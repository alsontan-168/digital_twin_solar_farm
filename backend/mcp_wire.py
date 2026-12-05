"""Bounded Streamable HTTP transport shared by the external MCP connectors."""

import logging
import re
from contextvars import ContextVar

import httpx

from .connector_contracts import ConnectorError

MAX_RESPONSE = 64 * 1024
MAX_REQUESTS = 6
TOOL_NAME = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
LOOPBACK = {"127.0.0.1", "::1", "localhost"}

ISSUES = {
    "source_auth": "Check the configured credentials and use Reconnect to submit a replacement.",
    "source_unavailable": "Check that the configured MCP listener is running and reachable, then use Test.",
    "source_timeout": "The MCP listener did not complete the bounded read in time. Check its health and use Test.",
    "source_protocol": "The MCP listener returned an invalid or incompatible response.",
    "source_limit": "The MCP listener exceeded the bounded response or request allowance.",
}


def failure(code):
    return ConnectorError(502, code, ISSUES[code])


# The SDK logs validation exceptions and their raw input. Suppress upstream
# diagnostic records in this exchange's context, leaving local SDK logs intact.
_upstream = ContextVar("mcp_upstream", default=False)


def _safe_log(_record):
    return not _upstream.get()


for _logger in (
    "root", "mcp.client.streamable_http", "mcp.client.session", "mcp.shared.session", "mcp.shared.experimental.tasks.in_memory_task_store",
    "httpx", "httpcore.connection", "httpcore.http11", "httpcore.http2", "httpcore.connection_pool",
):
    logging.getLogger(_logger).addFilter(_safe_log)


class BoundedBody(httpx.AsyncByteStream):
    def __init__(self, body, transport):
        self.body, self.transport = body, transport

    async def __aiter__(self):
        async for chunk in self.body:
            self.transport.remaining -= len(chunk)
            if self.transport.remaining < 0:
                self.transport.reject("source_limit")
            yield chunk

    async def aclose(self):
        await self.body.aclose()


class BoundedTransport(httpx.AsyncHTTPTransport):
    issues = ISSUES

    def __init__(self, endpoint, *, limit=MAX_RESPONSE, max_requests=MAX_REQUESTS):
        super().__init__(trust_env=False, retries=0)
        self.endpoint = httpx.URL(endpoint)
        self.remaining = limit
        self.max_requests = max_requests
        self.requests = 0
        self.problem = None

    def reject(self, code):
        self.problem = self.problem or code
        raise httpx.TransportError(self.issues[code])

    def require_healthy(self):
        if self.problem:
            raise ConnectorError(502, self.problem, self.issues[self.problem])

    async def handle_async_request(self, request):
        if self.problem:
            self.reject(self.problem)
        self.requests += 1
        if self.requests > self.max_requests:
            self.reject("source_limit")
        if request.url != self.endpoint:
            self.reject("source_protocol")
        try:
            response = await super().handle_async_request(request)
        except httpx.TimeoutException:
            self.reject("source_timeout")
        except httpx.HTTPError:
            self.reject("source_unavailable")
        try:
            if response.status_code in (401, 403):
                self.reject("source_auth")
            if 300 <= response.status_code < 400 or response.headers.get("content-encoding", "identity") != "identity":
                self.reject("source_protocol")
            if response.status_code >= 500:
                self.reject("source_unavailable")
        except httpx.TransportError:
            await response.aclose()
            raise
        response.stream = BoundedBody(response.stream, self)
        return response
