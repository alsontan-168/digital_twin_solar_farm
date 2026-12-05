"""Agent settings and profiles, conversation messages, reply stops and evidence content."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from .agent_profiles import AgentProfile, profile
from .agent_settings import AgentSettings, SettingsEdit, read_settings, save_settings
from .contracts import ApiError
from .supabase_contracts import EVIDENCE_PREFIX as SUPABASE_EVIDENCE
from .supabase_reads import exact as exact_supabase_evidence
from .demo import FarmReadScope
from .inspection_import_store import exact as exact_import_artifact
from .operations_contracts import ChatPage, ChatTask, Identifier, MessageAccepted, MessageCommand
from .operations_store import ChatError, accept, page
from .operations_tasks import stop
from .connector_contracts import AssetID
from .peer_contracts import AgentID
from .seed import PLANT_SCOPE
from .storage import connect
from .vsf.config import AGENT_ROLES
from .vsf.agent_feed import FeedPage, agent_feed
from .vsf.run_history import AgentRunPage, recent_runs
from .workspace_context import read_clock, transaction


def operations_router(path, persona_scope, runtime):
    router = APIRouter(prefix="/api", responses={
        status: {"model": ApiError} for status in (403, 404, 409)
    })

    @router.get("/agents/{role_id}/settings")
    def get_settings(role_id: AgentID, response: Response,
                     scope: Annotated[FarmReadScope, Depends(persona_scope)]) -> AgentSettings:
        response.headers["Cache-Control"] = "no-store"
        with connect(path) as db:
            return read_settings(db, scope.workspace_id, role_id)

    @router.patch("/agents/{role_id}/settings")
    def update_settings(role_id: AgentID, edit: SettingsEdit, response: Response,
                        scope: Annotated[FarmReadScope, Depends(persona_scope)]) -> AgentSettings:
        response.headers["Cache-Control"] = "no-store"
        if scope.persona.role != "operator":
            raise HTTPException(403, "Select Operator Alice to change shared agent settings.")
        try:
            with connect(path) as db, db:
                db.execute("BEGIN IMMEDIATE")
                return save_settings(db, scope.workspace_id, role_id, edit)
        except ChatError as exc:
            raise HTTPException(exc.status, str(exc)) from None

    @router.get("/agents/{role_id}/profile")
    def get_profile(role_id: AgentID, response: Response,
                    scope: Annotated[FarmReadScope, Depends(persona_scope)],
                    conversation_id: Identifier = "solar-operations", asset_id: AssetID = PLANT_SCOPE) -> AgentProfile:
        response.headers["Cache-Control"] = "no-store"
        try:
            with connect(path) as db:
                db.execute("BEGIN")
                return profile(db, path, read_clock(db, scope.workspace_id), scope, role_id,
                               conversation_id, asset_id, runtime.limits, platform=runtime.vsf is not None)
        except ChatError as exc:
            raise HTTPException(exc.status, str(exc)) from None

    @router.get("/agents/{role_id}/runs")
    def get_runs(role_id: AgentID, response: Response, scope: Annotated[FarmReadScope, Depends(persona_scope)],
                 limit: Annotated[int, Query(ge=1, le=50)] = 20) -> AgentRunPage:
        response.headers["Cache-Control"] = "no-store"
        with connect(path) as db:
            return recent_runs(db, AGENT_ROLES[role_id], limit)

    @router.get("/agents/feed")
    def get_feed(response: Response, scope: Annotated[FarmReadScope, Depends(persona_scope)],
                 limit: Annotated[int, Query(ge=1, le=200)] = 100,
                 before: Annotated[int | None, Query(ge=1)] = None) -> FeedPage:
        """What the agents tell each other while they work (Helio's Solar Operations group)."""
        response.headers["Cache-Control"] = "no-store"
        with connect(path) as db:
            return agent_feed(db, limit, before)

    @router.get("/conversations/{conversation_id}/messages")
    def get_messages(
        conversation_id: str, response: Response, scope: Annotated[FarmReadScope, Depends(persona_scope)],
        before_message_id: str | None = None, limit: Annotated[int, Query(ge=1, le=50)] = 30,
        message_ids: Annotated[list[Identifier] | None, Query(min_length=1, max_length=30)] = None,
    ) -> ChatPage:
        if before_message_id is not None and message_ids is not None:
            raise HTTPException(422, "Use either a transcript cursor or specific message IDs.")
        response.headers["Cache-Control"] = "no-store"
        try:
            with connect(path) as db:
                db.execute("BEGIN")
                return page(db, read_clock(db, scope.workspace_id), scope, conversation_id, before_message_id, limit, message_ids)
        except ChatError as exc:
            raise HTTPException(exc.status, str(exc)) from None

    @router.post("/conversations/{conversation_id}/messages", status_code=202)
    def post_message(conversation_id: str, command: MessageCommand,
                     scope: Annotated[FarmReadScope, Depends(persona_scope)]) -> MessageAccepted:
        try:
            return transaction(path, scope.workspace_id, lambda db, clock: accept(
                db, clock, scope, conversation_id, command,
            ))
        except ChatError as exc:
            raise HTTPException(exc.status, str(exc)) from None

    @router.get("/evidence/{artifact_id}/content", responses={200: {"content": {
        "application/json": {"schema": {"type": "object"}},
        "image/jpeg": {"schema": {"type": "string", "format": "binary"}},
        "application/octet-stream": {"schema": {"type": "string", "format": "binary"}},
    }}})
    def get_evidence(artifact_id: Identifier, scope: Annotated[FarmReadScope, Depends(persona_scope)]):
        headers = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
        with connect(path) as db:
            db.execute("BEGIN")
            if artifact_id.startswith(SUPABASE_EVIDENCE):
                record = exact_supabase_evidence(db, scope.workspace_id, scope.persona.id, artifact_id)
                if record:
                    return JSONResponse(record, headers=headers)
            if artifact_id.startswith("img_"):
                imported = exact_import_artifact(db, scope, artifact_id)
                if imported:
                    return Response(imported["pixels"], media_type=imported["media_type"], headers=headers)
        raise HTTPException(404, "Evidence unavailable for this demo persona.")

    @router.post("/conversations/{conversation_id}/tasks/{task_id}/stop")
    async def stop_reply(conversation_id: str, task_id: str,
                         scope: Annotated[FarmReadScope, Depends(persona_scope)]) -> ChatTask:
        try:
            result = await run_in_threadpool(transaction, path, scope.workspace_id, lambda db, clock: stop(
                db, clock, scope, conversation_id, task_id,
            ))
        except ChatError as exc:
            raise HTTPException(exc.status, str(exc)) from None
        runtime.cancel_stale()
        return result

    return router
