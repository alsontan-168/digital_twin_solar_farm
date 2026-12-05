"""The Solar Operations API: chat with the three agent roles, connectors, and the Solar-Farm platform gateway.

The platform owns the farm. When SOLAR_VSF_CREDENTIALS_FILE is set the agents run on the platform's events and
chat reads the platform through each role's read-only tools; without it, /api/vsf/status reports "disabled" and
chat still answers from the roles' local tools.
"""

import os
from asyncio import sleep
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

import httpx
from anyio import create_task_group
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.sse import EventSourceResponse, ServerSentEvent

from .connector_api import connector_router
from .connector_store import initialize as initialize_connectors
from .contracts import ApiError, Bootstrap, FarmEvent
from .demo import FarmReadScope, inspect_bootstrap, resolve_inspection_scope
from .events import event_cursor, stream_batch
from .inspection_import_store import initialize as initialize_inspection_imports
from .operations_api import operations_router
from .operations_runtime import OperationsRuntime
from .operations_store import initialize as initialize_operations
from .operations_tasks import recover as recover_replies
from .platform_config import PlatformLimits
from .seed import WORKSPACE_ID
from .solar_mcp import SolarMCP
from .storage import connect, initialize
from .vsf.gateway_api import vsf_router
from .workspace_context import transaction, use_farm_clock


def create_app(
    db_path: Path | None = None, *,
    operations_transport: httpx.AsyncBaseTransport | None = None,
    platform_limits: PlatformLimits | None = None,
) -> FastAPI:
    if db_path is None:
        db_path = Path(os.environ.get("SOLAR_DB_PATH", "data/workspaces/solar-demo/farm.sqlite3"))
    solar_mcp = SolarMCP()
    limits = platform_limits or PlatformLimits.configured()
    vsf = None
    if os.environ.get("SOLAR_VSF_CREDENTIALS_FILE"):
        from .vsf.config import VsfSettings
        from .vsf.runtime import VsfService

        vsf = VsfService(db_path, VsfSettings.load(), limits=platform_limits)
    operations = OperationsRuntime(db_path, solar_mcp, operations_transport, limits, vsf=vsf.settings if vsf else None)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        await run_in_threadpool(initialize, db_path)
        await run_in_threadpool(initialize_operations, db_path)
        await run_in_threadpool(initialize_connectors, db_path)
        await run_in_threadpool(initialize_inspection_imports, db_path)
        # Replies running when the backend stopped are reported as interrupted, never resumed silently.
        await run_in_threadpool(transaction, db_path, WORKSPACE_ID, recover_replies)
        # On the platform, chat is stamped with its farm clock: read once now, then followed while the app runs.
        restore_clock = use_farm_clock(vsf.farm_clock.now) if vsf else None
        try:
            if vsf:
                await vsf.farm_clock.refresh(vsf.settings)
            async with solar_mcp.lifespan(), create_task_group() as tasks:
                if vsf:
                    tasks.start_soon(vsf.run)
                    tasks.start_soon(vsf.farm_clock.follow, vsf.settings)
                tasks.start_soon(operations.run)
                try:
                    yield
                finally:
                    tasks.cancel_scope.cancel()
        finally:
            if restore_clock:
                restore_clock()

    app = FastAPI(title="Solar Operations API", version="0.1.0", lifespan=lifespan)

    def inspection_scope(demo_persona_id: Annotated[str, Query()] = "alice") -> FarmReadScope:
        if demo_persona_id not in ("alice", "bob"):
            raise HTTPException(403, "Unknown demo persona")
        scope = resolve_inspection_scope(db_path, demo_persona_id)
        if scope is None:
            raise HTTPException(403, "Unknown demo persona")
        return scope

    app.include_router(operations_router(db_path, inspection_scope, operations))
    app.include_router(connector_router(db_path, inspection_scope, operations.cancel_stale))
    app.include_router(vsf_router(vsf.settings if vsf else None, inspection_scope, vsf.status if vsf else None))

    @app.get("/api/bootstrap", responses={403: {"model": ApiError}})
    def get_bootstrap(response: Response, scope: Annotated[FarmReadScope, Depends(inspection_scope)]) -> Bootstrap:
        response.headers["Cache-Control"] = "no-store"
        with connect(db_path) as db:
            db.execute("BEGIN")
            return inspect_bootstrap(db, scope, event_cursor(db, scope))

    @app.get(
        "/api/events", response_class=EventSourceResponse,
        responses={200: {"model": FarmEvent}, 403: {"content": {
            "application/json": {"schema": {"$ref": "#/components/schemas/ApiError"}},
        }}},
    )
    async def get_events(
        scope: Annotated[FarmReadScope, Depends(inspection_scope)],
        after: Annotated[int, Query(ge=0)] = 0,
        last_event_id: Annotated[int | None, Header(ge=0)] = None,
    ) -> AsyncIterator[ServerSentEvent]:
        cursor = after if last_event_id is None else last_event_id
        announced = False
        access_stamp = None
        while True:
            batch, stamp = await run_in_threadpool(stream_batch, db_path, scope, cursor)
            if access_stamp is not None and stamp != access_stamp:
                yield ServerSentEvent(event="conversation.scope_changed", raw_data="{}")
            access_stamp = stamp
            for event in batch:
                yield ServerSentEvent(event=event.kind, id=str(event.id), raw_data=event.model_dump_json(exclude_none=True))
                cursor = event.id
            if batch:
                continue
            if not announced:
                yield ServerSentEvent(comment="caught up", retry=1500)
                announced = True
            await sleep(0.5)


    return app


app = create_app()
