"""OAuth 2.1 sign-in for the Supabase MCP server.

The operator signs in at Supabase in their own browser. The backend discovers the
authorization server from the MCP resource, registers itself as a client
dynamically, sends the browser there with a PKCE challenge, then exchanges the
returned code on the callback. Tokens go straight to git-ignored secret storage.
"""

import base64
import hashlib
import json
import secrets
import time
from dataclasses import dataclass, field
from threading import Lock
from urllib.parse import urlencode, urlsplit, urlunsplit

import httpx

from .connector_contracts import ConnectorError
from .mcp_wire import LOOPBACK

# List the account's projects to choose one, then read its database. Nothing that writes.
SCOPES = ("projects:read", "database:read")
CLIENT_NAME = "Solar Farm Agents"
PENDING_SECONDS = 600
MAX_PENDING = 32
MAX_METADATA = 64 * 1024
REFRESH_MARGIN = 60


def oauth_error(code, detail):
    return ConnectorError(502, code, detail)


def secure(url):
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return bool(parts.hostname) and (parts.scheme == "https" or (parts.scheme == "http" and parts.hostname in LOOPBACK))


def well_known(url, name):
    """RFC 8414 / RFC 9728: insert the well-known segment between host and path."""
    parts = urlsplit(url)
    path = parts.path.rstrip("/")
    return urlunsplit((parts.scheme, parts.netloc, f"/.well-known/{name}{path}", "", ""))


async def fetch_json(http, method, url, **kwargs):
    if not secure(url):
        raise oauth_error("oauth_metadata", "Supabase advertised an insecure OAuth endpoint.")
    try:
        response = await http.request(method, url, **kwargs)
    except httpx.HTTPError:
        raise oauth_error("source_unavailable", "Supabase sign-in could not reach the authorization server.") from None
    if len(response.content) > MAX_METADATA:
        raise oauth_error("source_limit", "The Supabase sign-in response was too large.")
    try:
        data = response.json()
    except ValueError:
        data = None
    return response.status_code, data if isinstance(data, dict) else None


@dataclass(frozen=True)
class AuthServer:
    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    registration_endpoint: str
    scope: str | None


async def discover(http, resource):
    status, protected = await fetch_json(http, "GET", well_known(resource, "oauth-protected-resource"))
    if status != 200 or not protected:
        status, protected = await fetch_json(http, "GET", well_known(resource.rsplit("/", 1)[0] + "/", "oauth-protected-resource"))
    servers = protected.get("authorization_servers") if protected else None
    if status != 200 or not isinstance(servers, list) or not servers or not isinstance(servers[0], str):
        raise oauth_error("oauth_metadata", "The Supabase MCP server did not advertise its authorization server.")
    issuer = servers[0].rstrip("/")
    status, metadata = await fetch_json(http, "GET", well_known(issuer, "oauth-authorization-server"))
    if status != 200 or not metadata or metadata.get("issuer", "").rstrip("/") != issuer:
        raise oauth_error("oauth_metadata", "The Supabase authorization server metadata did not match its issuer.")
    endpoints = [metadata.get(key) for key in ("authorization_endpoint", "token_endpoint", "registration_endpoint")]
    checked = [value for value in endpoints if isinstance(value, str) and secure(value)]
    if len(checked) != len(endpoints):
        raise oauth_error("oauth_metadata", "Supabase did not advertise dynamic client registration over HTTPS.")
    if "S256" not in (metadata.get("code_challenge_methods_supported") or []):
        raise oauth_error("oauth_metadata", "Supabase did not advertise PKCE with S256.")
    supported = metadata.get("scopes_supported") or (protected or {}).get("scopes_supported") or []
    scope = " ".join(item for item in SCOPES if item in supported)
    authorize, token, registration = checked
    return AuthServer(issuer, authorize, token, registration, scope=scope or None)


async def register(http, server, redirect_uri):
    body = {"client_name": CLIENT_NAME, "redirect_uris": [redirect_uri], "response_types": ["code"],
            "grant_types": ["authorization_code", "refresh_token"], "token_endpoint_auth_method": "client_secret_post"}
    if server.scope:
        body["scope"] = server.scope
    status, client = await fetch_json(http, "POST", server.registration_endpoint, json=body)
    if status not in (200, 201) or not client or not isinstance(client.get("client_id"), str):
        raise oauth_error("oauth_registration", "Supabase refused to register this app for sign-in.")
    secret = client.get("client_secret")
    return client["client_id"], secret if isinstance(secret, str) else None


def challenge(verifier):
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


@dataclass
class Pending:
    source_id: str
    workspace_id: str
    configuration_revision: int
    verifier: str
    redirect_uri: str
    resource: str
    server: AuthServer
    client_id: str
    client_secret: str | None
    created: float = field(default_factory=time.monotonic)


class PendingSignIns:
    """Single-use, short-lived sign-in attempts keyed by their state value."""

    def __init__(self):
        self.items = {}
        self.lock = Lock()

    def add(self, pending):
        state = secrets.token_urlsafe(32)
        with self.lock:
            self.prune()
            if len(self.items) >= MAX_PENDING:
                self.items.pop(next(iter(self.items)))
            self.items[state] = pending
        return state

    def take(self, state):
        with self.lock:
            self.prune()
            return self.items.pop(state, None) if isinstance(state, str) else None

    def prune(self):
        cutoff = time.monotonic() - PENDING_SECONDS
        for key in [key for key, item in self.items.items() if item.created < cutoff]:
            del self.items[key]


async def begin(pending_store, *, source_id, workspace_id, configuration_revision, resource, redirect_uri):
    async with httpx.AsyncClient(trust_env=False, timeout=10, follow_redirects=False) as http:
        server = await discover(http, resource)
        client_id, client_secret = await register(http, server, redirect_uri)
    verifier = secrets.token_urlsafe(64)
    state = pending_store.add(Pending(source_id, workspace_id, configuration_revision, verifier, redirect_uri,
                                      resource, server, client_id, client_secret))
    query = {"response_type": "code", "client_id": client_id, "redirect_uri": redirect_uri, "state": state,
             "code_challenge": challenge(verifier), "code_challenge_method": "S256", "resource": resource}
    if server.scope:
        query["scope"] = server.scope
    return f"{server.authorization_endpoint}?{urlencode(query)}"


def token_blob(data, pending_or_blob, previous_refresh=None):
    access = data.get("access_token") if data else None
    if not isinstance(access, str) or not access or str(data.get("token_type", "bearer")).lower() != "bearer":
        raise oauth_error("source_auth", "Supabase did not return a bearer access token. Sign in again.")
    expires_in = data.get("expires_in")
    refresh = data.get("refresh_token") if isinstance(data.get("refresh_token"), str) else previous_refresh
    source = pending_or_blob if isinstance(pending_or_blob, dict) else {
        "client_id": pending_or_blob.client_id, "client_secret": pending_or_blob.client_secret,
        "token_endpoint": pending_or_blob.server.token_endpoint, "resource": pending_or_blob.resource,
    }
    blob = {
        "access_token": access, "refresh_token": refresh,
        "expires_at": time.time() + expires_in if isinstance(expires_in, (int, float)) else None,
        **{key: source[key] for key in ("client_id", "client_secret", "token_endpoint", "resource")},
    }
    return json.dumps(blob, separators=(",", ":"))


async def finish(pending, code):
    form = {"grant_type": "authorization_code", "code": code, "redirect_uri": pending.redirect_uri,
            "client_id": pending.client_id, "code_verifier": pending.verifier, "resource": pending.resource}
    if pending.client_secret:
        form["client_secret"] = pending.client_secret
    async with httpx.AsyncClient(trust_env=False, timeout=10, follow_redirects=False) as http:
        # Supabase moved this endpoint from 201 to 200 on 2026-05-01. Accept both.
        status, data = await fetch_json(http, "POST", pending.server.token_endpoint, data=form)
    if status not in (200, 201):
        raise oauth_error("source_auth", "Supabase did not accept the sign-in code. Start Sign in with Supabase again.")
    return token_blob(data, pending)


def needs_refresh(blob):
    expires = blob.get("expires_at")
    return isinstance(expires, (int, float)) and expires - REFRESH_MARGIN <= time.time()


async def refresh(blob):
    if not blob.get("refresh_token"):
        raise oauth_error("source_auth", "The Supabase sign-in expired. Use Sign in with Supabase again.")
    form = {"grant_type": "refresh_token", "refresh_token": blob["refresh_token"], "client_id": blob["client_id"],
            "resource": blob["resource"]}
    if blob.get("client_secret"):
        form["client_secret"] = blob["client_secret"]
    async with httpx.AsyncClient(trust_env=False, timeout=10, follow_redirects=False) as http:
        status, data = await fetch_json(http, "POST", blob["token_endpoint"], data=form)
    if status not in (200, 201):
        raise oauth_error("source_auth", "The Supabase sign-in expired. Use Sign in with Supabase again.")
    return token_blob(data, blob, blob["refresh_token"])
