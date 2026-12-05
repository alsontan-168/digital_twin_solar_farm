"""Read-only anatomy assembled from the same role definitions and runtime ledger."""

from dataclasses import replace
from datetime import UTC, datetime
from hashlib import sha256
from json import loads
from typing import Literal, cast

from pydantic import BaseModel

from .agent_definitions import skill
from .agent_settings import disabled_tools, documents
from .ai_spend import workspace_cap
from .connector_reads import receipt_is_current, snapshot_scope_grants
from .inspection_import_store import PREFIX as MEDIA_PREFIX, people_can_read, selection_current
from .operations_access import conversation_humans, permitted_sources_sql
from .operations_store import CHAT_SOURCE, ChatError, require_conversation
from .operations_tasks import ROLE_SOURCES, ChatScope, conversation_sources
from .operations_tools import ChatReads
from .peer_contracts import AgentID
from .peer_runtime import CHILD_SECONDS, CHILD_TURNS, MAX_CONSULTATIONS, MAX_DEPTH
from .platform_ledger import configured_case_caps
from .remote_mcp_reads import external_tools
from .role_memory import RoleMemory, facts, private_preferences, private_usage, usage
from .seed import PLANT_SCOPE
from .vsf.config import AGENT_ROLES
from .vsf.skills import scenarios
from .vsf.tools import PLATFORM_ROLE_TOOLS, READ_TOOLS


class AuthoredDocument(BaseModel):
    id: str
    revision: str
    text: str


class ProfileTask(BaseModel):
    id: str
    kind: str
    state: str
    deadline: datetime | None = None
    tools: list[str] = []
    source_ids: list[str] = []


class ProfileCheckpoint(BaseModel):
    """A simulator case checkpoint. Kept in the response shape for existing clients; it is always empty now."""

    case_id: str
    asset_id: str
    revision: int
    stage: str
    budget_id: str
    remaining: dict[str, int]
    physical_cap_usd: int
    evidence_ids: list[str]
    recorded_holds: int


class ProfileLimits(BaseModel):
    config_revision: str
    root_turns: int
    root_tools: int
    root_seconds: float
    request_seconds: float
    inactivity_seconds: float
    input_budget: int
    case_starts: int
    case_turns: int
    case_tools: int
    case_microusd: int | None
    workspace_microusd: int | None
    consultation_depth: int
    consultation_starts: int
    consultation_turns: int
    consultation_seconds: int
    stop_control: str


class ProfileSnapshotGrant(BaseModel):
    source_id: str
    asset_id: str
    configuration_revision: int


class AgentProfile(BaseModel):
    """The role's anatomy in one conversation. `snapshot_grants`, `checkpoint` and `learning_outcome` belonged to the
    removed simulator and stay empty."""

    role_id: AgentID
    label: str
    run_id: str
    context_epoch: int
    audience: str
    soul: AuthoredDocument
    playbooks: list[AuthoredDocument]
    source_ids: list[str]
    snapshot_grants: list[ProfileSnapshotGrant]
    tool_grants: list[ProfileSnapshotGrant] = []
    inspection_grants: list[ProfileSnapshotGrant]
    tools: list[str]
    limits: ProfileLimits
    memory: RoleMemory
    current_task: ProfileTask | None = None
    checkpoint: ProfileCheckpoint | None = None
    consultations: list[ProfileTask]
    learning_outcome: Literal["learned", "full", "ineligible"] | None = None


def document(identity, text):
    return AuthoredDocument(id=identity, text=text, revision=sha256(text.encode("utf-8")).hexdigest())


def profile(db, path, clock, caller, role_id, conversation_id, asset_id, limits, *, platform):
    conversation = require_conversation(db, caller, conversation_id)
    if not any(member.kind == "agent" and member.id == role_id for member in conversation.members):
        raise ChatError(404, "This role is outside the selected conversation.")
    workspace_id = caller.workspace_id
    audience_sources = conversation_sources(db, workspace_id, conversation.id)
    sources = audience_sources & ROLE_SOURCES[role_id]
    if CHAT_SOURCE not in sources:
        raise ChatError(404, "This role is unavailable to the conversation audience.")
    task = db.execute("""
        SELECT t.id, t.kind, t.state, t.record, json_extract(t.record, '$.deadline') deadline,
               json_extract(c.command, '$.asset_id') asset_id,
               json_extract(c.command, '$.inspection_frame_ids') inspection_frames
        FROM conversation_turns c JOIN case_tasks t ON c.task_id = t.id AND t.kind = 'group_chat'
        WHERE c.workspace_id = ? AND c.conversation_id = ? AND c.audience = ?
          AND c.run_id = ? AND c.context_epoch = ? AND c.recipient_id = ?
          AND t.state IN ('ready', 'running')
          AND EXISTS (
              SELECT 1 FROM conversation_members m WHERE m.workspace_id = c.workspace_id
              AND m.conversation_id = c.conversation_id AND m.kind = 'human' AND m.member_id = c.caller_id
          ) AND
    """ + permitted_sources_sql("c.id", "c.workspace_id", "c.conversation_id") + """
        ORDER BY t.state = 'running' DESC, c.rowid DESC LIMIT 1
    """, (workspace_id, conversation.id, conversation.audience, clock.run_id, clock.context_epoch,
          role_id)).fetchone()
    peer_rows = db.execute("""
        SELECT t.id, t.state, t.kind, t.record, json_extract(t.record, '$.deadline') deadline
        FROM peer_consultations p JOIN case_tasks t ON t.id = p.task_id
        JOIN conversation_turns c ON c.id = p.origin_message_id
        WHERE c.workspace_id = ? AND c.conversation_id = ? AND c.audience = ?
          AND c.run_id = ? AND c.context_epoch = ?
          AND (json_extract(t.record, '$.recipient_id') = ? OR c.recipient_id = ?) AND
    """ + permitted_sources_sql("c.id", "c.workspace_id", "c.conversation_id") + """
        ORDER BY t.state = 'running' DESC, p.rowid DESC LIMIT 4
    """, (workspace_id, conversation.id, conversation.audience, clock.run_id, clock.context_epoch,
          role_id, role_id)).fetchall()
    charter = db.execute("SELECT label FROM agent_roles WHERE id = ?", (role_id,)).fetchone()
    scope = ChatScope(workspace_id, conversation.id, conversation.audience, caller.persona.id, role_id,
                      "", "", "", clock.run_id, clock.context_epoch, "", asset_id, sources, 0)
    preferences = private_preferences(db, workspace_id, role_id, caller.persona.id) if conversation.audience != "workspace" else []
    connector_grants = connector_profile_grants(db, scope, task)
    remote_tools = [grant for grant in connector_grants if grant.source_id.startswith("tool-")]
    databases = [grant for grant in connector_grants if grant.source_id.startswith("supabase-")]
    inspection_grants = [grant for grant in connector_grants if grant.source_id.startswith(MEDIA_PREFIX)]
    platform_reads = sorted(PLATFORM_ROLE_TOOLS[AGENT_ROLES[role_id]] & READ_TOOLS) if platform else []
    chat_tools = chat_capabilities(path, scope, databases, platform=platform_reads)
    playbooks = [document(f"scenario:{name}", skill(role_id, f"scenarios/{name}")) for name in scenarios(role_id)]
    current = None
    if task:
        frozen = loads(task["record"]).get("source_ids") or sources
        current_sources = set(frozen) & sources
        selected_frames = tuple(loads(task["inspection_frames"] or "[]"))
        task_scope = replace(scope, source_ids=frozenset(current_sources), inspection_frame_ids=selected_frames)
        external = external_tools(db, workspace_id, task["id"], role_id,
                                  conversation_humans(db, workspace_id, conversation.id))
        current_tools = [] if selected_frames and not inspection_grants else chat_capabilities(
            path, task_scope, databases, external, platform=platform_reads,
        )
        current = task_profile(task, current_sources, current_tools)
    caps = configured_case_caps(limits)
    today = datetime.now(UTC).date().isoformat()
    return AgentProfile(
        role_id=role_id, label=charter["label"], audience=conversation.audience,
        run_id=clock.run_id, context_epoch=clock.context_epoch,
        soul=document("soul", documents(db, workspace_id, role_id)["soul"]),
        playbooks=playbooks, source_ids=sorted(sources),
        tools=[tool for tool in chat_tools if tool not in disabled_tools(db, workspace_id, role_id)], snapshot_grants=[],
        tool_grants=remote_tools,
        inspection_grants=inspection_grants,
        limits=ProfileLimits(
            config_revision=limits.config_stamp, root_turns=limits.root_turns, root_tools=limits.root_tools,
            root_seconds=limits.root_seconds, request_seconds=limits.request_seconds,
            inactivity_seconds=limits.inactivity_seconds, input_budget=limits.input_budget, case_starts=cast(int, caps["case_starts"]),
            case_turns=cast(int, caps["case_turns"]), case_tools=cast(int, caps["case_tools"]),
            case_microusd=caps["case_ai_microusd"],
            workspace_microusd=workspace_cap(db, workspace_id, today, limits),
            consultation_depth=MAX_DEPTH, consultation_starts=MAX_CONSULTATIONS, consultation_turns=CHILD_TURNS,
            consultation_seconds=CHILD_SECONDS,
            stop_control="Stop in the active conversation. A stop cancels pending descendants.",
        ),
        current_task=current,
        consultations=[task_profile(peer, set(loads(peer["record"])["source_ids"])) for peer in peer_rows],
        memory=RoleMemory(facts=profile_facts(db, workspace_id, role_id, sources, asset_id),
                          usage=usage(db, workspace_id, role_id), private_preferences=preferences,
                          private_bytes=private_usage(preferences)),
    )


def within(asset_id, candidate):
    return asset_id == PLANT_SCOPE or candidate == asset_id or candidate.startswith(asset_id + ".")


def profile_facts(db, workspace_id, role_id, sources, asset_id):
    return [fact for fact in facts(db, workspace_id, role_id, sources)
            if any(within(asset_id, candidate) for candidate in (fact.asset_id, *fact.affected_footprint))]


def task_profile(task, sources, tools=()):
    return ProfileTask(id=task["id"], kind=task["kind"], state=task["state"], deadline=task["deadline"],
                       tools=list(tools), source_ids=sorted(sources))


def chat_capabilities(path, scope, databases=(), external=(), *, platform=()):
    reads = ChatReads(path, scope, lambda: None, supabase=bool(databases),
                      external=() if scope.inspection_frame_ids else external)
    if scope.inspection_frame_ids:
        return list(reads.operations)
    return [*reads.operations, *platform, "consult_peer"]


def connector_profile_grants(db, scope, task):
    identities = conversation_humans(db, scope.workspace_id, scope.conversation_id)
    media_allowed = people_can_read(db, scope.workspace_id, identities)
    selected = task and loads(task["inspection_frames"] or "[]")
    if selected:
        media_allowed = media_allowed and selection_current(db, scope.workspace_id, task["id"], scope.agent_id, identities)
    if task and (selected or task["state"] == "running"):
        receipts = db.execute("""
            SELECT * FROM snapshot_run_receipts WHERE root_id = ? AND role = ? ORDER BY source_id, asset_id
        """, (task["id"], scope.agent_id))
        return [ProfileSnapshotGrant(source_id=row["source_id"], asset_id=row["asset_id"],
                                     configuration_revision=row["configuration_revision"])
                for row in receipts if receipt_is_current(db, scope.workspace_id, row)
                and (not row["source_id"].startswith(("mcp-", "supabase-", "tool-")) or identities == loads(row["authorities"]).keys())
                and (not row["source_id"].startswith(MEDIA_PREFIX) or media_allowed)]
    asset_id = (task["asset_id"] or scope.asset_id) if task else scope.asset_id
    return [ProfileSnapshotGrant(source_id=source, asset_id=asset, configuration_revision=revision)
            for (source, asset, role, revision, _), _ in snapshot_scope_grants(
                db, scope.workspace_id, scope.agent_id, sorted(identities), asset_id,
            ) if role == scope.agent_id and (not source.startswith(MEDIA_PREFIX) or media_allowed)]
