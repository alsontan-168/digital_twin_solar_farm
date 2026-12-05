"""The conversation context every chat turn is keyed to.

The Solar-Farm platform owns farm time. This workspace keeps only an opaque `run_id` and a `context_epoch`
so stored conversations, task ledgers and the browser agree on which transcript is current. Turn times are
wall-clock UTC; a reply quotes platform times from its tool results.
"""

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

SCHEMA = """
CREATE TABLE IF NOT EXISTS workspace_context (
    workspace_id TEXT PRIMARY KEY REFERENCES demo_workspace(id),
    run_id TEXT NOT NULL,
    context_epoch INTEGER NOT NULL
);
"""


@dataclass(frozen=True)
class ChatClock:
    run_id: str
    context_epoch: int
    farm_time: datetime = field(default_factory=lambda: datetime.now(UTC))


def ensure(db: sqlite3.Connection, workspace_id: str) -> None:
    """Create the context once. An older workspace keeps the run and epoch its transcripts were written under."""
    if db.execute("SELECT 1 FROM workspace_context WHERE workspace_id = ?", (workspace_id,)).fetchone():
        return
    legacy = db.execute(
        "SELECT run_id, context_epoch FROM replay_clock WHERE workspace_id = ?", (workspace_id,),
    ).fetchone() if db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'replay_clock'").fetchone() else None
    run_id, epoch = (legacy["run_id"], legacy["context_epoch"]) if legacy else (uuid4().hex, 1)
    db.execute("INSERT INTO workspace_context VALUES (?, ?, ?)", (workspace_id, run_id, epoch))


# The farm clock chat is stamped with: the platform's (vsf/farm_clock.py) while the app runs against it, else wall time.
_farm_now: Callable[[], datetime | None] = lambda: None


def use_farm_clock(source: Callable[[], datetime | None]) -> Callable[[], None]:
    """Stamp chat with `source` (None means no reading yet: wall time). Returns the call that undoes it."""
    global _farm_now
    previous, _farm_now = _farm_now, source

    def restore() -> None:
        global _farm_now
        _farm_now = previous
    return restore


def read_clock(db: sqlite3.Connection, workspace_id: str) -> ChatClock:
    row = db.execute("SELECT run_id, context_epoch FROM workspace_context WHERE workspace_id = ?", (workspace_id,)).fetchone()
    return ChatClock(row["run_id"], row["context_epoch"], _farm_now() or datetime.now(UTC))


def transaction(path: Path, workspace_id: str, operation):
    """Run one write with the current context, serialized by SQLite's write lock."""
    from .storage import connect

    with connect(path) as db, db:
        db.execute("BEGIN IMMEDIATE")
        return operation(db, read_clock(db, workspace_id))
