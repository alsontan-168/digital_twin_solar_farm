"""Model-free compaction: older tool results shrink to their summary and IDs when a run nears its input budget."""

import json
from dataclasses import replace

import httpx
from fastapi.testclient import TestClient

from backend.api import create_app

from backend.platform_config import PlatformLimits
from backend.storage import connect, initialize
from backend.vsf.inbox import Wakeup, enqueue
from backend.vsf.runtime import RoleRuntime
from tests.model_proxy_fakes import tool_response
from tests.test_operations import answer
from tests.test_persona_dms import dm, send
from tests.test_vsf_chat import platform_chat, settle
from tests.test_vsf_runtime import LIMITS, provider, run_once, settings_for
from tests.vsf_backend import start_vsf_backend


def assets(kind, limit):
    return ("list_assets", {"type": kind, "limit": limit, "cursor": None})


BUDGET = 24_000  # tokens at two bytes each; instructions and tool schemas alone take about 10,500
# Each full read is about 5 KB; twelve of them cross the small budgets below several times over.
READS = [assets(kind, limit) for limit in (50, 49, 48) for kind in (None, "drone", "cleaning_robot", "crew")]

CHAT_READS = READS[:10]  # chat stops at 12 model turns of its own


def outputs(body):
    return [item["output"] for item in body["input"] if item.get("type") == "function_call_output"]


def scripted(bodies, reads=READS):
    reads = iter(reads)

    async def model(request):
        bodies.append(json.loads(request.content))
        step = next(reads, None)
        if step is None:
            return answer(len(bodies), "Assets reviewed.")
        name, arguments = step
        return tool_response(len(bodies), name, json.dumps(arguments))
    return model


def assert_compacted(bodies, reads=READS):
    last = outputs(bodies[-1])
    assert len(last) == len(reads)
    stubs = [json.loads(output) for output in last if output.startswith('{"compacted"')]
    assert stubs, "nothing was compacted"
    assert all(stub["ids"] for stub in stubs), "a compacted result lost its IDs"
    assert "D-01" in json.dumps(stubs), "the asset IDs an older read returned are gone"
    assert not last[-1].startswith('{"compacted"'), "the newest result was compacted"


def test_case_run_compacts_older_tool_results_instead_of_blocking(tmp_path):
    platform = start_vsf_backend(tmp_path / "vsf")
    try:
        settings = settings_for(platform)
        db_path = tmp_path / "farm.sqlite3"
        initialize(db_path)
        with connect(db_path) as db:
            enqueue(db, 1, [Wakeup("ops", None, "routine.startup")])
            db.commit()
        bodies = []
        limits = replace(LIMITS, input_target=BUDGET, root_turns=20, root_tools=20)
        assert run_once(RoleRuntime(db_path, settings, "field_ops_manager", provider=provider(scripted(bodies)),
                                    limits=limits))
        with connect(db_path) as db:
            assert tuple(db.execute("SELECT status, error FROM vsf_runs").fetchone()) == ("done", None)
        assert_compacted(bodies)
    finally:
        platform.stop()


def test_chat_compacts_older_tool_results_instead_of_blocking(tmp_path, monkeypatch, vsf_backend):
    platform_chat(monkeypatch, vsf_backend)
    bodies = []
    limits = PlatformLimits(input_target=BUDGET, root_turns=20, root_tools=20)
    app = create_app(tmp_path / "farm.sqlite3", platform_limits=limits,
                     operations_transport=httpx.MockTransport(scripted(bodies, CHAT_READS)))
    with TestClient(app) as client:
        thread = dm(client, "alice", "farm_manager")
        receipt = send(client, "alice", thread, "assets", "Which field assets do we have?").json()
        turn = settle(client, thread, receipt)
    assert turn["task"]["state"] == "done", (turn["task"].get("code"), turn["task"].get("detail"))
    assert_compacted(bodies, CHAT_READS)


def test_a_stub_keeps_every_id_a_closure_or_approval_gate_cites():
    from backend.compaction import stub

    assets = [{"asset_id": f"INV-{n:02d}.PV{m:02d}"} for n in range(1, 11) for m in range(1, 11)]
    # The hundred asset IDs come first, so a stub that simply kept the first IDs it met would lose the gate IDs.
    result = {"status": "ok", "data": {
        "items": assets, "summary": "INC-0002 linked to T-0003 and APR-0001.",
        "linked": {"task_ids": ["T-0003"], "approval_id": "APR-0001"}, "anomaly_id": "ANO-0004"},
        "evidence_id": "root-7:read:3"}
    short = json.loads(stub(json.dumps(result)))
    assert {"root-7:read:3", "INC-0002", "T-0003", "APR-0001", "ANO-0004"} <= set(short["ids"])
    assert short["more_ids"] == 100 - 24 and short["summary"].startswith("INC-0002")
    assert len(json.dumps(short)) < len(json.dumps(result)) / 3
