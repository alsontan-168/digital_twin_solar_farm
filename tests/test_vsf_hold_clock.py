"""With SOLAR_VSF_HOLD_CLOCK=1 the platform clock stands still while any agent run is active (Review Focus 5)."""

import asyncio
import time

import httpx

from backend.storage import connect, initialize
from backend.vsf.clock_hold import ClockHold
from backend.vsf.config import VsfSettings
from backend.vsf.inbox import Wakeup, enqueue
from backend.vsf.runtime import RoleRuntime
from tests.test_operations import answer
from tests.test_vsf_runtime import LIMITS, eventually, provider
from tests.vsf_backend import start_vsf_backend

AGENTS = {"pe": "platform_engineer", "ops": "field_ops_manager", "mgr": "farm_manager"}


def settings_for(platform, *, hold=True):
    return VsfSettings.load({"SOLAR_VSF_URL": platform.url, "SOLAR_VSF_CREDENTIALS_FILE": str(platform.credentials_file),
                             "SOLAR_VSF_HOLD_CLOCK": "1" if hold else "0"})


def playback(platform) -> dict:
    return httpx.get(f"{platform.url}/health", timeout=10).json()["playback"]


async def aplayback(platform) -> dict:
    async with httpx.AsyncClient(timeout=10) as http:
        return (await http.get(f"{platform.url}/health")).json()["playback"]


def running(platform):
    """The clock advances in real time: two samples a second apart differ."""
    first = playback(platform)
    time.sleep(1.1)
    second = playback(platform)
    return not second["paused"] and second["time"] > first["time"]


def stands_still(platform):
    first = playback(platform)
    time.sleep(1.1)
    second = playback(platform)
    return second["paused"] and second["time"] == first["time"]


class SlowModel:
    """A scripted model that blocks inside its first request until the test releases it."""

    def __init__(self, *, fail=False):
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.fail = fail

    async def __call__(self, request):
        self.started.set()
        await self.release.wait()
        if self.fail:
            return httpx.Response(500, json={"error": {"message": "scripted provider failure"}})
        return answer(1, "Routine review: nothing open.")


def database(tmp_path, *roles):
    db_path = tmp_path / "farm.sqlite3"
    initialize(db_path)
    with connect(db_path) as db:
        for seq, role in enumerate(roles, start=1):
            enqueue(db, seq, [Wakeup(role, None, "routine.daily")])
        db.commit()
    return db_path


def runtime(db_path, settings, role, model, hold=None):
    return RoleRuntime(db_path, settings, AGENTS[role], provider=provider(model), limits=LIMITS, clock_hold=hold)


def test_hold_clock_pauses_during_run(tmp_path):
    platform = start_vsf_backend(tmp_path / "vsf")
    try:
        platform.clock(speed=4, paused=False)
        assert running(platform)
        db_path = database(tmp_path, "mgr")
        model = SlowModel()

        async def scenario():
            work = asyncio.create_task(runtime(db_path, settings_for(platform), "mgr", model).run_once())
            await asyncio.wait_for(model.started.wait(), timeout=30)
            first = await aplayback(platform)
            await asyncio.sleep(1.5)  # 6 simulated seconds at speed 4 if the clock were running
            second = await aplayback(platform)
            model.release.set()
            assert await work
            return first, second

        first, second = asyncio.run(scenario())
        assert first["paused"] is True and second["paused"] is True
        assert first["time"] == second["time"]
        assert playback(platform)["paused"] is False
        assert eventually(lambda: running(platform))
        with connect(db_path) as db:
            assert db.execute("SELECT status FROM vsf_runs").fetchone()[0] == "done"
    finally:
        platform.stop()


def test_hold_clock_respects_operator_pause(tmp_path):
    platform = start_vsf_backend(tmp_path / "vsf")
    try:
        platform.clock(speed=4)  # the harness starts paused: the operator's pause
        before = playback(platform)
        assert before["paused"] is True
        db_path = database(tmp_path, "mgr")
        model = SlowModel()

        async def scenario():
            work = asyncio.create_task(runtime(db_path, settings_for(platform), "mgr", model).run_once())
            await asyncio.wait_for(model.started.wait(), timeout=30)
            during = await aplayback(platform)
            model.release.set()
            assert await work
            return during

        assert asyncio.run(scenario())["paused"] is True
        assert stands_still(platform)
        assert playback(platform)["time"] == before["time"]
    finally:
        platform.stop()


def test_hold_clock_resumes_after_failed_and_cancelled_runs(tmp_path):
    platform = start_vsf_backend(tmp_path / "vsf")
    try:
        platform.clock(speed=4, paused=False)
        db_path = database(tmp_path, "mgr", "pe")
        settings = settings_for(platform)

        async def failed():
            model = SlowModel(fail=True)
            work = asyncio.create_task(runtime(db_path, settings, "mgr", model).run_once())
            await asyncio.wait_for(model.started.wait(), timeout=30)
            during = await aplayback(platform)
            model.release.set()
            assert await work
            return during

        assert asyncio.run(failed())["paused"] is True
        assert eventually(lambda: running(platform))
        with connect(db_path) as db:
            assert db.execute("SELECT status FROM vsf_runs WHERE role = 'mgr'").fetchone()[0] == "failed"

        async def cancelled():
            model = SlowModel()
            work = asyncio.create_task(runtime(db_path, settings, "pe", model).run_once())
            await asyncio.wait_for(model.started.wait(), timeout=30)
            during = await aplayback(platform)
            work.cancel()
            await asyncio.gather(work, return_exceptions=True)
            return during

        assert asyncio.run(cancelled())["paused"] is True
        assert eventually(lambda: running(platform))
    finally:
        platform.stop()


def test_hold_clock_is_shared_across_role_runtimes(tmp_path):
    platform = start_vsf_backend(tmp_path / "vsf")
    try:
        platform.clock(speed=4, paused=False)
        db_path = database(tmp_path, "pe", "mgr")
        settings = settings_for(platform)
        hold = ClockHold(settings)
        pe, mgr = SlowModel(), SlowModel()

        async def scenario():
            pe_work = asyncio.create_task(runtime(db_path, settings, "pe", pe, hold).run_once())
            mgr_work = asyncio.create_task(runtime(db_path, settings, "mgr", mgr, hold).run_once())
            await asyncio.wait_for(asyncio.gather(pe.started.wait(), mgr.started.wait()), timeout=30)
            mgr.release.set()
            assert await mgr_work
            await asyncio.sleep(1.1)
            one_left = await aplayback(platform)
            await asyncio.sleep(1.1)
            still = await aplayback(platform)
            pe.release.set()
            assert await pe_work
            return one_left, still

        one_left, still = asyncio.run(scenario())
        assert one_left["paused"] is True and one_left["time"] == still["time"]
        assert eventually(lambda: running(platform))
    finally:
        platform.stop()


def test_hold_clock_yields_to_the_operator_mid_run(tmp_path):
    platform = start_vsf_backend(tmp_path / "vsf")
    try:
        platform.clock(speed=4, paused=False)
        db_path = database(tmp_path, "mgr", "pe")
        settings = settings_for(platform)

        async def operator_resumes():
            model = SlowModel()
            work = asyncio.create_task(runtime(db_path, settings, "mgr", model).run_once())
            await asyncio.wait_for(model.started.wait(), timeout=30)
            assert (await aplayback(platform))["paused"] is True
            await asyncio.to_thread(platform.clock, paused=False)
            model.release.set()
            assert await work

        asyncio.run(operator_resumes())
        assert running(platform)

        async def operator_steps():
            model = SlowModel()
            work = asyncio.create_task(runtime(db_path, settings, "pe", model).run_once())
            await asyncio.wait_for(model.started.wait(), timeout=30)
            await asyncio.to_thread(platform.clock, advance_minutes=5)
            model.release.set()
            assert await work

        asyncio.run(operator_steps())
        assert stands_still(platform)  # the operator drove the clock during the run, so it stays theirs
    finally:
        platform.stop()


def test_clock_untouched_without_hold(tmp_path):
    platform = start_vsf_backend(tmp_path / "vsf")
    try:
        platform.clock(speed=4, paused=False)
        db_path = database(tmp_path, "mgr")
        model = SlowModel()

        async def scenario():
            work = asyncio.create_task(runtime(db_path, settings_for(platform, hold=False), "mgr", model).run_once())
            await asyncio.wait_for(model.started.wait(), timeout=30)
            during = await aplayback(platform)
            model.release.set()
            assert await work
            return during

        assert asyncio.run(scenario())["paused"] is False
        assert running(platform)
    finally:
        platform.stop()
