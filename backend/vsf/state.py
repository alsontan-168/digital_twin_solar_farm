"""What this app remembers about platform objects: incident owners and targets, its own writes, reminders."""

import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from ..storage import connect
from .config import Role
from .events import VsfEvent
from .inbox import Wakeup

SCHEMA = """
CREATE TABLE IF NOT EXISTS vsf_incidents (
    incident_id TEXT PRIMARY KEY,
    targets TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'open',
    owner TEXT
);
CREATE TABLE IF NOT EXISTS vsf_objects (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    incident_id TEXT,
    created_by TEXT,
    payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS vsf_objects_kind ON vsf_objects(kind, incident_id);
CREATE TABLE IF NOT EXISTS vsf_reminders (
    id INTEGER PRIMARY KEY,
    role TEXT NOT NULL,
    incident_id TEXT,
    due_at TEXT NOT NULL,
    reason TEXT NOT NULL,
    fired_seq INTEGER
);
"""

CLOSED_STATUSES = frozenset({"resolved", "closed"})
ACTIVE_TASK_STATUSES = frozenset({"pending_approval", "queued", "in_progress"})
# 剧本 §2.6: recovery needs six comparable 5-minute intervals after the first full one.
CLEANING_RECHECK_MINUTES = 35
REPLACEMENT_RECHECK_MINUTES = 10
OBJECT_KEYS = {"task": "task_id", "vendor_ticket": "ticket_id", "isolation": "isolation_id"}


def covers(incident_target: str, target: str) -> bool:
    """An incident on a string covers its modules; one on a module covers only that module."""
    return target == incident_target or target.startswith(incident_target + ".")


def open_incident_covering(db: sqlite3.Connection, target: str) -> str | None:
    for row in db.execute("SELECT incident_id, targets, status FROM vsf_incidents ORDER BY incident_id"):
        if row["status"] not in CLOSED_STATUSES and any(covers(it, target) for it in json.loads(row["targets"])):
            return row["incident_id"]
    return None


class SqliteIncidentIndex:
    def __init__(self, db_path: Path):
        self.db_path = db_path

    def owner(self, incident_id: str) -> Role | None:
        with connect(self.db_path) as db:
            row = db.execute("SELECT owner FROM vsf_incidents WHERE incident_id = ?", (incident_id,)).fetchone()
            return row["owner"] if row and row["owner"] in ("pe", "ops", "mgr", "human") else None

    def open_incident_for(self, target: str) -> str | None:
        with connect(self.db_path) as db:
            return open_incident_covering(db, target)

    def author_of(self, seq: int) -> Role | None:
        # Platform events do not name the caller of a tool; routing falls back to the event's own from/agent.
        return None


def upsert_incident(db: sqlite3.Connection, incident_id: str, *, targets: list | None = None,
                    status: str | None = None, owner: str | None = None) -> None:
    db.execute("INSERT OR IGNORE INTO vsf_incidents(incident_id, owner) VALUES (?, 'pe')", (incident_id,))
    if targets:
        db.execute("UPDATE vsf_incidents SET targets = ? WHERE incident_id = ?", (json.dumps(sorted(map(str, targets))), incident_id))
    if status:
        db.execute("UPDATE vsf_incidents SET status = ? WHERE incident_id = ?", (status, incident_id))
    if owner:
        db.execute("UPDATE vsf_incidents SET owner = ? WHERE incident_id = ?", (owner, incident_id))


def upsert_object(db: sqlite3.Connection, kind: str, value: dict, created_by: str | None = None) -> None:
    identity = value.get(OBJECT_KEYS[kind])
    if not identity:
        return
    db.execute("""
        INSERT INTO vsf_objects(id, kind, incident_id, created_by, payload) VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET payload = excluded.payload, incident_id = coalesce(excluded.incident_id, incident_id),
                                      created_by = coalesce(created_by, excluded.created_by)
    """, (identity, kind, value.get("incident_id"), created_by or value.get("created_by"), json.dumps(value)))


def merge_object(db: sqlite3.Connection, kind: str, value: dict) -> None:
    """Fold a full or partial event payload (a cancel carries only id and status) into the stored record."""
    identity = value.get(OBJECT_KEYS[kind])
    row = db.execute("SELECT payload FROM vsf_objects WHERE id = ?", (identity,)).fetchone() if identity else None
    upsert_object(db, kind, {**json.loads(row["payload"]), **value} if row else value)


def schedule(db: sqlite3.Connection, role: str, incident_id: str | None, due_at: str, reason: str) -> int:
    """Keep one pending recheck per role and incident: the earliest time, carrying every reason.

    The woken role reads the incident afresh and can schedule again, so a later duplicate only costs a run.
    """
    pending = db.execute("SELECT id, due_at, reason FROM vsf_reminders WHERE fired_seq IS NULL AND role = ? "
                         "AND incident_id IS ? ORDER BY id LIMIT 1", (role, incident_id)).fetchone()
    if pending is None:
        cursor = db.execute("INSERT INTO vsf_reminders(role, incident_id, due_at, reason) VALUES (?, ?, ?, ?)",
                            (role, incident_id, due_at, reason))
        return int(cursor.lastrowid or 0)
    earliest = min(pending["due_at"], due_at, key=datetime.fromisoformat)
    reasons = pending["reason"] if reason in pending["reason"].split("\n") else f"{pending['reason']}\n{reason}"
    db.execute("UPDATE vsf_reminders SET due_at = ?, reason = ? WHERE id = ?", (earliest, reasons, pending["id"]))
    return int(pending["id"])


def fire_due_reminders(db: sqlite3.Connection, tick: VsfEvent) -> list[Wakeup]:
    """Wake each role whose recheck is due, unless its incident has closed since it was scheduled."""
    now = datetime.fromisoformat(tick.time)
    fired = []
    for row in db.execute("SELECT * FROM vsf_reminders WHERE fired_seq IS NULL ORDER BY due_at, id").fetchall():
        if datetime.fromisoformat(row["due_at"]) <= now:
            db.execute("UPDATE vsf_reminders SET fired_seq = ? WHERE id = ? AND fired_seq IS NULL", (tick.seq, row["id"]))
            status = db.execute("SELECT status FROM vsf_incidents WHERE incident_id = ?", (row["incident_id"],)).fetchone()
            if status is None or status[0] not in CLOSED_STATUSES:
                fired.append(Wakeup(row["role"], row["incident_id"], f"reminder: {row['reason']}"))
    return fired


def _later(time: str, minutes: int) -> str:
    return (datetime.fromisoformat(time) + timedelta(minutes=minutes)).isoformat()


def apply_event(db: sqlite3.Connection, event: VsfEvent) -> list[Wakeup]:
    """Fold one event into local state inside the pump's transaction; returns reminder wakeups it fires."""
    data, incident_id = event.data, event.incident_id
    if event.type == "telemetry.tick":
        return fire_due_reminders(db, event)
    if event.type == "anomaly.detected" and incident_id:
        upsert_incident(db, incident_id, targets=data.get("targets"))
    elif event.type == "incident.created" and incident_id:
        upsert_incident(db, incident_id, status=data.get("status"), owner=data.get("assignee"))
    elif event.type == "incident.updated" and incident_id:
        # recovery_observed is a hint, not a stored incident status (manual §1.5).
        status = data.get("status")
        upsert_incident(db, incident_id, status=status if status != "recovery_observed" else None, owner=data.get("assignee"))
    elif event.type == "handoff" and incident_id:
        upsert_incident(db, incident_id, owner=data.get("to"))
    elif event.type.startswith("task."):
        merge_object(db, "task", data)
    elif event.type.startswith("vendor_ticket."):
        upsert_object(db, "vendor_ticket", data)
    elif event.type.startswith("isolation.") or event.type == "module.replacement_completed":
        upsert_object(db, "isolation", data)
    if event.type == "task.completed" and data.get("type") == "robot_cleaning":
        schedule(db, "pe", incident_id, _later(data.get("completed_at") or event.time, CLEANING_RECHECK_MINUTES),
                 f"cleaning {data.get('task_id')} completed: check recovery over six comparable intervals")
    elif event.type == "module.replacement_completed":
        schedule(db, "pe", incident_id, _later(event.time, REPLACEMENT_RECHECK_MINUTES),
                 f"module replaced under {data.get('isolation_id')}: check recovery at the next comparable interval")
    return []


def record_write(db: sqlite3.Connection, role: str, tool: str, args: dict, result: dict) -> None:
    """Remember what a successful write created, before its event arrives."""
    if not result.get("ok") or not isinstance(result.get("data"), dict):
        return
    data = result["data"]
    if tool == "create_incident" and data.get("incident_id"):
        upsert_incident(db, data["incident_id"], targets=data.get("targets") or args.get("targets"),
                        status=data.get("status") or "open", owner=data.get("assignee") or args.get("assignee") or role)
    elif tool == "handoff" and args.get("incident_id"):
        upsert_incident(db, args["incident_id"], owner=args.get("to"))
    elif tool == "create_task":
        # The key lets a retried write through the duplicate guard; the platform answers it with the same task.
        upsert_object(db, "task", {**data, "_idempotency_key": args.get("idempotency_key")}, role)
    elif tool == "create_vendor_ticket":
        upsert_object(db, "vendor_ticket", data, role)
    elif tool in ("request_isolation", "decide_isolation", "complete_module_replacement"):
        upsert_object(db, "isolation", data, role)
