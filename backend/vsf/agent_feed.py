"""What the agents tell each other while they work: their incident notes and decisions, handoffs, approvals,
finished tasks and opened tickets, read from the platform events already stored in vsf_events. Helio's Solar
Operations group shows this beside the group chat, so the operator can follow the agents talking to each other."""

import json
import sqlite3
from typing import Literal

from pydantic import BaseModel

from .config import AGENT_ROLES

FeedKind = Literal["note", "decision", "action", "result", "handoff", "approval_requested", "approval_decided",
                   "task_completed", "ticket_opened", "incident_opened"]
STEP_KINDS: dict[str, FeedKind] = {"observation": "note", "decision": "decision", "action": "action", "result": "result"}
AGENTS = frozenset(AGENT_ROLES.values())
EVENT_TYPES = ("incident.step", "handoff", "approval.requested", "approval.decided", "task.completed",
               "vendor_ticket.created", "incident.created")


class FeedItem(BaseModel):
    id: str
    seq: int
    time: str
    incident_id: str | None
    kind: FeedKind
    agent: str | None
    to: str | None = None
    text: str
    ref: str | None = None


class FeedPage(BaseModel):
    items: list[FeedItem]
    next_before: int | None


def _task_outcome(data: dict) -> str:
    what = str(data.get("type") or "task").replace("_", " ")
    result = data.get("result") or {}
    parts = []
    if result.get("finding"):
        parts.append(str(result["finding"]))
    if isinstance(result.get("coverage"), (int, float)):
        parts.append(f"{round(result['coverage'] * 100)}% coverage")
    if isinstance(result.get("cracks"), bool):
        parts.append("cracks" if result["cracks"] else "no cracks")
    if isinstance(result.get("hotspots"), int):
        parts.append(f"{result['hotspots']} hotspot{'' if result['hotspots'] == 1 else 's'}")
    if result.get("cleaned") is True:
        parts.append("cleaned")
    tail = f": {', '.join(parts)}." if parts else "."
    return f"{what[:1].upper()}{what[1:]} {data.get('task_id', '')} finished{tail}"


def _creator(db: sqlite3.Connection, object_id: str | None) -> str | None:
    row = db.execute("SELECT created_by FROM vsf_objects WHERE id = ?", (object_id,)).fetchone() if object_id else None
    return row[0] if row else None


def _item(db: sqlite3.Connection, seq: int, kind: str, time: str, incident_id: str | None, data: dict) -> FeedItem | None:
    base = {"id": f"evt-{seq}", "seq": seq, "time": time, "incident_id": incident_id}
    if kind == "incident.step":
        step = STEP_KINDS.get(str(data.get("kind")))
        text = str(data.get("text") or "").strip()
        # Only the three agents' steps: the platform logs the operator's own reads through the gateway as "human".
        agent = data.get("agent")
        return FeedItem(**base, kind=step, agent=agent, text=text) if step and text and agent in AGENTS else None
    if kind == "handoff":
        return FeedItem(**base, kind="handoff", agent=data.get("from"), to=data.get("to"),
                        text=str(data.get("summary") or ""), ref=data.get("type"))
    subject = (data.get("subject") or {}).get("id")
    if kind == "approval.requested":
        return FeedItem(**base, kind="approval_requested", agent=_creator(db, subject), to=data.get("approver_role"),
                        text=f"{subject} needs approval.", ref=data.get("approval_id"))
    if kind == "approval.decided":
        decision = data.get("decision") or {}
        verdict = {"approve": "Approved", "reject": "Rejected"}.get(str(decision.get("decision")), "Decided")
        comment = str(decision.get("comment") or "").strip()
        return FeedItem(**base, kind="approval_decided", agent=decision.get("by"),
                        text=f"{verdict} {subject}{': ' + comment if comment else '.'}", ref=data.get("approval_id"))
    if kind == "task.completed":
        return FeedItem(**base, kind="task_completed", agent=data.get("created_by"), text=_task_outcome(data),
                        ref=data.get("task_id"))
    if kind == "vendor_ticket.created":
        return FeedItem(**base, kind="ticket_opened", agent=data.get("created_by"),
                        text=str(data.get("symptom") or ""), ref=data.get("ticket_id"))
    if kind == "incident.created":
        return FeedItem(**base, kind="incident_opened", agent=data.get("assignee"), text=str(data.get("title") or ""),
                        ref=incident_id)
    return None


def agent_feed(db: sqlite3.Connection, limit: int, before: int | None = None) -> FeedPage:
    """Newest first. `before` pages back: pass the previous page's next_before."""
    marks = ", ".join("?" for _ in EVENT_TYPES)
    rows = db.execute(
        f"SELECT seq, type, time, incident_id, payload FROM vsf_events WHERE type IN ({marks}) AND seq < ? "
        "ORDER BY seq DESC LIMIT ?", (*EVENT_TYPES, before if before is not None else 2**62, limit)).fetchall()
    items = [item for seq, kind, time, incident_id, payload in rows
             if (item := _item(db, seq, kind, time, incident_id, json.loads(payload).get("data") or {}))]
    return FeedPage(items=items, next_before=rows[-1][0] if len(rows) == limit else None)
