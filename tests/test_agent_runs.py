"""An agent's recent platform runs, for Helio's Agents tab (Activity)."""

from fastapi.testclient import TestClient

from backend.api import create_app
from backend.storage import connect, initialize


def seed_runs(db_path):
    initialize(db_path)
    rows = [
        (31, 358, "pe", None, "routine.hourly", "vsf_pe_1", "2026-12-04T06:47:24+00:00", "2026-12-04T06:48:30+00:00",
         "failed", "MaxTurnsExceeded", 22, 2.178285),
        (34, 372, "mgr", None, "routine.startup", "vsf_mgr_1", "2026-12-04T06:55:11+00:00",
         "2026-12-04T06:56:24+00:00", "failed", "UserError", 17, 2.661135),
        (35, 380, "mgr", "INC-0001", "incident.updated", "vsf_mgr_2", "2026-12-04T07:10:00+00:00",
         "2026-12-04T07:10:30+00:00", "done", None, 6, 0.5),
        (36, 381, "mgr", "INC-0001", "approval.requested", "vsf_mgr_3", "2026-12-04T07:20:00+00:00", None,
         "running", None, 1, 0.1),
    ]
    with connect(db_path) as db:
        for inbox_id, seq, role, incident, reason, run_id, started, finished, status, error, calls, cost in rows:
            db.execute("INSERT INTO vsf_inbox(id, seq, role, incident_id, reason, state, run_id, attempts) "
                       "VALUES (?, ?, ?, ?, ?, 'done', ?, 1)", (inbox_id, seq, role, incident, reason, run_id))
            db.execute("INSERT INTO vsf_runs(run_id, role, inbox_id, incident_id, started_at, finished_at, status, error,"
                       " tool_calls, cost_usd) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       (run_id, role, inbox_id, incident, started, finished, status, error, calls, cost))
        db.commit()


def test_an_agents_runs_come_newest_first_with_what_woke_it_and_how_it_ended(tmp_path):
    db_path = tmp_path / "farm.sqlite3"
    seed_runs(db_path)
    with TestClient(create_app(db_path)) as client:
        response = client.get("/api/agents/farm_manager/runs", params={"limit": 2})
        assert response.status_code == 200
        assert response.headers.get("Cache-Control") == "no-store"
        runs = response.json()["runs"]
        assert [run["run_id"] for run in runs] == ["vsf_mgr_3", "vsf_mgr_2"]
        assert runs[0] == {
            "run_id": "vsf_mgr_3", "reason": "approval.requested", "incident_id": "INC-0001",
            "started_at": "2026-12-04T07:20:00+00:00", "finished_at": None, "status": "running", "error": None,
            "tool_calls": 1, "cost_usd": 0.1,
        }
        failed = client.get("/api/agents/farm_manager/runs").json()["runs"][-1]
        assert (failed["reason"], failed["status"], failed["error"]) == ("routine.startup", "failed", "UserError")
        assert [run["run_id"] for run in client.get("/api/agents/platform_engineer/runs").json()["runs"]] == ["vsf_pe_1"]
        assert client.get("/api/agents/field_ops_manager/runs").json() == {"runs": []}
        assert client.get("/api/agents/nobody/runs").status_code == 422
        assert client.get("/api/agents/farm_manager/runs", params={"limit": 0}).status_code == 422
