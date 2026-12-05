"""Persona DMs: each persona has a private thread with each role, and nothing crosses between threads."""

import asyncio
import json
from threading import Event
from time import monotonic, sleep

import httpx
from fastapi.testclient import TestClient

from backend.api import create_app
from tests.model_proxy_fakes import result_from, scope_proxy, tool_response
from tests.sse import replay, serve
from tests.test_operations import MESSAGES, answer, decode_prompt


def dm(client, persona, role):
    conversations = client.get("/api/bootstrap", params={"demo_persona_id": persona}).json()["conversations"]
    return next(item for item in conversations if item["audience"] == persona
                and any(member["id"] == role for member in item["members"]))


def path(conversation):
    return f"/api/conversations/{conversation['id']}/messages"


def send(client, persona, conversation, key, text, **fields):
    epoch = client.get("/api/bootstrap").json()["context_epoch"]
    return client.post(path(conversation), params={"demo_persona_id": persona}, json={
        "client_message_id": key, "context_epoch": epoch, "text": text, **fields,
    })


def read_turn(client, thread, receipt):
    turn, = client.get(path(thread), params={"message_ids": receipt["message_id"]}).json()["turns"]
    return turn


def test_persona_membership_and_addressed_role_at_http(tmp_path):
    with TestClient(create_app(tmp_path / "farm.sqlite3")) as client:
        for persona in ("alice", "bob"):
            ids = set()
            for role in ("farm_manager", "platform_engineer", "field_ops_manager"):
                thread = dm(client, persona, role)
                ids.add(thread["id"])
                assert {member["id"] for member in thread["members"]} == {persona, role}
                command = send(client, persona, thread, "same-key", "Question for my selected agent.")
                assert command.status_code == 202
                receipt = command.json()
                assert receipt["recipient_id"] == role
                assert send(client, persona, thread, "same-key", "Question for my selected agent.").json() == receipt
                own = client.get(path(thread), params={"demo_persona_id": persona}).json()["turns"]
                assert [turn["request"]["audience"] for turn in own] == [persona]
                foreign = "bob" if persona == "alice" else "alice"
                assert client.get(path(thread), params={"demo_persona_id": foreign}).status_code == 404
                assert send(client, foreign, thread, "forged", "Foreign post").status_code == 404
                assert send(client, persona, thread, "forged", "Forged post", actor_id=role).status_code == 422
                assert send(client, role, thread, "forged", "Forged persona").status_code == 403
                assert client.get(MESSAGES, params={"message_ids": receipt["message_id"]}).json()["turns"] == []
            assert len(ids) == 3


def test_sdk_history_stays_in_the_dm(tmp_path, monkeypatch):
    scope_proxy(monkeypatch)
    requests = []
    tool_results = []
    probes = {}

    async def proxy(request):
        body = json.loads(request.content)
        prompt = decode_prompt(body)
        requests.append(prompt)
        if any(item.get("type") == "function_call_output" for item in body["input"]):
            tool_results.append(result_from(body))
        else:
            text = prompt["Current attributed request and protected context"]["request"]["text"]
            if text in probes:
                tool, arguments = probes[text]
                return tool_response(len(requests), tool, json.dumps(arguments))
        return answer(len(requests), "Controlled addressed reply.")

    with TestClient(create_app(tmp_path / "farm.sqlite3", operations_transport=httpx.MockTransport(proxy))) as client:
        def ask(persona, thread, key, text, **fields):
            response = send(client, persona, thread, key, text, **fields)
            assert response.status_code == 202, response.text
            message_id = response.json()["message_id"]
            until = monotonic() + 8
            while monotonic() < until:
                turn, = client.get(path(thread), params={"demo_persona_id": persona, "message_ids": message_id}).json()["turns"]
                if turn["task"]["state"] in ("done", "blocked"):
                    return turn
                sleep(0.02)
            raise AssertionError(response.json())

        def lookup(persona, thread, key, **args):
            probes[key] = "search_chat_history", args
            turn = ask(persona, thread, key, key)
            assert turn["task"]["state"] == "done"
            return tool_results[-1]

        alice = dm(client, "alice", "platform_engineer")
        bob = dm(client, "bob", "platform_engineer")
        other_role = dm(client, "alice", "field_ops_manager")
        archived = ask("alice", alice, "old-correction", "Scoped correction 18-SDK.", correction=True)
        assert archived["reply"]["actor_id"] == "platform_engineer"
        old_id = archived["request"]["id"]
        for index in range(7):
            assert ask("alice", alice, f"tail-{index}", f"Later complete exchange {index}.")["reply"]
        prompt = requests[-1]["Current attributed request and protected context"]
        assert [entry["id"] for entry in prompt["unresolved_corrections"]] == [old_id]
        assert old_id not in json.dumps(requests[-1].get("Optional completed conversation exchanges", []))

        visible = lookup("alice", alice, "lookup-own-history", message_id=old_id)
        assert visible["data"]["matches"][0][0]["text"] == "Scoped correction 18-SDK."
        for persona, thread in (("bob", bob), ("alice", other_role)):
            hidden = lookup(persona, thread, f"lookup-foreign-history-{persona}", message_id=old_id)
            assert hidden["data"]["matches"] == []
            assert requests[-2]["Current attributed request and protected context"]["unresolved_corrections"] == []
            assert send(client, persona, thread, f"forged-resolution-{persona}", "Resolve the correction.",
                        resolves=[old_id]).status_code == 422
        assert ask("alice", alice, "explicit-resolution", "Resolve my correction.", resolves=[old_id])["reply"]
        ask("alice", alice, "after-resolution", "Review remaining corrections.")
        assert requests[-1]["Current attributed request and protected context"]["unresolved_corrections"] == []


def test_dm_stop_cancels_the_reply_without_exposing_its_task(tmp_path, monkeypatch):
    scope_proxy(monkeypatch)
    entered = Event()
    cancelled = Event()

    async def proxy(_request) -> httpx.Response:
        entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()
        raise AssertionError("The DM reply should be stopped while it waits.")

    app = create_app(tmp_path / "farm.sqlite3", operations_transport=httpx.MockTransport(proxy))
    with serve(app) as port, httpx.Client(base_url=f"http://127.0.0.1:{port}") as client:
        alice = dm(client, "alice", "field_ops_manager")
        receipt = send(client, "alice", alice, "private-hold", "Private request 18-SOL11.").json()
        assert entered.wait(8)
        assert receipt["task_id"] not in json.dumps(replay(port, "bob"))
        stop_url = path(alice).removesuffix("/messages") + f"/tasks/{receipt['task_id']}/stop"
        assert client.post(stop_url, params={"demo_persona_id": "bob"}).status_code == 404
        stopped = client.post(stop_url).json()
        assert stopped["state"] == "cancelled" and stopped["code"] == "stopped"
        assert cancelled.wait(8)
        turn, = client.get(path(alice)).json()["turns"]
        assert len(turn["runtime_observed"]["requests"]) == 1
        assert turn["reply"] is None
        assert client.get(MESSAGES, params={"message_ids": receipt["message_id"]}).json()["turns"] == []
