"""Scripted Responses API replies and polling helpers shared by the chat and connector tests."""

import json
from time import monotonic, sleep

import httpx


def scope_proxy(monkeypatch):
    """Point the backend at a loopback CLI Proxy; tests answer its requests with a MockTransport."""
    monkeypatch.setenv("OPENAI_API_KEY", "test-proxy-key")
    monkeypatch.setenv("OPENAI_BASE_URL", "http://127.0.0.1:8317/v1")


def response_events(number, output, deltas=()):
    response = {
        "id": f"resp_test_{number}", "object": "response", "created_at": 0,
        "model": "gpt-6.2-sol", "status": "completed", "output": output,
        "tools": [], "tool_choice": "none", "parallel_tool_calls": False,
        "usage": {"input_tokens": 310, "output_tokens": 20, "total_tokens": 330,
                  "input_tokens_details": {"cached_tokens": 0}, "output_tokens_details": {"reasoning_tokens": 0}},
    }
    events = [
        {"type": "response.output_text.delta", "delta": delta, "item_id": "msg_test", "output_index": 0,
         "content_index": 0, "logprobs": []} for delta in deltas
    ]
    events.append({"type": "response.completed", "response": response})
    body = "".join(f"data: {json.dumps(dict(event, sequence_number=i))}\n\n" for i, event in enumerate(events))
    return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=body)


def answer_response(number, answer):
    return response_events(number, [{
        "type": "message", "id": f"msg_test_{number}", "role": "assistant", "status": "completed",
        "content": [{"type": "output_text", "text": json.dumps(answer), "annotations": [], "logprobs": []}],
    }])


def tool_response(number, name, arguments="{}"):
    return response_events(number, [{
        "type": "function_call", "id": f"fc_test_{number}", "call_id": f"call_test_{number}",
        "name": name, "arguments": arguments, "status": "completed",
    }])


def function_output(body):
    return next((item["output"] for item in reversed(body["input"]) if item.get("type") == "function_call_output"), None)


def result_from(body):
    return json.loads(next(item["output"] for item in reversed(body["input"])
                           if item.get("type") == "function_call_output"))


def eventually(read, ready, seconds=7):
    deadline = monotonic() + seconds
    value = None
    while monotonic() < deadline:
        value = read()
        if ready(value):
            return value
        sleep(0.04)
    raise AssertionError(f"Never reached the expected state: {value}")
