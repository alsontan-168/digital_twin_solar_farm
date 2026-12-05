"""Durable per-role wakeups derived from platform events."""

import sqlite3
from dataclasses import dataclass
from typing import Literal

WakeRole = Literal["pe", "ops", "mgr", "operator"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS vsf_cursor (
    plant_id TEXT PRIMARY KEY,
    seq INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS vsf_events (
    seq INTEGER PRIMARY KEY,
    type TEXT NOT NULL,
    time TEXT NOT NULL,
    incident_id TEXT,
    payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS vsf_inbox (
    id INTEGER PRIMARY KEY,
    seq INTEGER NOT NULL,
    role TEXT NOT NULL,
    incident_id TEXT,
    reason TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'ready' CHECK (state IN ('ready', 'claimed', 'done', 'failed')),
    run_id TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    UNIQUE (seq, role, incident_id)
);
CREATE INDEX IF NOT EXISTS vsf_inbox_ready ON vsf_inbox(role, state, seq);
"""


@dataclass(frozen=True)
class Wakeup:
    """One role should look at one incident because of one event. "operator" surfaces in the UI queue."""
    role: WakeRole
    incident_id: str | None
    reason: str


@dataclass(frozen=True)
class InboxItem:
    id: int
    seq: int
    role: WakeRole
    incident_id: str | None
    reason: str
    attempts: int


def enqueue(db: sqlite3.Connection, seq: int, wakeups: list[Wakeup]) -> None:
    # NULL never equals NULL in a UNIQUE index, so plant-wide wakeups dedupe on "" instead.
    db.executemany("INSERT OR IGNORE INTO vsf_inbox(seq, role, incident_id, reason) VALUES (?, ?, ?, ?)",
                   [(seq, wake.role, wake.incident_id or "", wake.reason) for wake in wakeups])


def _item(row) -> InboxItem:
    return InboxItem(id=row["id"], seq=row["seq"], role=row["role"], incident_id=row["incident_id"] or None,
                     reason=row["reason"], attempts=row["attempts"])


def claim(db: sqlite3.Connection, role: WakeRole) -> InboxItem | None:
    """Take the oldest ready wakeup for a role."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM vsf_inbox WHERE role = ? AND state = 'ready' ORDER BY seq, id LIMIT 1",
                         (role,)).fetchone()
        if row is None:
            return None
        db.execute("UPDATE vsf_inbox SET state = 'claimed', attempts = attempts + 1 WHERE id = ?", (row["id"],))
        return _item(db.execute("SELECT * FROM vsf_inbox WHERE id = ?", (row["id"],)).fetchone())


def finish(db: sqlite3.Connection, item_id: int, state: Literal["done", "failed"]) -> None:
    with db:
        db.execute("UPDATE vsf_inbox SET state = ? WHERE id = ? AND state = 'claimed'", (state, item_id))


def release_stale(db: sqlite3.Connection) -> int:
    """On startup nothing is running, so every claimed wakeup goes back to ready."""
    with db:
        return db.execute("UPDATE vsf_inbox SET state = 'ready' WHERE state = 'claimed'").rowcount

RUNS_SCHEMA = """
CREATE TABLE IF NOT EXISTS vsf_runs (
    run_id TEXT PRIMARY KEY,
    role TEXT NOT NULL,
    inbox_id INTEGER NOT NULL,
    incident_id TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL CHECK (status IN ('running', 'done', 'failed')),
    error TEXT,
    tool_calls INTEGER NOT NULL DEFAULT 0,
    cost_usd REAL NOT NULL DEFAULT 0
);
"""


def claim_key(db: sqlite3.Connection, role: str) -> list[InboxItem]:
    """Claim the oldest ready wakeup for a role and every other ready wakeup for the same incident.

    One run handles them together, so a burst of events for one incident coalesces into one run.
    """
    with db:
        db.execute("BEGIN IMMEDIATE")
        first = db.execute("SELECT * FROM vsf_inbox WHERE role = ? AND state = 'ready' ORDER BY seq, id LIMIT 1",
                           (role,)).fetchone()
        if first is None:
            return []
        rows = db.execute("""
            UPDATE vsf_inbox SET state = 'claimed', attempts = attempts + 1
            WHERE role = ? AND incident_id = ? AND state = 'ready' RETURNING *
        """, (role, first["incident_id"])).fetchall()
        return sorted((_item(row) for row in rows), key=lambda item: (item.seq, item.id))
