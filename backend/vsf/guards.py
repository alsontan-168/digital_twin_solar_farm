"""README §3.4: writes the runtime refuses in code, whatever the model asks for."""

import asyncio
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Protocol

from ..storage import connect
from .client import VsfClient, VsfError
from .config import Role, VsfSettings
from .state import ACTIVE_TASK_STATUSES, open_incident_covering, record_write, schedule

REPAIR_MINUTES = 60


class PlatformReader(Protocol):
    async def get(self, path: str) -> dict: ...
    async def now(self) -> datetime: ...


class LiveReader:
    def __init__(self, settings: VsfSettings):
        self.settings = settings

    async def get(self, path: str) -> dict:
        async with VsfClient(self.settings, "human") as client:
            return await client.get(path)

    async def now(self) -> datetime:
        async with VsfClient(self.settings, "human") as client:
            return datetime.fromisoformat((await client.health())["playback"]["time"])


def refusal(message: str, hint: str) -> dict:
    return {"ok": False, "error": {"code": "runtime_guard", "message": message, "hint": hint}}


class Guards:
    def __init__(self, db_path: Path, settings: VsfSettings, *, reader: PlatformReader | None = None):
        self.db_path = db_path
        self.reader = reader or LiveReader(settings)

    def _rows(self, sql: str, params: tuple = ()) -> list:
        with connect(self.db_path) as db:
            return db.execute(sql, params).fetchall()

    async def check(self, role: Role, tool: str, args: dict) -> dict | None:
        if tool == "create_incident":
            return await asyncio.to_thread(self._duplicate_incident, args)
        if tool == "create_task":
            return await self._duplicate_task(args)
        if tool == "request_isolation":
            return await self._technician_arrived(args)
        if tool == "complete_module_replacement":
            return await self._repair_window(args)
        return None

    async def record(self, role: Role, tool: str, args: dict, result: dict) -> None:
        def write():
            with connect(self.db_path) as db, db:
                record_write(db, role, tool, args, result)
        await asyncio.to_thread(write)

    def _duplicate_incident(self, args: dict) -> dict | None:
        with connect(self.db_path) as db:
            for target in args.get("targets") or []:
                if existing := open_incident_covering(db, str(target)):
                    return refusal(f"{target} is already covered by open incident {existing}.",
                                   f"Work on {existing}: read it with get_incident and add evidence with log_step.")
        return None

    async def _duplicate_task(self, args: dict) -> dict | None:
        wanted = sorted(map(str, args.get("targets") or []))
        rows = await asyncio.to_thread(self._rows, "SELECT id, payload FROM vsf_objects WHERE kind = 'task'")
        for row in rows:
            task = json.loads(row["payload"])
            if task.get("type") != args.get("type") or sorted(map(str, task.get("targets") or [])) != wanted:
                continue
            if args.get("idempotency_key") and task.get("_idempotency_key") == args["idempotency_key"]:
                return None
            status = task.get("status")
            try:
                status = (await self.reader.get(f"/api/v1/tasks/{row['id']}")).get("status", status)
            except VsfError:
                pass
            if status in ACTIVE_TASK_STATUSES:
                return refusal(f"Task {row['id']} already covers this {args.get('type')} on these targets ({status}).",
                               f"Follow {row['id']} with get_task instead of creating another.")
        return None

    async def _technician_arrived(self, args: dict) -> dict | None:
        target = str(args.get("target") or "")
        rows = await asyncio.to_thread(self._rows, "SELECT id, payload FROM vsf_objects WHERE kind = 'vendor_ticket'")
        for row in rows:
            ticket = json.loads(row["payload"])
            if not str(ticket.get("target") or "").startswith(target) or (
                    args.get("incident_id") and ticket.get("incident_id") not in (None, args["incident_id"])):
                continue
            try:
                status = (await self.reader.get(f"/api/v1/vendor-tickets/{row['id']}")).get("status")
            except VsfError:
                status = ticket.get("status")
            if status == "technician_arrived":
                return None
        return refusal(f"Isolating {target} needs a linked vendor ticket with status technician_arrived.",
                       "Wait for the vendor_ticket.visit event, then request isolation (剧本 §4.4).")

    async def _repair_window(self, args: dict) -> dict | None:
        isolation = await self.reader.get(f"/api/v1/isolations/{args.get('isolation_id')}")
        started, expires = isolation.get("started_at"), isolation.get("expires_at")
        if isolation.get("status") != "active" or not started or not expires:
            return refusal("Module replacement needs an active approved isolation.", "Wait for isolation.decided.")
        now = await self.reader.now()
        ready_at = datetime.fromisoformat(started) + timedelta(minutes=REPAIR_MINUTES)
        if now < ready_at:
            return refusal(f"The repair takes {REPAIR_MINUTES} simulated minutes; it can be recorded from {ready_at.isoformat()}.",
                           "Schedule a recheck with schedule_recheck and record the replacement then.")
        if now >= datetime.fromisoformat(expires):
            return refusal("The isolation has expired; replacement can no longer be recorded under it.",
                           "Request a new isolation.")
        return None

    async def schedule_recheck(self, role: Role, args: dict) -> dict:
        try:
            minutes = int(args.get("after_minutes"))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            minutes = 0
        if not 5 <= minutes <= 24 * 60 or not str(args.get("reason") or "").strip():
            return {"ok": False, "error": {"code": "invalid_argument",
                                           "message": "after_minutes must be 5–1440 and reason must be set.", "hint": None}}
        due = (await self.reader.now() + timedelta(minutes=minutes)).isoformat()

        def write():
            with connect(self.db_path) as db, db:
                return schedule(db, role, args.get("incident_id"), due, str(args["reason"]).strip())
        reminder = await asyncio.to_thread(write)
        return {"ok": True, "summary": "Recheck scheduled in simulated time.", "data": {"reminder_id": reminder, "due_at": due}}
