"""The SDK tool coordinating bounded, inline runs on the Operations runtime."""

import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from time import monotonic
from uuid import uuid4

from agents import FunctionTool
from agents.exceptions import MaxTurnsExceeded, ModelBehaviorError
from openai import APITimeoutError
from pydantic import ValidationError

from .agent_definitions import shared
from .agent_settings import instructions as settings_instructions
from .connector_reads import inherited_snapshot_versions
from .memory_context import FACT_POLICY, bind_dependencies, fact_excerpt, prompt_data, select_facts, uses_private_preferences
from .operations_access import origin_caller_sql, permitted_sources_sql, record_peer_origin, record_sources
from .operations_contracts import ChatTask
from .operations_store import CHAT_SOURCE, publish
from .operations_tasks import ROLE_SOURCES, ChatRun, require_active
from .peer_contracts import AssigneeAccount, ConsultPeer, EvidenceScope, PeerTask, SpecialistFinding
from .peer_store import SELECT, finish_peer, insert_peer, peer_task, require_peer_active, result
from .platform_config import DiagnosisHalt
from .platform_ledger import balances, check_start
from .supabase_contracts import READ_SUPABASE
from .supabase_reads import commit_evidence as commit_supabase_evidence
from .tool_gateway import ToolGateway, tool_problem
from .vsf.gateway import VsfGateway

CONSULT = "consult_peer"
MAX_DEPTH = 2
MAX_CONSULTATIONS = 6
CHILD_TURNS = 6
CHILD_SECONDS = 180
# There is no pinned evidence to pass: the specialist reads the platform with its own role's tools.
PLATFORM_EVIDENCE = "platform"
DESCRIPTION = (
    "Ask a specialist for a read-only finding using fresh context. Use a stable purpose and a short scoped brief "
    "that names the incident, devices and time window. Set evidence_ids to [\"platform\"]: the specialist reads the "
    "Solar-Farm platform with its own role's read-only tools. The result contract is specialist_finding_v1. "
    "Set rework to null unless revisiting an ended consultation in this root; then specify its task ID and why."
)
# Platform answers larger than this ask the model to narrow the read instead of filling its context.
PLATFORM_RESULT_BYTE_LIMIT = 24_576


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def problem(code, detail):
    return tool_problem("refused", code, detail)


def require_platform_evidence(command):
    if set(command.evidence_ids) != {PLATFORM_EVIDENCE}:
        raise DiagnosisHalt("evidence_scope", "Pass evidence_ids [\"platform\"]: the specialist reads the platform itself.")


def lineage(db, parent_scope, recipient_id):
    depth = 1
    parent_id = parent_scope.task_id
    if recipient_id == parent_scope.agent_id:
        raise DiagnosisHalt("ancestor_cycle", "The requested role already appears in this task's ancestry.")
    origin = parent_scope.origin_scope
    while origin and parent_id != origin.task_id:
        task = peer_task(db.execute(SELECT + " WHERE p.task_id = ?", (parent_id,)).fetchone())
        if recipient_id == task.requester_id:
            raise DiagnosisHalt("ancestor_cycle", "The requested role already appears in this task's ancestry.")
        parent_id = task.parent_task_id
        depth += 1
    if depth > MAX_DEPTH:
        raise DiagnosisHalt("depth_limit", "Two delegation edges are allowed in the original conversation.")
    return depth


def find_prior(db, key, scope):
    # Private origins can match their own work. Public tasks can be recognized
    # by a DM with the same evidence, without moving its account into that DM.
    return db.execute(SELECT + """
        JOIN conversation_turns c ON c.id = p.origin_message_id
        WHERE p.logical_key = ? AND c.workspace_id = ? AND c.run_id = ? AND c.context_epoch = ?
          AND (c.conversation_id = ? OR (c.audience = 'workspace' AND EXISTS (
            SELECT 1 FROM conversation_members member WHERE member.workspace_id = c.workspace_id
              AND member.conversation_id = c.conversation_id AND member.member_id = ? AND member.kind = 'human'
          )))
          AND """ + origin_caller_sql("c") + " AND " + permitted_sources_sql("c.id", "c.workspace_id", "c.conversation_id") + """
        ORDER BY (t.state = 'running') DESC, p.rowid DESC LIMIT 1
    """, (key, scope.workspace_id, scope.run_id, scope.context_epoch, scope.conversation_id, scope.caller_id)).fetchone()


def reference(task, state=None):
    return {"task_id": task.id, "status": state or task.state}


def tool_account(db, row):
    envelope = result(db, row)
    task, observed = envelope.task, envelope.runtime_observed
    return {
        **reference(task), "recipient_id": task.recipient_id, "code": task.code,
        "assignee_account": envelope.assignee_account.model_dump(mode="json") if envelope.assignee_account else None,
        "runtime_observed": {
            "evidence_scope_version": task.evidence_scope.version,
            "tools": [tool.model_dump(include={"operation", "status", "code", "evidence_id"}) for tool in observed.tools],
            "accounted_microusd": observed.accounted_microusd, "unconfirmed_microusd": observed.unconfirmed_microusd,
            "model_requests": len(observed.requests), "action_job_ids": [], "verdict_ids": [],
            "missing_observations": [tool.operation for tool in observed.tools if tool.status != "ok"],
        },
    }


class PeerConsultations:
    def __init__(self, runtime):
        self.runtime = runtime

    def begin(self, db, clock, parent, trace, reads, command):
        scope = parent.scope
        row = require_active(db, scope)
        trace.check_time()
        depth = lineage(db, scope, command.recipient_id)
        if scope.agent_id != "farm_manager" and command.recipient_id == "farm_manager":
            raise DiagnosisHalt("recipient_scope", "A specialist may consult the other specialist.")
        origin = scope.origin_scope or scope
        if scope.audience == "workspace" and not db.execute("""
            SELECT 1 FROM conversation_members WHERE workspace_id = ? AND conversation_id = ?
                AND member_id = ? AND kind = 'agent'
        """, (scope.workspace_id, scope.conversation_id, command.recipient_id)).fetchone():
            raise DiagnosisHalt("recipient_scope", "The specialist is outside the Operations group.")
        root = ChatTask.model_validate_json(row["task"])
        require_platform_evidence(command)
        used = {CHAT_SOURCE}
        sources = scope.source_ids & ROLE_SOURCES[command.recipient_id] & used
        memory = select_facts(db, scope.workspace_id, command.recipient_id, scope.asset_id, sources, scope.run_id)
        snapshot_versions = inherited_snapshot_versions(db, origin.root_id, used)
        # Platform reads are live, so a finding is reused only inside the conversation turn that asked for it.
        version = digest([{
            "run": scope.run_id, "epoch": scope.context_epoch,
            "outcomes": [fact_excerpt(item) for item in memory],
            **({"snapshot_grants": snapshot_versions} if snapshot_versions else {}),
        }, origin.task_id])
        evidence = EvidenceScope(asset_id=scope.asset_id, run_id=scope.run_id, context_epoch=scope.context_epoch,
                                 evidence_ids=sorted(set(command.evidence_ids)), version=version)
        key = digest([scope.run_id, command.purpose, command.recipient_id, scope.asset_id, version, command.result_contract])
        prior = find_prior(db, key, scope)
        if prior and prior["state"] == "running":
            previous = peer_task(prior)
            require_peer_active(db, previous)
            if datetime.now(UTC) >= previous.deadline:
                return tool_problem("failed", "superseded", "The earlier specialist deadline has elapsed.")
            record_peer_origin(db, row["id"], prior["origin_message_id"])
            if previous.root_task_id != origin.task_id:
                return {"status": "ok", "code": "pending_peer", "data": reference(previous, "pending")}
            return {"status": "ok", "data": reference(previous, "pending")}
        previous = None
        if command.rework:
            if (not prior or prior["task_id"] != command.rework.prior_task_id
                    or prior["root_task_id"] != origin.task_id):
                raise DiagnosisHalt("rework_scope", "Rework needs the latest ended matching task from the original root.")
            previous = peer_task(prior)
        elif prior:
            previous = peer_task(prior)
            validated = previous.state == "done" and previous.code == "validated" and bool(prior["account"])
            status = "ok" if validated else "failed"
            record_peer_origin(db, row["id"], prior["origin_message_id"])
            if previous.origin_conversation_id != scope.conversation_id:
                data = reference(previous)
                if not validated:
                    data["code"] = previous.code if previous.code != "validated" else "invalid_output"
                return {"status": status, "data": data}
            data = tool_account(db, prior)
            if not validated:
                data["assignee_account"] = None
            return {"status": status, "data": data}
        started = datetime.now(UTC)
        if db.execute("SELECT count(*) FROM peer_consultations WHERE root_task_id = ?", (origin.task_id,)).fetchone()[0] >= MAX_CONSULTATIONS:
            raise DiagnosisHalt("consultation_limit", "The original root already started six consultations.")
        deadline = min(root.deadline, started + timedelta(seconds=CHILD_SECONDS))
        if scope.peer:
            deadline = min(deadline, scope.peer.deadline)
        turns = CHILD_TURNS
        if previous:
            deadline = min(deadline, previous.deadline)
            turns -= db.execute("""
                SELECT count(*) FROM peer_consultations p JOIN platform_requests r ON r.root_id = p.task_id
                WHERE p.root_task_id = ? AND p.logical_key = ?
            """, (origin.task_id, key)).fetchone()[0]
            if previous.code == "invalid_output":
                if db.execute("""
                    SELECT 1 FROM peer_consultations p JOIN case_tasks t ON t.id = p.task_id
                    JOIN case_tasks prior ON prior.id = json_extract(t.record, '$.rework.prior_task_id')
                    WHERE p.root_task_id = ? AND json_extract(prior.record, '$.code') = 'invalid_output'
                """, (origin.task_id,)).fetchone():
                    raise DiagnosisHalt("repair_limit", "The original tree already corrected a structured output.")
                original_request = db.execute("""
                    SELECT json_extract(controls, '$.correction_deadline') FROM platform_roots WHERE id = ?
                """, (previous.id,)).fetchone()
                if original_request and original_request[0]:
                    deadline = min(deadline, datetime.fromisoformat(original_request[0]))
        if turns <= 0:
            raise DiagnosisHalt("root_limit", "The logical specialist task exhausted its original model turns.")
        hard_deadline = min(parent.deadline, monotonic() + CHILD_SECONDS,
                            origin.original_deadline + (deadline - root.deadline).total_seconds())
        trace.check_time()
        if hard_deadline <= monotonic() or deadline <= started:
            raise DiagnosisHalt("timeout", "The original specialist deadline has elapsed.")
        limits = replace(trace.limits, root_turns=turns, root_seconds=(deadline - started).total_seconds())
        check_start(db, scope.workspace_id, scope.budget_id,
                    balances(db, scope.workspace_id, scope.budget_id, limits, started), limits, started, resuming=True)
        soul = settings_instructions(db, scope.workspace_id, command.recipient_id)
        task_id = f"peer_{uuid4().hex}"
        brief, rework = command.brief, command.rework
        if uses_private_preferences(db, row["id"]):
            # The parent has private presentation data. Send the typed
            # purpose and pinned IDs without forwarding any parent model prose.
            brief = f"Provide {command.purpose.replace('_', ' ')} using the selected evidence."
            if rework:
                rework = rework.model_copy(update={"reason": "Revisit the selected evidence."})
        task = PeerTask(
            id=task_id, parent_task_id=scope.task_id, root_task_id=origin.task_id, requester_id=scope.agent_id,
            recipient_id=command.recipient_id, origin_conversation_id=scope.conversation_id, audience=scope.audience,
            evidence_scope=evidence, source_ids=sorted(sources),
            role_revision=sha256(soul.encode()).hexdigest(), depth=depth, purpose=command.purpose, brief=brief,
            result_contract=command.result_contract, rework=rework, started_at=started,
            original_root_deadline=root.deadline, deadline=deadline,
        )
        insert_peer(db, task, scope.message_id, key, scope.budget_id, limits)
        bind_dependencies(db, row["id"], scope.workspace_id, command.recipient_id, memory)
        record_sources(db, scope.message_id, used)
        publish(db, clock, scope.message_id, scope.agent_id, consultation=task)
        child_scope = replace(scope, task_id=task_id, root_id=task_id, agent_id=command.recipient_id,
                              source_ids=sources, peer=task, origin_scope=origin)
        instructions = f"{soul.strip()}\n\n{shared('consultation')} {FACT_POLICY}"
        return ChatRun(child_scope, instructions, hard_deadline), limits, prompt_data(memory)

    async def consult(self, parent, trace, reads, arguments, gateway):
        try:
            command = ConsultPeer.model_validate(arguments)
        except ValidationError:
            return problem("invalid_arguments", "Supply the typed specialist, purpose, evidence IDs and result contract.")
        try:
            prepared = self.runtime.transaction(
                lambda db, clock: self.begin(db, clock, parent, trace, reads, command),
            )
        except DiagnosisHalt as exc:
            return problem(exc.code, str(exc))
        if isinstance(prepared, dict):
            return prepared
        child, limits, memory = prepared
        return await self.execute(child, limits, memory, gateway)

    async def execute(self, child, limits, memory, parent_gateway):
        task = child.scope.peer
        trace = self.runtime.new_trace(child, limits=limits)
        brief = json.dumps({
            "requester": task.requester_id, "purpose": task.purpose, "brief": task.brief,
            "selected_evidence": task.evidence_scope.model_dump(), "result_contract": task.result_contract,
            "rework_reason": task.rework.reason if task.rework else None,
        }, ensure_ascii=False)
        messages = [{"role": "user", "content": "Scoped specialist brief\n" + brief}]
        if memory:
            messages.append({"role": "user", "content": memory})
        account, code, detail = None, "interrupted", "The original conversation interrupted this specialist."
        try:
            async with asyncio.timeout(child.deadline - monotonic()):
                value, gateway = await self.runtime.run_chat(
                    child, trace, messages, output_type=SpecialistFinding, parent_gateway=parent_gateway,
                )
                trace.check_time()
                if not isinstance(value, SpecialistFinding) or any(
                    not set(claim.evidence_ids) <= gateway.evidence for claim in value.claims
                ):
                    raise DiagnosisHalt("invalid_output", "The specialist result must cite only its actual successful reads.")
                account = AssigneeAccount(**value.model_dump())
                code, detail = "validated", "The specialist returned a schema-valid finding."
        except asyncio.CancelledError:
            if monotonic() >= child.deadline:
                code, detail = "timeout", "The original conversation deadline elapsed."
            raise
        except (TimeoutError, APITimeoutError):
            code, detail = "timeout", "The specialist exceeded its original deadline or request timeout."
        except MaxTurnsExceeded:
            code, detail = "root_limit", "The specialist exhausted its original six model turns."
        except ModelBehaviorError:
            code, detail = "invalid_output", "The specialist output did not match the finding contract."
        except DiagnosisHalt as exc:
            code, detail = exc.code, str(exc)
        except Exception as exc:
            code, detail = (
                (trace.halt.code, str(trace.halt)) if trace.halt
                else ("provider_error", f"The specialist encountered a runtime error ({type(exc).__name__}).")
            )
        finally:
            result_at_commit = self.runtime.transaction(
                lambda db, clock: self.settle(db, clock, child, trace, code, detail, account),
            )
        return result_at_commit

    def settle(self, db, clock, child, trace, code, detail, account):
        task = child.scope.peer
        try:
            require_active(db, child.scope)
        except DiagnosisHalt as exc:
            code, detail, account = exc.code, str(exc), None
        else:
            if trace.output:
                db.execute("UPDATE platform_roots SET partial_output = ? WHERE id = ? AND outcome IS NULL",
                           (trace.output, child.scope.root_id))
            if code == "invalid_output":
                remaining = trace.request_deadline - monotonic()
                cutoff = datetime.now(UTC) + timedelta(seconds=remaining)
                db.execute("""
                    UPDATE platform_roots SET controls = json_set(controls, '$.correction_deadline', ?)
                    WHERE id = ? AND outcome IS NULL
                """, (cutoff.isoformat(), child.scope.root_id))
        if code == "validated" and monotonic() >= child.deadline:
            code, detail, account = "timeout", "The specialist exceeded its original deadline.", None
        updated, tools = finish_peer(db, task, code, detail, account)
        if not updated:
            return tool_problem("failed", "superseded", "The specialist's original conversation has ended.")
        if clock.run_id == child.scope.run_id and clock.context_epoch == child.scope.context_epoch:
            publish(db, clock, child.scope.message_id, task.recipient_id, consultation=updated,
                    assignee_account=account, tools=tools)
        outcome = tool_account(db, db.execute(SELECT + " WHERE p.task_id = ?", (task.id,)).fetchone())
        return {"status": "ok" if code == "validated" else "failed", "data": outcome}


class ConsultationGateway(ToolGateway):
    """A chat run's tools: local reads over Solar MCP, the role's read-only platform tools, and consult_peer."""

    def __init__(self, trace, mcp, reads, service, run, parent=None, *, platform: VsfGateway | None = None):
        # A platform tool wins over a same-named local one: the platform is the farm's source of truth.
        self.platform_tools = frozenset(platform.allowed) if platform else frozenset()
        local = tuple(name for name in reads.operations if name not in self.platform_tools)
        super().__init__(trace, mcp, local + tuple(sorted(self.platform_tools)),
                         allowance=parent.allowance if parent else None)
        self.reads, self.service, self.run, self.platform = reads, service, run, platform
        self.consults = CONSULT not in self.disabled_tools and (not run.scope.peer or run.scope.peer.depth < MAX_DEPTH)

    def allows(self, operation):
        return self.consults if operation == CONSULT else super().allows(operation)

    async def sdk_tools(self):
        tools = await (self.chat_tools() if self.platform else super().sdk_tools())
        if self.consults:
            async def invoke(context, arguments):
                return await self.invoke(CONSULT, context, arguments)

            tools.append(FunctionTool(CONSULT, DESCRIPTION, ConsultPeer.model_json_schema(), invoke))
        return tools

    async def chat_tools(self):
        assert self.platform is not None
        local = {name for name in self.operations if name not in self.platform_tools}
        tools = [self.sdk_tool(tool) for tool in await self.mcp.list_tools() if tool.name in local] if local else []
        tools += [self.platform_tool(tool) for tool in (await self.platform.session.list_tools()).tools
                  if tool.name in self.platform_tools and self.allows(tool.name)]
        if {tool.name for tool in tools} != set(self.operations):
            raise DiagnosisHalt("provider_unavailable", "The role's chat reads are unavailable.")
        return tools

    def platform_tool(self, tool):
        async def invoke(context, arguments):
            return await self.invoke(tool.name, context, arguments)

        # The platform validates its own arguments and answers ok:false, so its schema is passed through verbatim.
        return FunctionTool(tool.name, tool.description or "", tool.inputSchema, invoke, strict_json_schema=False)

    async def platform_read(self, operation, arguments):
        assert self.platform is not None
        try:
            async with asyncio.timeout(self.trace.expires_at - monotonic()):
                result = json.loads(await self.platform.call(operation, arguments))
        except TimeoutError:
            return tool_problem("failed", "timeout", "The platform read exceeded the useful-activity deadline.")
        return platform_outcome(result)

    async def read(self, operation, arguments):
        if operation in self.platform_tools:
            return await self.platform_read(operation, arguments)
        if operation != CONSULT:
            return await super().read(operation, arguments)
        # An inline wait transfers this serial execution slot to the child.
        # Only the original subtree deadline governs the parent's wait.
        self.trace.io_deadline = None
        return await self.service.consult(self.run, self.trace, self.reads, arguments, self)

    def is_evidence(self, attempt, data):
        return attempt.status == "ok" and (attempt.operation != CONSULT or bool(data.get("assignee_account")))

    def evidence_id(self, attempt, data):
        if attempt.operation == READ_SUPABASE:
            return data["id"]
        return super().evidence_id(attempt, data)

    def record_evidence(self, db, attempt, data):
        if attempt.operation == READ_SUPABASE:
            commit_supabase_evidence(db, self.scope, data)

    def complete(self, attempt, arguments, result):
        if attempt.operation == CONSULT:
            data = result.get("data", {})
            # Brief paraphrasing and volatile provider fields do not reset the guard.
            arguments = [arguments.get("recipient_id"), arguments.get("purpose")] if arguments else None
        reply = super().complete(attempt, arguments, result)
        if self.allowance.repeat_halt:
            halt = self.allowance.repeat_halt
            raise self.trace.fail(halt.code, str(halt))
        if (attempt.operation == READ_SUPABASE or attempt.operation in self.reads.external) and result.get("code") == "source_revoked":
            raise self.trace.fail("source_revoked", result["detail"])
        if result.get("code") == "pending_peer":
            raise self.trace.fail("pending_peer", f"Consultation {data['task_id']} is pending in another conversation turn.")
        return reply


def platform_outcome(result):
    """A platform envelope as a chat tool outcome; `ok:false` is the model's answer, not a crash."""
    if result.get("ok") is True:
        data = {key: value for key, value in result.items() if key != "ok"}
        if len(json.dumps(data, separators=(",", ":")).encode()) > PLATFORM_RESULT_BYTE_LIMIT:
            return tool_problem("failed", "read_result_limit",
                                "This platform read is too large. Narrow it: fewer IDs, a shorter window or a smaller limit.")
        return {"status": "ok", "data": data}
    error = result.get("error") if isinstance(result.get("error"), dict) else {}
    code = error.get("code") or "invalid_read"
    detail = " ".join(str(part) for part in (error.get("message"), error.get("hint")) if part)
    return tool_problem("refused" if code in ("not_allowed", "invalid_argument") else "failed", code,
                        detail or "The platform could not complete the read.")
