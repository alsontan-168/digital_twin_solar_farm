"""Same-origin gateway: the browser reads the platform through /api/vsf/* and never holds a token.

Reads are an allow-list over README §3.6 matched against the decoded path, so `..` or an encoded
slash can never reach another platform route. Writes are the four operator actions and need the
operator persona. Every call upstream carries the human token, which stays on this server: no
request header from the browser is forwarded and no upstream header is returned.
"""

import json
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Annotated, Any
from urllib.parse import quote

import anyio
import httpx
from fastapi import APIRouter, Depends, Header, Query, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel

from ..demo import FarmReadScope
from .client import TIMEOUT_SECONDS
from .config import VsfSettings
from .ui_contracts import (
    VsfAnomalyPageReply, VsfAnyReply, VsfApprovalDecisionInput, VsfApprovalPageReply, VsfApprovalReply, VsfClockInput, VsfClockReply,
    VsfCommandReply, VsfDeviceMetaReply, VsfDevicePageReply, VsfFailure, VsfHealth, VsfIncidentDetailReply, VsfIncidentPageReply,
    VsfInverterRealtimeListReply, VsfIsolationDecisionInput, VsfIsolationReply, VsfPlantReply, VsfPlantStatusReply,
    VsfStatus,
    VsfStringListReply, VsfTaskReply, VsfVendorTicketReply,
)

_ID = r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}"
# README §3.6, as platform paths under /api/v1.
READ_PATHS = tuple(re.compile(pattern.replace("{id}", _ID)) for pattern in (
    r"plants", r"plants/{id}", r"plants/{id}/realtime", r"plants/{id}/devices", r"plants/{id}/devices/realtime",
    r"plants/{id}/strings/ranking", r"plants/{id}/energy", r"plants/{id}/weather/forecast",
    r"plants/{id}/optimizers/findings", r"plants/{id}/optimizers/ranking", r"plants/{id}/history-records",
    r"devices/{id}", r"devices/{id}/realtime", r"devices/{id}/strings", r"devices/{id}/baseline",
    r"strings/{id}", r"strings/{id}/optimizers",
    r"history", r"history/search",
    r"alarms", r"alarms/{id}", r"analytics/anomalies", r"assets",
    r"incidents", r"incidents/{id}", r"tasks/{id}", r"commands/{id}", r"approvals", r"approvals/{id}",
    r"vendor-tickets/{id}", r"isolations/{id}", r"reports",
))
# Query parameters that belong to this app, not to the platform (which refuses unknown fields).
LOCAL_QUERY = frozenset({"demo_persona_id"})
SSE_READ_SECONDS = 30  # The platform sends a heartbeat every second while idle.

ScopeDependency = Callable[..., FarmReadScope]
StatusSource = Callable[[], Awaitable[dict]]


def _failure(status: int, code: str, message: str, hint: str | None = None) -> JSONResponse:
    return JSONResponse({"ok": False, "error": {"code": code, "message": message, "hint": hint}}, status_code=status,
                        headers={"Cache-Control": "no-store"})


def _not_listed() -> JSONResponse:
    return _failure(404, "not_found", "This platform path is not available through the gateway.")


def _unavailable(message: str = "The platform is unreachable.") -> JSONResponse:
    return _failure(503, "upstream_unavailable", message, "Check /api/vsf/status and the platform logs.")


def allowed_read(path: str) -> str | None:
    """The upstream path for an allow-listed read, or None. `path` is already percent-decoded."""
    segments = path.split("/")
    if any(segment in ("", ".", "..") for segment in segments):
        return None
    if not any(pattern.fullmatch(path) for pattern in READ_PATHS):
        return None
    return "/api/v1/" + "/".join(quote(segment, safe="") for segment in segments)


def _id(value: str) -> str | None:
    return quote(value, safe="") if re.fullmatch(_ID, value) else None


def _forwarded_query(request: Request) -> tuple[tuple[str, str], ...]:
    return tuple((key, value) for key, value in request.query_params.multi_items() if key not in LOCAL_QUERY)


def _relay(upstream: httpx.Response) -> Response:
    """The platform's envelope and status, with none of its headers."""
    if not upstream.headers.get("content-type", "").startswith("application/json"):
        return _unavailable(f"The platform answered {upstream.status_code} without JSON.")
    return Response(upstream.content, status_code=upstream.status_code, media_type="application/json",
                    headers={"Cache-Control": "no-store"})


def _errors(*statuses: int) -> dict[int | str, dict[str, Any]]:
    return {status: {"model": VsfFailure} for status in statuses}


READ_ERRORS = _errors(400, 403, 404, 503)
WRITE_ERRORS = _errors(400, 403, 404, 409, 503)


def vsf_router(settings: VsfSettings | None, inspection_scope: ScopeDependency,
               status_source: StatusSource | None) -> APIRouter:
    """`settings` and `status_source` are None when the platform is not configured."""
    # Every route needs a known demo persona; writes also check that it is the operator.
    router = APIRouter(prefix="/api/vsf", tags=["platform"], dependencies=[Depends(inspection_scope)])

    def client() -> httpx.AsyncClient:
        assert settings is not None
        return httpx.AsyncClient(
            base_url=settings.url, timeout=TIMEOUT_SECONDS, trust_env=False,
            headers={"Authorization": f"Bearer {settings.tokens['human'].get_secret_value()}"})

    async def send(method: str, path: str, *, params: tuple[tuple[str, str], ...] | None = None,
                   body: BaseModel | None = None) -> Response:
        if settings is None:
            return _unavailable("The platform is not configured on this server.")
        content = json.dumps(body.model_dump(exclude_none=True)) if body is not None else "{}"
        try:
            async with client() as http:
                if method == "GET":
                    upstream = await http.get(path, params=params)
                else:
                    upstream = await http.post(path, content=content, headers={"Content-Type": "application/json"})
        except httpx.HTTPError as exc:
            return _unavailable(f"The platform is unreachable: {type(exc).__name__}.")
        return _relay(upstream)

    async def read(request: Request, path: str) -> Response:
        upstream = allowed_read(path)
        if upstream is None:
            return _not_listed()
        return await send("GET", upstream, params=_forwarded_query(request))

    def operator(scope: FarmReadScope) -> JSONResponse | None:
        if scope.persona.id == "alice" and scope.persona.role == "operator":
            return None
        return _failure(403, "not_allowed", "Only the demo operator may decide or control the platform.",
                        "Switch to the operator persona.")

    async def write(scope: FarmReadScope, path: str | None, body: BaseModel | None = None) -> Response:
        if refused := operator(scope):
            return refused
        if path is None:
            return _not_listed()
        return await send("POST", path, body=body)

    @router.get("/status", response_model=VsfStatus)
    async def vsf_status() -> VsfStatus:
        if status_source is None:
            return VsfStatus(platform="disabled")
        status = await status_source()
        return VsfStatus(platform="ready" if status.get("platform") == "ready" else "unavailable",
                         plant_id=status.get("plant_id"), playback=status.get("playback"), model=status.get("model"))

    @router.get("/health", responses={200: {"model": VsfHealth}, **READ_ERRORS})
    async def vsf_health() -> Response:
        # /health is not wrapped in {ok, data}: it answers ok/status/playback directly (manual §1.3).
        return await send("GET", "/health")

    @router.get("/events", response_class=StreamingResponse,
                responses={200: {"content": {"text/event-stream": {}}}, **READ_ERRORS})
    async def vsf_events(since: Annotated[int | None, Query(ge=0)] = None,
                         last_event_id: Annotated[str | None, Header()] = None) -> Response:
        """The platform's SSE, relayed unchanged. A reconnecting EventSource resumes from Last-Event-ID."""
        if settings is None:
            return _unavailable("The platform is not configured on this server.")
        if since is None:
            since = int(last_event_id) if last_event_id and last_event_id.isdigit() else 0
        http = client()
        request = http.build_request("GET", "/api/v1/events", params={"plant_id": settings.plant_id, "since": since},
                                     timeout=httpx.Timeout(TIMEOUT_SECONDS, read=SSE_READ_SECONDS))
        try:
            upstream = await http.send(request, stream=True)
        except httpx.HTTPError as exc:
            await http.aclose()
            return _unavailable(f"The platform is unreachable: {type(exc).__name__}.")
        if not upstream.is_success:
            await upstream.aread()
            await upstream.aclose()
            await http.aclose()
            return _relay(upstream)

        async def stream() -> AsyncIterator[bytes]:
            try:
                async for chunk in upstream.aiter_raw():
                    yield chunk
            except httpx.HTTPError:
                return  # The browser reconnects with Last-Event-ID.
            finally:
                with anyio.CancelScope(shield=True):
                    await upstream.aclose()
                    await http.aclose()
        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    @router.get("/plants/{plant_id}", responses={200: {"model": VsfPlantReply}, **READ_ERRORS})
    async def vsf_plant(request: Request, plant_id: str) -> Response:
        return await read(request, f"plants/{plant_id}")

    @router.get("/plants/{plant_id}/realtime", responses={200: {"model": VsfPlantStatusReply}, **READ_ERRORS})
    async def vsf_plant_status(request: Request, plant_id: str) -> Response:
        return await read(request, f"plants/{plant_id}/realtime")

    @router.get("/plants/{plant_id}/devices", responses={200: {"model": VsfDevicePageReply}, **READ_ERRORS})
    async def vsf_devices(request: Request, plant_id: str, type: str | None = None,
                          state: str | None = None, limit: Annotated[int | None, Query(ge=1, le=50)] = None,
                          cursor: str | None = None) -> Response:
        return await read(request, f"plants/{plant_id}/devices")

    @router.get("/plants/{plant_id}/devices/realtime",
                responses={200: {"model": VsfInverterRealtimeListReply}, **READ_ERRORS},
                description="Typed for type=inverter, the platform's default; other types carry other fields.")
    async def vsf_devices_realtime(request: Request, plant_id: str, type: str | None = None) -> Response:
        return await read(request, f"plants/{plant_id}/devices/realtime")

    @router.get("/devices/{device_id}", responses={200: {"model": VsfDeviceMetaReply}, **READ_ERRORS})
    async def vsf_device(request: Request, device_id: str) -> Response:
        return await read(request, f"devices/{device_id}")

    @router.get("/devices/{device_id}/strings", responses={200: {"model": VsfStringListReply}, **READ_ERRORS})
    async def vsf_inverter_strings(request: Request, device_id: str) -> Response:
        return await read(request, f"devices/{device_id}/strings")

    @router.get("/incidents", responses={200: {"model": VsfIncidentPageReply}, **READ_ERRORS})
    async def vsf_incidents(request: Request, status: str | None = None, assignee: str | None = None,
                            limit: Annotated[int | None, Query(ge=1, le=50)] = None,
                            cursor: str | None = None) -> Response:
        return await read(request, "incidents")

    @router.get("/analytics/anomalies", responses={200: {"model": VsfAnomalyPageReply}, **READ_ERRORS})
    async def vsf_anomalies(request: Request, plant_id: str, status: str | None = None,
                            limit: Annotated[int | None, Query(ge=1, le=50)] = None,
                            cursor: str | None = None) -> Response:
        return await read(request, "analytics/anomalies")

    @router.get("/incidents/{incident_id}", responses={200: {"model": VsfIncidentDetailReply}, **READ_ERRORS})
    async def vsf_incident(request: Request, incident_id: str) -> Response:
        return await read(request, f"incidents/{incident_id}")

    @router.get("/tasks/{task_id}", responses={200: {"model": VsfTaskReply}, **READ_ERRORS})
    async def vsf_task(request: Request, task_id: str) -> Response:
        return await read(request, f"tasks/{task_id}")

    @router.get("/commands/{command_id}", responses={200: {"model": VsfCommandReply}, **READ_ERRORS})
    async def vsf_command(request: Request, command_id: str) -> Response:
        return await read(request, f"commands/{command_id}")

    @router.get("/approvals", responses={200: {"model": VsfApprovalPageReply}, **READ_ERRORS})
    async def vsf_approvals(request: Request, status: str | None = None,
                            limit: Annotated[int | None, Query(ge=1, le=50)] = None,
                            cursor: str | None = None) -> Response:
        return await read(request, "approvals")

    @router.get("/approvals/{approval_id}", responses={200: {"model": VsfApprovalReply}, **READ_ERRORS})
    async def vsf_approval(request: Request, approval_id: str) -> Response:
        return await read(request, f"approvals/{approval_id}")

    @router.get("/vendor-tickets/{ticket_id}", responses={200: {"model": VsfVendorTicketReply}, **READ_ERRORS})
    async def vsf_vendor_ticket(request: Request, ticket_id: str) -> Response:
        return await read(request, f"vendor-tickets/{ticket_id}")

    @router.get("/isolations/{isolation_id}", responses={200: {"model": VsfIsolationReply}, **READ_ERRORS})
    async def vsf_isolation(request: Request, isolation_id: str) -> Response:
        return await read(request, f"isolations/{isolation_id}")

    @router.post("/approvals/{approval_id}/decision", responses={200: {"model": VsfApprovalReply}, **WRITE_ERRORS})
    async def vsf_decide_approval(
            scope: Annotated[FarmReadScope, Depends(inspection_scope)], approval_id: str, body: VsfApprovalDecisionInput) -> Response:
        path = f"/api/v1/approvals/{quoted}/decision" if (quoted := _id(approval_id)) else None
        return await write(scope, path, body)

    @router.post("/isolations/{isolation_id}/decision", responses={200: {"model": VsfIsolationReply}, **WRITE_ERRORS})
    async def vsf_decide_isolation(
            scope: Annotated[FarmReadScope, Depends(inspection_scope)], isolation_id: str, body: VsfIsolationDecisionInput) -> Response:
        path = f"/api/v1/isolations/{quoted}/decision" if (quoted := _id(isolation_id)) else None
        return await write(scope, path, body)

    @router.post("/tasks/{task_id}/cancel", responses={200: {"model": VsfTaskReply}, **WRITE_ERRORS})
    async def vsf_cancel_task(
            scope: Annotated[FarmReadScope, Depends(inspection_scope)], task_id: str) -> Response:
        path = f"/api/v1/tasks/{quoted}/cancel" if (quoted := _id(task_id)) else None
        return await write(scope, path)

    @router.post("/admin/clock", responses={200: {"model": VsfClockReply}, **WRITE_ERRORS})
    async def vsf_clock(
            scope: Annotated[FarmReadScope, Depends(inspection_scope)], body: VsfClockInput) -> Response:
        return await write(scope, "/admin/clock", body)

    @router.get("/{path:path}", responses={200: {"model": VsfAnyReply}, **READ_ERRORS},
                description="Any other allow-listed platform read (README §3.6); everything else is 404.")
    async def vsf_read(request: Request, path: str) -> Response:
        return await read(request, path)

    return router
