"""Durable specialist tasks and their settlement in the Operations ledger."""

import json

from .peer_contracts import AssigneeAccount, PeerResult, PeerTask
from .platform_config import DiagnosisHalt
from .platform_ledger import observed, terminate_root

PEER_KIND = "peer_consultation"
PEER_SCHEMA = """
CREATE TABLE IF NOT EXISTS peer_consultations (
    task_id TEXT PRIMARY KEY REFERENCES case_tasks(id),
    root_task_id TEXT NOT NULL REFERENCES case_tasks(id),
    origin_message_id TEXT NOT NULL REFERENCES conversation_turns(id),
    logical_key TEXT NOT NULL,
    account TEXT
);
CREATE INDEX IF NOT EXISTS peer_root_tasks ON peer_consultations(root_task_id);
CREATE INDEX IF NOT EXISTS peer_logical_tasks ON peer_consultations(logical_key);
"""
SELECT = """
    SELECT p.*, t.record, t.state FROM peer_consultations p JOIN case_tasks t ON p.task_id = t.id
"""


def peer_task(row):
    return PeerTask.model_validate_json(row["record"])


def tree_results(db, root_task_id):
    return [result(db, row) for row in db.execute(
        SELECT + " WHERE p.root_task_id = ? ORDER BY p.rowid", (root_task_id,),
    )]


def result(db, row):
    return PeerResult(
        task=peer_task(row), runtime_observed=observed(db, row["task_id"]),
        assignee_account=AssigneeAccount.model_validate_json(row["account"]) if row["account"] else None,
    )


def require_peer_active(db, task):
    row = db.execute(SELECT + " WHERE p.task_id = ? AND t.state = 'running'", (task.id,)).fetchone()
    if row is None:
        raise DiagnosisHalt("superseded", "The specialist task is no longer active.")
    if not db.execute(
        "SELECT 1 FROM case_tasks WHERE id = ? AND state = 'running'", (task.parent_task_id,),
    ).fetchone():
        raise DiagnosisHalt("superseded", "The specialist's parent task has ended.")
    return row


def insert_peer(db, task, origin_message_id, key, budget_id, limits):
    db.execute("INSERT INTO case_tasks VALUES (?, NULL, ?, ?, ?)",
               (task.id, PEER_KIND, task.state, task.model_dump_json()))
    db.execute("INSERT INTO peer_consultations VALUES (?, ?, ?, ?, NULL)",
               (task.id, task.root_task_id, origin_message_id, key))
    controls = json.dumps({
        "root_model_limit": limits.root_turns, "root_tool_limit": limits.root_tools, "root_seconds": limits.root_seconds,
    })
    db.execute("INSERT INTO platform_roots VALUES (?, ?, ?, ?, ?, ?, ?, NULL, NULL)", (
        task.id, task.id, db.execute("SELECT workspace_id FROM conversation_turns WHERE id = ?",
                                     (origin_message_id,)).fetchone()[0],
        budget_id, task.started_at.isoformat(), PEER_KIND, controls,
    ))


def finish_peer(db, task, code, detail, account=None, *, cancel_interrupted=False):
    state = {"validated": "done", "stopped": "cancelled", "superseded": "cancelled",
             "paused": "cancelled"}.get(code, "blocked")
    task = task.model_copy(update={"state": state, "code": code, "detail": detail, "revision": task.revision + 1})
    changed = db.execute('''
        UPDATE case_tasks SET state = ?, record = ? WHERE id = ? AND (state = 'running' OR (?
            AND state = 'blocked' AND json_extract(record, '$.code') = 'interrupted'))
    ''', (task.state, task.model_dump_json(), task.id, cancel_interrupted)).rowcount
    if not changed:
        return None, []
    if account is not None:
        db.execute("UPDATE peer_consultations SET account = ? WHERE task_id = ?", (account.model_dump_json(), task.id))
        db.execute("UPDATE platform_roots SET partial_output = NULL WHERE id = ?", (task.id,))
    return task, terminate_root(db, task.id, code)


def active_peers(db, root_task_id, *, include_interrupted=False):
    return [peer_task(row) for row in db.execute(
        SELECT + ''' WHERE p.root_task_id = ? AND (t.state = 'running'
            OR (? AND t.state = 'blocked' AND json_extract(t.record, '$.code') = 'interrupted'))
            ORDER BY p.rowid DESC''', (root_task_id, include_interrupted),
    )]
