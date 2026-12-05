"""Group chat: membership, routing, idempotency, attribution, history and context bounds."""

import json
from threading import Event
from time import monotonic, sleep

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.api import create_app
from backend.platform_config import PlatformLimits
from tests.model_proxy_fakes import response_events, result_from, scope_proxy, tool_response
from tests.sse import replay, serve

MESSAGES = "/api/conversations/solar-operations/messages"


def answer(number, text):
    return response_events(number, [{
        "type": "message", "id": f"msg_chat_{number}", "role": "assistant", "status": "completed",
        "content": [{"type": "output_text", "text": text, "annotations": [], "logprobs": []}],
    }])


def context_epoch(client):
    return client.get("/api/bootstrap").json()["context_epoch"]


def transcript(client, persona="alice"):
    return client.get(MESSAGES, params={"demo_persona_id": persona}).json()["turns"]


def settled(client, task_id):
    until = monotonic() + 8
    while monotonic() < until:
        for turn in transcript(client):
            if turn["accepted"]["task_id"] == task_id and turn["task"]["state"] in ("done", "blocked", "cancelled"):
                return turn
        sleep(0.02)
    raise AssertionError(transcript(client))


def send(client, key, text="How is the farm?", *, persona="alice", **fields):
    return client.post(MESSAGES, params={"demo_persona_id": persona}, json={
        "client_message_id": key, "text": text, "context_epoch": context_epoch(client), **fields,
    })


def stop(client, task_id, persona="bob"):
    return client.post(MESSAGES.removesuffix("/messages") + f"/tasks/{task_id}/stop",
                       params={"demo_persona_id": persona})


def test_group_membership_explicit_routing_and_idempotency(tmp_path):
    with TestClient(create_app(tmp_path / "farm.sqlite3")) as client:
        group, = [item for item in client.get("/api/bootstrap").json()["conversations"] if item["audience"] == "workspace"]
        assert group["label"] == "Solar Operations"
        assert [member["id"] for member in group["members"]] == [
            "alice", "bob", "farm_manager", "platform_engineer", "field_ops_manager",
        ]
        message = send(client, "one", "Ask @Platform Engineer about the farm.")
        assert message.status_code == 202
        first = message.json()
        assert first["recipient_id"] == "farm_manager"
        retry = send(client, "one", "Ask @Platform Engineer about the farm.")
        assert retry.json() == first
        assert send(client, "one", "Changed payload").status_code == 409
        assert send(client, "one", persona="bob").json()["task_id"] != first["task_id"]
        assert send(client, "two", mentions=["platform_engineer"]).json()["recipient_id"] == "platform_engineer"
        joint = send(client, "three", mentions=["field_ops_manager", "platform_engineer"]).json()
        assert (joint["recipient_id"], joint["consultation"]) == ("farm_manager", "available")
        assert send(client, "invalid", mentions=["alice"]).status_code == 422
        assert send(client, "duplicate-mention", mentions=["farm_manager", "farm_manager"]).status_code == 422
        assert send(client, "impersonate", actor_id="field_ops_manager").status_code == 422


def test_message_id_lookup_keeps_conversation_scope(tmp_path):
    with TestClient(create_app(tmp_path / "farm.sqlite3")) as client:
        one = send(client, "one").json()["message_id"]
        two = send(client, "two").json()["message_id"]
        lookup = client.get(MESSAGES, params=[("demo_persona_id", "bob"), ("message_ids", one)])
        assert [turn["request"]["id"] for turn in lookup.json()["turns"]] == [one]
        assert lookup.json()["next_before_message_id"] is None
        assert client.get(MESSAGES, params={"message_ids": one, "before_message_id": two}).status_code == 422
        assert client.get(MESSAGES, params=[("message_ids", one)] * 31).status_code == 422
        assert client.get(MESSAGES.replace("solar-operations", "other"), params={"message_ids": one}).status_code == 404
        assert client.get(MESSAGES, params={"message_ids": one, "demo_persona_id": "field_ops_manager"}).status_code == 403


@pytest.mark.parametrize("fields", [
    {"intent": "investigate", "asset_id": "INV-09"},
    {"case_id": "case-1"},
    {"attachment": "A private note."},
    {"crew_report": {"available": True}},
    {"steering": {"run_id": "run", "replay_version": 1, "case_revision": 1, "steering_revision": 0, "direction": "wait"}},
])
def test_removed_simulator_features_are_refused_but_keep_their_fields(tmp_path, fields):
    with TestClient(create_app(tmp_path / "farm.sqlite3")) as client:
        response = send(client, "retired", **fields)
        assert response.status_code == 422
        assert "removed with the built-in simulator" in json.dumps(response.json())
        assert transcript(client) == []


def test_a_stale_context_epoch_is_refused(tmp_path):
    with TestClient(create_app(tmp_path / "farm.sqlite3")) as client:
        response = client.post(MESSAGES, json={"client_message_id": "stale", "text": "Hi", "context_epoch": context_epoch(client) + 1})
        assert response.status_code == 409


def test_a_reply_running_at_shutdown_is_interrupted_on_restart(tmp_path, monkeypatch):
    scope_proxy(monkeypatch)
    entered = Event()

    async def held(request) -> httpx.Response:
        import asyncio

        entered.set()
        await asyncio.sleep(30)
        raise AssertionError("The held reply should be interrupted by the shutdown.")

    path = tmp_path / "farm.sqlite3"
    with TestClient(create_app(path, operations_transport=httpx.MockTransport(held))) as client:
        receipt = send(client, "held", mentions=["platform_engineer"]).json()
        assert entered.wait(5)
    with TestClient(create_app(path)) as client:
        turn, = transcript(client)
        assert turn["accepted"]["task_id"] == receipt["task_id"]
        assert (turn["task"]["state"], turn["task"]["code"]) == ("blocked", "interrupted")
        assert turn["reply"] is None


def test_accepted_before_provider_finishes_and_runtime_attributes_mcp_and_reply(tmp_path, monkeypatch):
    scope_proxy(monkeypatch)
    entered = Event()
    release = Event()
    requests = []

    async def proxy(request):
        import asyncio

        body = json.loads(request.content)
        requests.append(body)
        if len(requests) == 1:
            entered.set()
            while not release.is_set():
                await asyncio.sleep(0.01)
            return tool_response(1, "search_chat_history", json.dumps({"query": "farm"}))
        assert result_from(body)["status"] == "ok"
        return answer(2, "The farm snapshot is ready. @Field Ops Manager can see the group.")

    app = create_app(tmp_path / "farm.sqlite3", operations_transport=httpx.MockTransport(proxy))
    with serve(app) as port, httpx.Client(base_url=f"http://127.0.0.1:{port}") as client:
        assert not requests
        try:
            started = monotonic()
            response = send(client, "held", mentions=["platform_engineer"])
            assert monotonic() - started < 1
            assert response.status_code == 202
            receipt = response.json()
            assert entered.wait(2)
            assert send(client, "held", mentions=["platform_engineer"]).json() == receipt
        finally:
            release.set()
        result = settled(client, receipt["task_id"])
        assert result["reply"]["actor_id"] == "platform_engineer"
        assert result["reply"]["actor_kind"] == "agent"
        assert result["request"]["actor_id"] == "alice"
        assert result["task"]["caller_id"] == "alice"
        assert "Platform Engineer" in requests[0]["instructions"]
        observed = result["runtime_observed"]
        assert [entry["operation"] for entry in observed["tools"]] == ["search_chat_history"]
        assert observed["tools"][0]["status"] == "ok"
        assert [entry["usage"]["input_tokens"] for entry in observed["requests"]] == [310, 310]
        assert all(entry["image_count"] == 0 for entry in observed["requests"])
        assert transcript(client, "bob") == [result]
        events = [event for event in replay(port, "bob") if event["kind"] == "conversation.activity"]
        assert len(events) >= 5
        assert events[0]["payload"]["message"] == {k: v for k, v in result["request"].items() if v is not None}
        assert events[-1]["payload"]["task"]["state"] == "done"
        assert events[-1]["audience"] == "workspace"
        assert [event["entity_revision"] for event in events] == list(range(1, len(events) + 1))
        completed_tool = next(tool for event in events for tool in event["payload"]["tools"] if tool["status"] == "ok")
        assert completed_tool["evidence_id"] == observed["tools"][0]["evidence_id"]
        assert all(event["payload"]["actor_id"] == "platform_engineer" for event in events[1:])
        assert any((event["payload"].get("message") or {}).get("id") == result["reply"]["id"] for event in events)
        assert replay(port, "alice", events[-1]["id"]) == []
        assert send(client, "held", mentions=["platform_engineer"]).json() == receipt
        sleep(0.2)
        assert len(requests) == 2


def test_field_ops_has_no_grant_to_book_work_from_prose(tmp_path, monkeypatch):
    scope_proxy(monkeypatch)
    requests = []

    async def proxy(request):
        requests.append(json.loads(request.content))
        return tool_response(1, "submit_inspection_job")

    with TestClient(create_app(tmp_path / "farm.sqlite3", operations_transport=httpx.MockTransport(proxy))) as client:
        receipt = send(client, "book", "Order a new cleaning job at INV-09.", mentions=["field_ops_manager"]).json()
        result = settled(client, receipt["task_id"])
        assert result["task"]["code"] == "out_of_scope"
        assert result["reply"] is None
        attempts = result["runtime_observed"]["tools"]
        assert [(entry["operation"], entry["status"]) for entry in attempts] == [("submit_inspection_job", "refused")]
        # Without platform settings a role keeps only its local tools.
        assert {tool["name"] for tool in requests[0]["tools"]} == {"search_chat_history", "consult_peer"}
        assert "Field Ops Manager" in requests[0]["instructions"]
        assert "inspection-media" not in result["task"]["source_ids"]


def decode_prompt(body):
    result = {}
    for item in body["input"]:
        if item.get("role") != "user":
            continue
        content = item["content"]
        if isinstance(content, list):
            content = content[0]["text"]
        key, _, raw = content.partition("\n")
        result[key] = json.loads(raw)
    return result


def test_role_history_is_complete_bounded_and_retains_older_unresolved_correction(tmp_path, monkeypatch):
    scope_proxy(monkeypatch)
    history = []
    lookup_id = None
    other_role_id = None

    async def proxy(request):
        body = json.loads(request.content)
        number = len(history) + 1
        history.append(body)
        if any(item.get("type") == "function_call_output" for item in body["input"]):
            return answer(number, "I checked the earlier exchange.")
        prompt = decode_prompt(body)["Current attributed request and protected context"]
        raw = prompt["request"]["text"]
        if raw.startswith("lookup"):
            selected = {"lookup visible": lookup_id, "lookup other role": other_role_id}[raw]
            return tool_response(number, "search_chat_history", json.dumps({"message_id": selected}))
        return answer(number, f"Reply to {prompt['request']['id']}")

    with TestClient(create_app(tmp_path / "farm.sqlite3", operations_transport=httpx.MockTransport(proxy))) as client:
        def field(key, value, **extra):
            receipt = send(client, key, value, mentions=["field_ops_manager"], **extra).json()
            return settled(client, receipt["task_id"])

        correction = field("correction", "Keep the earlier correction alive.", correction=True)
        lookup_id = correction["reply"]["id"]
        correction_id = correction["request"]["id"]
        manager = settled(client, send(client, "manager", "Manager-only context.").json()["task_id"])
        other_role_id = manager["request"]["id"]
        exchanges = [field(f"roll-{i}", f"Exchange {i}") for i in range(7)]
        visible = field("probe", "lookup visible")
        prompt = decode_prompt(history[-2])
        tail = prompt["Optional completed conversation exchanges"]
        assert [pair[0]["id"] for pair in tail] == [turn["request"]["id"] for turn in exchanges[-6:]]
        assert all([message["kind"] for message in pair] == ["human", "agent"] for pair in tail)
        protected = prompt["Current attributed request and protected context"]
        assert [item["id"] for item in protected["unresolved_corrections"]] == [correction_id]
        by_id, = visible["runtime_observed"]["tools"][0]["evidence"]["matches"]
        assert [message["id"] for message in by_id] == [correction_id, lookup_id]
        hidden = field("other-role", "lookup other role")
        assert hidden["runtime_observed"]["tools"][0]["evidence"]["matches"] == []
        assert send(client, "wrong-author", mentions=["field_ops_manager"], resolves=[correction_id],
                    persona="bob").status_code == 422
        field("resolution", "The correction was resolved.", resolves=[correction_id])
        assert decode_prompt(history[-1])["Current attributed request and protected context"]["unresolved_corrections"] == []


def test_context_limit_keeps_protected_request_without_calling_provider(tmp_path, monkeypatch):
    scope_proxy(monkeypatch)
    calls = []

    async def proxy(request):
        calls.append(request)
        return answer(1, "Correction received.")

    # The protected first correction fits with the consultation schema.
    # The current request plus that unresolved correction must still be refused.
    # Input is counted at two bytes per token.
    limits = PlatformLimits(input_target=4750)
    with TestClient(create_app(
        tmp_path / "farm.sqlite3", operations_transport=httpx.MockTransport(proxy), platform_limits=limits,
    )) as client:
        correction = send(client, "correction-cap", "A" * 3400, mentions=["field_ops_manager"], correction=True).json()
        assert settled(client, correction["task_id"])["task"]["state"] == "done"
        receipt = send(client, "limited", "B" * 3400, mentions=["field_ops_manager"]).json()
        blocked = settled(client, receipt["task_id"])
        assert blocked["task"]["code"] == "context_limit"
        assert blocked["request"]["text"] == "B" * 3400
        assert transcript(client)[0]["request"]["text"] == "A" * 3400
        assert len(calls) == 1
