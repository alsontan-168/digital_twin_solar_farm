"""Follow the platform's SSE stream and persist each event with its wakeups in one transaction."""

import asyncio
import json
import logging
import sqlite3
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from pathlib import Path

import httpx

from ..storage import connect
from .client import VsfClient, VsfError
from .config import VsfSettings
from .inbox import Wakeup, enqueue

logger = logging.getLogger(__name__)

MAX_BACKOFF_SECONDS = 30
# The platform sends a heartbeat every second while idle.
READ_TIMEOUT_SECONDS = 30


@dataclass(frozen=True)
class VsfEvent:
    seq: int
    type: str
    time: str
    plant_id: str
    incident_id: str | None
    data: dict


def _event(payload: str) -> VsfEvent:
    raw = json.loads(payload)
    return VsfEvent(seq=int(raw["seq"]), type=str(raw["type"]), time=str(raw["time"]), plant_id=str(raw["plant_id"]),
                    incident_id=raw.get("incident_id") or None, data=raw.get("data") or {})


async def stream_events(client: VsfClient, plant_id: str, since: int) -> AsyncIterator[VsfEvent]:
    """Yield events after `since`; ends when the server closes the stream."""
    timeout = httpx.Timeout(15, read=READ_TIMEOUT_SECONDS)
    async with client.http.stream("GET", "/api/v1/events", params={"plant_id": plant_id, "since": since},
                                  timeout=timeout) as response:
        if not response.is_success:
            await response.aread()
            raise VsfError(response.status_code, "upstream_unavailable", f"The event stream answered {response.status_code}.")
        data: list[str] = []
        async for line in response.aiter_lines():
            if not line:
                if data:
                    yield _event("\n".join(data))
                data = []
            elif line.startswith(":"):
                continue
            elif line.startswith("data:"):
                data.append(line[5:].removeprefix(" "))
        if data:
            yield _event("\n".join(data))


class EventPump:
    def __init__(self, db_path: Path, settings: VsfSettings, router: Callable[[VsfEvent], list[Wakeup]], *,
                 on_commit: Callable[[sqlite3.Connection, "VsfEvent"], list[Wakeup]] | None = None,
                 transport: httpx.AsyncBaseTransport | None = None, initial_backoff: float = 1.0):
        self.db_path = db_path
        self.settings = settings
        self.router = router
        self.on_commit = on_commit
        self.transport = transport
        self.initial_backoff = initial_backoff

    def cursor(self) -> int:
        with connect(self.db_path) as db:
            row = db.execute("SELECT seq FROM vsf_cursor WHERE plant_id = ?", (self.settings.plant_id,)).fetchone()
            return row["seq"] if row else 0

    def ingest(self, event: VsfEvent) -> None:
        """Route, then store the event, its wakeups and the cursor together, or nothing."""
        wakeups = self.router(event)
        with connect(self.db_path) as db, db:
            db.execute("BEGIN IMMEDIATE")
            new = db.execute("INSERT OR IGNORE INTO vsf_events(seq, type, time, incident_id, payload) VALUES (?, ?, ?, ?, ?)",
                       (event.seq, event.type, event.time, event.incident_id,
                        json.dumps({"seq": event.seq, "type": event.type, "time": event.time, "plant_id": event.plant_id,
                                    "incident_id": event.incident_id, "data": event.data}, separators=(",", ":")))).rowcount
            # Local state and reminders change once per event, even when a reconnect replays it.
            if new and self.on_commit is not None:
                wakeups = [*wakeups, *self.on_commit(db, event)]
            enqueue(db, event.seq, wakeups)
            db.execute("""
                INSERT INTO vsf_cursor(plant_id, seq) VALUES (?, ?)
                ON CONFLICT(plant_id) DO UPDATE SET seq = MAX(seq, excluded.seq)
            """, (self.settings.plant_id, event.seq))

    async def _consume(self) -> int:
        received = 0
        async with VsfClient(self.settings, "human", transport=self.transport) as client:
            async for event in stream_events(client, self.settings.plant_id, await asyncio.to_thread(self.cursor)):
                await asyncio.to_thread(self.ingest, event)
                received += 1
        return received

    async def run(self, stop: asyncio.Event) -> None:
        """Follow the stream until `stop` is set, reconnecting from the stored cursor."""
        delay = self.initial_backoff
        while not stop.is_set():
            consumer = asyncio.create_task(self._consume())
            stopper = asyncio.create_task(stop.wait())
            done, _ = await asyncio.wait({consumer, stopper}, return_when=asyncio.FIRST_COMPLETED)
            if stopper in done:
                consumer.cancel()
                await asyncio.gather(consumer, return_exceptions=True)
                return
            stopper.cancel()
            error = consumer.exception()
            if error is None and consumer.result():
                delay = self.initial_backoff
            if error is not None:
                logger.warning("VSF event stream interrupted: %s; reconnecting in %.0f s", type(error).__name__, delay)
            try:
                await asyncio.wait_for(stop.wait(), timeout=delay)
            except TimeoutError:
                pass
            delay = min(delay * 2, MAX_BACKOFF_SECONDS)
