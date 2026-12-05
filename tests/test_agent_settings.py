"""Operator settings through HTTP, persisted workspace and Responses boundaries."""

from fastapi.testclient import TestClient

from backend.api import create_app


def test_agent_documents_and_tools_persist_per_role_with_revision_conflicts(tmp_path):
    database = tmp_path / "farm.sqlite3"
    route = "/api/agents/farm_manager/settings"
    with TestClient(create_app(database, )) as client:
        response = client.get(route)
        assert response.status_code == 200
        settings = response.json()
        assert "coordinate" in settings["soul"].lower()
        assert settings["revision"] == 0
        patch = {"revision": 0, "soul": "You are Sunny, the farm coordinator.",
                 "memory": "The east gate is the crew meeting point.", "disabled_tools": ["search_chat_history"]}
        saved = client.patch(route, json=patch)
        assert saved.status_code == 200
        assert saved.json()["revision"] == 1
        assert client.patch(route, json=patch).status_code == 409
        assert client.patch(route, params={"demo_persona_id": "bob"}, json={**patch, "revision": 1}).status_code == 403
        assert client.patch(route, json={**patch, "revision": 1, "disabled_tools": ["run_shell"]}).status_code == 422
        assert client.get("/api/agents/platform_engineer/settings").json()["memory"] == ""
    with TestClient(create_app(database, )) as client:
        saved = client.get(route).json()
        assert saved["soul"] == patch["soul"] and saved["memory"] == patch["memory"]
        assert saved["disabled_tools"] == ["search_chat_history"]
        profile = client.get("/api/agents/farm_manager/profile").json()
        assert profile["soul"]["text"] == patch["soul"]
        assert "search_chat_history" not in profile["tools"]


def test_saved_settings_reach_real_sdk_prompt_and_subtract_tools_only_for_that_agent(tmp_path, monkeypatch):
    import json

    import httpx

    from tests.model_proxy_fakes import eventually, scope_proxy
    from tests.test_operations import answer
    from tests.test_persona_dms import dm, read_turn, send

    scope_proxy(monkeypatch)
    requests = []

    async def proxy(request):
        body = json.loads(request.content)
        requests.append(body)
        return answer(len(requests), "Settings received.")

    with TestClient(create_app(tmp_path / "farm.sqlite3", operations_transport=httpx.MockTransport(proxy))) as client:
        response = client.patch("/api/agents/farm_manager/settings", json={
            "revision": 0, "soul": "You are Sunny. Answer concisely.",
            "memory": "The east gate is the crew meeting point.", "disabled_tools": ["search_chat_history", "consult_peer"],
        })
        assert response.status_code == 200
        for role in ("farm_manager", "platform_engineer"):
            thread = dm(client, "alice", role)
            receipt = send(client, "alice", thread, f"settings-{role}", "Describe your role.").json()
            eventually(lambda thread=thread, receipt=receipt: read_turn(client, thread, receipt), lambda turn: turn["task"]["state"] == "done")
        assert "You are Sunny." in requests[0]["instructions"]
        assert "east gate" in requests[0]["instructions"]
        assert "read-only conversation response" in requests[0]["instructions"]
        assert not {"search_chat_history", "consult_peer"} & {tool["name"] for tool in requests[0]["tools"]}
        assert "Sunny" not in requests[1]["instructions"]
        assert {"search_chat_history", "consult_peer"} <= {tool["name"] for tool in requests[1]["tools"]}


def test_each_agent_picks_its_own_model_and_thinking_level(tmp_path):
    database = tmp_path / "farm.sqlite3"
    route = "/api/agents/farm_manager/settings"
    with TestClient(create_app(database, )) as client:
        settings = client.get(route).json()
        assert (settings["model"], settings["effort"]) == ("gpt-6.2-sol", "high")
        assert [option["id"] for option in settings["models"]] == ["gpt-6.1-terra", "gpt-6-luna", "gpt-6.2-sol", "gpt-6.2-astra"]
        assert [option["label"] for option in settings["models"]] == ["Terra", "Luna", "Sol", "Astra"]
        assert settings["efforts"] == ["low", "medium", "high", "xhigh", "max"]
        edit = {key: settings[key] for key in ("revision", "soul", "memory", "disabled_tools")}
        saved = client.patch(route, json={**edit, "model": "gpt-6-luna", "effort": "xhigh"})
        assert saved.status_code == 200
        assert (saved.json()["model"], saved.json()["effort"]) == ("gpt-6-luna", "xhigh")
        # an edit that leaves them out keeps them
        kept = client.patch(route, json={**edit, "revision": 1, "memory": "Gate B."}).json()
        assert (kept["model"], kept["effort"]) == ("gpt-6-luna", "xhigh")
        assert client.patch(route, json={**edit, "revision": 2, "model": "gpt-4o"}).status_code == 422
        assert client.patch(route, json={**edit, "revision": 2, "effort": "none"}).status_code == 422
        assert client.get("/api/agents/platform_engineer/settings").json()["model"] == "gpt-6.2-sol"
    with TestClient(create_app(database, )) as client:
        assert (client.get(route).json()["model"], client.get(route).json()["effort"]) == ("gpt-6-luna", "xhigh")


def test_settings_saved_before_models_could_be_chosen_still_load(tmp_path):
    import sqlite3

    database = tmp_path / "farm.sqlite3"
    with TestClient(create_app(database, )):
        pass
    with sqlite3.connect(database) as db:
        db.execute("DROP TABLE agent_settings")
        db.execute("""CREATE TABLE agent_settings (workspace_id TEXT NOT NULL, role_id TEXT NOT NULL,
                      revision INTEGER NOT NULL, soul TEXT NOT NULL, memory TEXT NOT NULL,
                      disabled_tools TEXT NOT NULL, PRIMARY KEY (workspace_id, role_id))""")
        workspace = db.execute("SELECT id FROM demo_workspace").fetchone()[0]
        db.execute("INSERT INTO agent_settings VALUES (?, 'farm_manager', 3, 'You are Sunny.', '', '[]')", (workspace,))
    with TestClient(create_app(database, )) as client:
        settings = client.get("/api/agents/farm_manager/settings").json()
        assert (settings["soul"], settings["revision"]) == ("You are Sunny.", 3)
        assert (settings["model"], settings["effort"]) == ("gpt-6.2-sol", "high")


def test_a_chat_reply_uses_the_agents_chosen_model_and_thinking_level(tmp_path, monkeypatch):
    import json

    import httpx

    from tests.model_proxy_fakes import eventually, scope_proxy
    from tests.test_operations import answer
    from tests.test_persona_dms import dm, read_turn, send

    scope_proxy(monkeypatch)
    requests = []

    async def proxy(request):
        body = json.loads(request.content)
        requests.append(body)
        return answer(len(requests), "Model received.")

    with TestClient(create_app(tmp_path / "farm.sqlite3", operations_transport=httpx.MockTransport(proxy))) as client:
        current = client.get("/api/agents/farm_manager/settings").json()
        edit = {key: current[key] for key in ("revision", "soul", "memory", "disabled_tools")}
        assert client.patch("/api/agents/farm_manager/settings",
                            json={**edit, "model": "gpt-6.2-astra", "effort": "max"}).status_code == 200
        for role in ("farm_manager", "platform_engineer"):
            thread = dm(client, "alice", role)
            receipt = send(client, "alice", thread, f"model-{role}", "Which model are you?").json()
            eventually(lambda thread=thread, receipt=receipt: read_turn(client, thread, receipt), lambda turn: turn["task"]["state"] == "done")
        assert (requests[0]["model"], requests[0]["reasoning"]["effort"]) == ("gpt-6.2-astra", "max")
        assert (requests[1]["model"], requests[1]["reasoning"]["effort"]) == ("gpt-6.2-sol", "high")


def test_an_agent_with_no_choice_shows_the_model_the_endpoint_is_configured_with(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_MODEL", "gpt-5.5")
    with TestClient(create_app(tmp_path / "farm.sqlite3", )) as client:
        response = client.get("/api/agents/farm_manager/settings")
        assert response.status_code == 200
        assert (response.json()["model"], response.json()["effort"]) == ("gpt-5.5", "high")
