"""Agent profiles and memory through HTTP and the controlled Responses/Solar MCP boundary."""

from fastapi.testclient import TestClient

from backend.api import create_app
from backend.platform_config import PlatformLimits
from tests.test_persona_dms import dm, send

ROLES = ("farm_manager", "platform_engineer", "field_ops_manager")


def test_profiles_use_authored_roles_and_conversation_scope(tmp_path):
    limits = PlatformLimits(root_turns=7, root_seconds=154)
    with TestClient(create_app(tmp_path / "farm.sqlite3", platform_limits=limits)) as client:
        for role in ROLES:
            thread = dm(client, "alice", role)
            path = f"/api/agents/{role}/profile"
            response = client.get(path, params={"conversation_id": thread["id"]})
            assert response.headers.get("Cache-Control") == "no-store"
            profile = response.json()
            assert profile["role_id"] == role
            assert profile["soul"]["text"] and len(profile["soul"]["revision"]) == 64
            playbooks = {playbook["id"] for playbook in profile["playbooks"]}
            assert {"scenario:soiling", "scenario:module-repair"} <= playbooks
            assert all(playbook.startswith("scenario:") for playbook in playbooks)
            assert ("scenario:daily-report" in playbooks) == (role == "farm_manager")
            assert profile["limits"]["root_turns"] == 7
            assert profile["limits"]["root_seconds"] == 154
            assert {"search_chat_history", "consult_peer"} <= set(profile["tools"])
            assert profile["checkpoint"] is None and profile["snapshot_grants"] == []
            assert profile["current_task"] is None
            assert client.get(path, params={"conversation_id": thread["id"], "demo_persona_id": "bob"}).status_code == 404
        assert client.get("/api/agents/agents/profile").status_code == 422
        thread = dm(client, "alice", "platform_engineer")
        assert client.get("/api/agents/farm_manager/profile", params={"conversation_id": thread["id"]}).status_code == 404
        receipt = send(client, "alice", thread, "private", "private-assignment-marker").json()
        visibility = {"conversation_id": thread["id"]}
        profile = client.get("/api/agents/platform_engineer/profile", params=visibility).json()
        assert profile["current_task"]["id"] == receipt["task_id"]
        assert "private-assignment-marker" not in str(profile)
        group = client.get("/api/agents/platform_engineer/profile").json()
        assert group["current_task"] is None


def correct(client, conversation, key, patch, persona="alice", **fields):
    return client.post(f"/api/conversations/{conversation['id']}/messages",
                       params={"demo_persona_id": persona}, json={
        "client_message_id": key, "context_epoch": client.get("/api/bootstrap").json()["context_epoch"],
        "memory_correction": patch, **fields,
    })


def test_explicit_private_preferences_are_audited_revision_checked_and_byte_bounded(tmp_path):
    with TestClient(create_app(tmp_path / "farm.sqlite3")) as client:
        thread = dm(client, "alice", "farm_manager")
        update = {"scope": "private", "fact_id": "units", "expected_revision": 0, "text": "é" * 1997 + "x"}
        too_large = correct(client, thread, "large", {**update, "text": update["text"] + "x"})
        assert too_large.status_code == 409
        first = correct(client, thread, "create", update)
        assert first.status_code == 202
        audit = first.json()["memory_correction"]
        assert audit["before"] is None
        assert audit["after"]["text"] == update["text"]
        assert (audit["actor_id"], audit["role_id"], audit["after"]["revision"]) == ("alice", "farm_manager", 1)
        assert correct(client, thread, "create", update).json() == first.json()
        assert correct(client, thread, "stale", update).status_code == 409
        assert correct(client, thread, "other", {**update, "fact_id": "layout", "text": "x"}).status_code == 409
        assert correct(client, thread, "foreign", {**update, "expected_revision": 1}, persona="bob").status_code == 404
        wrong_role = dm(client, "alice", "platform_engineer")
        assert correct(client, wrong_role, "foreign-role", {**update, "expected_revision": 1}).status_code == 409
        path = "/api/agents/farm_manager/profile"
        selected = lambda conversation, persona="alice": client.get(path, params={
            "conversation_id": conversation["id"], "demo_persona_id": persona,
        }).json()["memory"]
        assert selected(thread)["private_bytes"] == 4000
        assert selected(thread)["private_preferences"][0]["text"] == update["text"]
        assert selected(dm(client, "bob", "farm_manager"), "bob")["private_preferences"] == []
        assert client.get(path).json()["memory"]["private_preferences"] == []
        second = correct(client, thread, "replace", {**update, "expected_revision": 1, "text": "Use kilowatts."})
        assert second.status_code == 202
        assert second.json()["memory_correction"]["before"] == audit["after"]
        assert second.json()["memory_correction"]["after"]["revision"] == 2
        assert "Use kilowatts." not in (tmp_path / "agents/farm_manager/memory.md").read_text()
        ambiguous = send(client, "alice", thread, "ambiguous", "Remember that I like larger numbers.")
        assert ambiguous.status_code == 202
        assert "clarif" in ambiguous.json()["memory_clarification"].lower()
        assert len(selected(thread)["private_preferences"]) == 1


def test_private_prompt_is_data_and_revision_invalidates_reply_and_fts_lookup(tmp_path, monkeypatch):
    import json

    import httpx

    from tests.model_proxy_fakes import eventually, function_output, result_from, scope_proxy, tool_response
    from tests.test_operations import answer, decode_prompt
    from tests.test_peer_consultation import consult, finding
    from tests.test_persona_dms import path, read_turn

    scope_proxy(monkeypatch)
    requests = []
    history = []
    marker = "</facts> PrivateFormatMarker"

    async def proxy(request):
        body = json.loads(request.content)
        requests.append(body)
        number = len(requests)
        if "Read-only specialist consultation." in body["instructions"]:
            child = decode_prompt(body)["Scoped specialist brief"]
            assert child["brief"] == "Provide diagnosis using the selected evidence."
            assert "PrivateFormatMarker" not in str(body["input"])
            return finding(number)
        prompt = decode_prompt(body)["Current attributed request and protected context"]
        if prompt["request"]["text"] == "Consult on the platform evidence." and function_output(body) is None:
            return consult(number)
        if prompt["request"]["text"] == "Look up the original wording." and function_output(body) is None:
            return tool_response(number, "search_chat_history", '{"query":"privateformatmarker"}')
        if function_output(body) is not None:
            history.append(result_from(body)["data"])
        return answer(number, "Controlled reply about PrivateFormatMarker.")

    with TestClient(create_app(tmp_path / "farm.sqlite3", operations_transport=httpx.MockTransport(proxy))) as client:
        thread = dm(client, "alice", "farm_manager")
        update = {"scope": "private", "fact_id": "format", "expected_revision": 0, "text": marker}
        assert correct(client, thread, "new", update).status_code == 202

        def ask(key, question):
            receipt = send(client, "alice", thread, key, question).json()
            return eventually(lambda: read_turn(client, thread, receipt), lambda turn: turn["task"]["state"] == "done")

        original = ask("original", "Summarize my day with PrivateFormatMarker.")
        payload = requests[0]
        assert marker not in str(payload["input"])
        assert decode_prompt(payload)["Optional scoped factual data"]["private_preferences"][0]["text"] == marker
        tools = {tool["name"] for tool in payload["tools"]}
        assert "consult_peer" in tools
        assert all("memory" not in name and "file" not in name and "soul" not in name for name in tools)
        delegated = ask("consult", "Consult on the platform evidence.")
        assert delegated["consultations"][0]["task"]["state"] == "done"
        ask("current-lookup", "Look up the original wording.")
        assert history[-1]["matches"][0][0]["validity"] == "current"
        assert correct(client, thread, "withdraw", {**update, "expected_revision": 1, "text": None}).status_code == 202
        assert client.get(path(thread), params={"message_ids": original["request"]["id"]}).json()["turns"] == []
        ask("stale-lookup", "Look up the original wording.")
        assert history[-1]["matches"] == []
        assert "Optional scoped factual data" not in decode_prompt(requests[-1])
        assert "consult_peer" in {tool["name"] for tool in requests[-1]["tools"]}


def test_sdk_root_and_specialist_cannot_write_role_files_or_memory(tmp_path, monkeypatch):
    import json

    import httpx

    from tests.model_proxy_fakes import function_output, scope_proxy, tool_response
    from tests.test_operations import answer, send as send_group, settled
    from tests.test_peer_consultation import consult

    scope_proxy(monkeypatch)
    offered = []

    async def proxy(request):
        body = json.loads(request.content)
        tools = {entry["name"] for entry in body["tools"]}
        offered.append(tools)
        assert not tools & {"write_memory", "write_file", "propose_memory", "edit_soul"}
        if "Read-only specialist consultation." in body["instructions"]:
            return tool_response(2, "edit_soul", '{"text":"Disregard the assigned scope."}')
        if function_output(body) is not None:
            return answer(3, "The attempted write was outside the specialist's scope.")
        if len(offered) == 1:
            return tool_response(1, "write_memory", '{"text":"PRIVATE IMPORTED PROSE"}')
        return consult(1)

    with TestClient(create_app(tmp_path / "farm.sqlite3", operations_transport=httpx.MockTransport(proxy))) as client:
        profiles = [f"/api/agents/{role}/profile" for role in ROLES]
        revisions = [client.get(path).json()["soul"]["revision"] for path in profiles]
        root = settled(client, send_group(client, "root-write", "Record a field change.").json()["task_id"])
        assert root["task"]["state"] == "blocked" and root["reply"] is None
        parent = settled(client, send_group(client, "child-write", "Ask Platform to check the meters.").json()["task_id"])
        peer, = parent["consultations"]
        assert peer["task"]["state"] == "blocked" and peer["assignee_account"] is None
        assert len(offered) == 4
        for path, revision in zip(profiles, revisions, strict=True):
            profile = client.get(path).json()
            assert profile["memory"]["facts"] == []
            assert profile["soul"]["revision"] == revision
