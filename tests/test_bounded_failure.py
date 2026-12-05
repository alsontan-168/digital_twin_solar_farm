"""Every chat tree stops inside its time, request, tool and repeat bounds, children included."""

import json
from datetime import datetime, timedelta
from time import monotonic

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.api import create_app
from backend import operations_runtime, operations_tasks, peer_runtime, platform_model, tool_gateway
from tests.model_proxy_fakes import eventually, response_events, result_from, scope_proxy, tool_response
from tests.test_operations import answer, send, transcript
from tests.test_peer_consultation import PLANT_STATUS, consult, finding
from tests.test_vsf_chat import platform_chat


def settled_turn(client, task_id):
    return eventually(
        lambda: next(turn for turn in transcript(client) if turn['accepted']['task_id'] == task_id),
        lambda turn: turn['task']['state'] in ('done', 'blocked', 'cancelled'), seconds=45,
    )


class ProviderStream(httpx.AsyncByteStream):
    def __init__(self, advance, frames):
        self.advance, self.frames = advance, frames

    async def __aiter__(self):
        for seconds, data in self.frames:
            self.advance(seconds)
            yield data


@pytest.fixture
def advance_conversation_time(monkeypatch):
    elapsed = 0

    def advance(seconds):
        nonlocal elapsed
        elapsed += seconds

    class ControlledDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz) + timedelta(seconds=elapsed)

    for module in (operations_runtime, operations_tasks, peer_runtime, platform_model, tool_gateway):
        monkeypatch.setattr(module, 'monotonic', lambda: monotonic() + elapsed)
    for module in (operations_tasks, peer_runtime):
        monkeypatch.setattr(module, 'datetime', ControlledDatetime)
    return advance


def delta(text, sequence):
    event = {'type': 'response.output_text.delta', 'delta': text, 'sequence_number': sequence,
             'item_id': 'controlled-output', 'output_index': 0, 'content_index': 0, 'logprobs': []}
    return f'data: {json.dumps(event)}\n\n'.encode()


@pytest.mark.parametrize('request_seconds,useful,expected_prefix', [
    (120, False, 'initial '), (120, True, 'initial update update '), (180, True, 'initial update update update '),
])
def test_stream_progress_preserves_inactivity_and_total_bounds(
    tmp_path, monkeypatch, request_seconds, useful, expected_prefix,
):
    scope_proxy(monkeypatch)
    if request_seconds == 180:
        monkeypatch.setenv('SOLAR_PLATFORM_REQUEST_SECONDS', '180')
    elapsed = 0

    def advance(seconds):
        nonlocal elapsed
        elapsed += seconds

    monkeypatch.setattr(platform_model, 'monotonic', lambda: monotonic() + elapsed)

    async def proxy(_request):
        frames = [(0, delta('initial ', 0))]
        if useful:
            frames += [(45, delta('update ', i)) for i in range(1, 5 if request_seconds == 180 else 4)]
        else:
            frames += [(30, b': heartbeat\n\n'), (31, delta('late update', 1))]
        frames.append((1, answer(7, 'Late completion must not be published.').content))
        return httpx.Response(200, headers={'content-type': 'text/event-stream'},
                              stream=ProviderStream(advance, frames))

    app = create_app(tmp_path / 'farm.sqlite3', operations_transport=httpx.MockTransport(proxy))
    with TestClient(app) as client:
        turn = settled_turn(client, send(client, 'stream-limit').json()['task_id'])
    assert turn['task']['code'] == 'timeout'
    assert turn['runtime_observed']['partial_output'] == expected_prefix
    assert turn['runtime_observed']['unconfirmed_microusd'] > 0
    assert turn['runtime_observed']['requests'][0]['response_id'] is None


@pytest.mark.parametrize('setting,value,message', [
    ('REQUEST_SECONDS', '181', 'Invalid Platform request or root deadline'),
    ('INPUT_USD_PER_MILLION', '0', 'Platform requires positive pricing'),
])
def test_invalid_runtime_configuration_is_rejected_before_dispatch(tmp_path, monkeypatch, setting, value, message):
    monkeypatch.setenv(f'SOLAR_PLATFORM_{setting}', value)
    with pytest.raises(ValueError, match=message):
        create_app(tmp_path / 'farm.sqlite3')


@pytest.mark.parametrize('status', ['ok', 'refused'])
def test_child_repeat_stops_the_original_root_tree(tmp_path, monkeypatch, vsf_backend, status):
    platform_chat(monkeypatch, vsf_backend)
    calls = 0

    async def proxy(request):
        nonlocal calls
        calls += 1
        if calls == 1:
            return consult(1)
        if 'Read-only specialist consultation.' in json.loads(request.content)['instructions']:
            # The platform refuses arguments it does not know.
            arguments = PLANT_STATUS if status == 'ok' else json.dumps({'unexpected': calls})
            return tool_response(calls, 'get_plant_status', arguments)
        return answer(calls, 'A parent reply after three repeated child outcomes.')

    app = create_app(tmp_path / 'farm.sqlite3', operations_transport=httpx.MockTransport(proxy))
    with TestClient(app) as client:
        accepted = send(client, 'child-repeat').json()
        turn = settled_turn(client, accepted['task_id'])
    child, = turn['consultations']
    assert child['task']['code'] == turn['task']['code'] == 'repeat_limit'
    assert not turn['reply'] and not child['assignee_account']
    assert calls == 4
    assert [tool['status'] for tool in child['runtime_observed']['tools']] == [status] * 3


@pytest.mark.parametrize('parent_elapsed,child_seconds', [(0, 180), (140, 160)])
def test_child_deadline_is_bounded_by_parent_and_its_own_start(
    tmp_path, monkeypatch, vsf_backend, advance_conversation_time, parent_elapsed, child_seconds,
):
    platform_chat(monkeypatch, vsf_backend)
    monkeypatch.setenv('SOLAR_PLATFORM_REQUEST_SECONDS', '180')
    calls = 0
    child_calls = 0

    async def proxy(request):
        nonlocal calls, child_calls
        calls += 1
        body = json.loads(request.content)
        if 'Read-only specialist consultation.' in body['instructions']:
            child_calls += 1
            if child_calls == 1:
                return tool_response(calls, 'get_plant_status', PLANT_STATUS)
            frames = [(55, delta('child observation ', i)) for i in range(2)]
            frames += [(40, delta('last useful observation', 2)),
                       (child_seconds - 149, finding(calls, result_from(body)['evidence_id']).content)]
        elif calls == 1 and parent_elapsed:
            frames = [(45, delta('parent observation ', i)) for i in range(3)]
            frames += [(5, consult(calls).content)]
        elif calls == 1:
            return consult(calls)
        else:
            assert result_from(body)['data']['code'] == 'timeout'
            return answer(calls, 'The specialist could not complete its readout.')
        return httpx.Response(200, headers={'content-type': 'text/event-stream'},
                              stream=ProviderStream(advance_conversation_time, frames))

    app = create_app(tmp_path / 'farm.sqlite3', operations_transport=httpx.MockTransport(proxy))
    with TestClient(app) as client:
        turn = settled_turn(client, send(client, 'tree-deadline').json()['task_id'])
    child, = turn['consultations']
    child_task = child['task']
    duration = (datetime.fromisoformat(child_task['deadline']) - datetime.fromisoformat(child_task['started_at']))
    assert duration.total_seconds() == pytest.approx(child_seconds, abs=1)
    assert child_task['code'] == 'timeout' and not child['assignee_account']
    assert child['runtime_observed']['partial_output'].endswith('last useful observation')
    assert child['runtime_observed']['tools'][0]['status'] == 'ok'
    if parent_elapsed:
        assert child_task['deadline'] == child_task['original_root_deadline'] == turn['task']['deadline']
        assert turn['task']['code'] == 'timeout' and calls == 3
    else:
        assert turn['task']['code'] == 'validated' and calls == 4


def test_explicit_specialist_correction_cannot_restart_an_expired_request(tmp_path, monkeypatch, advance_conversation_time):
    scope_proxy(monkeypatch)
    calls = 0

    async def proxy(request):
        nonlocal calls
        calls += 1
        if calls == 1:
            return consult(1)
        if calls == 2:
            frames = [(30, answer(2, 'This specialist text is unvalidated.').content)]
        elif calls == 3:
            prior = result_from(json.loads(request.content))['data']['task_id']
            correction = consult(3, rework={'prior_task_id': prior, 'reason': 'Correct the result schema.'})
            frames = [(45, delta('Considering the finding ', 0)), (46, correction.content)]
        elif calls == 4:
            return finding(4)
        else:
            return answer(calls, 'I received a corrected specialist finding.')
        return httpx.Response(200, headers={'content-type': 'text/event-stream'},
                              stream=ProviderStream(advance_conversation_time, frames))

    app = create_app(tmp_path / 'farm.sqlite3', operations_transport=httpx.MockTransport(proxy))
    with TestClient(app) as client:
        turn = settled_turn(client, send(client, 'late-specialist-correction').json()['task_id'])
    child, = turn['consultations']
    assert child['task']['code'] == 'invalid_output' and child['assignee_account'] is None
    assert child['runtime_observed']['partial_output'] == 'This specialist text is unvalidated.'
    assert turn['task']['code'] == 'timeout' and calls == 3
    assert turn['runtime_observed']['tools'][-1]['code'] == 'timeout'


def search_calls(request_number, *, first, size):
    return response_events(request_number, [
        {'type': 'function_call', 'name': 'search_chat_history', 'status': 'completed',
         'id': f'fc_bounded_{number}', 'call_id': f'call_bounded_{number}',
         'arguments': json.dumps({'query': f'bounded evidence marker {number}'})}
        for number in range(first, first + size)
    ])


def test_default_root_tool_allowance_is_shared_with_the_specialist(tmp_path, monkeypatch, vsf_backend):
    platform_chat(monkeypatch, vsf_backend)
    calls = 0

    async def proxy(request):
        nonlocal calls
        calls += 1
        body = json.loads(request.content)
        match calls:
            case 1:
                return consult(1)
            case 2:
                return tool_response(calls, 'get_plant_status', PLANT_STATUS)
            case 3:
                return tool_response(calls, 'get_weather_forecast', json.dumps({'plant_id': 'plant-a'}))
            case 4:
                return finding(calls, result_from(body)['evidence_id'])
            case 5:
                return search_calls(calls, first=1, size=21)
            case 6:
                assert body['tool_choice'] == 'none'
                return search_calls(calls, first=22, size=1)
        raise AssertionError('The shared tool cap should have stopped the tree.')

    app = create_app(tmp_path / 'farm.sqlite3', operations_transport=httpx.MockTransport(proxy))
    with TestClient(app) as client:
        turn = settled_turn(client, send(client, 'shared-default-tools').json()['task_id'])
    child, = turn['consultations']
    assert child['task']['code'] == 'validated' and turn['task']['code'] == 'tool_limit'
    assert len(child['runtime_observed']['tools']) == 2
    assert len(turn['runtime_observed']['tools']) == 22
    assert turn['runtime_observed']['root_tool_limit'] == 24 and calls == 6
