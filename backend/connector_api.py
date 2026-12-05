import asyncio
import os
from collections.abc import Callable
from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import Field

from . import connector_secrets, connector_store, inspection_import_store as media, remote_mcp_store, supabase_oauth, supabase_store
from .connector_contracts import MAX_RESOURCES, AssetID, ConnectorApiError, ConnectorInput, PreviewIssue, SnapshotGrant
from .connector_store import ConnectorError
from .mcp_wire import LOOPBACK
from .remote_mcp_contracts import MAX_APPROVED, RemoteMCPConnector, RemoteMCPSetup, RemoteMCPTest, ToolName
from .demo import FarmReadScope
from .inspection_import_contracts import (
    MAX_UPLOAD_BYTES, UPLOAD_SECONDS, ImportedCapture, InspectionImportConfig, InspectionImportConnector,
    InspectionImportPreview,
)
from .storage import connect
from .supabase_contracts import SupabaseConnector, SupabaseProject, SupabaseSetup, SupabaseSignIn, SupabaseTest
from .supabase_protocol import base_url as supabase_base_url


class ConnectorEdit(ConnectorInput):
    revision: int = Field(ge=1)
    config: InspectionImportConfig | SupabaseSetup | RemoteMCPSetup | None = None
    replace_snapshot: bool = False
    enabled: bool | None = None
    resources: list[AssetID] | None = Field(default=None, max_length=MAX_RESOURCES)
    grants: list[SnapshotGrant] | None = Field(default=None, max_length=3)
    capabilities: list[ToolName] | None = Field(default=None, max_length=MAX_APPROVED)


MEDIA_RADIOMETRY_ERROR = "Radiometry is unavailable for JPEG and Y4M uploads. Leave numeric temperatures and emissivity empty."
MEDIA_FIELD_ERRORS = {
    "captured_at": "Use an ISO 8601 capture civil time with an explicit UTC offset or leave it unknown.",
    "asset_id": "Use a platform string ID such as INV-09.PV07.",
    "radiometry_provenance": MEDIA_RADIOMETRY_ERROR,
    "t_min_c": MEDIA_RADIOMETRY_ERROR,
    "t_max_c": MEDIA_RADIOMETRY_ERROR,
    "t_ref_median_c": MEDIA_RADIOMETRY_ERROR,
    "delta_t_c": MEDIA_RADIOMETRY_ERROR,
    "emissivity": MEDIA_RADIOMETRY_ERROR,
    "poa_w_m2": "Enter a finite non-negative poa_w_m2 value.",
    "wind_m_s": "Enter a finite non-negative wind_m_s value.",
    "viewing_angle_deg": "Enter a finite viewing_angle_deg value from 0 to 90.",
    "frames": "Map up to four distinct JPEG views or RGB video offsets, with module IDs and four ROI coordinates.",
    "format": "Select JPEG frames or 4 fps Y4M video.",
}


def media_validation_error(exc):
    for error in exc.errors():
        location = error["loc"]
        if any("InspectionImportConfig" in part for part in location if isinstance(part, str)):
            if error["msg"] == "Value error, Unsupported radiometry fields must be null":
                return MEDIA_RADIOMETRY_ERROR
            for field in location:
                if field in MEDIA_FIELD_ERRORS:
                    return MEDIA_FIELD_ERRORS[field]
    return "Check the inspection fields. Use distinct JPEG roles or distinct RGB offsets on the 250 ms grid."


def operator(scope):
    if scope.persona.id != "alice" or scope.persona.role != "operator":
        raise ConnectorError(403, "operator_required", "Select Operator Alice to configure connectors.")


def error_response(exc):
    return HTTPException(exc.status, {"code": exc.code, "detail": str(exc)}, headers={"Cache-Control": "no-store"})


class ConnectorRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def without_input_echo(request):
            try:
                return await handle(request)
            except RequestValidationError as exc:
                body = exc.body if isinstance(exc.body, dict) else {}
                config = body.get("config", body)
                detail = (media_validation_error(exc) if isinstance(config, dict) and config.get("kind") == "inspection_media"
                          else "Check the connector fields and try again.")
                raise error_response(ConnectorError(422, "invalid_configuration", detail)) from None

        return without_input_echo


def setup_transport(request, endpoint):
    local = request.url.hostname in LOOPBACK and request.client and request.client.host in LOOPBACK
    if not local and (request.url.scheme != "https" or endpoint.lower().startswith("http:")):
        raise ConnectorError(422, "https_required", "Use HTTPS for hosted setup. The HTTP demo listener is local only.")


def connector_router(path, persona_scope, cancel_stale):
    sign_ins = supabase_oauth.PendingSignIns()
    router = APIRouter(prefix="/api", route_class=ConnectorRoute, responses={
        status: {"model": ConnectorApiError} for status in (403, 404, 408, 409, 413, 422)
    })

    @contextmanager
    def transaction(scope, *, write=False, setup=False):
        try:
            if setup:
                operator(scope)
            with connect(path) as db, db:
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield db
        except ConnectorError as exc:
            raise error_response(exc) from None

    @router.get("/connectors")
    def connectors(response: Response, scope: Annotated[FarmReadScope, Depends(persona_scope)]) -> list[InspectionImportConnector | SupabaseConnector | RemoteMCPConnector]:
        response.headers["Cache-Control"] = "no-store"
        with transaction(scope) as db:
            if scope.persona.id == "alice" and scope.persona.role == "operator":
                serializers: dict[str, Callable[..., InspectionImportConnector | SupabaseConnector | RemoteMCPConnector]] = {
                    "supabase": supabase_store.serialize, "tool": remote_mcp_store.serialize}
                if "inspection-media" in scope.source_ids:
                    serializers["media"] = media.serialize
                return connector_store.registry(db, scope.workspace_id, serializers)
            return []

    @router.get("/inspection-media/imports")
    def inspection_imports(asset_id: AssetID, response: Response,
                           scope: Annotated[FarmReadScope, Depends(persona_scope)]) -> list[ImportedCapture]:
        """The enabled imported captures of a string the persona may read (the simulator catalog captures are gone)."""
        response.headers["Cache-Control"] = "no-store"
        with transaction(scope) as db:
            return media.listing(db, scope, asset_id)

    @router.post("/connectors", status_code=201)
    def create(command: InspectionImportConfig | SupabaseSetup | RemoteMCPSetup, request: Request,
               response: Response, scope: Annotated[FarmReadScope, Depends(persona_scope)],
               ) -> InspectionImportConnector | SupabaseConnector | RemoteMCPConnector:
        response.headers["Cache-Control"] = "no-store"
        with connector_secrets.secret_changes(path) as secrets, transaction(scope, write=True, setup=True) as db:
            if isinstance(command, SupabaseSetup):
                setup_transport(request, supabase_base_url())
                return supabase_store.create(db, scope.workspace_id, command, secrets)
            if isinstance(command, RemoteMCPSetup):
                setup_transport(request, remote_mcp_store.config_for(command).endpoint)
                return remote_mcp_store.create(db, scope.workspace_id, command, secrets)
            media.assert_persona(scope)
            media.footprint(command)
            source_id = connector_store.create_row(db, scope.workspace_id, command, "media")
            return media.serialize(db, connector_store.require_source(db, scope.workspace_id, source_id))

    @router.patch("/connectors/{source_id}")
    async def edit(source_id: str, command: ConnectorEdit, request: Request, response: Response,
                   scope: Annotated[FarmReadScope, Depends(persona_scope)],
                   ) -> InspectionImportConnector | SupabaseConnector | RemoteMCPConnector:
        response.headers["Cache-Control"] = "no-store"
        def save():
            with connector_secrets.secret_changes(path) as secrets, transaction(scope, write=True, setup=True) as db:
                if source_id.startswith("supabase-"):
                    if isinstance(command.config, SupabaseSetup):
                        setup_transport(request, supabase_base_url())
                    elif command.config is not None:
                        raise ConnectorError(422, "invalid_source_type", "Use a Supabase project configuration.")
                    return supabase_store.edit(db, scope.workspace_id, source_id, command, secrets)
                if source_id.startswith(remote_mcp_store.PREFIX + "-"):
                    if isinstance(command.config, RemoteMCPSetup):
                        setup_transport(request, remote_mcp_store.config_for(command.config).endpoint)
                    elif command.config is not None:
                        raise ConnectorError(422, "invalid_source_type", "Use an MCP server configuration.")
                    return remote_mcp_store.edit(db, scope.workspace_id, source_id, command, secrets)
                if source_id.startswith(media.PREFIX):
                    media.assert_persona(scope)
                    if command.config is not None and not isinstance(command.config, InspectionImportConfig):
                        raise ConnectorError(422, "invalid_source_type", "Use an inspection media configuration.")
                    if command.config:
                        media.footprint(command.config)
                    if command.grants and any(grant.role != media.ROLE for grant in command.grants):
                        raise ConnectorError(422, "invalid_role", "Inspection pixels are available to Field Ops only.")
                    if command.grants and not media.people_can_read(
                        db, scope.workspace_id, [identity for grant in command.grants for identity in grant.identities]
                    ):
                        raise ConnectorError(422, "invalid_identity", "Choose a demo persona with an inspection media grant.")
                    if command.capabilities is not None:
                        raise ConnectorError(422, "invalid_capability", "Inspection media supports selected frame reads only.")
                    return connector_store.edit(db, scope.workspace_id, source_id, command,
                                                serializer=media.serialize, commit=media.commit, discard=media.discard_staged)
                raise ConnectorError(404, "source_unavailable", "Select a configured connector.")
        result = await run_in_threadpool(save)
        cancel_stale()
        return result

    @router.delete("/connectors/{source_id}", status_code=204)
    async def remove(source_id: str, revision: Annotated[int, Query(ge=1)],
                     scope: Annotated[FarmReadScope, Depends(persona_scope)]) -> Response:
        def delete():
            with connector_secrets.secret_changes(path) as secrets, transaction(scope, write=True, setup=True) as db:
                if source_id.startswith("supabase-"):
                    return supabase_store.remove(db, scope.workspace_id, source_id, revision, secrets)
                if source_id.startswith(remote_mcp_store.PREFIX + "-"):
                    return remote_mcp_store.remove(db, scope.workspace_id, source_id, revision, secrets)
                if source_id.startswith(media.PREFIX):
                    media.assert_persona(scope)
                    return connector_store.remove(db, scope.workspace_id, source_id, revision, discard=media.discard_staged)
                raise ConnectorError(404, "source_unavailable", "Select a configured connector.")
        await run_in_threadpool(delete)
        cancel_stale()
        return Response(status_code=204)

    @router.post("/connectors/{source_id}/test", openapi_extra={"requestBody": {
        "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}},
    }})
    async def test(source_id: str, config_revision: Annotated[int, Query(ge=1)], request: Request, response: Response,
                   scope: Annotated[FarmReadScope, Depends(persona_scope)],
                   ) -> InspectionImportPreview | SupabaseTest | RemoteMCPTest:
        response.headers["Cache-Control"] = "no-store"
        if source_id.startswith("supabase-"):
            def load_project():
                with transaction(scope, setup=True) as db:
                    row = connector_store.require_source(db, scope.workspace_id, source_id)
                    connector_store.expect_revision(row, config_revision, "configuration_revision")
                    setup_transport(request, supabase_store.serialize(db, row).endpoint)
                    return row

            row = await run_in_threadpool(load_project)
            result = await supabase_store.probe(path, scope.workspace_id, row)

            def commit_project():
                with transaction(scope, write=True, setup=True) as db:
                    supabase_store.save_test(db, scope.workspace_id, source_id, result)

            await run_in_threadpool(commit_project)
            if not result.passed:
                cancel_stale()
            return result
        if source_id.startswith(remote_mcp_store.PREFIX + "-"):
            def load_remote():
                with transaction(scope, setup=True) as db:
                    row = connector_store.require_source(db, scope.workspace_id, source_id)
                    connector_store.expect_revision(row, config_revision, "configuration_revision")
                    setup_transport(request, remote_mcp_store.serialize(db, row).config.endpoint)
                    return row, remote_mcp_store.source_details(db, source_id)["secret_ref"]

            row, ref = await run_in_threadpool(load_remote)
            result = await remote_mcp_store.probe(path, row, ref)

            def commit_remote():
                with transaction(scope, write=True, setup=True) as db:
                    remote_mcp_store.save_test(db, scope.workspace_id, source_id, result)

            await run_in_threadpool(commit_remote)
            cancel_stale()
            return result
        if not source_id.startswith(media.PREFIX):
            raise error_response(ConnectorError(404, "source_unavailable", "Select a configured connector."))

        def validate():
            with transaction(scope, setup=True) as db:
                row = connector_store.require_source(db, scope.workspace_id, source_id)
                connector_store.expect_revision(row, config_revision, "configuration_revision")
                media.assert_persona(scope)
                config = InspectionImportConfig.model_validate_json(row["config"])
                return row, config, media.footprint(config)
        row, config, footprint = await run_in_threadpool(validate)
        revision = row["revision"]
        limit = MAX_UPLOAD_BYTES
        payload = bytearray()
        failure = None
        transport_status = None
        try:
            async with asyncio.timeout(UPLOAD_SECONDS):
                async for chunk in request.stream():
                    if len(payload) + len(chunk) > limit:
                        failure = PreviewIssue(code="upload_limit", detail=f"Choose a file no larger than {limit // 1024} KiB.")
                        transport_status = 413
                        break
                    payload.extend(chunk)
        except TimeoutError:
            failure = PreviewIssue(code="upload_timeout", detail="The inspection upload timed out. Retry with smaller files.")
            transport_status = 408

        prepared = None
        if payload and not failure:
            try:
                prepared = await run_in_threadpool(media.prepare, row, config, footprint, payload)
            except ConnectorError as exc:
                failure = PreviewIssue(code=exc.code, detail=str(exc))

        def save():
            with transaction(scope, write=True, setup=True) as db:
                current = connector_store.require_source(db, scope.workspace_id, source_id)
                connector_store.expect_revision(current, revision)
                return media.stage(db, current, prepared, failure)
        result = await run_in_threadpool(save)
        if transport_status:
            raise error_response(ConnectorError(transport_status, failure.code, failure.detail))
        cancel_stale()
        return result

    @router.get("/connectors/{source_id}/preview/{artifact_id}", response_class=Response, responses={
        200: {"content": {"image/jpeg": {"schema": {"type": "string", "format": "binary"}}}},
    })
    def preview_media(source_id: str, artifact_id: str, revision: Annotated[int, Query(ge=1)],
                      scope: Annotated[FarmReadScope, Depends(persona_scope)]):
        with transaction(scope, setup=True) as db:
            media.assert_persona(scope)
            row = connector_store.require_source(db, scope.workspace_id, source_id)
            artifact = media.setup_artifact(db, row, revision, artifact_id)
            if artifact is None:
                raise ConnectorError(404, "preview_unavailable", "Open the current inspection test preview.")
            return Response(artifact["pixels"], media_type=artifact["media_type"],
                            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

    @router.post("/connectors/{source_id}/sign-in")
    async def supabase_sign_in(source_id: str, request: Request, response: Response,
                               scope: Annotated[FarmReadScope, Depends(persona_scope)]) -> SupabaseSignIn:
        """Start Sign in with Supabase. The browser completes it at Supabase, never here."""
        response.headers["Cache-Control"] = "no-store"

        def load():
            with transaction(scope, setup=True) as db:
                row, _config = supabase_store.require_oauth(db, scope.workspace_id, source_id)
                resource = supabase_base_url()
                setup_transport(request, resource)
                return row, resource

        row, resource = await run_in_threadpool(load)
        public = os.environ.get("SOLAR_PUBLIC_URL") or str(request.base_url)
        try:
            url = await supabase_oauth.begin(
                sign_ins, source_id=source_id, workspace_id=scope.workspace_id,
                configuration_revision=row["configuration_revision"], resource=resource,
                redirect_uri=public.rstrip("/") + "/api/connectors/supabase/callback",
            )
        except ConnectorError as exc:
            raise error_response(exc) from None
        return SupabaseSignIn(authorization_url=url)

    @router.get("/connectors/{source_id}/projects")
    async def supabase_projects(source_id: str, response: Response,
                                scope: Annotated[FarmReadScope, Depends(persona_scope)]) -> list[SupabaseProject]:
        """The signed-in account's Supabase projects, to choose the one agents may read."""
        response.headers["Cache-Control"] = "no-store"

        def load():
            with transaction(scope, setup=True) as db:
                if not source_id.startswith("supabase-"):
                    raise ConnectorError(404, "source_unavailable", "Select a Supabase connector.")
                connector_store.require_source(db, scope.workspace_id, source_id)

        await run_in_threadpool(load)
        try:
            return [SupabaseProject.model_validate(item)
                    for item in await supabase_store.projects(path, scope.workspace_id, source_id)]
        except ConnectorError as exc:
            raise error_response(exc) from None

    @router.get("/connectors/supabase/callback", include_in_schema=False)
    async def supabase_callback(state: str = "", code: str = "", iss: str | None = None) -> RedirectResponse:
        """Finish sign-in. The unguessable, single-use state binds this browser return to one source."""
        pending = sign_ins.take(state)
        outcome = "failed"
        if pending and code and (iss is None or iss.rstrip("/") == pending.server.issuer):
            try:
                blob = await supabase_oauth.finish(pending, code)

                def save():
                    with connector_secrets.secret_changes(path) as secrets, connect(path) as db, db:
                        db.execute("BEGIN IMMEDIATE")
                        supabase_store.save_sign_in(db, pending, blob, secrets)

                await run_in_threadpool(save)
                cancel_stale()
                outcome = "signed_in"
            except ConnectorError:
                outcome = "failed"
        target = "/?view=connectors&supabase=" + outcome
        if pending:
            target += "#source=" + pending.source_id
        return RedirectResponse(target, status_code=303, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})

    return router
