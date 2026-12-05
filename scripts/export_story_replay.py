"""Export one incident's recorded platform events from an agents' database, for Helio's story replay.

    uv run python scripts/export_story_replay.py AGENTS_DB INC-0002 helio/src/replays/dust-2026-12-05.json

The agents' database keeps every platform event it received (table vsf_events). This takes the incident's events
from its creation up to the moment it is resolved (and the steps written at that same moment), drops telemetry and
other incidents, and shortens the long free-text fields the farm scene does not show. The database is opened read-only.
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

LONG_FIELDS = ("reason",)
LIMIT = 400


def trimmed(data: dict[str, Any]) -> dict[str, Any]:
    out = dict(data)
    for key in LONG_FIELDS:
        if isinstance(out.get(key), str) and len(out[key]) > LIMIT:
            out[key] = out[key][: LIMIT - 1] + "…"
    payload = out.get("payload")
    if isinstance(payload, dict) and isinstance(payload.get("note"), str) and len(payload["note"]) > LIMIT:
        out["payload"] = {**payload, "note": payload["note"][: LIMIT - 1] + "…"}
    return out


def export(db_path: Path, incident_id: str) -> list[dict[str, Any]]:
    with sqlite3.connect(f"file:{db_path}?mode=ro", uri=True) as db:
        rows = db.execute(
            "SELECT payload FROM vsf_events WHERE incident_id = ? AND type != 'telemetry.tick' ORDER BY seq", (incident_id,)
        ).fetchall()
    events = [json.loads(row[0]) for row in rows]
    resolved_at = next(
        (e["time"] for e in events if e["type"] == "incident.updated" and e["data"].get("status") in {"resolved", "closed"}),
        None,
    )
    if resolved_at is None:
        raise SystemExit(f"{incident_id} is not resolved in this database.")
    # the resolving run writes its last steps a second after the status change
    end = max(e["time"] for e in events if e["time"][:16] == resolved_at[:16])
    return [
        {k: e[k] for k in ("seq", "type", "time", "incident_id")} | {"data": trimmed(e["data"])}
        for e in events
        if e["time"] <= end
    ]


def main(argv: list[str]) -> None:
    if len(argv) != 4:
        raise SystemExit(__doc__)
    db_path, incident_id, out = Path(argv[1]), argv[2], Path(argv[3])
    events = export(db_path, incident_id)
    out.parent.mkdir(parents=True, exist_ok=True)
    body = {"incident_id": incident_id, "recorded": events[0]["time"][:10], "events": events}
    out.write_text(json.dumps(body, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(events)} events of {incident_id}, {events[0]['time']} to {events[-1]['time']}, written to {out}")


if __name__ == "__main__":
    main(sys.argv)
