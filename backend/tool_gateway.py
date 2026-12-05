"""The audited tool boundary every agent run goes through: per-run budget, repeat guard and tool ledger."""

import asyncio
import json
from collections.abc import AsyncGenerator
from contextlib import aclosing
from itertools import chain
from typing import cast
from time import monotonic

import httpx
from agents import FunctionTool, RunConfig, Runner
from mcp.shared.exceptions import McpError
from mcp.types import CONNECTION_CLOSED

from .compaction import compaction_filter
from .agent_settings import disabled_tools
from .platform_config import DiagnosisHalt
from .platform_ledger import begin_tool, update_tool
from .storage import connect

TOOL_RESULT_BYTE_LIMIT = 8_192


class ToolAllowance:
    def __init__(self):
        self.last_results = {}
        self.retried = False
        self.repeat_halt = None

    def repeated(self, operation, arguments, result):
        return self.repeats(operation, arguments, result) >= 3

    def repeats(self, operation, arguments, result):
        """How many times in a row this call has returned this same outcome."""
        successful = result["status"] == "ok"
        call = (operation, json.dumps(arguments, sort_keys=True, separators=(",", ":")) if successful else None)
        normalized = json.dumps(result, sort_keys=True, separators=(",", ":"))
        previous, count = self.last_results.get(call, (None, 0))
        if successful and previous != normalized:
            self.last_results.pop((operation, None), None)
        count = count + 1 if previous == normalized else 1
        self.last_results[call] = normalized, count
        return count


class ToolGateway:
    finish_after_evidence = False

    def __init__(self, trace, mcp, operations, *, allowance=None):
        self.trace = trace
        self.scope = trace.scope
        self.mcp = mcp
        with connect(trace.path) as db:
            self.disabled_tools = disabled_tools(db, self.scope.workspace_id, self.scope.agent_id)
        self.operations = tuple(name for name in operations if name not in self.disabled_tools)
        self.allowance = allowance if allowance is not None else ToolAllowance()
        self.evidence: set[str] = set()
        self.serial = asyncio.Lock()
        self.pending = {}

    def allows(self, operation):
        return operation in self.operations

    def begin(self, operation):
        self.trace.check_time()
        try:
            with connect(self.trace.path) as db, db:
                db.execute("BEGIN IMMEDIATE")
                self.trace.require_active(db)
                self.trace.check_time()
                return begin_tool(db, self.scope, self.trace.limits, operation)
        except DiagnosisHalt as exc:
            raise self.trace.fail(exc.code, str(exc)) from None

    def complete(self, attempt, arguments, result):
        self.trace.check_time()
        data = result.get("data")
        attempt.status = result["status"]
        attempt.code = result.get("code")
        attempt.detail = result.get("detail")
        if data is not None:
            if self.is_evidence(attempt, data):
                attempt.evidence_id = self.evidence_id(attempt, data)
            attempt.evidence = data
        with connect(self.trace.path) as db, db:
            db.execute("BEGIN IMMEDIATE")
            case = self.trace.require_active(db)
            self.trace.check_time()
            if attempt.evidence_id:
                self.record_evidence(db, attempt, data)
            update_tool(db, self.scope.root_id, attempt)
            self.trace.publish_tools(db, case, [attempt])
        if self.allowance.repeated(attempt.operation, arguments, result):
            self.allowance.repeat_halt = self.trace.fail(
                "repeat_limit", "Three identical tool outcomes returned without new evidence.",
            )
            raise self.allowance.repeat_halt
        if attempt.evidence_id:
            if attempt.operation != "get_evidence":
                self.evidence.add(attempt.evidence_id)
            result["evidence_id"] = attempt.evidence_id
        return json.dumps(result, separators=(",", ":"))

    def is_evidence(self, attempt, data):
        return True

    def evidence_id(self, attempt, data):
        return f"{self.scope.root_id}:read:{attempt.number}"

    def record_evidence(self, db, attempt, data):
        pass

    def audit_batch(self, calls, *, blocked=None):
        first = next(calls, None)
        if first is None:
            return
        accepted = {}
        attempts = []
        refusal = None
        overflow = None
        with connect(self.trace.path) as db, db:
            db.execute("BEGIN IMMEDIATE")
            case = self.trace.require_active(db)
            self.trace.check_time()
            for call in chain((first,), calls):
                try:
                    attempt = begin_tool(db, self.scope, self.trace.limits, call.name)
                except DiagnosisHalt as exc:
                    overflow = exc
                    break
                attempts.append(attempt)
                if not self.allows(call.name):
                    attempt.status, attempt.code = "refused", "out_of_scope"
                    attempt.detail = "The assigned role has no grant for this operation."
                elif not call.call_id or call.call_id in accepted:
                    attempt.status, attempt.code = "refused", "provider_error"
                    attempt.detail = "The provider returned an empty or duplicate tool call ID."
                else:
                    accepted[call.call_id] = attempt
                if attempt.status == "refused" and refusal is None:
                    refusal = DiagnosisHalt(attempt.code, attempt.detail)
            halt = blocked or overflow or refusal
            if halt:
                for attempt in attempts:
                    if attempt.status == "running":
                        attempt.status, attempt.code = "cancelled", halt.code
                        attempt.detail = "The batch was blocked before execution."
                    update_tool(db, self.scope.root_id, attempt)
            if attempts:
                self.trace.publish_tools(db, case, attempts)
        if blocked:
            # The terminal response owns the outcome. Its calls were counted
            # above and never registered for execution.
            return
        if halt:
            raise self.trace.fail(halt.code, str(halt))
        self.pending = accepted

    async def invoke(self, operation, context, raw_arguments):
        if context.context is not self.scope:
            raise self.trace.fail("out_of_scope", "The SDK tool call lacks the active diagnostic scope.")
        async with self.serial:
            self.trace.check_time()
            with connect(self.trace.path) as db:
                self.trace.require_active(db)
                if operation in disabled_tools(db, self.scope.workspace_id, self.scope.agent_id):
                    raise self.trace.fail("out_of_scope", "This tool was disabled in the agent settings.")
            attempt = self.pending.pop(context.tool_call_id, None)
            if attempt is None or attempt.operation != operation:
                raise self.trace.fail("provider_error", "The SDK tool call does not match an audited provider attempt.")
            limits = self.trace.limits
            self.trace.io_deadline = monotonic() + min(limits.inactivity_seconds, limits.request_seconds)
            try:
                try:
                    arguments = json.loads(raw_arguments)
                    if not isinstance(arguments, dict):
                        raise ValueError()
                except ValueError:
                    return self.complete(attempt, None, tool_problem(
                        "refused", "invalid_arguments", "Supply a JSON object matching this read's schema.",
                    ))
                while True:
                    outcome = await self.read(operation, arguments)
                    reply = self.complete(attempt, arguments, outcome)
                    if outcome.get("code") in ("superseded", "out_of_scope", "timeout"):
                        raise self.trace.fail(outcome["code"], outcome["detail"])
                    if not outcome.get("retryable") or self.allowance.retried or not self.can_retry(operation):
                        return reply
                    if not self.trace.spend_step_allowance('transient_read_retry'):
                        return reply
                    self.allowance.retried = True
                    attempt = self.begin(operation)
            finally:
                self.trace.io_deadline = None

    def can_retry(self, operation):
        return True

    async def read(self, operation, arguments):
        try:
            self.trace.check_time()
            async with asyncio.timeout(self.trace.expires_at - monotonic()):
                result = await self.mcp.call_tool(operation, arguments)
            self.trace.check_time()
            return self.decode_result(operation, result)
        except (TimeoutError, httpx.TimeoutException):
            return tool_problem("failed", "timeout", "The Solar MCP read exceeded the useful-activity deadline.")
        except httpx.TransportError:
            return tool_problem("failed", "transient_read", "The read transport was interrupted.", retryable=True)
        except McpError as exc:
            if exc.error.code in (408, -32001):
                return tool_problem("failed", "timeout", "The Solar MCP read exceeded its deadline.")
            if exc.error.code == CONNECTION_CLOSED:
                return tool_problem("failed", "transient_read", "The read connection closed.", retryable=True)
            return tool_problem("failed", "invalid_read", "Solar MCP could not complete the read.")
        except (AttributeError, TypeError, ValueError):
            return tool_problem("failed", "invalid_read", "Solar MCP returned an unexpected read result.")

    def decode_result(self, operation, result):
        if len(result.content) == 1 and result.content[0].type == "text":
            return self.decode_text(result.content[0])
        return tool_problem("failed", "invalid_read", "Solar MCP returned an unexpected read result.")

    def decode_text(self, item):
        if item.type == "text":
            if len(item.text.encode()) > TOOL_RESULT_BYTE_LIMIT:
                return tool_problem("failed", "read_result_limit", "This read exceeded the bounded evidence size.")
            decoded = json.loads(item.text)
            if isinstance(decoded, dict) and decoded.get("status") in ("ok", "refused", "failed"):
                return decoded
        return tool_problem("failed", "invalid_read", "Solar MCP returned an unexpected read result.")

    async def sdk_tools(self):
        if not self.operations:
            return []
        tools = [self.sdk_tool(tool) for tool in await self.mcp.list_tools() if self.allows(tool.name)]
        if {tool.name for tool in tools} != set(self.operations):
            raise DiagnosisHalt("provider_unavailable", "The scoped Solar MCP reads are unavailable.")
        return tools

    def sdk_tool(self, tool):
        async def invoke(context, arguments):
            return await self.invoke(tool.name, context, arguments)

        return FunctionTool(tool.name, tool.description or "", tool.inputSchema, invoke)


def tool_problem(status, code, detail, *, retryable=False):
    return {"status": status, "code": code, "detail": detail, "retryable": retryable}


async def consume(agent, inputs, scope, remaining, trace):
    result = Runner.run_streamed(
        agent, inputs, context=scope, max_turns=remaining,
        run_config=RunConfig(tracing_disabled=True, trace_include_sensitive_data=False,
                             call_model_input_filter=compaction_filter(trace.limits.input_budget, scope.task_id)),
    )
    try:
        # stream_events is an async generator; its declared AsyncIterator type omits aclose.
        async with aclosing(cast(AsyncGenerator, result.stream_events())) as stream:
            async for _event in stream:
                if trace.halt:
                    result.cancel()
                    raise trace.halt
        if result.run_loop_exception:
            raise result.run_loop_exception
    finally:
        if not result.is_complete:
            result.cancel()
        if result.run_loop_task is not None:
            await asyncio.gather(result.run_loop_task, return_exceptions=True)
    if trace.halt:
        raise trace.halt
    return result.final_output
