import json

from .memory_context import prompt_facts
from .operations_access import inherit_peer_origins, permitted_run_sources_sql, permitted_sources_sql, source_uses
from .operations_contracts import ChatMessage
from .operations_history import fts_query, related
from .platform_config import DiagnosisHalt
from .platform_model import OPTIONAL_CHAT_PREFIX, input_ceiling

TAIL_MESSAGES = 12
TAIL_TOKENS = 8_000
SCOPED_TURNS = """
    SELECT c.* FROM conversation_turns c JOIN case_tasks t ON t.id = c.task_id
    WHERE c.workspace_id = ? AND c.conversation_id = ? AND c.audience = ?
      AND c.run_id = ? AND c.context_epoch = ? AND c.recipient_id = ? AND c.rowid < ?
      AND """ + permitted_sources_sql("c.id", "c.workspace_id", "c.conversation_id") + " AND " + permitted_run_sources_sql("c.id")

CURRENT_EXCHANGES = """
    AND t.kind = 'group_chat' AND t.state = 'done' AND c.reply IS NOT NULL
"""


def prior_scope(row):
    return tuple(row[key] for key in (
        "workspace_id", "conversation_id", "audience", "run_id", "context_epoch", "recipient_id", "sequence", "task_id",
    ))


def attributed(raw, limit=None):
    message = ChatMessage.model_validate_json(raw)
    text = message.text
    return {
        "id": message.id, "actor": message.actor_id, "kind": message.actor_kind,
        "farm_time": message.farm_time.isoformat(), "text": text if limit is None else text[:limit],
        **({"mentions": message.mentions} if message.mentions else {}),
        **({"excerpt": True} if limit is not None and len(text) > limit else {}),
    }


def exchange(row, limit=None):
    return [attributed(row["request"], limit), attributed(row["reply"], limit)]


def inputs(db, row, scope, budget):
    corrections = []
    previous_ids = []
    protected_tokens = 0
    request = attributed(row["request"])
    for prior in db.execute(SCOPED_TURNS + """
        AND (c.correction_open = 1 OR EXISTS (
            SELECT 1 FROM conversation_turns resolution
            WHERE resolution.id = c.resolved_by AND resolution.rowid > ?
        ))
        ORDER BY c.rowid
    """, (*prior_scope(row), row["sequence"])):
        correction = attributed(prior["request"])
        protected_tokens += input_ceiling(correction)[0]
        if protected_tokens > budget:
            raise DiagnosisHalt("context_limit", "Unresolved corrections exceed the protected conversation input budget.")
        corrections.append(correction)
        previous_ids.append(prior["id"])
    protected = {
        "workspace_id": scope.workspace_id, "conversation_id": scope.conversation_id, "audience": scope.audience,
        "caller_id": scope.caller_id, "recipient_id": scope.agent_id, "context_epoch": scope.context_epoch,
        "conversation_run_id": scope.run_id, "task_id": scope.task_id,
        "asset_id": scope.asset_id, "authority": "conversation_read_only",
        "request": request, "unresolved_corrections": corrections,
    }
    tail = []
    sources = set()
    for pair in db.execute(SCOPED_TURNS + CURRENT_EXCHANGES + " ORDER BY c.rowid DESC LIMIT ?",
                           (*prior_scope(row), TAIL_MESSAGES // 2)):
        candidate = [exchange(pair), *tail]
        if input_ceiling(candidate)[0] > TAIL_TOKENS:
            break
        tail = candidate
        previous_ids.append(pair["id"])
        sources.update(source_uses(db, pair["id"]))
    inherit_peer_origins(db, row["id"], previous_ids)
    messages = [{
        "role": "user",
        "content": "Current attributed request and protected context\n" + json.dumps(protected, ensure_ascii=False),
    }]
    if tail:
        messages.insert(0, {
            "role": "user", "content": OPTIONAL_CHAT_PREFIX + json.dumps(tail, ensure_ascii=False, separators=(",", ":")),
        })
    memory, memory_sources = prompt_facts(
        db, row["id"], scope.workspace_id, scope.agent_id, scope.asset_id, scope.source_ids, scope.run_id,
        persona=scope.caller_id if scope.audience == scope.caller_id else None,
    )
    if memory:
        messages.append({"role": "user", "content": memory})
    sources.update(memory_sources)
    return messages, sources


def search(db, row, scope, *, query=None, message_id=None):
    sql = SCOPED_TURNS + CURRENT_EXCHANGES
    params = prior_scope(row)
    if message_id:
        sql += " AND (c.id = ? OR c.id || ':reply' = ?)"
        params += (message_id, message_id)
    match = fts_query(query)
    if query is not None:
        sql += """ AND c.id IN (SELECT id FROM operations_history_fts
            WHERE kind = 'turn' AND operations_history_fts MATCH ?)"""
        params += (match or '""',)
    matches = db.execute(sql + " ORDER BY c.rowid DESC LIMIT 4", params).fetchall()
    inherit_peer_origins(db, row["id"], [item["id"] for item in matches])
    sources = set().union(*(source_uses(db, item["id"]) for item in matches))
    memory, related_sources = related(db, row, scope, match)
    return {
        "context_epoch": row["context_epoch"],
        "matches": [[message | {"validity": "current"} for message in exchange(item, limit=350)] for item in matches],
        "facts": memory,
    }, sources | related_sources
