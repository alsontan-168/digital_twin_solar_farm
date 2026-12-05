"""The workspace SQLite database: personas, agents, conversations, connectors, model ledgers and the platform inbox.

The Solar-Farm platform owns farm data. Tables an older workspace still holds from the removed simulator are
left in place and unused, so upgrading never deletes an operator's data.
"""

import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from .ai_spend import AI_SPEND_SCHEMA
from .agent_settings import SCHEMA as AGENT_SETTINGS_SCHEMA
from .platform_ledger import CLOCK_HOLD_SCHEMA, PLATFORM_SCHEMA
from .role_memory import SCHEMA as MEMORY_SCHEMA, ensure_projections, flush_projections
from .seed import RETIRED_SOURCES, WORKSPACE_ID, seed_demo
from .workspace_context import SCHEMA as CONTEXT_SCHEMA, ensure as ensure_context

SCHEMA = """
CREATE TABLE IF NOT EXISTS demo_workspace (
    id TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    mode TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS demo_personas (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES demo_workspace(id),
    label TEXT NOT NULL,
    role TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS agent_roles (
    id TEXT PRIMARY KEY,
    label TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS demo_grants (
    workspace_id TEXT NOT NULL REFERENCES demo_workspace(id),
    role TEXT NOT NULL,
    task_id TEXT NOT NULL,
    source_id TEXT NOT NULL,
    PRIMARY KEY (workspace_id, role, task_id, source_id)
);
CREATE TABLE IF NOT EXISTS farm_state (
    workspace_id TEXT PRIMARY KEY REFERENCES demo_workspace(id),
    revision INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS farm_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    workspace_id TEXT NOT NULL REFERENCES demo_workspace(id),
    kind TEXT NOT NULL,
    audience TEXT NOT NULL,
    source_id TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    entity_revision INTEGER NOT NULL,
    workspace_revision INTEGER NOT NULL,
    farm_time TEXT NOT NULL,
    wall_time TEXT NOT NULL,
    payload TEXT NOT NULL,
    UNIQUE (workspace_id, kind, entity_id, entity_revision)
);
CREATE INDEX IF NOT EXISTS event_replay ON farm_events(workspace_id, id);
"""

# Conversation replies and peer consultations are tasks in this ledger; model requests and tool attempts hang off
# their roots in platform_roots. The table keeps its original name so existing workspaces keep their history.
TASKS_SCHEMA = """
CREATE TABLE IF NOT EXISTS case_tasks (
    id TEXT PRIMARY KEY,
    case_id TEXT,
    kind TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('ready', 'running', 'waiting', 'blocked', 'done', 'cancelled')),
    record TEXT NOT NULL,
    UNIQUE (case_id, kind)
);
"""


@contextmanager
def connect(path: Path):
    with closing(sqlite3.connect(path)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        yield db


def initialize(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with connect(path) as db:
        db.execute("PRAGMA journal_mode = WAL")
        from .vsf.inbox import RUNS_SCHEMA as VSF_RUNS_SCHEMA, SCHEMA as VSF_SCHEMA
        from .vsf.state import SCHEMA as VSF_STATE_SCHEMA

        db.executescript(SCHEMA + CONTEXT_SCHEMA + TASKS_SCHEMA + PLATFORM_SCHEMA + AI_SPEND_SCHEMA + MEMORY_SCHEMA
                         + AGENT_SETTINGS_SCHEMA + VSF_SCHEMA + VSF_RUNS_SCHEMA + VSF_STATE_SCHEMA)
        allow_conversation_tasks(db)
        allow_parallel_conversation_holds(db)
        allow_model_choice(db)
        with db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM farm_state WHERE workspace_id = ?", (WORKSPACE_ID,)).fetchone() is None:
                seed_demo(db)
                db.execute("INSERT INTO farm_state VALUES (?, 1)", (WORKSPACE_ID,))
            else:
                # Repair the three IDs written by the original SOL-01 demo seed.
                db.executemany("UPDATE agent_roles SET id = ? WHERE id = ?", [
                    ("farm_manager", "farm-manager"),
                    ("platform_engineer", "platform-engineer"),
                    ("field_ops_manager", "field-ops-manager"),
                ])
                # Grants to the removed simulator's sources name nothing that exists any more.
                db.execute(f"DELETE FROM demo_grants WHERE source_id IN ({', '.join('?' for _ in RETIRED_SOURCES)})",
                           tuple(RETIRED_SOURCES))
                seed_demo(db, only_missing=True)
            ensure_context(db, WORKSPACE_ID)
            ensure_projections(db)
        flush_projections(db, path.parent)


def allow_model_choice(db: sqlite3.Connection) -> None:
    """Add the model and thinking-level columns to agent settings saved before they could be chosen."""
    missing = {"model", "effort"} - {column["name"] for column in db.execute("PRAGMA table_info(agent_settings)")}
    if not missing:
        return
    with db:
        db.execute("BEGIN IMMEDIATE")
        for name in sorted(missing):
            db.execute(f"ALTER TABLE agent_settings ADD COLUMN {name} TEXT")


def allow_parallel_conversation_holds(db: sqlite3.Connection) -> None:
    if any(column["name"] == "root_id" and column["pk"]
           for column in db.execute("PRAGMA table_info(platform_clock_hold)")):
        return
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("ALTER TABLE platform_clock_hold RENAME TO single_platform_clock_hold")
        db.execute(CLOCK_HOLD_SCHEMA)
        db.execute("INSERT INTO platform_clock_hold SELECT * FROM single_platform_clock_hold")
        db.execute("DROP TABLE single_platform_clock_hold")


def allow_conversation_tasks(db: sqlite3.Connection) -> None:
    """Rebuild an older task ledger whose rows had to belong to a simulator case."""
    if not any(column["name"] == "case_id" and column["notnull"]
               for column in db.execute("PRAGMA table_info(case_tasks)")):
        return
    # Preserve the task IDs, insertion order, and references from the existing ledgers.
    replacement = TASKS_SCHEMA.replace("case_tasks", "case_tasks_upgrade", 1)
    db.execute("PRAGMA foreign_keys = OFF")
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(replacement)
            db.execute("INSERT INTO case_tasks_upgrade SELECT * FROM case_tasks ORDER BY rowid")
            db.execute("DROP TABLE case_tasks")
            db.execute("ALTER TABLE case_tasks_upgrade RENAME TO case_tasks")
    finally:
        db.execute("PRAGMA foreign_keys = ON")
