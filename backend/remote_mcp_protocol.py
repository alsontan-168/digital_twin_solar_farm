"""Bounded Streamable HTTP exchanges with operator-reviewed remote MCP servers."""

import asyncio
import json
import os
from datetime import timedelta
from hashlib import sha256
from urllib.parse import urlsplit

import httpx
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import McpError
from mcp.types import PaginatedRequestParams

from .connector_contracts import ConnectorError
from .mcp_wire import LOOPBACK, TOOL_NAME, BoundedTransport, _upstream
from .remote_mcp_contracts import RemoteTool

ISSUES = {
    "source_auth": "The server rejected the saved credential. Use Reconnect to submit a new token.",
    "source_unavailable": "The MCP server could not be reached. Check its URL and network access, then use Test.",
    "source_timeout": "The MCP server did not answer within the time allowed. Check its health and use Test.",
    "source_protocol": "The MCP server returned an invalid or incompatible response.",
    "source_limit": "The MCP server exceeded the response size or request allowance.",
}


def failure(code):
    return ConnectorError(502, code, ISSUES[code])


class RemoteTransport(BoundedTransport):
    issues = ISSUES


EXCHANGE_SECONDS = 15
MAX_RESPONSE = 512 * 1024
MAX_PAGES = 4
MAX_TOOLS = 64
MAX_REQUESTS = 4 + MAX_PAGES + 1
MAX_DESCRIPTION = 1000
MAX_SCHEMA_BYTES = 8 * 1024
MAX_ARGUMENT_BYTES = 16 * 1024
MAX_CONTENT_BYTES = 6 * 1024
def allowed_endpoint(endpoint, kind):
    """HTTPS anywhere, or HTTP on loopback when the backend operator allows local servers."""
    try:
        url = urlsplit(endpoint)
        port = url.port
    except ValueError:
        return False
    if (not url.hostname or url.username is not None or url.password is not None or url.fragment
            or "#" in endpoint or "\\" in endpoint or any(ord(char) < 33 or ord(char) > 126 for char in endpoint)):
        return False
    if url.scheme == "https":
        return True
    if url.scheme != "http" or not port or url.hostname not in LOOPBACK:
        return False
    return os.environ.get("SOLAR_REMOTE_MCP_LOOPBACK") == "1"


def fingerprint(tool):
    """The reviewed contract: the agent can call a tool only while this is unchanged."""
    annotations = tool.annotations.model_dump(exclude_none=True) if tool.annotations else {}
    contract = {"name": tool.name, "input": tool.inputSchema, "output": tool.outputSchema, "annotations": annotations}
    return sha256(json.dumps(contract, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def review(tool, kind):
    """Return (declared read-only, grantable, reason). Labels alone never grant: the operator still approves."""
    annotations = tool.annotations
    declared = bool(annotations and annotations.readOnlyHint is True and annotations.destructiveHint is not True)
    if len(json.dumps(tool.inputSchema, separators=(",", ":")).encode()) > MAX_SCHEMA_BYTES:
        return declared, False, "The input schema is larger than this workspace accepts."
    try:
        Draft202012Validator.check_schema(tool.inputSchema)
    except SchemaError:
        return declared, False, "The input schema is not valid JSON Schema."
    if annotations and annotations.destructiveHint is True:
        return False, False, "The server declares this tool destructive."
    if not declared:
        return False, False, "The server does not declare this tool read-only."
    return True, True, "The server declares this tool read-only. Approve it to make it available."


def describe(tool, kind, secret):
    if not TOOL_NAME.fullmatch(tool.name) or (secret and secret in tool.name):
        return None
    read_only, grantable, reason = review(tool, kind)
    text = " ".join((tool.description or "").split())[:MAX_DESCRIPTION]
    return RemoteTool(name=tool.name, description=text, input_schema=tool.inputSchema, read_only=read_only,
                      grantable=grantable, review=reason, fingerprint=fingerprint(tool))


async def list_all(session):
    tools, cursor = [], None
    for _ in range(MAX_PAGES):
        page = await session.list_tools(params=PaginatedRequestParams(cursor=cursor) if cursor else None)
        tools.extend(page.tools)
        if len(tools) > MAX_TOOLS:
            raise failure("source_limit")
        cursor = page.nextCursor
        if cursor is None:
            break
    else:
        raise failure("source_limit")
    if len({tool.name for tool in tools}) != len(tools):
        raise failure("source_protocol")
    return tools


async def exchange(config, secret, action, *, seconds=EXCHANGE_SECONDS):
    if not allowed_endpoint(config.endpoint, config.kind):
        raise failure("source_unavailable")
    if config.auth != "none" and secret is None:
        raise failure("source_auth")
    headers = {"Accept-Encoding": "identity"}
    if config.auth == "bearer":
        headers["Authorization"] = f"Bearer {secret}"
    elif config.auth == "api_key":
        headers["X-API-Key"] = secret
    transport = RemoteTransport(config.endpoint, limit=MAX_RESPONSE, max_requests=MAX_REQUESTS)
    marker = _upstream.set(True)

    async def check_message(message):
        if isinstance(message, Exception):
            transport.reject("source_protocol")

    try:
        async with asyncio.timeout(seconds):
            async with httpx.AsyncClient(transport=transport, headers=headers, timeout=seconds, trust_env=False) as http:
                async with streamable_http_client(config.endpoint, http_client=http) as (reader, writer, _):
                    async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=seconds),
                                             message_handler=check_message) as session:
                        hello = await session.initialize()
                        result = await action(session)
                        transport.require_healthy()
            transport.require_healthy()
            return hello, result
    except TimeoutError:
        raise failure(transport.problem or "source_timeout") from None
    except McpError as exc:
        raise failure(transport.problem or ("source_timeout" if exc.error.code == 408 else "source_protocol")) from None
    except ConnectorError:
        raise
    except Exception:
        raise failure(transport.problem or "source_protocol") from None
    finally:
        _upstream.reset(marker)


async def discover(config, secret):
    hello, tools = await exchange(config, secret, list_all)
    described = [item for tool in tools if (item := describe(tool, config.kind, secret))]
    info = hello.serverInfo
    name = " ".join(str(info.name).split())[:80] if info and info.name else None
    version = " ".join(str(info.version).split())[:40] if info and info.version else None
    return hello.protocolVersion, name, version, described


class SchemaChanged(ConnectorError):
    def __init__(self):
        super().__init__(409, "schema_changed",
                         "This tool changed on the server after it was approved. Test the connector and approve it again.")


def check_arguments(schema, arguments):
    if not isinstance(arguments, dict) or len(json.dumps(arguments).encode()) > MAX_ARGUMENT_BYTES:
        return False
    return not any(Draft202012Validator(schema).iter_errors(arguments))


def content_of(result, secret):
    """Untrusted remote output, bounded for the model's context."""
    if result.structuredContent is not None:
        content = result.structuredContent
    else:
        texts = [item.text for item in result.content if item.type == "text"]
        content = texts[0] if len(texts) == 1 else texts
        if isinstance(content, str):
            try:
                content = json.loads(content)
            except ValueError:
                pass
    text = json.dumps(content, ensure_ascii=False, separators=(",", ":"))
    if secret and secret in text:
        raise failure("source_protocol")
    omitted = sum(1 for item in result.content if item.type != "text")
    if len(text.encode()) > MAX_CONTENT_BYTES:
        content = text.encode()[:MAX_CONTENT_BYTES].decode("utf-8", "ignore")
        return content, True, omitted
    return content, False, omitted


async def call(config, secret, name, arguments, expected):
    async def action(session):
        # Raising inside the SDK's task group would wrap the error, so report the mismatch instead.
        current = next((tool for tool in await list_all(session) if tool.name == name), None)
        if current is None or fingerprint(current) != expected:
            return None
        return await session.call_tool(name, arguments)

    _, result = await exchange(config, secret, action)
    if result is None:
        raise SchemaChanged()
    content, truncated, omitted = content_of(result, secret)
    return content, truncated, omitted, bool(result.isError)
