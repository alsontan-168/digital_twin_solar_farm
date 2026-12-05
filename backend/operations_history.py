"""Bounded, scoped FTS5 lookups over attributed public records."""

import re

from .memory_context import bind_dependencies, fact_excerpt
from .role_memory import facts

SCHEMA = """
CREATE VIRTUAL TABLE IF NOT EXISTS operations_history_fts USING fts5(
    id UNINDEXED, kind UNINDEXED, text, tokenize = 'unicode61'
);
CREATE TABLE IF NOT EXISTS operations_history_initialized (version INTEGER PRIMARY KEY);

CREATE TRIGGER IF NOT EXISTS operations_history_turn_add AFTER INSERT ON conversation_turns BEGIN
    INSERT INTO operations_history_fts
    VALUES (new.id, 'turn', substr(json_extract(new.request, '$.text'), 1, 16000));
END;
CREATE TRIGGER IF NOT EXISTS operations_history_turn_reply AFTER UPDATE OF reply ON conversation_turns BEGIN
    DELETE FROM operations_history_fts WHERE id = new.id AND kind = 'turn';
    INSERT INTO operations_history_fts VALUES (new.id, 'turn',
        substr(json_extract(new.request, '$.text'), 1, 16000) || ' ' ||
        substr(coalesce(json_extract(new.reply, '$.text'), ''), 1, 15000));
END;
CREATE TRIGGER IF NOT EXISTS operations_history_fact_add AFTER INSERT ON role_memory BEGIN
    INSERT INTO operations_history_fts VALUES (new.id, 'fact',
        json_extract(new.record, '$.asset_id') || ' ' ||
        json_extract(new.record, '$.action') || ' ' ||
        json_extract(new.record, '$.result') || ' ' ||
        json_extract(new.record, '$.cause_status'));
END;
"""


def backfill(db):
    if not db.execute("INSERT OR IGNORE INTO operations_history_initialized VALUES (1)").rowcount:
        return
    db.execute("DELETE FROM operations_history_fts")
    db.execute("""
        INSERT INTO operations_history_fts
        SELECT id, 'turn', substr(json_extract(request, '$.text'), 1, 16000) || ' ' ||
           substr(coalesce(json_extract(reply, '$.text'), ''), 1, 15000) FROM conversation_turns
    """)
    db.execute("""
        INSERT INTO operations_history_fts SELECT id, 'fact',
          json_extract(record, '$.asset_id') || ' ' || json_extract(record, '$.action') || ' ' ||
          json_extract(record, '$.result') || ' ' || json_extract(record, '$.cause_status')
        FROM role_memory
    """)


def fts_query(query):
    # User/model syntax is always data. Cap the number of conjuncts as well as
    # the source text, page size and returned excerpts.
    words = re.findall(r"[^\W_]+", query or "")[:8]
    return " AND ".join(f'"{word}"' for word in words)


def related(db, turn, scope, match):
    if not match:
        return [], set()
    role_facts = facts(db, scope.workspace_id, scope.agent_id, scope.source_ids, asset_id=scope.asset_id)
    matched = {item[0] for item in db.execute("""
        SELECT f.id FROM operations_history_fts f JOIN role_memory m ON m.id = f.id
        WHERE operations_history_fts MATCH ? AND f.kind = 'fact'
          AND m.workspace_id = ? AND m.role_id = ?
    """, (match, scope.workspace_id, scope.agent_id))}
    selected = [item for item in role_facts if item.id in matched and item.status == "verified"][:3]
    bind_dependencies(db, turn["id"], scope.workspace_id, scope.agent_id, selected)
    dependencies = {source for item in selected for source in item.source_ids}
    return [fact_excerpt(item) for item in selected], dependencies
