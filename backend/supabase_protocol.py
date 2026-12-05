"""Bounded Streamable HTTP exchange with the hosted Supabase MCP server.

The backend, not the operator, builds the endpoint: one project, the database
feature group only, and Supabase's server-side read-only mode. Only the reviewed
table listing and SQL tools are ever called, and SQL must be a single read.
"""

import asyncio
import json
import os
import re
from datetime import timedelta
from urllib.parse import urlencode, urlsplit

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import McpError
from mcp.types import TextContent

from .connector_contracts import ConnectorError, MCPCapability
from .mcp_wire import LOOPBACK, TOOL_NAME, BoundedTransport, _upstream
from .supabase_contracts import REVIEWED_TOOLS

DEFAULT_URL = "https://mcp.supabase.com/mcp"
DEFAULT_API = "https://api.supabase.com"
MAX_PROJECTS = 100
MAX_PROJECT_LIST = 256 * 1024
EXCHANGE_SECONDS = 15
MAX_RESPONSE = 512 * 1024
MAX_REQUESTS = 8
MAX_TOOLS = 64
MAX_RESULT = 32 * 1024
MAX_TABLES = 50
TABLE = re.compile(r"[A-Za-z0-9_.$-]{1,128}")
READ_SQL = re.compile(r"\s*(select|with|explain|show|table|values)\b", re.IGNORECASE)

ISSUES = {
    "source_auth": "Supabase refused the credential. Use Sign in with Supabase again or replace the access token.",
    "source_unavailable": "The Supabase MCP server was unreachable. Check the network and use Test.",
    "source_timeout": "The Supabase MCP server did not answer in time. Use Test to retry.",
    "source_protocol": "The Supabase MCP server returned an unexpected response.",
    "source_limit": "The Supabase response exceeded the bounded size or request allowance.",
    "unsupported_capability": "The server did not offer the reviewed list_tables and execute_sql database tools.",
    "endpoint_not_configured": "The Supabase MCP base URL must be HTTPS or a local loopback test listener.",
    "project_required": "Choose a Supabase project for this connector.",
    "project_list_auth": "Supabase did not let this sign-in list projects. Sign in again and allow project access.",
}


def failure(code):
    return ConnectorError(502, code, ISSUES[code])


class SupabaseTransport(BoundedTransport):
    issues = ISSUES


def base_url():
    return checked_url(os.environ.get("SOLAR_SUPABASE_MCP_URL", DEFAULT_URL))


def checked_url(configured):
    try:
        url = urlsplit(configured)
        url.port  # noqa: B018 - validates the port.
    except ValueError:
        raise failure("endpoint_not_configured") from None
    loopback = url.scheme == "http" and url.hostname in LOOPBACK
    if not (url.scheme == "https" or loopback) or url.query or url.fragment or url.username is not None:
        raise failure("endpoint_not_configured")
    return configured


def endpoint(project_ref):
    if not project_ref:
        raise ConnectorError(409, "project_required", ISSUES["project_required"])
    query = urlencode({"project_ref": project_ref, "read_only": "true", "features": "database"})
    return f"{base_url()}?{query}"


def reviewed(tool):
    properties = (tool.inputSchema or {}).get("properties") or {}
    if tool.name == "execute_sql":
        return (properties.get("query") or {}).get("type") == "string"
    return tool.name == "list_tables"


def discovery(tools, secret):
    if tools.nextCursor is not None or len(tools.tools) > MAX_TOOLS:
        raise failure("source_limit")
    items = [item for item in tools.tools if TOOL_NAME.fullmatch(item.name) and secret not in item.name]
    if len({item.name for item in items}) != len(items):
        raise failure("source_protocol")
    return [MCPCapability(name=item.name, reviewed=item.name in REVIEWED_TOOLS and reviewed(item)) for item in items]


def read_only_sql(sql):
    """A client-side guard in front of Supabase's read-only database role."""
    text = sql.strip().removesuffix(";")
    if not READ_SQL.match(text) or ";" in text or "--" in text or "/*" in text:
        raise ConnectorError(422, "read_only_sql", "Use one SELECT or WITH statement without comments.")
    return text


def text_of(result, secret):
    text = "\n".join(item.text for item in result.content if isinstance(item, TextContent))
    if secret in text:
        raise failure("source_protocol")
    return text[:MAX_RESULT], len(text) > MAX_RESULT


def table_names(text):
    """Name the listed tables for the setup summary. The listing may sit inside a text wrapper."""
    start, end = text.find("["), text.rfind("]")
    try:
        tables = json.loads(text[start:end + 1]) if 0 <= start < end else []
    except ValueError:
        return []
    names = [item.get("name") for item in tables if isinstance(item, dict)] if isinstance(tables, list) else []
    return list(dict.fromkeys(name for name in names if isinstance(name, str) and TABLE.fullmatch(name)))[:MAX_TABLES]


def connector_error(exc):
    """Task groups can wrap a deliberate refusal raised inside the session."""
    if isinstance(exc, ConnectorError):
        return exc
    if isinstance(exc, BaseExceptionGroup):
        return next(filter(None, map(connector_error, exc.exceptions)), None)
    return None


async def exchange(project_ref, secret, operation=None, sql=None, *, seconds=EXCHANGE_SECONDS):
    """Initialize, review the tools and run at most one reviewed call.

    Returns (server info, protocol, capabilities, text, truncated). Without an
    operation, the setup test lists public tables.
    """
    if not secret:
        raise failure("source_auth")
    url = endpoint(project_ref)
    query = read_only_sql(sql) if operation == "execute_sql" else None
    transport = SupabaseTransport(url, limit=MAX_RESPONSE, max_requests=MAX_REQUESTS)
    headers = {"Accept-Encoding": "identity", "Authorization": f"Bearer {secret}"}
    marker = _upstream.set(True)

    async def check_message(message):
        if isinstance(message, Exception):
            transport.reject("source_protocol")

    try:
        async with asyncio.timeout(seconds):
            async with httpx.AsyncClient(transport=transport, headers=headers, timeout=seconds, trust_env=False) as http:
                async with streamable_http_client(url, http_client=http) as (reader, writer, _):
                    async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=seconds),
                                             message_handler=check_message) as session:
                        hello = await session.initialize()
                        capabilities = discovery(await session.list_tools(), secret)
                        transport.require_healthy()
                        if not all(any(item.name == name and item.reviewed for item in capabilities)
                                   for name in REVIEWED_TOOLS):
                            raise failure("unsupported_capability")
                        if operation == "execute_sql":
                            result = await session.call_tool("execute_sql", {"query": query})
                        else:
                            result = await session.call_tool("list_tables", {"schemas": ["public"]})
                        text, truncated = text_of(result, secret)
                        if result.isError:
                            raise ConnectorError(422, "query_failed",
                                                 "Supabase rejected the read: " + " ".join(text.split())[:300])
            transport.require_healthy()
            info = (hello.serverInfo.name[:64], (hello.serverInfo.version or "")[:64] or None)
            return info, hello.protocolVersion, capabilities, text, truncated
    except TimeoutError:
        raise failure(transport.problem or "source_timeout") from None
    except McpError as exc:
        raise failure(transport.problem or ("source_timeout" if exc.error.code == 408 else "source_protocol")) from None
    except ConnectorError:
        raise
    except Exception as exc:
        raise connector_error(exc) or failure(transport.problem or "source_protocol") from None
    finally:
        _upstream.reset(marker)


def api_url():
    """The Management API host that lists the signed-in account's projects."""
    return checked_url(os.environ.get("SOLAR_SUPABASE_API_URL", DEFAULT_API).rstrip("/"))


def project_entries(data):
    """Keep well-formed project entries. The Management API names the ref as id, and newer versions as ref too."""
    if not isinstance(data, list):
        raise failure("source_protocol")
    found = {}
    for item in data[:MAX_PROJECTS]:
        if not isinstance(item, dict):
            continue
        ref = item.get("ref") or item.get("id")
        name = item.get("name")
        if not isinstance(ref, str) or not re.fullmatch(r"[a-z]{20}", ref) or not isinstance(name, str) or ref in found:
            continue
        found[ref] = {"ref": ref, "name": name[:128],
                      **{key: item[key][:64] for key in ("region", "status") if isinstance(item.get(key), str)}}
    return list(found.values())


async def list_projects(secret):
    if not secret:
        raise failure("source_auth")
    url = api_url() + "/v1/projects"
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=EXCHANGE_SECONDS, follow_redirects=False) as http:
            async with http.stream("GET", url, headers={"Authorization": f"Bearer {secret}", "Accept": "application/json"}) as response:
                body = b""
                async for chunk in response.aiter_bytes():
                    body += chunk
                    if len(body) > MAX_PROJECT_LIST:
                        raise failure("source_limit")
    except httpx.TimeoutException:
        raise failure("source_timeout") from None
    except httpx.HTTPError:
        raise failure("source_unavailable") from None
    if response.status_code in (401, 403):
        raise ConnectorError(502, "source_auth", ISSUES["project_list_auth"])
    if response.status_code != 200:
        raise failure("source_unavailable")
    try:
        return project_entries(json.loads(body))
    except ValueError:
        raise failure("source_protocol") from None
