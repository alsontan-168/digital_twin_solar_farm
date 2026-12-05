"""Role runtimes wake on platform events and act through the role's platform tools."""

import asyncio
from dataclasses import replace
import json
import re
from time import monotonic

import httpx
from fastapi.testclient import TestClient
from typing import Any, cast

from openai import AsyncOpenAI

from backend.api import create_app
from backend.platform_config import PlatformLimits
from backend.storage import connect, initialize
from backend.vsf.client import VsfClient
from backend.vsf.config import VsfSettings
from backend.vsf.events import EventPump
from backend.vsf.inbox import Wakeup, enqueue, release_stale
from backend.vsf.routing import route
from backend.vsf.runtime import RoleRuntime
from tests.test_operations import answer
from tests.model_proxy_fakes import result_from, tool_response
from tests.vsf_backend import start_vsf_backend

TARGETS = [f"INV-09.PV{pv:02d}" for pv in range(7, 13)]
LIMITS = PlatformLimits(root_seconds=60, request_seconds=30, inactivity_seconds=30)


class NoIndex:
    def owner(self, incident_id):
        return None

    def open_incident_for(self, target):
        return None

    def author_of(self, seq):
        return None


def settings_for(platform):
    return VsfSettings.load({"SOLAR_VSF_URL": platform.url, "SOLAR_VSF_CREDENTIALS_FILE": str(platform.credentials_file)})


def provider(handler):
    # openai types its client against httpx2; a plain httpx client with a mock transport works the same.
    http = cast(Any, httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    return AsyncOpenAI(base_url="http://127.0.0.1:9/v1", api_key="test", http_client=http, max_retries=0)


def outputs(body):
    return sum(1 for item in body["input"] if item.get("type") == "function_call_output")


def user_text(body):
    return "\n".join(item["content"] if isinstance(item["content"], str) else item["content"][0]["text"]
                     for item in body["input"] if item.get("role") == "user")


def call(number, name, arguments):
    return tool_response(number, name, json.dumps(arguments))


def rest(settings, role, path):
    async def get():
        async with VsfClient(settings, role) as client:
            return await client.get(path)
    return asyncio.run(get())


def eventually(check, seconds=15):
    until = monotonic() + seconds
    while monotonic() < until:
        if result := check():
            return result
        asyncio.run(asyncio.sleep(.1))
    raise AssertionError("condition not met in time")


def pump_until(db_path, settings, done, seconds=20):
    async def run():
        stop = asyncio.Event()

        def router(event):
            wakeups = route(event, NoIndex())
            if done(event):
                stop.set()
            return wakeups
        await asyncio.wait_for(EventPump(db_path, settings, router).run(stop), timeout=seconds)
    asyncio.run(run())


def run_once(runtime):
    return asyncio.run(runtime.run_once())


def test_anomaly_wakes_pe_and_handoff_wakes_ops(tmp_path):
    platform = start_vsf_backend(tmp_path / "vsf")
    try:
        settings = settings_for(platform)
        db_path = tmp_path / "farm.sqlite3"
        initialize(db_path)
        platform.clock(advance_minutes=45)
        pump_until(db_path, settings, lambda event: event.type == "anomaly.detected")
        note = "PV07-PV12 sit near 0.80 of baseline; field inspection needed."

        async def pe(request):
            body = json.loads(request.content)
            incident = re.search(r"INC-\d+", user_text(body))
            if incident is None:
                return answer(1, "Routine start: nothing to do.")
            incident = incident.group()
            step = outputs(body)
            if step == 0:
                return call(1, "get_incident", {"incident_id": incident})
            if step == 1:
                return call(2, "get_inverter_strings", {"inverter_id": "INV-09"})
            if step == 2:
                return call(3, "log_step", {"incident_id": incident, "kind": "observation", "text": note})
            if step == 3:
                return call(4, "handoff", {"incident_id": incident, "to": "ops", "type": "inspection_request",
                                        "summary": "Inspect PV07-PV12.", "payload": {"targets": TARGETS, "task_ids": None,
                                                                                     "note": None}, "idempotency_key": None})
            return answer(5, "Handed to field ops.")

        runtime = RoleRuntime(db_path, settings, "platform_engineer", provider=provider(pe), limits=LIMITS)
        assert run_once(runtime) and run_once(runtime)
        with connect(db_path) as db:
            incident = db.execute("SELECT incident_id FROM vsf_events WHERE type = 'anomaly.detected'").fetchone()[0]
            assert [tuple(row) for row in db.execute("SELECT status, error FROM vsf_runs ORDER BY started_at")] == [
                ("done", None), ("done", None)]
        detail = rest(settings, "pe", f"/api/v1/incidents/{incident}")
        assert detail["assignee"] == "ops"
        assert note in json.dumps(detail)
        pump_until(db_path, settings, lambda event: event.type == "handoff")
        with connect(db_path) as db:
            ready = db.execute("SELECT state FROM vsf_inbox WHERE role = 'ops' AND incident_id = ?", (incident,)).fetchall()
            assert [row["state"] for row in ready] == ["ready"]
    finally:
        platform.stop()


def test_runtime_pauses_when_platform_unhealthy(tmp_path, monkeypatch):
    platform = start_vsf_backend(tmp_path / "vsf")
    settings = settings_for(platform)
    db_path = tmp_path / "farm.sqlite3"
    initialize(db_path)
    with connect(db_path) as db:
        enqueue(db, 1, [Wakeup("pe", None, "routine.startup")])
        db.commit()
    platform.stop()

    def unreachable(request):
        raise AssertionError("no model request while the platform is down")

    runtime = RoleRuntime(db_path, settings, "platform_engineer", provider=provider(unreachable), limits=LIMITS)
    assert run_once(runtime) is False
    with connect(db_path) as db:
        assert db.execute("SELECT COUNT(*) FROM vsf_runs").fetchone()[0] == 0
        assert db.execute("SELECT state FROM vsf_inbox").fetchone()[0] == "ready"
    monkeypatch.setenv("SOLAR_VSF_URL", platform.url)
    monkeypatch.setenv("SOLAR_VSF_CREDENTIALS_FILE", str(platform.credentials_file))
    with TestClient(create_app(tmp_path / "app.sqlite3")) as client:
        assert client.get("/api/vsf/status").json()["platform"] == "unavailable"


def test_restart_reuses_idempotency_keys(tmp_path):
    platform = start_vsf_backend(tmp_path / "vsf")
    try:
        settings = settings_for(platform)
        db_path = tmp_path / "farm.sqlite3"
        initialize(db_path)
        platform.clock(advance_minutes=45)
        pump_until(db_path, settings, lambda event: event.type == "anomaly.detected")
        with connect(db_path) as db:
            incident = db.execute("SELECT incident_id FROM vsf_events WHERE type = 'anomaly.detected'").fetchone()[0]
            db.execute("DELETE FROM vsf_inbox")
            enqueue(db, 900, [Wakeup("ops", incident, "handoff")])
            db.commit()
        request = {"type": "drone_inspection", "targets": TARGETS, "asset_id": None, "incident_id": incident,
                   "reason": "PE handoff: inspect PV07-PV12.", "priority": None, "scheduled_for": None,
                   "idempotency_key": None}
        created = []
        reached = asyncio.Event()

        async def first(http_request):
            body = json.loads(http_request.content)
            if outputs(body) == 0:
                return call(1, "create_task", request)
            created.append(result_from(body))
            reached.set()
            await asyncio.sleep(3600)  # the process dies here, before the run finishes
            raise AssertionError("unreachable")

        async def killed():
            runtime = RoleRuntime(db_path, settings, "field_ops_manager", provider=provider(first), limits=LIMITS)
            work = asyncio.create_task(runtime.run_once())
            await asyncio.wait_for(reached.wait(), timeout=30)
            work.cancel()
            await asyncio.gather(work, return_exceptions=True)

        asyncio.run(killed())
        with connect(db_path) as db:
            assert db.execute("SELECT state FROM vsf_inbox").fetchone()[0] == "claimed"
            assert release_stale(db) == 1

        async def second(http_request):
            body = json.loads(http_request.content)
            if outputs(body) == 0:
                return call(1, "create_task", request)
            created.append(result_from(body))
            return answer(2, "Drone inspection scheduled.")

        assert run_once(RoleRuntime(db_path, settings, "field_ops_manager", provider=provider(second), limits=LIMITS))
        assert len(created) == 2 and all(result["ok"] for result in created)
        assert created[0]["data"]["task_id"] == created[1]["data"]["task_id"]
        assert len(rest(settings, "ops", f"/api/v1/incidents/{incident}")["linked"]["tasks"]) == 1
        with connect(db_path) as db:
            assert db.execute("SELECT state FROM vsf_inbox").fetchone()[0] == "done"
    finally:
        platform.stop()


def test_agent_status_posted(tmp_path):
    platform = start_vsf_backend(tmp_path / "vsf")
    try:
        settings = settings_for(platform)
        db_path = tmp_path / "farm.sqlite3"
        initialize(db_path)
        with connect(db_path) as db:
            enqueue(db, 1, [Wakeup("mgr", None, "routine.daily")])
            db.commit()

        async def mgr(request):
            return answer(1, "Daily review: nothing open.")

        assert run_once(RoleRuntime(db_path, settings, "farm_manager", provider=provider(mgr), limits=LIMITS))
        statuses = []

        def done(event):
            if event.type == "agent.status" and event.data["agent"] == "mgr":
                statuses.append(event.data["status"])
            return statuses[-1:] == ["idle"]
        pump_until(db_path, settings, done)
        assert statuses == ["thinking", "idle"]
    finally:
        platform.stop()


def test_a_case_run_uses_the_roles_chosen_model_and_thinking_level(tmp_path):
    from backend.agent_settings import SettingsEdit, documents, save_settings
    from backend.seed import WORKSPACE_ID

    platform = start_vsf_backend(tmp_path / "vsf")
    try:
        settings = settings_for(platform)
        db_path = tmp_path / "farm.sqlite3"
        initialize(db_path)
        with connect(db_path) as db, db:
            current = documents(db, WORKSPACE_ID, "farm_manager")
            save_settings(db, WORKSPACE_ID, "farm_manager",
                          SettingsEdit(**{**current, "model": "gpt-6.1-terra", "effort": "low"}))
            enqueue(db, 1, [Wakeup("mgr", None, "routine.daily")])
        bodies = []

        async def mgr(request):
            bodies.append(json.loads(request.content))
            return answer(1, "Daily review: nothing open.")

        assert run_once(RoleRuntime(db_path, settings, "farm_manager", provider=provider(mgr), limits=LIMITS))
        assert [(body["model"], body["reasoning"]["effort"]) for body in bodies] == [("gpt-6.1-terra", "low")]
    finally:
        platform.stop()


def test_case_run_reserves_its_request_not_the_whole_window(tmp_path):
    # Live, case runs reserved the whole 272,000-token budget (USD 4.40) per request, so a workspace with
    # USD 7 left refused a run whose real request cost USD 0.30: workspace_limit with the cap unspent.
    platform = start_vsf_backend(tmp_path / "vsf")
    try:
        settings = settings_for(platform)
        db_path = tmp_path / "farm.sqlite3"
        initialize(db_path)
        with connect(db_path) as db:
            enqueue(db, 1, [Wakeup("mgr", None, "routine.daily")])
            db.commit()

        async def mgr(request):
            return answer(1, "Daily review: nothing open.")

        limits = replace(LIMITS, workspace_microusd=3_000_000)
        assert run_once(RoleRuntime(db_path, settings, "farm_manager", provider=provider(mgr), limits=limits))
        with connect(db_path) as db:
            status, error = db.execute("SELECT status, error FROM vsf_runs").fetchone()
            reserved = [row[0] for row in db.execute("SELECT reserved FROM workspace_ai_requests")]
        assert (status, error) == ("done", None)
        assert reserved and max(reserved) < 1_000_000, reserved
    finally:
        platform.stop()


def test_case_run_with_input_past_272k_tokens_runs(tmp_path):
    # Up to 2026-12-04 the window stopped at 272,000 tokens; the model takes 922,000 input tokens.
    platform = start_vsf_backend(tmp_path / "vsf")
    try:
        settings = settings_for(platform)
        db_path = tmp_path / "farm.sqlite3"
        initialize(db_path)
        with connect(db_path) as db:
            enqueue(db, 1, [Wakeup("mgr", None, "routine.daily " + "x" * 700_000)])
            db.commit()
        sizes = []

        async def mgr(request):
            sizes.append(len(request.content))
            return answer(1, "Daily review: nothing open.")

        assert run_once(RoleRuntime(db_path, settings, "farm_manager", provider=provider(mgr), limits=LIMITS))
        with connect(db_path) as db:
            assert tuple(db.execute("SELECT status, error FROM vsf_runs").fetchone()) == ("done", None)
        assert sizes and min(sizes) > 2 * 272_000
    finally:
        platform.stop()


def test_a_case_run_can_take_forty_tool_turns_before_it_answers(tmp_path):
    # Live 2026-12-04: the hourly check posted its note on turn 12 of 12 and failed with no turn left to answer.
    # The user raised the turn limit to 50; the tool budget must not stop the run first.
    platform = start_vsf_backend(tmp_path / "vsf")
    try:
        settings = settings_for(platform)
        db_path = tmp_path / "farm.sqlite3"
        initialize(db_path)
        with connect(db_path) as db:
            enqueue(db, 1, [Wakeup("pe", None, "routine.hourly")])
            db.commit()

        async def pe(request):
            done = outputs(json.loads(request.content))
            if done < 40:
                return call(done + 1, "list_anomalies", {"plant_id": "plant-a", "status": None, "start_time": None,
                                                         "end_time": None, "limit": done + 1, "cursor": None})
            return answer(done + 1, "Hourly check: nothing new.")

        limits = PlatformLimits(root_seconds=LIMITS.root_seconds, request_seconds=30, inactivity_seconds=30)
        assert limits.root_turns == 50
        assert run_once(RoleRuntime(db_path, settings, "platform_engineer", provider=provider(pe), limits=limits))
        with connect(db_path) as db:
            assert tuple(db.execute("SELECT status, error, tool_calls FROM vsf_runs").fetchone()) == ("done", None, 40)
    finally:
        platform.stop()


def test_the_run_deadline_leaves_time_for_fifty_turns():
    limits = PlatformLimits()
    assert limits.root_turns == 50 and limits.root_tools >= 2 * limits.root_turns
    assert limits.root_seconds >= 50 * 12
