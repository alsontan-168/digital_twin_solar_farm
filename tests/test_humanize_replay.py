"""The story replay's messages get a plain-language version (title + short lines) for an audience of non-engineers."""

import json
from pathlib import Path

import pytest

from scripts.humanize_replay import humanize, spoken


def event(seq: int, type_: str, data: dict) -> dict:
    return {"seq": seq, "type": type_, "time": "2026-12-05T10:25:06+08:00", "incident_id": "INC-0002", "data": data}


def test_only_what_the_agents_said_is_rewritten() -> None:
    events = [
        event(1, "incident.step", {"agent": "pe", "kind": "observation", "text": "Incident INC-0002 and its evidence."}),
        event(2, "incident.step", {"agent": "pe", "kind": "decision", "text": "PV07-PV12 were at 80% of baseline."}),
        event(3, "handoff", {"from": "pe", "to": "ops", "summary": "Request a targeted field inspection."}),
        event(4, "agent.status", {"agent": "ops", "status": "working"}),
        event(5, "incident.step", {"agent": "ops", "kind": "note", "text": "T-0003: pending_approval."}),
        event(6, "approval.decided", {"decision": {"by": "mgr", "decision": "approve", "comment": "RM300 within authority."}}),
    ]
    assert [(e["seq"], text) for e, text in spoken(events)] == [
        (2, "PV07-PV12 were at 80% of baseline."),
        (3, "Request a targeted field inspection."),
        (6, "RM300 within authority."),
    ]


def test_each_message_keeps_its_original_and_gains_a_plain_version() -> None:
    events = [event(2, "incident.step", {"agent": "pe", "kind": "decision", "text": "PV07-PV12 were at 80% of baseline."})]
    asked: list[str] = []

    def model(text: str) -> dict:
        asked.append(text)
        return {"title": "Six strings are losing power", "points": ["Making 20% less than their neighbours", "Probably dust"]}

    out = humanize(events, model)
    assert asked == ["PV07-PV12 were at 80% of baseline."]
    assert out[0]["data"]["text"] == "PV07-PV12 were at 80% of baseline."
    assert out[0]["data"]["plain"] == {"title": "Six strings are losing power", "points": ["Making 20% less than their neighbours", "Probably dust"]}
    assert "plain" not in events[0]["data"], "the input is not changed"


def test_a_bad_model_answer_is_refused_rather_than_shown() -> None:
    events = [event(2, "incident.step", {"agent": "pe", "kind": "decision", "text": "x"})]
    for bad in ({"title": ""}, {"title": "ok", "points": []}, {"title": "ok", "points": ["a"] * 6}, {"points": ["a"]}):
        try:
            humanize(events, lambda _text, bad=bad: bad)
        except ValueError:
            continue
        raise AssertionError(f"accepted {json.dumps(bad)}")


@pytest.mark.parametrize("name", ["dust-2026-12-05.json", "cracked-panel-2026-12-05.json", "rain-2026-12-05.json"])
def test_each_recorded_story_has_a_plain_version_of_every_message(name: str) -> None:
    body = json.loads(Path("helio/src/replays", name).read_text(encoding="utf-8"))
    said = spoken(body["events"])
    assert said, "the recording has messages"
    for e, _text in said:
        plain = e["data"].get("plain")
        assert plain and plain["title"] and 1 <= len(plain["points"]) <= 4, e["seq"]
