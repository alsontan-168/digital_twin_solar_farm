"""The workspace event stream serves only conversation activity each persona may see, and resumes by ID."""

import json

import httpx

from backend.api import create_app
from tests.model_proxy_fakes import scope_proxy
from tests.sse import replay, serve
from tests.test_operations import answer, send, settled


def test_reconnect_replays_only_new_permitted_events_after_restart(tmp_path, monkeypatch):
    scope_proxy(monkeypatch)
    path = tmp_path / "farm.sqlite3"
    marker = "test-source-credential-should-never-leave-backend"
    monkeypatch.setenv("SOLAR_SOURCE_TOKEN", marker)

    async def proxy(request):
        return answer(1, "All quiet.")

    with serve(create_app(path, operations_transport=httpx.MockTransport(proxy))) as port, \
            httpx.Client(base_url=f"http://127.0.0.1:{port}") as client:
        assert replay(port) == []
        group = settled(client, send(client, "group", "Status?").json()["task_id"])
        private = client.post("/api/conversations/dm-alice-farm_manager/messages", params={"demo_persona_id": "alice"},
                              json={"client_message_id": "dm", "text": "Private status?", "context_epoch": group["accepted"]["context_epoch"]})
        assert private.status_code == 202
        first = replay(port)
        assert {event["kind"] for event in first} == {"conversation.activity"}
        assert marker not in json.dumps(first)
        conversations = {event["payload"]["conversation_id"] for event in first}
        assert conversations == {"solar-operations", "dm-alice-farm_manager"}
        bob = replay(port, "bob")
        assert bob and {event["payload"]["conversation_id"] for event in bob} == {"solar-operations"}

    with serve(create_app(path)) as port:
        # Restarting interrupts nothing that finished, so no event is added for these turns.
        recovered = replay(port)
        assert [event["id"] for event in recovered][:len(first)] == [event["id"] for event in first]
        assert replay(port, last_id=first[-1]["id"]) == recovered[len(first):]
        assert replay(port, last_id=recovered[-1]["id"]) == []
