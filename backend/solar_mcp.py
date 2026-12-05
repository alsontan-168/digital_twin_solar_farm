"""Solar MCP: the in-process MCP server that serves a chat run's local tools (operations_tools.ChatReads).

The run's scope travels inside the ASGI transport, never in the model's arguments or HTTP headers.
"""

from contextlib import asynccontextmanager

import httpx
from anyio import to_thread
from agents.mcp import MCPServerStreamableHttp
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.types import CallToolResult, TextContent, Tool
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.routing import Mount

from .inspection_import_store import FRAME_TOOL
from .operations_tools import ChatReads
from .seed import WORKSPACE_ID
from .supabase_contracts import READ_SUPABASE

SCOPE_KEY = "solar_chat_reads"


class SolarMCP:
    def __init__(self):
        server = Server("Solar MCP")
        self.session_manager = StreamableHTTPSessionManager(app=server, json_response=True, stateless=True)
        self._internal_app = Starlette(routes=[Mount("/solar-mcp", app=self.session_manager.handle_request)])
        self._ready = False

        def chat_reads() -> ChatReads | None:
            request = server.request_context.request
            reads = request.scope.get(SCOPE_KEY) if isinstance(request, Request) else None
            return reads if isinstance(reads, ChatReads) else None

        @server.list_tools()
        async def list_tools() -> list[Tool]:
            reads = chat_reads()
            return reads.list() if reads else []

        @server.call_tool(validate_input=False)
        async def call_tool(name: str, arguments: dict) -> CallToolResult:
            reads = chat_reads()
            if reads is None:
                return CallToolResult(isError=True, content=[TextContent(type="text", text="This tool is outside the task's scope.")])
            if name == FRAME_TOOL:
                return await to_thread.run_sync(reads.call_frames, arguments, abandon_on_cancel=True)
            if name in reads.external:
                return await reads.call_external(name, arguments)
            if name == READ_SUPABASE:
                return await reads.call_supabase(arguments)
            return await to_thread.run_sync(reads.call, name, arguments, abandon_on_cancel=True)

    @asynccontextmanager
    async def lifespan(self):
        async with self.session_manager.run():
            self._ready = True
            try:
                yield
            finally:
                self._ready = False

    @asynccontextmanager
    async def connect_chat(self, reads: ChatReads, timeout: float):
        if not self._ready or reads.scope.workspace_id != WORKSPACE_ID:
            raise PermissionError("Solar MCP requires an active workspace conversation.")

        async def scoped_app(scope, receive, send):
            await self._internal_app({**scope, SCOPE_KEY: reads}, receive, send)

        def http_client(**options):
            return httpx.AsyncClient(transport=httpx.ASGITransport(app=scoped_app), trust_env=False, **options)

        async with MCPServerStreamableHttp(
            name="Solar MCP",
            params={"url": "http://localhost/solar-mcp/", "httpx_client_factory": http_client, "timeout": timeout},
            client_session_timeout_seconds=timeout,
            cache_tools_list=True,
            max_retry_attempts=0,
        ) as client:
            yield client
