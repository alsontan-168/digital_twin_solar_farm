"""README §3.3–3.4: runtime guards refuse unsafe writes, and simulated-time reminders fire once."""

import asyncio
import json
from datetime import datetime, timedelta

import pytest

from backend.storage import connect, initialize
from backend.vsf.client import VsfClient
from backend.vsf.config import VsfSettings
from backend.vsf.events import VsfEvent
from backend.vsf.gateway import VsfGateway
from backend.vsf.guards import REPAIR_MINUTES, Guards
from backend.vsf.state import (
    SqliteIncidentIndex, apply_event, fire_due_reminders, record_write, schedule, upsert_incident,
)
from tests.test_vsf_gateway import RecordingTrace
from tests.vsf_backend import start_vsf_backend

TARGETS = [f"INV-09.PV{pv:02d}" for pv in range(7, 13)]
START = datetime.fromisoformat("2026-11-29T11:00:00+08:00")


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "farm.sqlite3"
    initialize(path)
    return path


def settings_for(platform):
    return VsfSettings.load({"SOLAR_VSF_URL": platform.url, "SOLAR_VSF_CREDENTIALS_FILE": str(platform.credentials_file)})


class FakeReader:
    def __init__(self, objects, now):
        self.objects = objects
        self.now_value = now

    async def get(self, path):
        return self.objects[path.rsplit("/", 1)[-1]]

    async def now(self):
        return self.now_value


def check(guards, role, tool, args):
    return asyncio.run(guards.check(role, tool, args))


def refusal_code(guards, role, tool, args) -> str | None:
    refused = check(guards, role, tool, args)
    return refused["error"]["code"] if refused else None


def gateway_call(settings, role, guards, tool, args):
    async def run():
        async with VsfGateway(RecordingTrace(), settings, role, mode="case", guards=guards) as gateway:
            return json.loads(await gateway.call(tool, args))
    return asyncio.run(run())


def incident_count(settings):
    async def count():
        async with VsfClient(settings, "pe") as client:
            data = await client.get("/api/v1/incidents")
            return len(data["items"]) if isinstance(data, dict) else len(data)
    return asyncio.run(count())


def test_duplicate_incident_refused(db_path, vsf_backend):
    settings = settings_for(vsf_backend)
    with connect(db_path) as db, db:
        db.execute("INSERT INTO vsf_incidents VALUES ('INC-0042', ?, 'investigating', 'pe')", (json.dumps(["INV-12.PV03.M14"]),))
    before = incident_count(settings)
    guards = Guards(db_path, settings)
    for targets in (["INV-12.PV03.M14"], ["INV-12.PV03.M14", "INV-09.PV01"]):
        result = gateway_call(settings, "pe", guards, "create_incident",
                              {"title": "Hot module", "targets": targets, "assignee": None, "trigger": None})
        assert result["ok"] is False and result["error"]["code"] == "runtime_guard"
        assert "INC-0042" in result["error"]["message"]
    assert incident_count(settings) == before
    # An incident on the whole string covers its modules; a resolved one does not block.
    with connect(db_path) as db, db:
        db.execute("INSERT INTO vsf_incidents VALUES ('INC-0043', ?, 'open', 'pe')", (json.dumps(["INV-07.PV02"]),))
        db.execute("INSERT INTO vsf_incidents VALUES ('INC-0044', ?, 'resolved', 'pe')", (json.dumps(["INV-08.PV01"]),))
    assert refusal_code(guards, "pe", "create_incident", {"targets": ["INV-07.PV02.M03"]}) == "runtime_guard"
    assert check(guards, "pe", "create_incident", {"targets": ["INV-08.PV01"]}) is None


def test_duplicate_task_refused(tmp_path, db_path):
    platform = start_vsf_backend(tmp_path / "vsf")
    try:
        settings = settings_for(platform)
        guards = Guards(db_path, settings)
        request = {"type": "drone_inspection", "targets": TARGETS, "asset_id": None, "incident_id": None,
                   "reason": "Inspect PV07-PV12.", "priority": None, "scheduled_for": None, "idempotency_key": None}
        first = gateway_call(settings, "ops", guards, "create_task", request)
        assert first["ok"] is True and first["data"]["status"] in ("queued", "pending_approval")
        again = gateway_call(settings, "ops", guards, "create_task", {**request, "targets": list(reversed(TARGETS)),
                                                                     "reason": "Inspect again."})
        assert again["ok"] is False and again["error"]["code"] == "runtime_guard"
        assert first["data"]["task_id"] in again["error"]["message"]
        other = gateway_call(settings, "ops", guards, "create_task", {**request, "targets": TARGETS[:2]})
        assert other["ok"] is True
    finally:
        platform.stop()


def test_isolation_requires_technician_arrived(db_path, tmp_path):
    credentials = tmp_path / "credentials.json"
    credentials.write_text(json.dumps({"pe": "a", "ops": "b", "mgr": "c", "human": "d"}))
    settings = VsfSettings.load({"SOLAR_VSF_CREDENTIALS_FILE": str(credentials)})
    ticket = {"ticket_id": "VT-0001", "target": "INV-12.PV03.M14", "incident_id": "INC-0001", "status": "visit_scheduled"}
    with connect(db_path) as db, db:
        record_write(db, "ops", "create_vendor_ticket", {}, {"ok": True, "data": ticket})
    reader = FakeReader({"VT-0001": ticket}, START)
    guards = Guards(db_path, settings, reader=reader)
    request = {"target": "INV-12.PV03", "incident_id": "INC-0001", "reason": "Replace M14.", "duration_minutes": 90}
    refused = check(guards, "ops", "request_isolation", request)
    assert refused and refused["error"]["code"] == "runtime_guard" and "technician_arrived" in refused["error"]["message"]
    ticket["status"] = "technician_arrived"
    assert check(guards, "ops", "request_isolation", request) is None
    assert refusal_code(guards, "ops", "request_isolation", {**request, "target": "INV-12.PV04"}) == "runtime_guard"


def test_replacement_waits_repair_minutes(db_path, tmp_path):
    credentials = tmp_path / "credentials.json"
    credentials.write_text(json.dumps({"pe": "a", "ops": "b", "mgr": "c", "human": "d"}))
    settings = VsfSettings.load({"SOLAR_VSF_CREDENTIALS_FILE": str(credentials)})
    isolation = {"isolation_id": "ISO-0001", "target": "INV-12.PV03", "status": "active",
                 "started_at": START.isoformat(), "expires_at": (START + timedelta(minutes=90)).isoformat()}
    reader = FakeReader({"ISO-0001": isolation}, START)
    guards = Guards(db_path, settings, reader=reader)
    request = {"isolation_id": "ISO-0001", "module_id": "INV-12.PV03.M14", "evidence": ["T-0001"]}
    assert REPAIR_MINUTES == 60
    reader.now_value = START + timedelta(minutes=59)
    assert refusal_code(guards, "ops", "complete_module_replacement", request) == "runtime_guard"
    reader.now_value = START + timedelta(minutes=60)
    assert check(guards, "ops", "complete_module_replacement", request) is None
    reader.now_value = START + timedelta(minutes=90)
    assert refusal_code(guards, "ops", "complete_module_replacement", request) == "runtime_guard"


def tick(seq, time):
    return VsfEvent(seq=seq, type="telemetry.tick", time=time.isoformat(), plant_id="plant-a", incident_id=None, data={})


def test_reminder_fires_once_on_tick(db_path):
    with connect(db_path) as db, db:
        schedule(db, "pe", "INC-0001", (START + timedelta(minutes=35)).isoformat(), "Check recovery")
        assert fire_due_reminders(db, tick(10, START + timedelta(minutes=30))) == []
        fired = fire_due_reminders(db, tick(11, START + timedelta(minutes=35)))
        assert [(wake.role, wake.incident_id) for wake in fired] == [("pe", "INC-0001")]
        assert "Check recovery" in fired[0].reason
        assert fire_due_reminders(db, tick(12, START + timedelta(minutes=40))) == []
        assert db.execute("SELECT fired_seq FROM vsf_reminders").fetchone()[0] == 11


def test_reminder_for_a_closed_incident_wakes_nobody(db_path):
    # Live, pe resolved INC-0002 at 11:35:04 and three of its own rechecks still woke it afterwards.
    with connect(db_path) as db, db:
        schedule(db, "pe", "INC-0001", (START + timedelta(minutes=35)).isoformat(), "Check recovery")
        upsert_incident(db, "INC-0001", status="resolved")
        assert fire_due_reminders(db, tick(11, START + timedelta(minutes=35))) == []
        assert fire_due_reminders(db, tick(12, START + timedelta(minutes=40))) == []


def test_rechecks_for_one_role_and_incident_collapse_to_the_earliest(db_path):
    with connect(db_path) as db, db:
        for minutes, reason in ((40, "Aligned history"), (35, "Confirm completion"), (38, "Six samples")):
            schedule(db, "pe", "INC-0001", (START + timedelta(minutes=minutes)).isoformat(), reason)
        schedule(db, "ops", "INC-0001", (START + timedelta(minutes=38)).isoformat(), "Field follow-up")
        fired = fire_due_reminders(db, tick(11, START + timedelta(minutes=35)))
        wake, = fired
        assert (wake.role, wake.incident_id) == ("pe", "INC-0001")
        assert all(text in wake.reason for text in ("Aligned history", "Confirm completion", "Six samples"))
        later = fire_due_reminders(db, tick(12, START + timedelta(minutes=40)))
        assert [(item.role, item.incident_id) for item in later] == [("ops", "INC-0001")]


def test_completed_cleaning_and_replacement_schedule_pe_rechecks(db_path):
    completed = START.isoformat()
    cleaning = VsfEvent(20, "task.completed", completed, "plant-a", "INC-0001",
                        {"task_id": "T-0002", "type": "robot_cleaning", "completed_at": completed, "created_by": "ops"})
    replaced = VsfEvent(21, "module.replacement_completed", completed, "plant-a", "INC-0002", {"isolation_id": "ISO-0001"})
    with connect(db_path) as db, db:
        assert apply_event(db, cleaning) == [] and apply_event(db, replaced) == []
        due = [tuple(row) for row in db.execute("SELECT role, incident_id, due_at FROM vsf_reminders ORDER BY id")]
    assert due == [("pe", "INC-0001", (START + timedelta(minutes=35)).isoformat()),
                   ("pe", "INC-0002", (START + timedelta(minutes=10)).isoformat())]


def test_index_follows_incident_events(db_path):
    index = SqliteIncidentIndex(db_path)
    events = [
        VsfEvent(1, "anomaly.detected", "t", "plant-a", "INC-0001", {"targets": TARGETS, "incident_id": "INC-0001"}),
        VsfEvent(2, "incident.created", "t", "plant-a", "INC-0001", {"status": "open", "assignee": "pe"}),
        VsfEvent(3, "handoff", "t", "plant-a", "INC-0001", {"from": "pe", "to": "ops"}),
    ]
    with connect(db_path) as db, db:
        for event in events:
            apply_event(db, event)
    assert index.owner("INC-0001") == "ops"
    assert index.open_incident_for("INV-09.PV08") == "INC-0001"
    with connect(db_path) as db, db:
        apply_event(db, VsfEvent(4, "incident.updated", "t", "plant-a", "INC-0001", {"status": "closed"}))
    assert index.open_incident_for("INV-09.PV08") is None


def test_pump_fires_reminders_in_the_event_transaction(tmp_path, db_path):
    from backend.vsf.events import EventPump

    credentials = tmp_path / "credentials.json"
    credentials.write_text(json.dumps({"pe": "a", "ops": "b", "mgr": "c", "human": "d"}))
    settings = VsfSettings.load({"SOLAR_VSF_CREDENTIALS_FILE": str(credentials)})
    pump = EventPump(db_path, settings, lambda event: [], on_commit=apply_event)
    with connect(db_path) as db, db:
        schedule(db, "pe", "INC-0001", START.isoformat(), "Check recovery")
    pump.ingest(tick(30, START))
    pump.ingest(tick(30, START))
    pump.ingest(tick(31, START + timedelta(minutes=5)))
    with connect(db_path) as db:
        rows = [tuple(row) for row in db.execute("SELECT seq, role, incident_id, state FROM vsf_inbox")]
    assert rows == [(30, "pe", "INC-0001", "ready")]


def test_cancelled_task_keeps_its_record(db_path):
    task = {"task_id": "T-0001", "type": "robot_cleaning", "targets": TARGETS, "status": "queued", "incident_id": "INC-0001"}
    with connect(db_path) as db, db:
        record_write(db, "ops", "create_task", {}, {"ok": True, "data": task})
        apply_event(db, VsfEvent(5, "task.failed", "t", "plant-a", "INC-0001", {"task_id": "T-0001", "status": "cancelled"}))
        payload = json.loads(db.execute("SELECT payload FROM vsf_objects WHERE id = 'T-0001'").fetchone()[0])
    assert payload["type"] == "robot_cleaning" and payload["status"] == "cancelled"


def test_schedule_recheck_is_a_case_tool(tmp_path, db_path, vsf_backend):
    settings = settings_for(vsf_backend)

    async def run(mode):
        async with VsfGateway(RecordingTrace(), settings, "pe", mode=mode, guards=Guards(db_path, settings)) as gateway:
            names = {tool.name for tool in await gateway.sdk_tools()}
            reply = json.loads(await gateway.call("schedule_recheck", {"incident_id": "INC-0001", "after_minutes": 35,
                                                                        "reason": "Check recovery"}))
            return names, reply
    names, reply = asyncio.run(run("case"))
    assert "schedule_recheck" in names and reply["ok"] is True
    with connect(db_path) as db:
        assert db.execute("SELECT role, incident_id, due_at FROM vsf_reminders").fetchone()["due_at"] == reply["data"]["due_at"]
    names, reply = asyncio.run(run("chat"))
    assert "schedule_recheck" not in names and reply["ok"] is False


def test_task_replay_under_same_key_is_forwarded(db_path, tmp_path):
    credentials = tmp_path / "credentials.json"
    credentials.write_text(json.dumps({"pe": "a", "ops": "b", "mgr": "c", "human": "d"}))
    settings = VsfSettings.load({"SOLAR_VSF_CREDENTIALS_FILE": str(credentials)})
    task = {"task_id": "T-0001", "type": "drone_inspection", "targets": TARGETS, "status": "queued"}
    request = {"type": "drone_inspection", "targets": TARGETS, "idempotency_key": "vsf:7:900:create_task:abc"}
    with connect(db_path) as db, db:
        record_write(db, "ops", "create_task", request, {"ok": True, "data": task})
    guards = Guards(db_path, settings, reader=FakeReader({"T-0001": task}, START))
    assert check(guards, "ops", "create_task", request) is None
    assert refusal_code(guards, "ops", "create_task", {**request, "idempotency_key": "other"}) == "runtime_guard"
