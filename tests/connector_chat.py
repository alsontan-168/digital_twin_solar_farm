"""Shared helpers for connector tests that drive a chat turn through the app."""

import httpx
from fastapi.testclient import TestClient

from backend.api import create_app
from tests.model_proxy_fakes import eventually
from tests.test_operations import decode_prompt
from tests.test_persona_dms import path, send


def app_for(tmp_path, proxy=None, *, limits=None):
    return create_app(tmp_path / 'farm.sqlite', platform_limits=limits,
                      operations_transport=httpx.MockTransport(proxy) if proxy else None)


def client_for(app):
    return TestClient(app, base_url='http://127.0.0.1', client=('127.0.0.1', 50_000))


def run_test(client, source):
    response = client.post(f"/api/connectors/{source['id']}/test", params={'config_revision': source['configuration_revision']})
    assert response.status_code == 200, response.text
    return response.json()


def edit(client, source, **data):
    response = client.patch(f"/api/connectors/{source['id']}", json={'revision': source['revision'], **data})
    assert response.status_code == 200, response.text
    return response.json()


def submit(client, persona, thread, key, question, **kwargs):
    response = send(client, persona, thread, key, question, **{'asset_id': 'INV-09', **kwargs})
    assert response.status_code == 202, response.text
    return response.json()


def turns(client, thread, accepted, persona='alice'):
    return client.get(path(thread), params={'message_ids': accepted['message_id'], 'demo_persona_id': persona}).json()['turns']


def completed(client, thread, accepted, persona='alice', *, seconds=12):
    return eventually(lambda: turns(client, thread, accepted, persona),
                      lambda result: result and result[0]['task']['state'] in ('done', 'blocked', 'cancelled'), seconds=seconds)[0]


def request_body(body):
    prompt = decode_prompt(body)['Current attributed request and protected context']
    return prompt['request']['text'], any(item.get('type') == 'function_call_output' for item in body['input'])
