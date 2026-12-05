"""An agent's recent platform runs: what woke it, how long it took and how it ended (Helio's Activity panel)."""

import sqlite3

from pydantic import BaseModel


class AgentRun(BaseModel):
    run_id: str
    reason: str
    incident_id: str | None
    started_at: str
    finished_at: str | None
    status: str
    error: str | None
    tool_calls: int
    cost_usd: float


class AgentRunPage(BaseModel):
    runs: list[AgentRun]


def recent_runs(db: sqlite3.Connection, role: str, limit: int) -> AgentRunPage:
    """The role's newest runs first. A run that coalesced several wakeups names each reason once."""
    rows = db.execute(
        "SELECT run_id, incident_id, started_at, finished_at, status, error, tool_calls, cost_usd FROM vsf_runs "
        "WHERE role = ? ORDER BY started_at DESC, rowid DESC LIMIT ?", (role, limit)).fetchall()
    runs = []
    for run_id, incident_id, started_at, finished_at, status, error, tool_calls, cost_usd in rows:
        reasons = [reason for (reason,) in db.execute(
            "SELECT reason FROM vsf_inbox WHERE run_id = ? ORDER BY seq, id", (run_id,))]
        runs.append(AgentRun(
            run_id=run_id, reason=", ".join(dict.fromkeys(reasons)), incident_id=incident_id, started_at=started_at,
            finished_at=finished_at, status=status, error=error, tool_calls=tool_calls, cost_usd=cost_usd))
    return AgentRunPage(runs=runs)
