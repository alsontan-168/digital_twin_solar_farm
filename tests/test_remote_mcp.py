"""General remote MCP and Supabase connectors: setup, tool review, grants and agent calls."""

import json

import httpx

from backend.api import create_app
from tests.remote_mcp_fixture import NO_INPUT, READ_ONLY, remote_app, warehouse_tools
from tests.connector_chat import completed, edit, request_body, run_test
from tests.sse import serve
from tests.test_operations import answer
from tests.test_persona_dms import dm, send
from tests.model_proxy_fakes import result_from, scope_proxy, tool_response
from tests.storage_scan import stored_bytes

TOKEN = 'warehouse-token-never-published'
ENGINEER = [{'role': 'platform_engineer', 'identities': ['alice']}]


def app_for(tmp_path, proxy=None):
    return create_app(tmp_path / 'farm.sqlite',
                      operations_transport=httpx.MockTransport(proxy) if proxy else None)


def create(client, **body):
    return client.post('/api/connectors', json=body)


def remote(client, endpoint, **auth):
    return create(client, name='Warehouse', kind='remote_mcp', endpoint=endpoint, **auth)


def ask(client, persona, thread, key, text):
    response = send(client, persona, thread, key, text)
    assert response.status_code == 202, response.text
    return completed(client, thread, response.json(), persona)


def test_remote_mcp_setup_reviews_tools_before_any_grant(tmp_path, monkeypatch):
    calls = []
    with serve(remote_app(warehouse_tools(), token=TOKEN, calls=calls)) as port, serve(app_for(tmp_path)) as farm, \
            httpx.Client(base_url=f'http://127.0.0.1:{farm}') as client:
        endpoint = f'http://127.0.0.1:{port}/mcp'
        refused = remote(client, endpoint, auth='bearer', secret=TOKEN)
        assert refused.status_code == 422 and refused.json()['detail']['code'] == 'endpoint_not_allowed'
        assert TOKEN not in refused.text
        monkeypatch.setenv('SOLAR_REMOTE_MCP_LOOPBACK', '1')
        assert remote(client, 'ftp://example.com/mcp').status_code == 422
        assert remote(client, 'https://user:pass@example.com/mcp').status_code == 422
        missing = remote(client, endpoint, auth='bearer')
        assert missing.status_code == 422 and missing.json()['detail']['code'] == 'credential_required'

        wrong = remote(client, endpoint, auth='bearer', secret='wrong-token').json()
        failed = run_test(client, wrong)
        assert not failed['passed'] and failed['issue']['code'] == 'source_auth'

        response = remote(client, endpoint, auth='bearer', secret=TOKEN)
        assert response.status_code == 201, response.text
        source = response.json()
        assert source['id'].startswith('tool-') and source['kind'] == 'remote_mcp' and not source['enabled']
        assert source['health'] == 'untested' and TOKEN not in response.text
        probe = run_test(client, source)
        assert probe['passed'] and probe['server_name'] == 'warehouse-mcp' and probe['protocol']
        review = {tool['name']: (tool['read_only'], tool['grantable']) for tool in probe['tools']}
        assert review == {'list_tables': (True, True), 'query': (True, True),
                          'drop_table': (False, False), 'notes': (False, False)}
        assert all(name != 'tools/call' for name, _ in calls) and not calls
        source = {**source, 'revision': probe['revision']}

        refused = client.patch(f"/api/connectors/{source['id']}", json={
            'revision': source['revision'], 'capabilities': ['drop_table'], 'grants': ENGINEER})
        assert refused.status_code == 422 and refused.json()['detail']['code'] == 'tool_not_grantable'
        early = client.patch(f"/api/connectors/{source['id']}", json={'revision': source['revision'], 'enabled': True})
        assert early.status_code == 409 and early.json()['detail']['code'] == 'access_required'

        source = edit(client, source, capabilities=['list_tables', 'query'], grants=ENGINEER)
        assert source['resources'] == ['PLANT'] and not source['enabled']
        source = edit(client, source, enabled=True)
        assert source['enabled'] and source['capabilities'] == ['list_tables', 'query']
        listed = client.get('/api/connectors').json()
        assert any(item['id'] == source['id'] for item in listed)
        assert TOKEN not in json.dumps(listed)
        assert all(TOKEN.encode() not in data for data in stored_bytes(tmp_path / "farm.sqlite"))

        moved = {'name': 'Warehouse', 'kind': 'remote_mcp', 'endpoint': endpoint + '?v=2', 'auth': 'bearer'}
        assert client.patch(f"/api/connectors/{source['id']}", json={'revision': source['revision'], 'config': moved}
                            ).json()['detail']['code'] == 'credential_required'
        renamed = edit(client, source, config={**moved, 'secret': TOKEN})
        assert renamed['last_test'] is None and not renamed['enabled'] and renamed['capabilities'] == []


def test_agent_calls_only_approved_remote_tools_and_stops_on_change(tmp_path, monkeypatch):
    scope_proxy(monkeypatch)
    monkeypatch.setenv('SOLAR_REMOTE_MCP_LOOPBACK', '1')
    tools = warehouse_tools()
    calls, offered = [], {}

    async def proxy(request):
        body = json.loads(request.content)
        question, output = request_body(body)
        offered[question] = {tool['name'] for tool in body['tools']}
        assert TOKEN not in json.dumps(body)
        if output:
            result = result_from(body)
            if result['status'] != 'ok':
                return answer(2, f"Refused: {result['code']}.")
            return answer(2, 'Tables: ' + ', '.join(result['data']['content']['tables']) + '.')
        if question.startswith('List'):
            return tool_response(1, 'warehouse__list_tables', '{}')
        if question == 'Drop the table.':
            return tool_response(1, 'warehouse__drop_table', '{"query":"drop table work_orders"}')
        if question == 'Bad arguments.':
            return tool_response(1, 'warehouse__query', '{"sql":"select 1"}')
        return answer(1, 'No warehouse tools.')

    with serve(remote_app(tools, token=TOKEN, calls=calls)) as port, serve(app_for(tmp_path, proxy)) as farm, \
            httpx.Client(base_url=f'http://127.0.0.1:{farm}') as client:
        source = remote(client, f'http://127.0.0.1:{port}/mcp', auth='bearer', secret=TOKEN).json()
        probe = run_test(client, source)
        source = edit(client, {**source, 'revision': probe['revision']}, capabilities=['list_tables', 'query'], grants=ENGINEER)
        source = edit(client, source, enabled=True)
        engineer = dm(client, 'alice', 'platform_engineer')
        profile = client.get('/api/agents/platform_engineer/profile', params={
            'conversation_id': engineer['id'], 'asset_id': 'PLANT'}).json()
        assert [grant['source_id'] for grant in profile['tool_grants']] == [source['id']]

        turn = ask(client, 'alice', engineer, 'list', 'List warehouse tables.')
        assert {'warehouse__list_tables', 'warehouse__query'} <= offered['List warehouse tables.']
        assert not {'warehouse__drop_table', 'warehouse__notes'} & offered['List warehouse tables.']
        tool, = turn['runtime_observed']['tools']
        assert (tool['operation'], tool['status']) == ('warehouse__list_tables', 'ok')
        assert tool['evidence']['provenance'] == 'external_mcp' and tool['evidence']['source_id'] == source['id']
        assert turn['reply']['text'] == 'Tables: inverter_logs, work_orders.'
        assert calls == [('list_tables', {})]

        denied = ask(client, 'alice', engineer, 'drop', 'Drop the table.')
        assert denied['runtime_observed']['tools'][0]['code'] == 'out_of_scope'
        invalid = ask(client, 'alice', engineer, 'bad', 'Bad arguments.')
        assert invalid['runtime_observed']['tools'][0]['code'] == 'invalid_arguments'
        assert calls == [('list_tables', {})]

        field = dm(client, 'alice', 'field_ops_manager')
        ask(client, 'alice', field, 'field', 'Other role.')
        assert not any(name.startswith('warehouse__') for name in offered['Other role.'])
        bob = dm(client, 'bob', 'platform_engineer')
        ask(client, 'bob', bob, 'bob', 'Other persona.')
        assert not any(name.startswith('warehouse__') for name in offered['Other persona.'])

        tools['list_tables'] = tools['list_tables'].model_copy(update={'inputSchema': {
            **NO_INPUT, 'properties': {'schema': {'type': 'string'}}}, 'annotations': READ_ONLY})
        changed = ask(client, 'alice', engineer, 'changed', 'List again after a schema change.')
        assert changed['runtime_observed']['tools'][0]['code'] == 'schema_changed'
        assert calls == [('list_tables', {})]

        source = client.get('/api/connectors').json()
        source = next(item for item in source if item['id'].startswith('tool-'))
        edit(client, source, enabled=False)
        ask(client, 'alice', engineer, 'disabled', 'List after disabling.')
        assert not any(name.startswith('warehouse__') for name in offered['List after disabling.'])
