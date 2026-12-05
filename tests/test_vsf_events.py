"""The SSE pump stores each platform event and its role wakeups once, before advancing the cursor."""

import asyncio
import json

import httpx
import pytest

from backend.storage import connect, initialize
from backend.vsf.client import VsfClient
from backend.vsf.config import VsfSettings
from backend.vsf.events import EventPump, VsfEvent, stream_events
from backend.vsf.inbox import Wakeup, claim, finish, release_stale


def frame(seq, kind="incident.updated", incident="INC-0001"):
    payload = {"seq": seq, "type": kind, "time": "2026-11-29T10:30:00+08:00", "plant_id": "plant-a",
               "incident_id": incident, "data": {"n": seq}}
    return f"id: {seq}\nevent: {kind}\ndata: {json.dumps(payload)}\n\n"


class Chunks(httpx.AsyncByteStream):
    def __init__(self, chunks):
        self.chunks = chunks

    async def __aiter__(self):
        for chunk in self.chunks:
            yield chunk.encode()


def fake_settings(tmp_path):
    credentials = tmp_path / "credentials.json"
    credentials.write_text(json.dumps({"pe": "a", "ops": "b", "mgr": "c", "human": "d"}))
    return VsfSettings.load({"SOLAR_VSF_URL": "http://vsf.test", "SOLAR_VSF_CREDENTIALS_FILE": str(credentials)})


def every_role(event):
    return [Wakeup("pe", event.incident_id, event.type), Wakeup("mgr", event.incident_id, event.type)]


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "farm.sqlite3"
    initialize(path)
    return path


def test_parse_frames_across_chunk_boundaries(tmp_path):
    text = frame(1) + ": heartbeat\n\n" + frame(2)
    cuts = [17, len(frame(1)) + 5]
    chunks = [text[:cuts[0]], text[cuts[0]:cuts[1]], text[cuts[1]:]]
    transport = httpx.MockTransport(lambda request: httpx.Response(200, stream=Chunks(chunks),
                                                                   headers={"content-type": "text/event-stream"}))

    async def read():
        async with VsfClient(fake_settings(tmp_path), "human", transport=transport) as client:
            return [event async for event in stream_events(client, "plant-a", 0)]

    events = asyncio.run(read())
    assert [event.seq for event in events] == [1, 2]
    assert events[0] == VsfEvent(seq=1, type="incident.updated", time="2026-11-29T10:30:00+08:00",
                                 plant_id="plant-a", incident_id="INC-0001", data={"n": 1})


def test_pump_persists_event_before_cursor(tmp_path, db_path):
    def router(event):
        if event.seq == 2:
            raise RuntimeError("routing failed")
        return every_role(event)

    pump = EventPump(db_path, fake_settings(tmp_path), router)
    pump.ingest(VsfEvent(1, "incident.created", "t", "plant-a", "INC-0001", {}))
    with pytest.raises(RuntimeError):
        pump.ingest(VsfEvent(2, "incident.updated", "t", "plant-a", "INC-0001", {}))
    with connect(db_path) as db:
        assert db.execute("SELECT seq FROM vsf_cursor WHERE plant_id = 'plant-a'").fetchone()["seq"] == 1
        assert [tuple(row) for row in db.execute("SELECT seq FROM vsf_events")] == [(1,)]
        assert db.execute("SELECT COUNT(*) FROM vsf_inbox").fetchone()[0] == 2
    assert pump.cursor() == 1


def test_pump_reconnect_does_not_duplicate_wakeups(tmp_path, db_path):
    requests = []
    stop = asyncio.Event()

    def handler(request):
        requests.append(int(request.url.params["since"]))
        if len(requests) == 1:
            body = frame(1) + frame(2) + frame(3)
        else:
            # The platform may replay from an older cursor; the pump must not double-queue it.
            body = frame(2) + frame(3)
            stop.set()
        return httpx.Response(200, stream=Chunks([body]), headers={"content-type": "text/event-stream"})

    pump = EventPump(db_path, fake_settings(tmp_path), every_role, transport=httpx.MockTransport(handler),
                     initial_backoff=.01)

    async def run():
        await asyncio.wait_for(pump.run(stop), timeout=10)

    asyncio.run(run())
    assert requests[:2] == [0, 3]
    with connect(db_path) as db:
        rows = db.execute("SELECT seq, role, incident_id FROM vsf_inbox ORDER BY seq, role").fetchall()
        assert [tuple(row) for row in rows] == [(seq, role, "INC-0001") for seq in (1, 2, 3) for role in ("mgr", "pe")]
        assert db.execute("SELECT COUNT(*) FROM vsf_events").fetchone()[0] == 3


def test_release_stale_requeues_claimed(tmp_path, db_path):
    pump = EventPump(db_path, fake_settings(tmp_path), every_role)
    pump.ingest(VsfEvent(1, "incident.created", "t", "plant-a", "INC-0001", {}))
    with connect(db_path) as db:
        item = claim(db, "pe")
        assert item is not None and (item.seq, item.role, item.incident_id) == (1, "pe", "INC-0001")
        assert claim(db, "pe") is None
        assert release_stale(db) == 1
        again = claim(db, "pe")
        assert again is not None and again.id == item.id and again.attempts == 2
        finish(db, again.id, "done")
        assert claim(db, "pe") is None
        assert release_stale(db) == 0


def test_pump_reads_real_platform_events(tmp_path, db_path, vsf_backend):
    settings = VsfSettings.load({"SOLAR_VSF_URL": vsf_backend.url,
                                 "SOLAR_VSF_CREDENTIALS_FILE": str(vsf_backend.credentials_file)})
    vsf_backend.clock(advance_minutes=60)
    stop = asyncio.Event()

    def router(event):
        if event.type == "agent.status":
            stop.set()
        return []

    async def run():
        async with VsfClient(settings, "pe") as client:
            await client.post("/api/v1/agents/pe/status", {"status": "thinking"})
        await asyncio.wait_for(EventPump(db_path, settings, router).run(stop), timeout=20)

    asyncio.run(run())
    with connect(db_path) as db:
        stored = db.execute("SELECT payload FROM vsf_events WHERE type = 'agent.status'").fetchone()
        assert stored is not None
        assert json.loads(stored["payload"])["data"]["status"] == "thinking"
