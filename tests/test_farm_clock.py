"""On the platform, chat is stamped with the platform's farm clock, so Helio's Solar Operations group can place
the operator's messages among the agents' platform work (live 2026-12-04: chat carried wall time, a day early)."""

from datetime import UTC, datetime, timedelta

import httpx
from fastapi.testclient import TestClient

from backend.vsf.farm_clock import FarmClock
from tests.test_operations import answer
from tests.test_persona_dms import dm, send
from tests.test_vsf_chat import app_for, platform_chat, settle


def test_the_farm_clock_runs_on_from_the_last_platform_reading():
    wall = [datetime(2026, 12, 4, 8, 0, tzinfo=UTC)]
    clock = FarmClock(now=lambda: wall[0])
    assert clock.now() is None
    clock.observe({"time": "2026-12-05T09:45:00+08:00", "paused": False, "speed": 4})
    wall[0] += timedelta(seconds=30)
    assert clock.now() == datetime.fromisoformat("2026-12-05T09:47:00+08:00")
    clock.observe({"time": "2026-12-05T10:00:00+08:00", "paused": True, "speed": 4})
    wall[0] += timedelta(minutes=5)
    assert clock.now() == datetime.fromisoformat("2026-12-05T10:00:00+08:00")
    clock.observe(None)
    clock.observe({"paused": True})
    assert clock.now() == datetime.fromisoformat("2026-12-05T10:00:00+08:00")


def test_chat_messages_and_replies_carry_the_platform_farm_time(tmp_path, monkeypatch, vsf_backend):
    platform_chat(monkeypatch, vsf_backend)
    vsf_backend.clock(paused=True)
    farm = datetime.fromisoformat(httpx.get(f"{vsf_backend.url}/health", timeout=10).json()["playback"]["time"])

    async def proxy(_request):
        return answer(1, "All quiet.")

    with TestClient(app_for(tmp_path, proxy)) as client:
        thread = dm(client, "alice", "farm_manager")
        receipt = send(client, "alice", thread, "farm-clock", "Anything open?").json()
        turn = settle(client, thread, receipt)
    assert turn["task"]["state"] == "done", turn["task"]
    assert datetime.fromisoformat(turn["request"]["farm_time"]) == farm
    assert datetime.fromisoformat(turn["reply"]["farm_time"]) == farm


def test_without_the_platform_chat_keeps_wall_time(tmp_path):
    from backend.api import create_app

    before = datetime.now(UTC)

    async def proxy(_request):
        return answer(1, "All quiet.")

    with TestClient(create_app(tmp_path / "farm.sqlite3", operations_transport=httpx.MockTransport(proxy))) as client:
        thread = dm(client, "alice", "farm_manager")
        receipt = send(client, "alice", thread, "wall-clock", "Anything open?").json()
        turn = settle(client, thread, receipt)
    assert before <= datetime.fromisoformat(turn["request"]["farm_time"]) <= datetime.now(UTC)
