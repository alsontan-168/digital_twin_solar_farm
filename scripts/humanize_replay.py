"""Give each message of a story replay a plain-language version, for an audience that is not solar engineers.

    uv run python scripts/humanize_replay.py helio/src/replays/dust-2026-12-05.json

For every message an agent said in the recording (its steps, handoffs and approval decisions, without the look-ups
and status lines), the configured model writes a short title and two or three plain lines. They are stored next to
the original as data.plain = {title, points}; the original text is kept, so Helio can show both. Uses the model
endpoint from the git-ignored .env (backend.model_proxy), one call per message.
"""

from __future__ import annotations

import copy
import json
import re
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

LOOKUP = re.compile(r"^(Incident INC-\d+ and its evidence\.|Task T-\d+ status and observed result\.)$")
STATUS_LINE = re.compile(r"^(Updated INC-\d+: [a-z_]+\.|Handed INC-\d+ to [a-z]+\.|(T|APR|VT)-\d+: [a-z_]+\.)$")

INSTRUCTIONS = """You rewrite messages written by AI agents that run a solar farm, for hackathon judges who are not engineers.
Return JSON: {"title": "...", "points": ["...", "..."]}
- title: what this message means, in at most 8 plain words, like a headline. No IDs.
- points: 2 or 3 short lines, at most 12 words each, plain English, most important first.
- Keep the facts that matter to a business reader: percentages, money (write RM, not MYR), times, what was decided and why.
- Drop equipment IDs (INV-09.PV07, MPPT, T-0002, D-02), units like W/m², and hedging. Say "six panel strings", "the drone", "the cleaning robot".
- Never add a fact that is not in the message."""


def spoken(events: list[dict[str, Any]]) -> list[tuple[dict[str, Any], str]]:
    """The messages of a recording that people read: each event with the text it says."""
    out: list[tuple[dict[str, Any], str]] = []
    for e in events:
        d = e.get("data") or {}
        if e["type"] == "incident.step":
            text = d.get("text") or ""
            if text and not LOOKUP.match(text) and not STATUS_LINE.match(text):
                out.append((e, text))
        elif e["type"] == "handoff" and d.get("summary"):
            out.append((e, d["summary"]))
        elif e["type"] == "approval.decided" and isinstance(d.get("decision"), dict) and d["decision"].get("comment"):
            out.append((e, d["decision"]["comment"]))
    return out


def checked(answer: Any) -> dict[str, Any]:
    if not isinstance(answer, dict):
        raise ValueError("the model did not answer with an object")
    title, points = answer.get("title"), answer.get("points")
    if not isinstance(title, str) or not title.strip():
        raise ValueError("no title")
    if not isinstance(points, list) or not 1 <= len(points) <= 4 or not all(isinstance(p, str) and p.strip() for p in points):
        raise ValueError("points must be 1 to 4 lines")
    return {"title": title.strip(), "points": [p.strip() for p in points]}


def humanize(events: list[dict[str, Any]], model: Callable[[str], Any]) -> list[dict[str, Any]]:
    """A copy of the events where every spoken message carries data.plain from the model."""
    out = copy.deepcopy(events)
    by_seq = {e["seq"]: e for e in out}
    for e, text in spoken(events):
        by_seq[e["seq"]]["data"]["plain"] = checked(model(text))
    return out


def endpoint_model() -> Callable[[str], Any]:
    from openai import OpenAI

    from backend.model_proxy import ProxySettings, setting

    proxy = ProxySettings.load()
    if proxy is None:
        raise SystemExit("No model endpoint: set OPENAI_BASE_URL and OPENAI_API_KEY in .env.")
    client = OpenAI(base_url=proxy.base_url, api_key=proxy.key, max_retries=2)
    model_name = setting("OPENAI_MODEL") or "gpt-6.2-sol"

    def ask(text: str) -> Any:
        reply = client.responses.create(
            model=model_name,
            instructions=INSTRUCTIONS,
            input=f"Rewrite this message as json:\n\n{text}",
            reasoning={"effort": "low"},
            text={"format": {"type": "json_object"}},
        )
        return json.loads(reply.output_text)

    return ask


def main(argv: list[str]) -> None:
    if len(argv) != 2:
        raise SystemExit(__doc__)
    path = Path(argv[1])
    body = json.loads(path.read_text(encoding="utf-8"))
    body["events"] = humanize(body["events"], endpoint_model())
    path.write_text(json.dumps(body, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for e, _text in spoken(body["events"]):
        plain = e["data"]["plain"]
        print(f"{e['time'][11:16]}  {plain['title']}\n       " + "\n       ".join(plain["points"]))


if __name__ == "__main__":
    main(sys.argv)
