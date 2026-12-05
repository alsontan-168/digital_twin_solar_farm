"""What the agents tell each other while they work, for Helio's Solar Operations group (GET /api/agents/feed)."""

import json

from fastapi.testclient import TestClient

from backend.api import create_app
from backend.storage import connect, initialize

EVENTS = [
    (101, "agent.status", None, {"agent": "pe", "status": "thinking"}),
    (102, "incident.created", "INC-0002", {"title": "INV-09 strings below baseline", "status": "open", "assignee": "pe"}),
    (103, "incident.step", "INC-0002", {"agent": "pe", "kind": "observation", "text": "Six strings near 80% of baseline."}),
    (104, "handoff", "INC-0002", {"from": "pe", "to": "ops", "type": "inspection_request",
                                  "summary": "Request a visual inspection of INV-09.PV07–PV12.", "payload": {"note": "x"}}),
    (105, "telemetry.tick", None, {"power_kw": 1356}),
    (106, "task.completed", "INC-0002", {"task_id": "T-0002", "type": "drone_inspection", "created_by": "ops",
                                         "result": {"finding": "soiling", "coverage": 0.79, "cracks": False, "hotspots": 0}}),
    (107, "approval.requested", "INC-0002", {"approval_id": "APR-0001", "subject": {"kind": "task", "id": "T-0003"},
                                             "summary": "task T-0003 requests approval.", "approver_role": "mgr"}),
    (108, "approval.decided", "INC-0002", {"approval_id": "APR-0001", "subject": {"kind": "task", "id": "T-0003"},
                                           "decision": {"by": "mgr", "decision": "approve", "comment": "Within authority."}}),
    (109, "incident.step", "INC-0002", {"agent": "mgr", "kind": "decision", "text": "Clean the six strings."}),
    (110, "vendor_ticket.created", "INC-0001", {"ticket_id": "VT-0001", "created_by": "ops", "symptom": "Hotspot on M14."}),
]


def seed(db_path):
    initialize(db_path)
    with connect(db_path) as db:
        for seq, kind, incident, data in EVENTS:
            payload = {"seq": seq, "type": kind, "time": f"2026-12-05T10:{seq - 100:02d}:00+08:00", "incident_id": incident,
                       "data": data}
            db.execute("INSERT INTO vsf_events(seq, type, time, incident_id, payload) VALUES (?, ?, ?, ?, ?)",
                       (seq, kind, payload["time"], incident, json.dumps(payload)))
        db.execute("INSERT INTO vsf_objects(id, kind, incident_id, created_by, payload) VALUES "
                   "('T-0003', 'task', 'INC-0002', 'ops', '{}')")
        db.commit()


def test_the_feed_lists_what_each_agent_said_and_handed_over_newest_first(tmp_path):
    db_path = tmp_path / "farm.sqlite3"
    seed(db_path)
    with TestClient(create_app(db_path)) as client:
        response = client.get("/api/agents/feed")
        assert response.status_code == 200
        assert response.headers.get("Cache-Control") == "no-store"
        page = response.json()
        items = page["items"]
        assert [item["seq"] for item in items] == [110, 109, 108, 107, 106, 104, 103, 102]
        assert page["next_before"] is None
        by_seq = {item["seq"]: item for item in items}
        assert by_seq[104] == {
            "id": "evt-104", "seq": 104, "time": "2026-12-05T10:04:00+08:00", "incident_id": "INC-0002",
            "kind": "handoff", "agent": "pe", "to": "ops", "text": "Request a visual inspection of INV-09.PV07–PV12.",
            "ref": "inspection_request",
        }
        assert (by_seq[103]["kind"], by_seq[103]["agent"], by_seq[103]["text"]) == (
            "note", "pe", "Six strings near 80% of baseline.")
        assert (by_seq[109]["kind"], by_seq[109]["agent"]) == ("decision", "mgr")
        assert (by_seq[102]["kind"], by_seq[102]["agent"], by_seq[102]["text"], by_seq[102]["ref"]) == (
            "incident_opened", "pe", "INV-09 strings below baseline", "INC-0002")
        assert (by_seq[106]["kind"], by_seq[106]["agent"], by_seq[106]["ref"], by_seq[106]["text"]) == (
            "task_completed", "ops", "T-0002", "Drone inspection T-0002 finished: soiling, 79% coverage, no cracks, 0 hotspots.")
        # the requester of an approval is whoever created the task it approves; the approver is who it goes to
        assert (by_seq[107]["kind"], by_seq[107]["agent"], by_seq[107]["to"], by_seq[107]["ref"], by_seq[107]["text"]) == (
            "approval_requested", "ops", "mgr", "APR-0001", "T-0003 needs approval.")
        assert (by_seq[108]["kind"], by_seq[108]["agent"], by_seq[108]["text"]) == (
            "approval_decided", "mgr", "Approved T-0003: Within authority.")
        assert (by_seq[110]["kind"], by_seq[110]["agent"], by_seq[110]["ref"], by_seq[110]["text"]) == (
            "ticket_opened", "ops", "VT-0001", "Hotspot on M14.")


def test_the_feed_pages_back_by_sequence(tmp_path):
    db_path = tmp_path / "farm.sqlite3"
    seed(db_path)
    with TestClient(create_app(db_path)) as client:
        first = client.get("/api/agents/feed", params={"limit": 3}).json()
        assert [item["seq"] for item in first["items"]] == [110, 109, 108]
        assert first["next_before"] == 108
        second = client.get("/api/agents/feed", params={"limit": 3, "before": 108}).json()
        assert [item["seq"] for item in second["items"]] == [107, 106, 104]
        assert client.get("/api/agents/feed", params={"limit": 0}).status_code == 422
        assert client.get("/api/agents/feed", params={"limit": 201}).status_code == 422


def test_the_operators_own_lookups_are_not_agent_talk(tmp_path):
    """Live 2026-12-05 10:18: reading INC-0001 through the gateway logged human steps, shown as 'An agent'."""
    db_path = tmp_path / "farm.sqlite3"
    initialize(db_path)
    with connect(db_path) as db:
        # the platform logs the operator's reads as agent "human"; a step with no agent at all is dropped too
        for seq, agent in ((200, "human"), (201, None), (202, "pe")):
            payload = {"seq": seq, "type": "incident.step", "time": "2026-12-05T10:18:00+08:00", "incident_id": "INC-0001",
                       "data": {"agent": agent, "kind": "observation", "text": "Incident INC-0001 and its evidence."}}
            db.execute("INSERT INTO vsf_events(seq, type, time, incident_id, payload) VALUES (?, ?, ?, ?, ?)",
                       (seq, "incident.step", payload["time"], "INC-0001", json.dumps(payload)))
        db.commit()
    with TestClient(create_app(db_path)) as client:
        items = client.get("/api/agents/feed").json()["items"]
    assert [(item["seq"], item["agent"]) for item in items] == [(202, "pe")]
