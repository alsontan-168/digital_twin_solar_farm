"""Live acceptance on out-v3: the three agents work the soiling story on the real platform and model.

Opt-in, because it spends real model money (about USD 15–20 a run). Start a platform on out-v3 with a FRESH
database, paused at 09:45 (docs/vsf-demo.md), keep the model endpoint reachable, then:

    SOLAR_VSF_LIVE=1 SOLAR_VSF_SCENARIO=main \\
    SOLAR_VSF_URL=http://127.0.0.1:8001 SOLAR_VSF_CREDENTIALS_FILE=<credentials.json> \\
    uv run --locked pytest tests/test_vsf_live.py -q -s

SOLAR_VSF_SCENARIO is the branch the platform was started with: main or partial. The test is the operator: it
runs the clock at 4x and lets the app's clock hold pause it while an agent thinks. It asserts the story's outcome
(agent-docs 6-data-storyline; platform vsf-dummy-data/AUDIT-V3.md).
"""

import asyncio
import json
import os
import sqlite3
from time import monotonic, sleep

import pytest
from fastapi.testclient import TestClient

from backend.api import create_app
from backend.vsf.client import VsfClient
from backend.vsf.config import VsfSettings

pytestmark = pytest.mark.skipif(os.environ.get("SOLAR_VSF_LIVE") != "1", reason="live: set SOLAR_VSF_LIVE=1")

SIX = [f"INV-09.PV{n:02d}" for n in range(7, 13)]
REMAINING = ["INV-09.PV08", "INV-09.PV11"]
START = "2026-12-05T09:45:00+08:00"
STOP = "2026-12-05T12:30:00+08:00"  # main recovers by about 11:35; partial's follow-up comes soon after
WALL_SECONDS = 90 * 60


def platform(settings, method, path, body=None, **query):
    async def call():
        async with VsfClient(settings, "human") as client:
            if method == "health":
                return await client.health()
            if method == "post":
                return await client.post(path, body)
            return await client.get(path, **query)
    return asyncio.run(call())


def farm_time(settings):
    return platform(settings, "health", "")["playback"]["time"]


def events(db_path, kind):
    with sqlite3.connect(db_path) as db:
        rows = db.execute("SELECT time, incident_id, payload FROM vsf_events WHERE type = ? ORDER BY seq", (kind,))
        return [(time, incident, json.loads(payload)) for time, incident, payload in rows]


def settled(db_path):
    with sqlite3.connect(db_path) as db:
        busy = db.execute("SELECT count(*) FROM vsf_runs WHERE status = 'running'").fetchone()[0]
        waiting = db.execute("SELECT count(*) FROM vsf_inbox WHERE state IN ('ready', 'claimed')").fetchone()[0]
    return busy == 0 and waiting == 0


def soiling(settings):
    """The platform's INV-09 soiling incidents and its anomaly, read once the story is over."""
    incidents = platform(settings, "get", "/api/v1/incidents", plant_id=settings.plant_id)["items"]
    six = [item for item in incidents if set(item["targets"]) & set(SIX)]
    anomalies = platform(settings, "get", "/api/v1/analytics/anomalies", plant_id=settings.plant_id)["items"]
    anomaly, = [item for item in anomalies if item["rule"] == "string_below_baseline" and set(item["targets"]) == set(SIX)]
    return six, anomaly


def cleanings(settings, incident):
    tasks = [platform(settings, "get", f"/api/v1/tasks/{task_id}")
             for task_id in incident.get("linked", {}).get("tasks", [])]
    return [task for task in tasks if task["type"] == "robot_cleaning"]


def test_agents_work_the_soiling_story(tmp_path, monkeypatch):
    scenario = os.environ.get("SOLAR_VSF_SCENARIO", "main")
    assert scenario in ("main", "partial")
    monkeypatch.setenv("SOLAR_VSF_HOLD_CLOCK", "1")
    settings = VsfSettings.load()
    playback = platform(settings, "health", "")["playback"]
    assert (playback["time"], playback["paused"]) == (START, True), "start a fresh platform paused at 09:45"
    db_path = tmp_path / "farm.sqlite3"

    with TestClient(create_app(db_path)):
        platform(settings, "post", "/admin/clock", {"speed": 4, "paused": False})
        deadline = monotonic() + WALL_SECONDS
        while monotonic() < deadline and farm_time(settings) < STOP:
            done = [payload for _, incident, payload in events(db_path, "incident.updated")
                    if payload.get("data", payload).get("status") == "resolved"]
            if scenario == "main" and done:
                break
            sleep(10)
        platform(settings, "post", "/admin/clock", {"paused": True})
        until = monotonic() + 600
        while not settled(db_path) and monotonic() < until:
            sleep(5)

    with sqlite3.connect(db_path) as db:
        runs = db.execute("SELECT count(*), round(sum(cost_usd), 2), sum(status != 'done') FROM vsf_runs").fetchone()
    print(f"\n{scenario}: farm time {farm_time(settings)}, {runs[0]} agent runs, USD {runs[1]}, {runs[2]} not done")

    six, anomaly = soiling(settings)
    assert len(six) == 1, f"the agents opened a duplicate incident: {[item['incident_id'] for item in six]}"
    incident = platform(settings, "get", f"/api/v1/incidents/{six[0]['incident_id']}")
    cleaning, = cleanings(settings, incident)
    assert sorted(cleaning["targets"]) == SIX

    approval = platform(settings, "get", f"/api/v1/approvals/{cleaning['approval_id']}")
    assert approval["approver_role"] == "mgr" and approval["decision"]["by"] == "mgr"
    assert approval["decision"]["decision"] == "approve"
    assert approval["cost"] <= 300 and approval["benefit"]["projected_30d_benefit"] >= approval["cost"]

    resolved = [time for time, incident_id, payload in events(db_path, "incident.updated")
                if incident_id == incident["incident_id"] and payload.get("data", payload).get("status") == "resolved"]
    if scenario == "main":
        assert anomaly["status"] == "closed" and anomaly["remaining_targets"] == []
        assert incident["status"] == "resolved", incident["status"]
        assert resolved and resolved[0] >= anomaly["ended_at"], "resolved before the anomaly closed"
    else:
        assert sorted(anomaly["remaining_targets"]) == REMAINING
        assert sorted(anomaly["recovered_targets"]) == sorted(set(SIX) - set(REMAINING)), "expected 4 recovered"
        assert incident["status"] != "resolved" and not resolved
        follow_up = [payload.get("data", payload) for _, incident_id, payload in events(db_path, "handoff")
                     if incident_id == incident["incident_id"]]
        assert any(sorted(item.get("payload", {}).get("targets", [])) == REMAINING for item in follow_up), (
            "no follow-up on the two strings that did not recover")
