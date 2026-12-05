"""Group chat and DMs read the platform through the speaking role's read-only tools."""

import json
from datetime import datetime
import sqlite3

import httpx
from fastapi.testclient import TestClient

from backend.api import create_app
from backend.platform_config import PlatformLimits
from backend.platform_model import input_ceiling
from backend.vsf.runtime import VsfService
from backend.vsf.tools import PLATFORM_ROLE_TOOLS, READ_TOOLS, WRITE_TOOLS
from tests.model_proxy_fakes import answer_response, eventually, result_from, scope_proxy, tool_response
from tests.test_operations import answer
from tests.test_persona_dms import dm, read_turn, send
from tests.test_vsf_runtime import rest, settings_for
from tests.vsf_backend import start_vsf_backend

CONSULTATION = "Read-only specialist consultation."


def platform_chat(monkeypatch, platform):
    """Point the app at a platform; the event-driven case runtime is not under test here."""
    scope_proxy(monkeypatch)
    monkeypatch.setenv("SOLAR_VSF_URL", platform.url)
    monkeypatch.setenv("SOLAR_VSF_CREDENTIALS_FILE", str(platform.credentials_file))

    async def idle(_self):
        return None
    monkeypatch.setattr(VsfService, "run", idle)


def app_for(tmp_path, proxy):
    return create_app(tmp_path / "farm.sqlite3", operations_transport=httpx.MockTransport(proxy))


def settle(client, thread, receipt):
    return eventually(lambda: read_turn(client, thread, receipt),
                      lambda turn: turn["task"]["state"] in ("done", "blocked", "cancelled"), seconds=20)


def names(body):
    return {tool["name"] for tool in body["tools"]}


def has_output(body):
    return any(item.get("type") == "function_call_output" for item in body["input"])


def test_dm_platform_engineer_reads_strings(tmp_path, monkeypatch, vsf_backend):
    platform_chat(monkeypatch, vsf_backend)
    requests, results = [], []

    async def proxy(request):
        body = json.loads(request.content)
        requests.append(body)
        if not has_output(body):
            return tool_response(1, "get_inverter_strings", json.dumps({"inverter_id": "INV-09"}))
        result = result_from(body)
        results.append(result)
        item = result["data"]["data"]["items"][0]
        return answer(2, f"INV-09 {item['string_id']} baseline_ratio is {item['baseline_ratio']}.")

    with TestClient(app_for(tmp_path, proxy)) as client:
        thread = dm(client, "alice", "platform_engineer")
        receipt = send(client, "alice", thread, "inv-09", "How is INV-09?").json()
        turn = settle(client, thread, receipt)
    assert turn["task"]["state"] == "done", turn["task"]
    assert "baseline_ratio" in turn["reply"]["text"]
    assert "In conversation your platform tools are read-only." in requests[0]["instructions"]
    advertised = names(requests[0])
    assert advertised & WRITE_TOOLS == set()
    assert PLATFORM_ROLE_TOOLS["pe"] & READ_TOOLS <= advertised
    assert {"get_farm_context", "get_case_evidence", "get_private_evidence", "get_snapshot_evidence"} & advertised == set()
    result, = results
    assert result["status"] == "ok" and result["data"]["as_of"]
    assert {"string_id", "baseline_ratio"} <= set(result["data"]["data"]["items"][0])
    tool, = turn["runtime_observed"]["tools"]
    assert (tool["operation"], tool["status"]) == ("get_inverter_strings", "ok")


def test_chat_cannot_write(tmp_path, monkeypatch):
    platform = start_vsf_backend(tmp_path / "vsf")
    try:
        platform.clock(advance_minutes=45)
        settings = settings_for(platform)
        incident = rest(settings, "human", "/api/v1/incidents")["items"][0]
        before = rest(settings, "human", f"/api/v1/incidents/{incident['incident_id']}")
        platform_chat(monkeypatch, platform)
        requests = []

        async def proxy(request):
            body = json.loads(request.content)
            requests.append(body)
            return tool_response(1, "handoff", json.dumps({
                "incident_id": incident["incident_id"], "to": "mgr", "type": "approval_request",
                "summary": "Approve cleaning.", "payload": {"targets": None, "task_ids": None, "note": None},
                "idempotency_key": None}))

        with TestClient(app_for(tmp_path, proxy)) as client:
            thread = dm(client, "alice", "platform_engineer")
            receipt = send(client, "alice", thread, "hand-off", "Hand the incident to the manager.").json()
            turn = settle(client, thread, receipt)
        assert "handoff" not in names(requests[0])
        assert turn["task"]["code"] == "out_of_scope" and turn["reply"] is None
        tool, = turn["runtime_observed"]["tools"]
        assert (tool["operation"], tool["status"]) == ("handoff", "refused")
        assert "no grant" in tool["detail"]
        after = rest(settings, "human", f"/api/v1/incidents/{incident['incident_id']}")
        assert after["assignee"] == before["assignee"]
        added = after["timeline"][len(before["timeline"]):]
        assert after["timeline"][:len(before["timeline"])] == before["timeline"]
        assert [entry["agent"] for entry in added if entry["agent"] != "human"] == []
        assert "handoff" not in json.dumps(added)
    finally:
        platform.stop()


def test_peer_consult_uses_peer_role(tmp_path, monkeypatch, vsf_backend):
    platform_chat(monkeypatch, vsf_backend)
    child_tools, parent_tools = [], []

    async def proxy(request):
        body = json.loads(request.content)
        if CONSULTATION in body["instructions"]:
            child_tools.append(names(body))
            if not has_output(body):
                return tool_response(2, "get_plant_status", json.dumps({"plant_id": "plant-a"}))
            result = result_from(body)
            assert result["status"] == "ok" and result["data"]["as_of"]
            return answer_response(3, {
                "summary": "Field ops read the plant status.",
                "claims": [{"statement": "The plant status was read.", "evidence_ids": [result["evidence_id"]]}],
                "uncertainty": "A status read is not an inspection.",
                "suggested_next_step": "Inspect the weak strings if the anomaly persists.",
            })
        parent_tools.append(names(body))
        if not has_output(body):
            return tool_response(1, "consult_peer", json.dumps({
                "recipient_id": "field_ops_manager", "purpose": "field_evidence", "brief": "Is a crew needed at INV-09?",
                "evidence_ids": ["platform"], "result_contract": "specialist_finding_v1"}))
        outcome = result_from(body)
        assert outcome["data"]["assignee_account"]["validation"] == "validated", outcome
        return answer(4, "Field ops checked the plant.")

    with TestClient(app_for(tmp_path, proxy)) as client:
        thread = dm(client, "alice", "platform_engineer")
        receipt = send(client, "alice", thread, "consult-ops", "Ask field ops about INV-09.").json()
        turn = settle(client, thread, receipt)
    assert turn["task"]["state"] == "done", turn["task"]
    assert parent_tools[0] - {"consult_peer", "search_chat_history"} == PLATFORM_ROLE_TOOLS["pe"] & READ_TOOLS
    assert child_tools[0] - {"consult_peer"} == PLATFORM_ROLE_TOOLS["ops"] & READ_TOOLS
    child, = turn["consultations"]
    assert (child["task"]["requester_id"], child["task"]["recipient_id"]) == ("platform_engineer", "field_ops_manager")
    tool, = child["runtime_observed"]["tools"]
    assert (tool["operation"], tool["status"]) == ("get_plant_status", "ok")


def test_chat_halts_when_the_platform_is_unreachable(tmp_path, monkeypatch):
    platform = start_vsf_backend(tmp_path / "vsf")
    platform.stop()
    platform_chat(monkeypatch, platform)
    requests = []

    async def proxy(request):
        requests.append(request)
        return answer(1, "Guessing without data.")

    with TestClient(app_for(tmp_path, proxy)) as client:
        thread = dm(client, "alice", "platform_engineer")
        receipt = send(client, "alice", thread, "offline", "How is INV-09?").json()
        turn = settle(client, thread, receipt)
    assert turn["task"]["code"] == "provider_unavailable" and turn["reply"] is None
    assert requests == []


def test_chat_answers_after_restart_over_a_paused_legacy_replay_clock(tmp_path, monkeypatch, vsf_backend):
    """Live regression: a restarted backend whose old replay clock recovered as paused left every turn 'ready'."""
    platform_chat(monkeypatch, vsf_backend)
    vsf_backend.clock(paused=True)
    farm = datetime.fromisoformat(httpx.get(f"{vsf_backend.url}/health", timeout=10).json()["playback"]["time"])
    database = tmp_path / "farm.sqlite3"
    with sqlite3.connect(database) as db:
        # The removed simulator's clock table, as a workspace written before the switch-over left it.
        db.execute("""CREATE TABLE replay_clock (workspace_id TEXT PRIMARY KEY, run_id TEXT NOT NULL,
            context_epoch INTEGER NOT NULL, state TEXT NOT NULL, farm_time TEXT NOT NULL)""")
        db.execute("INSERT INTO replay_clock VALUES ('solar-demo', 'legacy-run', 4, 'paused', '2026-12-02T09:00:00+08:00')")
    requests = []

    async def proxy(request):
        requests.append(request)
        return answer(len(requests), "The Farm Manager is answering.")

    def ask(key):
        app = create_app(database, operations_transport=httpx.MockTransport(proxy))
        with TestClient(app) as client:
            thread = {"id": "dm-alice-farm_manager"}
            receipt = send(client, "alice", thread, key, "How is the plant?").json()
            return settle(client, thread, receipt)

    first = ask("before-restart")
    second = ask("after-restart")
    for turn in (first, second):
        assert turn["task"]["state"] == "done", turn["task"]
        assert turn["reply"]["text"] == "The Farm Manager is answering."
        # Turn times are the platform's farm clock, never the removed replay's paused 2 December farm time.
        assert not turn["request"]["farm_time"].startswith("2026-12-02T09:00"), turn["request"]
        assert datetime.fromisoformat(turn["request"]["farm_time"]) == farm
# Live, the Farm Manager's demo question blocked with context_limit on its fourth request: twenty
# read-tool schemas plus a few large history reads passed a 40,000-token budget that
# counted one token per byte, against a model window of about a million tokens.
def energy(start):
    return ("get_energy_report", {"plant_id": "plant-a", "start_time": start, "end_time": "2026-11-29T09:00:00+08:00",
                                  "interval": "1h", "limit": None, "cursor": None})


def assets(kind):
    return ("list_assets", {"type": kind, "limit": None, "cursor": None})


LARGE_READS = [assets(None), energy("2026-11-26T00:00:00+08:00"), assets("drone"), energy("2026-11-25T00:00:00+08:00"),
               assets("cleaning_robot"), energy("2026-11-24T00:00:00+08:00"), assets("crew"),
               energy("2026-11-23T00:00:00+08:00"), energy("2026-11-22T00:00:00+08:00"),
               energy("2026-11-21T00:00:00+08:00"), energy("2026-11-20T00:00:00+08:00"), assets(None)]


def test_chat_reads_past_sixty_thousand_input_bytes(tmp_path, monkeypatch, vsf_backend):
    platform_chat(monkeypatch, vsf_backend)
    sizes, reads = [], iter(LARGE_READS)

    async def proxy(request):
        sizes.append(len(request.content))
        if sizes[-1] > 62_000 or (step := next(reads, None)) is None:
            return answer(len(sizes), "Everything is running; nothing is open.")
        name, arguments = step
        return tool_response(len(sizes), name, json.dumps(arguments))

    with TestClient(app_for(tmp_path, proxy)) as client:
        thread = dm(client, "alice", "farm_manager")
        receipt = send(client, "alice", thread, "big", "What is the plant doing right now?").json()
        turn = settle(client, thread, receipt)
    assert turn["task"]["state"] == "done", (turn["task"].get("code"), turn["task"].get("detail"))
    assert max(sizes) > 62_000, sizes


def test_input_count_bounds_tokens_without_counting_each_byte():
    text = "a" * 100_000
    count, images = input_ceiling({"text": text})
    assert images == 0 and len(text) // 4 < count <= len(text) // 2 + 16
    assert PlatformLimits().input_budget >= 250_000
