"""One run's door to the platform: the role's MCP endpoint, its allowed tools and the run's tool budget."""

import json
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import timedelta
from typing import Any, Literal, Protocol

import httpx
from agents import FunctionTool
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import McpError

from ..platform_config import PlatformLimits
from ..tool_gateway import ToolAllowance
from .client import VsfError
from .config import Role, VsfSettings
from .tools import IDEMPOTENT_TOOLS, PLATFORM_ROLE_TOOLS, READ_TOOLS

SESSION_SECONDS = 30
CALL_SECONDS = 60


class GatewayTrace(Protocol):
    limits: PlatformLimits

    def check_time(self) -> None: ...
    def fail(self, code: str, detail: str) -> Exception: ...
    def record(self, name: str, arguments: dict, result: dict) -> None: ...


class Guards(Protocol):
    async def check(self, role: Role, tool: str, args: dict) -> dict | None: ...
    async def record(self, role: Role, tool: str, args: dict, result: dict) -> None: ...
    async def schedule_recheck(self, role: Role, args: dict) -> dict: ...


SCHEDULE_RECHECK_DESCRIPTION = (
    "Wake yourself again after a number of simulated minutes, for example to check recovery after six comparable "
    "5-minute intervals. Use this instead of waiting or polling.")
SCHEDULE_RECHECK_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["incident_id", "after_minutes", "reason"],
    "properties": {
        "incident_id": {"type": ["string", "null"], "description": "Incident to recheck, or null for a plant-wide check"},
        "after_minutes": {"type": "integer", "minimum": 5, "maximum": 1440, "description": "Simulated minutes from now"},
        "reason": {"type": "string", "description": "What to check when it fires"},
    },
}


def problem(code: str, message: str, hint: str | None = None) -> dict:
    return {"ok": False, "error": {"code": code, "message": message, "hint": hint}}


@asynccontextmanager
async def role_session(settings: VsfSettings, role: Role, *, token_role: Role | None = None) -> AsyncIterator[ClientSession]:
    """An initialized MCP session to /mcp/{role}/ using the token of `token_role` (default: the same role)."""
    refused: list[int] = []

    async def watch(response: httpx.Response) -> None:
        if response.status_code in (401, 403):
            refused.append(response.status_code)

    token = settings.tokens[token_role or role].get_secret_value()
    try:
        async with AsyncExitStack() as stack:
            http = await stack.enter_async_context(httpx.AsyncClient(
                headers={"Authorization": f"Bearer {token}"}, timeout=SESSION_SECONDS, trust_env=False,
                event_hooks={"response": [watch]}))
            reader, writer, _ = await stack.enter_async_context(
                streamable_http_client(f"{settings.url}/mcp/{role}/", http_client=http))
            session = await stack.enter_async_context(
                ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=CALL_SECONDS)))
            await session.initialize()
            yield session
    except VsfError:
        raise
    except Exception as exc:
        if refused:
            raise VsfError(refused[0], "not_allowed", f"The platform refused the {role} MCP endpoint for this token.") from None
        if isinstance(exc, BaseExceptionGroup):
            raise VsfError(503, "upstream_unavailable", "The platform MCP endpoint is unreachable.") from None
        raise


class VsfGateway:
    """`async with VsfGateway(...) as gateway:` holds one MCP session for one run."""

    def __init__(self, trace: GatewayTrace, settings: VsfSettings, role: Role, *, mode: Literal["case", "chat"],
                 guards: Guards | None = None, idempotency_prefix: str | None = None):
        self.trace = trace
        self.settings = settings
        self.role: Role = role
        self.mode = mode
        self.guards = guards
        self.idempotency_prefix = idempotency_prefix
        self.allowed = PLATFORM_ROLE_TOOLS[role] & READ_TOOLS if mode == "chat" else PLATFORM_ROLE_TOOLS[role]
        self.allowance = ToolAllowance()
        self.calls = 0
        self._stack: AsyncExitStack | None = None
        self._session: ClientSession | None = None

    async def __aenter__(self) -> "VsfGateway":
        self._stack = AsyncExitStack()
        try:
            self._session = await self._stack.enter_async_context(role_session(self.settings, self.role))
        except BaseException:
            await self._stack.aclose()
            raise
        return self

    async def __aexit__(self, *exc_info) -> None:
        if self._stack is not None:
            await self._stack.aclose()
        self._stack = self._session = None

    @property
    def session(self) -> ClientSession:
        if self._session is None:
            raise RuntimeError("Use VsfGateway inside `async with`.")
        return self._session

    @property
    def local_tools(self) -> frozenset[str]:
        return frozenset({"schedule_recheck"}) if self.mode == "case" and self.guards else frozenset()

    async def sdk_tools(self) -> list[FunctionTool]:
        listed = (await self.session.list_tools()).tools
        tools = [self._sdk_tool(tool.name, tool.description or "", tool.inputSchema)
                 for tool in listed if tool.name in self.allowed]
        if {tool.name for tool in tools} != self.allowed:
            raise self.trace.fail("provider_unavailable", "The platform does not offer this role's expected tools.")
        if "schedule_recheck" in self.local_tools:
            tools.append(self._sdk_tool("schedule_recheck", SCHEDULE_RECHECK_DESCRIPTION, SCHEDULE_RECHECK_SCHEMA))
        return tools

    def _sdk_tool(self, name: str, description: str, schema: dict[str, Any]) -> FunctionTool:
        async def invoke(_context, raw: str) -> str:
            return await self.call(name, raw)

        # The platform validates arguments itself and answers with an ok:false envelope.
        return FunctionTool(name=name, description=description, params_json_schema=schema, on_invoke_tool=invoke,
                            strict_json_schema=False)

    async def call(self, name: str, arguments: dict | str) -> str:
        self.trace.check_time()
        parsed: object = arguments
        if isinstance(arguments, str):
            try:
                parsed = json.loads(arguments or "{}")
            except ValueError:
                parsed = None
        arguments = parsed if isinstance(parsed, dict) else {}
        if not isinstance(parsed, dict):
            result = problem("invalid_argument", "Tool arguments must be a JSON object.")
        elif name in self.local_tools and self.guards:
            result = await self.guards.schedule_recheck(self.role, arguments)
        elif name not in self.allowed:
            result = problem("not_allowed", f"{name} is not available to {self.role} in a {self.mode} run.")
        else:
            if name in IDEMPOTENT_TOOLS and self.idempotency_prefix and not arguments.get("idempotency_key"):
                from .runtime import idempotency_key
                arguments = {**arguments, "idempotency_key": idempotency_key(self.idempotency_prefix, name, arguments)}
            # A chat run's tool budget and repeat guard belong to its chat gateway, shared by the whole tree.
            self.calls += 1
            if self.mode == "case" and self.calls > self.trace.limits.root_tools:
                raise self.trace.fail("tool_limit", "The run used its whole tool budget.")
            refused = await self.guards.check(self.role, name, arguments) if self.guards else None
            result = refused or await self._forward(name, arguments)
            if self.guards and not refused and result.get("ok"):
                await self.guards.record(self.role, name, arguments, result)
        self.trace.record(name, arguments, result)
        outcome = {"status": "ok" if result.get("ok") else "failed", "data": result.get("data"), "error": result.get("error")}
        repeats = self.allowance.repeats(name, arguments, outcome) if self.mode == "case" else 0
        if repeats >= 4:
            raise self.trace.fail("repeat_limit", "Four identical tool outcomes returned without new evidence.")
        if repeats == 3:
            # A third identical outcome first asks the agent to wrap up; only a fourth stops the run.
            result = problem("repeated_result", "This call returned the same result three times in a row. Nothing has "
                             "changed: finish now with what you already have and reply with your summary.")
        return json.dumps(result, separators=(",", ":"))

    async def _forward(self, name: str, arguments: dict) -> dict:
        try:
            reply = await self.session.call_tool(name, arguments)
        except McpError as exc:
            return problem("upstream_unavailable", f"The platform could not run {name}: {exc.error.message}")
        except (httpx.HTTPError, OSError):
            return problem("upstream_unavailable", f"The platform connection failed during {name}.")
        if isinstance(reply.structuredContent, dict):
            return reply.structuredContent
        text = next((item.text for item in reply.content if item.type == "text"), None)
        try:
            decoded = json.loads(text) if text else None
        except ValueError:
            decoded = None
        return decoded if isinstance(decoded, dict) else problem("upstream_unavailable", f"{name} returned no result.")
