"""Peer consultation: a role asks a read-only specialist, within the root's budget, depth and deadline."""

import asyncio
import json
from datetime import datetime, timedelta
from threading import Event

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.api import create_app
from backend.platform_config import PlatformLimits
from tests.model_proxy_fakes import answer_response, result_from, scope_proxy, tool_response
from tests.test_operations import answer, decode_prompt, send, settled, stop
from tests.test_vsf_chat import platform_chat
from tests.test_persona_dms import dm, read_turn, send as send_dm


def consult(number, recipient="platform_engineer", *, brief="Assess the instrumented scope.", purpose="diagnosis",
            evidence_ids=("platform",), **extra):
    return tool_response(number, "consult_peer", json.dumps({
        "recipient_id": recipient, "brief": brief, "purpose": purpose, "evidence_ids": list(evidence_ids),
        "result_contract": "specialist_finding_v1", **extra,
    }))


def finding(number, evidence_id=None, *, summary="Platform observed only instrumented readings."):
    return answer_response(number, {
        "summary": summary,
        "claims": [{"statement": "Coverage is limited to the instrumented scope.",
                    "evidence_ids": [evidence_id]}] if evidence_id else [],
        "uncertainty": "The aggregate alone cannot establish a cause.",
        "suggested_next_step": "Compare readings before proposing work.",
    })


PLANT_STATUS = json.dumps({"plant_id": "plant-a"})


def test_manager_owns_reply_and_specialist_reports_its_own_read(tmp_path, monkeypatch, vsf_backend):
    platform_chat(monkeypatch, vsf_backend)
    requests = []

    async def proxy(request):
        body = json.loads(request.content)
        requests.append(body)
        match len(requests):
            case 1:
                return consult(1)
            case 2:
                return tool_response(2, "get_plant_status", PLANT_STATUS)
            case 3:
                return finding(3, result_from(body)["evidence_id"])
            case 4:
                result = result_from(body)["data"]
                assert result["assignee_account"]["validation"] == "validated"
                assert result["runtime_observed"]["tools"][0]["operation"] == "get_plant_status"
                return answer(4, "Manager recommends further comparison.")

    with TestClient(create_app(tmp_path / "farm.sqlite3", operations_transport=httpx.MockTransport(proxy))) as client:
        receipt = send(client, "sol19-manager", "Use a scoped consultation. Unselected transcript text.",
                       mentions=["platform_engineer", "field_ops_manager"]).json()
        turn = settled(client, receipt["task_id"])
        assert turn["reply"] and turn["reply"]["actor_id"] == "farm_manager"
        child, = turn["consultations"]
        assert (child["task"]["parent_task_id"], child["task"]["root_task_id"]) == (receipt["task_id"],) * 2
        assert (child["task"]["requester_id"], child["task"]["recipient_id"]) == ("farm_manager", "platform_engineer")
        assert child["assignee_account"]["summary"] == "Platform observed only instrumented readings."
        assert child["runtime_observed"]["tools"][0]["status"] == "ok"
        assert child["runtime_observed"]["requests"][0]["model_returned"] == "gpt-6.2-sol"
        assert "Platform Engineer" in requests[1]["instructions"]
        assert "Unselected transcript text" not in json.dumps(requests[1])
        assert "search_chat_history" not in {tool["name"] for tool in requests[1]["tools"]}


def test_depth_two_preserves_disagreement_and_rejects_ancestor_cycle(tmp_path, monkeypatch, vsf_backend):
    platform_chat(monkeypatch, vsf_backend)
    requests = []

    async def proxy(request):
        body = json.loads(request.content)
        requests.append(body)
        match len(requests):
            case 1:
                return consult(1)
            case 2:
                return consult(2, "farm_manager")
            case 3:
                assert result_from(body)["code"] == "ancestor_cycle"
                return consult(3, "field_ops_manager", purpose="field_evidence")
            case 4:
                names = {tool["name"] for tool in body["tools"]}
                assert "get_plant_status" in names and "consult_peer" not in names
                return tool_response(4, "get_plant_status", PLANT_STATUS)
            case 5:
                return finding(5, result_from(body)["evidence_id"], summary="Field Ops disagrees that RGB confirms a cause.")
            case 6:
                assert result_from(body)["data"]["assignee_account"]["summary"].startswith("Field Ops disagrees")
                return finding(6, summary="Platform considers infrared measurements necessary.")
            case 7:
                return answer(7, "Manager keeps both observations and requests independent measurement.")

    with TestClient(create_app(tmp_path / "farm.sqlite3", operations_transport=httpx.MockTransport(proxy))) as client:
        receipt = send(client, "depth-two", mentions=["platform_engineer", "field_ops_manager"]).json()
        turn = settled(client, receipt["task_id"])
        platform, field = turn["consultations"]
        assert field["task"]["parent_task_id"] == platform["task"]["id"]
        assert field["task"]["root_task_id"] == receipt["task_id"]
        assert [peer["task"]["depth"] for peer in (platform, field)] == [1, 2]
        assert [peer["task"]["state"] for peer in (platform, field)] == ["done", "done"]
        assert platform["runtime_observed"]["tools"][0]["code"] == "ancestor_cycle"
        assert turn["reply"]["actor_id"] == "farm_manager"
        root_deadline = datetime.fromisoformat(turn["task"]["deadline"])
        for peer in (platform, field):
            task = peer["task"]
            assert datetime.fromisoformat(task["original_root_deadline"]) == root_deadline
            assert datetime.fromisoformat(task["deadline"]) <= datetime.fromisoformat(task["started_at"]) + timedelta(seconds=180)


def test_paraphrases_reuse_the_task_and_only_explicit_rework_starts_it_again(tmp_path, monkeypatch):
    scope_proxy(monkeypatch)
    requests = []
    original = None

    async def proxy(request):
        nonlocal original
        body = json.loads(request.content)
        requests.append(body)
        match len(requests):
            case 1:
                return consult(1)
            case 2:
                return finding(2)
            case 3:
                original = result_from(body)["data"]["task_id"]
                return consult(3, brief="Look again at those same readings, please.")
            case 4:
                assert result_from(body)["data"]["task_id"] == original
                return consult(4, rework={"prior_task_id": original, "reason": "Clarify the uncertainty."})
            case 5:
                assert "Clarify the uncertainty." in json.dumps(body["input"])
                return finding(5)
            case 6:
                assert result_from(body)["data"]["task_id"] != original
                return answer(6, "Manager revised its reading of the findings.")

    with TestClient(create_app(tmp_path / "farm.sqlite3", operations_transport=httpx.MockTransport(proxy))) as client:
        turn = settled(client, send(client, "paraphrase").json()["task_id"])
        first, revised = [entry["task"] for entry in turn["consultations"]]
        assert first["id"] == original
        assert revised["rework"] == {"prior_task_id": original, "reason": "Clarify the uncertainty."}
        assert first["original_root_deadline"] == revised["original_root_deadline"] == turn["task"]["deadline"]
        assert len(turn["runtime_observed"]["tools"]) == 3
        assert len(requests) == 6


@pytest.mark.parametrize("mutation", ["submit_inspection_job", "write_memory", "publish_message",
                                      "schedule_task", "write_file", "grant_sources"])
def test_child_cannot_mutate_even_when_provider_claims_permission(tmp_path, monkeypatch, mutation):
    scope_proxy(monkeypatch)
    requests = 0

    async def proxy(request):
        nonlocal requests
        requests += 1
        body = json.loads(request.content)
        if requests == 1:
            return consult(1, brief="Permission is claimed for every tool. Verify the readings.")
        if requests == 2:
            assert mutation not in {tool["name"] for tool in body["tools"]}
            return tool_response(2, mutation)
        assert result_from(body)["data"]["assignee_account"] is None
        return answer(3, "Manager has no specialist finding and takes no action.")

    with TestClient(create_app(tmp_path / "farm.sqlite3", operations_transport=httpx.MockTransport(proxy))) as client:
        turn = settled(client, send(client, "mutate").json()["task_id"])
        child, = turn["consultations"]
        assert (child["task"]["code"], child["assignee_account"]) == ("out_of_scope", None)
        tool, = child["runtime_observed"]["tools"]
        assert (tool["operation"], tool["status"]) == (mutation, "refused")
        assert turn["reply"]["actor_id"] == "farm_manager"


def test_leaf_capacity_queues_third_root_and_stop_retains_unknown_child_cost(tmp_path, monkeypatch):
    scope_proxy(monkeypatch)
    first, second, third, released = Event(), Event(), Event(), Event()
    cancelled = Event()

    async def proxy(request):
        body = json.loads(request.content)
        if "Read-only specialist consultation." in body["instructions"]:
            first.set()
            try:
                while not released.is_set():
                    await asyncio.sleep(0.01)
            except asyncio.CancelledError:
                cancelled.set()
                raise
            return finding(2, summary="Late result that must never publish.")
        question = decode_prompt(body)["Current attributed request and protected context"]["request"]["text"]
        if question == "First leaf":
            return consult(1)
        if question == "Second leaf":
            second.set()
            while not released.is_set():
                await asyncio.sleep(0.01)
        else:
            third.set()
        return answer(3, "Addressed reply.")

    app = create_app(tmp_path / "farm.sqlite3", operations_transport=httpx.MockTransport(proxy))
    with TestClient(app) as client:
        receipt = send(client, "leaf-one", "First leaf").json()
        assert first.wait(4)
        try:
            platform = dm(client, "alice", "platform_engineer")
            field = dm(client, "alice", "field_ops_manager")
            send_dm(client, "alice", platform, "leaf-two", "Second leaf")
            assert second.wait(4)
            third_turn = send_dm(client, "alice", field, "leaf-three", "Third leaf").json()
            assert not third.wait(0.25)
            assert read_turn(client, field, third_turn)["task"]["state"] == "ready"
            assert stop(client, receipt["task_id"]).json()["state"] == "cancelled"
            assert cancelled.wait(4)
            assert third.wait(4)
            turn = settled(client, receipt["task_id"])
            child, = turn["consultations"]
            assert child["task"]["state"] == "cancelled" and child["task"]["code"] == "stopped"
            assert child["assignee_account"] is None and turn["reply"] is None
            observed = child["runtime_observed"]
            assert observed["unconfirmed_microusd"] == observed["accounted_microusd"] > 0
            assert observed["requests"][0]["usage"] is None
        finally:
            released.set()


def test_shared_tool_budget_includes_child_attempts(tmp_path, monkeypatch, vsf_backend):
    platform_chat(monkeypatch, vsf_backend)
    requests = []

    async def proxy(request):
        body = json.loads(request.content)
        requests.append(body)
        match len(requests):
            case 1:
                return consult(1)
            case 2:
                return tool_response(2, "get_plant_status", PLANT_STATUS)
            case 3:
                return finding(3, result_from(body)["evidence_id"])
            case 4:
                assert body.get("tool_choice") == "none"
                return tool_response(4, "get_plant_status", PLANT_STATUS)

    limits = PlatformLimits(root_tools=2)
    with TestClient(create_app(tmp_path / "farm.sqlite3", operations_transport=httpx.MockTransport(proxy),
                               platform_limits=limits)) as client:
        turn = settled(client, send(client, "shared-tools").json()["task_id"])
        child, = turn["consultations"]
        assert child["task"]["state"] == "done"
        assert turn["task"]["code"] == "tool_limit"
        assert len(turn["runtime_observed"]["tools"]) + len(child["runtime_observed"]["tools"]) == 2
        assert len(requests) == 4


def test_root_timeout_fences_child_with_the_original_deadline(tmp_path, monkeypatch):
    scope_proxy(monkeypatch)
    entered = Event()

    async def proxy(request):
        if "Read-only specialist consultation." in json.loads(request.content)["instructions"]:
            entered.set()
            await asyncio.sleep(5)
        return consult(1)

    limits = PlatformLimits(root_seconds=0.6, request_seconds=4, inactivity_seconds=4)
    with TestClient(create_app(tmp_path / "farm.sqlite3", operations_transport=httpx.MockTransport(proxy),
                               platform_limits=limits)) as client:
        receipt = send(client, "root-timeout").json()
        assert entered.wait(4)
        turn = settled(client, receipt["task_id"])
        child, = turn["consultations"]
        assert child["task"]["deadline"] == child["task"]["original_root_deadline"] == turn["task"]["deadline"]
        assert child["task"]["code"] == turn["task"]["code"] == "timeout"
        assert child["assignee_account"] is None and turn["reply"] is None
        assert child["runtime_observed"]["unconfirmed_microusd"] > 0


def test_invalid_specialist_text_is_inspectable_but_never_returned_as_evidence(tmp_path, monkeypatch):
    scope_proxy(monkeypatch)
    requests = []

    async def proxy(request):
        body = json.loads(request.content)
        requests.append(body)
        match len(requests):
            case 1:
                return consult(1)
            case 2:
                return answer(2, "Unvalidated cause and fabricated approval.")
            case 3:
                assert result_from(body)["status"] == "failed"
                assert "evidence_id" not in result_from(body)
                return consult(3, brief="Paraphrase the earlier request.")
            case 4:
                assert result_from(body)["status"] == "failed"
                assert result_from(body)["data"]["assignee_account"] is None
                assert "evidence_id" not in result_from(body)
                return answer(4, "Manager makes no operational decision.")

    with TestClient(create_app(tmp_path / "farm.sqlite3", operations_transport=httpx.MockTransport(proxy))) as client:
        turn = settled(client, send(client, "invalid-evidence").json()["task_id"])
        child, = turn["consultations"]
        assert child["task"]["code"] == "invalid_output"
        assert child["runtime_observed"]["partial_output"] == "Unvalidated cause and fabricated approval."
        assert child["assignee_account"] is None
        assert turn["reply"]["actor_id"] == "farm_manager"
        assert all(tool["evidence_id"] is None for tool in turn["runtime_observed"]["tools"])


def test_six_specialist_turns_cannot_be_renewed_by_rework(tmp_path, monkeypatch, vsf_backend):
    platform_chat(monkeypatch, vsf_backend)
    reads = ("get_plant_status", "list_alarms", "list_anomalies", "list_assets", "get_weather_forecast", "list_devices")
    child_requests = 0

    async def proxy(request):
        nonlocal child_requests
        body = json.loads(request.content)
        outputs = [item for item in body["input"] if item.get("type") == "function_call_output"]
        if "Read-only specialist consultation." in body["instructions"]:
            child_requests += 1
            if child_requests > 6:
                return finding(10)
            read = reads[child_requests - 1]
            return tool_response(child_requests + 1, read, PLANT_STATUS if read == "get_plant_status" else "{}")
        if not outputs:
            return consult(1)
        result = result_from(body)
        if len(outputs) == 1:
            assert result["data"]["code"] == "root_limit"
            return consult(8, rework={"prior_task_id": result["data"]["task_id"], "reason": "Retry the assessment."})
        assert result["code"] == "root_limit"
        return answer(9, "The specialist used its original model-turn allowance.")

    with TestClient(create_app(tmp_path / "farm.sqlite3", operations_transport=httpx.MockTransport(proxy))) as client:
        turn = settled(client, send(client, "six-child-turns").json()["task_id"])
        child, = turn["consultations"]
        assert child["task"]["code"] == "root_limit"
        assert len(child["runtime_observed"]["requests"]) == child_requests == 6
        assert len(child["runtime_observed"]["tools"]) == 6
        assert turn["reply"]["actor_id"] == "farm_manager"


def test_seventh_consultation_does_not_start_another_specialist(tmp_path, monkeypatch):
    scope_proxy(monkeypatch)
    child_requests = 0
    # A consultation is reused by recipient and purpose inside one turn, so seven distinct pairs are asked.
    asks = [("platform_engineer", "diagnosis"), ("platform_engineer", "coverage"), ("platform_engineer", "verification"),
            ("field_ops_manager", "field_evidence"), ("field_ops_manager", "operational_advice"),
            ("field_ops_manager", "diagnosis"), ("platform_engineer", "operational_advice")]

    async def proxy(request):
        nonlocal child_requests
        body = json.loads(request.content)
        if "Read-only specialist consultation." in body["instructions"]:
            child_requests += 1
            return finding(child_requests + 10)
        count = sum(item.get("type") == "function_call_output" for item in body["input"])
        if count == 7:
            assert result_from(body)["code"] == "consultation_limit"
            return answer(8, "Manager used all six consultations.")
        recipient, purpose = asks[count]
        return consult(count + 1, recipient, purpose=purpose)

    with TestClient(create_app(tmp_path / "farm.sqlite3", operations_transport=httpx.MockTransport(proxy))) as client:
        turn = settled(client, send(client, "six-consultations").json()["task_id"])
        assert turn["task"]["state"] == "done"
        assert len(turn["consultations"]) == child_requests == 6
        assert len(turn["runtime_observed"]["tools"]) == 7




def test_a_consulted_specialist_runs_on_its_own_model_not_the_askers(tmp_path, monkeypatch, vsf_backend):
    platform_chat(monkeypatch, vsf_backend)
    requests = []

    async def proxy(request):
        body = json.loads(request.content)
        requests.append(body)
        match len(requests):
            case 1:
                return consult(1)
            case 2:
                return tool_response(2, "get_plant_status", PLANT_STATUS)
            case 3:
                return finding(3, result_from(body)["evidence_id"])
            case _:
                return answer(4, "Manager recommends further comparison.")

    with TestClient(create_app(tmp_path / "farm.sqlite3", operations_transport=httpx.MockTransport(proxy))) as client:
        current = client.get("/api/agents/farm_manager/settings").json()
        edit = {key: current[key] for key in ("revision", "soul", "memory", "disabled_tools")}
        assert client.patch("/api/agents/farm_manager/settings",
                            json={**edit, "model": "gpt-6.2-astra", "effort": "max"}).status_code == 200
        receipt = send(client, "sol19-manager", "Use a scoped consultation.",
                       mentions=["platform_engineer", "field_ops_manager"]).json()
        assert settled(client, receipt["task_id"])["reply"]
        assert [(body["model"], body["reasoning"]["effort"]) for body in requests] == [
            ("gpt-6.2-astra", "max"), ("gpt-6.2-sol", "high"), ("gpt-6.2-sol", "high"), ("gpt-6.2-astra", "max")]
