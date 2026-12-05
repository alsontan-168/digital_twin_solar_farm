"""Supabase connector: sign-in, bounded test, grants and attributed read-only agent queries."""

import json
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from backend.connector_contracts import ConnectorError
from backend.supabase_protocol import endpoint, read_only_sql
from tests.supabase_fake import PROJECT, supabase_app
from tests.connector_chat import app_for, client_for, completed, request_body, submit
from tests.sse import serve
from tests.test_operations import answer
from tests.test_persona_dms import dm
from tests.model_proxy_fakes import result_from, scope_proxy, tool_response
from tests.storage_scan import stored_bytes

READ = "query_supabase"
SECRETS = ("oauth-first-never-published", "oauth-refreshed-never-published", "refresh-never-published",
           "client-secret-never-published")
GRANT = {"resources": ["INV-09"], "grants": [{"role": "platform_engineer", "identities": ["alice"]}]}


def create(client, **fields):
    return client.post("/api/connectors", json={"kind": "supabase", "name": "Supabase", **fields})


def choose(client, source, ref=PROJECT, auth="oauth"):
    """Pick a project after sign-in, as the connect dialog does."""
    return edit(client, source, config={"kind": "supabase", "name": "Plant database", "project_ref": ref, "auth": auth})


def projects(client, source):
    response = client.get(f"/api/connectors/{source['id']}/projects")
    assert response.status_code == 200, response.text
    return response.json()


def run_test(client, source):
    response = client.post(f"/api/connectors/{source['id']}/test", params={"config_revision": source["configuration_revision"]})
    assert response.status_code == 200, response.text
    return response.json()


def edit(client, source, **data):
    response = client.patch(f"/api/connectors/{source['id']}", json={"revision": source["revision"], **data})
    assert response.status_code == 200, response.text
    return response.json()


def current(client, source_id):
    return next(item for item in client.get("/api/connectors").json() if item["id"] == source_id)


def sign_in(client, source):
    started = client.post(f"/api/connectors/{source['id']}/sign-in")
    assert started.status_code == 200, started.text
    url = started.json()["authorization_url"]
    # The operator's browser visits Supabase, which redirects back to the backend callback.
    consent = httpx.get(url, follow_redirects=False)
    assert consent.status_code == 302, consent.text
    callback = consent.headers["location"]
    returned = client.get(callback.removeprefix(str(client.base_url)), follow_redirects=False)
    return url, callback, returned


def test_sql_guard_and_backend_built_endpoint(monkeypatch):
    monkeypatch.delenv("SOLAR_SUPABASE_MCP_URL", raising=False)
    assert endpoint(PROJECT) == f"https://mcp.supabase.com/mcp?project_ref={PROJECT}&read_only=true&features=database"
    assert read_only_sql("  select * from readings; ") == "select * from readings"
    assert read_only_sql("WITH latest AS (SELECT 1) SELECT * FROM latest")
    for sql in ("delete from readings", "select 1; drop table readings", "select 1 -- hidden", "/* x */ select 1",
                "update readings set power_kw = 0", "insert into readings values (1)"):
        with pytest.raises(ConnectorError) as refused:
            read_only_sql(sql)
        assert refused.value.code == "read_only_sql"
    monkeypatch.setenv("SOLAR_SUPABASE_MCP_URL", "http://mcp.example.com/mcp")
    with pytest.raises(ConnectorError) as insecure:
        endpoint(PROJECT)
    assert insecure.value.code == "endpoint_not_configured"


def test_sign_in_with_supabase_grants_a_read_only_agent_query(tmp_path, monkeypatch, caplog):
    scope_proxy(monkeypatch)
    state = {"first_token": SECRETS[0], "refreshed_token": SECRETS[1], "tokens": {SECRETS[1]}}
    seen = {}
    source_id = ""

    async def proxy(request):
        body = json.loads(request.content)
        question, output = request_body(body)
        seen[question] = json.dumps(body)
        assert all(secret not in seen[question] for secret in SECRETS)
        if output:
            result = result_from(body)
            if result["status"] != "ok":
                return answer(2, f"Refused: {result['code']}.")
            return answer(2, f"Plant database shows 812.4 kW. Evidence {result['evidence_id']}.")
        if question == "Write attempt.":
            return tool_response(1, READ, json.dumps({"asset_id": "INV-09", "sql": "delete from readings"}))
        if question == "Unknown tool.":
            return tool_response(1, "apply_migration", json.dumps({"name": "x", "query": "drop table readings"}))
        if question in ("Query the plant database.",):
            return tool_response(1, READ, json.dumps({"asset_id": "INV-09", "source_id": source_id,
                                                      "sql": "select * from readings order by measured_at desc limit 5"}))
        assert READ not in {tool["name"] for tool in body["tools"]}
        return answer(1, "No database grant.")

    with serve(supabase_app(state)) as port, serve(app_for(tmp_path, proxy)) as farm_port, \
            httpx.Client(base_url=f"http://127.0.0.1:{farm_port}") as client:
        monkeypatch.setenv("SOLAR_SUPABASE_MCP_URL", f"http://127.0.0.1:{port}/mcp")
        monkeypatch.setenv("SOLAR_SUPABASE_API_URL", f"http://127.0.0.1:{port}")
        assert create(client, project_ref="Not-A-Ref").status_code == 422
        assert create(client, token="sbp_never-published").status_code == 422  # OAuth sources take no pasted token.
        # Connect needs nothing up front: the project is chosen after signing in, like any app sign-in.
        response = create(client)
        assert response.status_code == 201, response.text
        source = response.json()
        source_id = source["id"]
        assert (source["kind"], source["signed_in"], source["enabled"], source["health"]) == ("supabase", False, False, "untested")
        assert source["config"]["project_ref"] is None and source["endpoint"] == ""
        assert client.get(f"/api/connectors/{source_id}/projects").json()["detail"]["code"] == "source_auth"

        before = run_test(client, source)
        assert not before["passed"] and before["issue"]["code"] == "source_auth"
        source = current(client, source_id)

        url, callback, returned = sign_in(client, source)
        query = parse_qs(urlsplit(url).query)
        assert url.startswith(f"http://127.0.0.1:{port}/v1/oauth/authorize?")
        assert query["code_challenge_method"] == ["S256"] and query["scope"] == ["projects:read database:read"]
        assert query["resource"] == [f"http://127.0.0.1:{port}/mcp"]
        assert state["registered"][-1]["redirect_uris"] == [f"http://127.0.0.1:{farm_port}/api/connectors/supabase/callback"]
        assert returned.status_code == 303
        assert returned.headers["location"] == f"/?view=connectors&supabase=signed_in#source={source_id}"
        replayed = client.get(callback.removeprefix(str(client.base_url)), follow_redirects=False)
        assert replayed.headers["location"] == "/?view=connectors&supabase=failed"  # State is single use.

        source = current(client, source_id)
        assert source["signed_in"] and source["configuration_revision"] == 2 and source["last_test"] is None
        stored, = (tmp_path / ".connector-secrets").iterdir()
        assert stored.stat().st_mode & 0o777 == 0o600 and SECRETS[0] in stored.read_text()

        # The signed-in account's projects, read with the projects:read scope. Malformed entries are dropped.
        assert projects(client, source) == [
            {"ref": PROJECT, "name": "Plant database", "region": "ap-southeast-1", "status": "ACTIVE_HEALTHY"},
            {"ref": "zyxwvutsrqponmlkjihg", "name": "Staging", "region": "us-east-1", "status": "INACTIVE"}]
        assert state["refreshes"] == 1  # The expiring sign-in was refreshed before use.
        refreshed, = (tmp_path / ".connector-secrets").iterdir()
        assert refreshed != stored and SECRETS[1] in refreshed.read_text()
        unchosen = run_test(client, current(client, source_id))
        assert not unchosen["passed"] and unchosen["issue"]["code"] == "project_required"

        source = choose(client, current(client, source_id))
        assert source["signed_in"] and source["name"] == "Plant database"  # Choosing a project keeps the sign-in.
        assert source["endpoint"] == f"http://127.0.0.1:{port}/mcp?project_ref={PROJECT}&read_only=true&features=database"
        assert client.get(f"/api/connectors/{source_id}/projects", params={"demo_persona_id": "bob"}).status_code == 403
        probe = run_test(client, source)
        assert probe["passed"], probe
        assert probe["tables"] == ["readings"] and probe["server_name"] == "supabase"
        assert {(item["name"], item["reviewed"]) for item in probe["capabilities"]} == {
            ("list_tables", True), ("execute_sql", True), ("apply_migration", False)}
        assert state["calls"][-1] == ("list_tables", {"schemas": ["public"]})

        source = current(client, source_id)
        rejected = client.patch(f"/api/connectors/{source_id}", json={"revision": source["revision"], "enabled": True})
        assert rejected.status_code == 409 and rejected.json()["detail"]["code"] == "access_required"
        unknown = client.patch(f"/api/connectors/{source_id}", json={
            "revision": source["revision"], **GRANT, "resources": ["PLANT", "INV-09"]})
        assert unknown.status_code == 422 and unknown.json()["detail"]["code"] == "invalid_resources"
        source = edit(client, edit(client, source, **GRANT), enabled=True)
        assert source["enabled"] and source["health"] == "healthy"

        engineer = dm(client, "alice", "platform_engineer")
        field = dm(client, "alice", "field_ops_manager")
        completed(client, field, submit(client, "alice", field, "field", "Other role."))
        calls = len(state["calls"])
        write = completed(client, engineer, submit(client, "alice", engineer, "write", "Write attempt."))
        assert write["runtime_observed"]["tools"][0]["code"] == "read_only_sql"
        unknown_tool = completed(client, engineer, submit(client, "alice", engineer, "unknown", "Unknown tool."))
        assert unknown_tool["runtime_observed"]["tools"][0]["code"] == "out_of_scope"
        assert len(state["calls"]) == calls  # Neither refusal reached Supabase.

        turn = completed(client, engineer, submit(client, "alice", engineer, "valid", "Query the plant database."))
        tool, = turn["runtime_observed"]["tools"]
        evidence = tool["evidence"]
        assert (tool["operation"], tool["status"], evidence["operation"], evidence["provenance"]) == (
            READ, "ok", "execute_sql", "untrusted_database_content")
        assert "812.4" in evidence["result"] and "untrusted-data-" in evidence["result"]
        assert tool["evidence_id"] == evidence["id"] and evidence["id"] in turn["reply"]["text"]
        assert state["calls"][-1] == ("execute_sql", {"query": "select * from readings order by measured_at desc limit 5"})
        evidence_url = f"/api/evidence/{evidence['id']}/content"
        assert client.get(evidence_url).json() == evidence
        assert client.get(evidence_url, params={"demo_persona_id": "bob"}).status_code == 404

        everything = json.dumps([client.get("/api/connectors").json(), turn, probe, seen])
        assert all(secret not in everything for secret in SECRETS)
        assert all(secret not in caplog.text for secret in SECRETS)
        assert all(secret.encode() not in data for data in stored_bytes(tmp_path / "farm.sqlite") for secret in SECRETS)

        source = current(client, source_id)
        assert client.delete(f"/api/connectors/{source_id}", params={"revision": source["revision"]}).status_code == 204
        assert client.get(evidence_url).status_code == 404
        assert not list((tmp_path / ".connector-secrets").iterdir())


def test_scoped_access_token_mode(tmp_path, monkeypatch):
    token = "sbp_scoped-token-never-published"
    state = {"tokens": {token}}
    with serve(supabase_app(state)) as port, client_for(app_for(tmp_path)) as client:
        monkeypatch.setenv("SOLAR_SUPABASE_MCP_URL", f"http://127.0.0.1:{port}/mcp")
        monkeypatch.setenv("SOLAR_SUPABASE_API_URL", f"http://127.0.0.1:{port}")
        assert create(client, auth="token").json()["detail"]["code"] == "credential_required"
        assert create(client, auth="token", token="two words").status_code == 422
        response = create(client, auth="token", token=token)
        assert response.status_code == 201 and token not in response.text
        source = response.json()
        assert source["signed_in"]
        refused = client.post(f"/api/connectors/{source['id']}/sign-in")
        assert refused.status_code == 422 and refused.json()["detail"]["code"] == "invalid_source_type"
        assert client.post(f"/api/connectors/{source['id']}/sign-in", params={"demo_persona_id": "bob"}).status_code == 403
        assert [item["ref"] for item in projects(client, source)] == [PROJECT, "zyxwvutsrqponmlkjihg"]
        source = choose(client, current(client, source["id"]), auth="token")
        probe = run_test(client, source)
        assert probe["passed"], probe
        assert token not in json.dumps(client.get("/api/connectors").json())
        # Renaming keeps the test; another project keeps the account token but needs a fresh test.
        source = edit(client, current(client, source["id"]), config={"kind": "supabase", "name": "Renamed",
                                                                   "project_ref": PROJECT, "auth": "token"})
        assert source["last_test"] is not None and source["signed_in"]
        moved = choose(client, source, ref="zyxwvutsrqponmlkjihg", auth="token")
        assert moved["signed_in"] and moved["last_test"] is None and moved["grants"] == []
        # Switching to Sign in with Supabase retires the token.
        switched = edit(client, moved, config={"kind": "supabase", "name": "Renamed", "auth": "oauth",
                                               "project_ref": "zyxwvutsrqponmlkjihg"})
        assert not switched["signed_in"] and not list((tmp_path / ".connector-secrets").iterdir())
