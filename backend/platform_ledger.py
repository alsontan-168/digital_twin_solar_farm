import json
from typing import Any
from dataclasses import replace
from datetime import UTC, datetime

from .ai_spend import (
    check_workspace_breach, pin_workspace_cap, reservation_charge, reserve_workspace, settle_workspace,
    workspace_cap, workspace_spent,
)
from .supabase_contracts import READ_SUPABASE
from .platform_config import DiagnosisHalt, PlatformLimits
from .platform_contracts import PlatformObserved, PlatformRequest, PlatformToolActivity

CLOCK_HOLD_SCHEMA = """
CREATE TABLE IF NOT EXISTS platform_clock_hold (
    workspace_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    root_id TEXT NOT NULL REFERENCES platform_roots(id),
    PRIMARY KEY (workspace_id, root_id)
);
"""

PLATFORM_SCHEMA = """
CREATE TABLE IF NOT EXISTS platform_roots (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES case_tasks(id),
    workspace_id TEXT NOT NULL,
    budget_id TEXT NOT NULL,
    started_at TEXT NOT NULL,
    playbook TEXT NOT NULL,
    controls TEXT NOT NULL,
    outcome TEXT,
    partial_output TEXT
);
CREATE INDEX IF NOT EXISTS platform_task_roots ON platform_roots(task_id);
CREATE INDEX IF NOT EXISTS platform_budget_roots ON platform_roots(workspace_id, budget_id);
CREATE TABLE IF NOT EXISTS platform_requests (
    root_id TEXT NOT NULL REFERENCES platform_roots(id),
    number INTEGER NOT NULL,
    accounted INTEGER NOT NULL,
    record TEXT NOT NULL,
    PRIMARY KEY (root_id, number)
);
CREATE TABLE IF NOT EXISTS platform_tool_attempts (
    root_id TEXT NOT NULL REFERENCES platform_roots(id),
    number INTEGER NOT NULL,
    record TEXT NOT NULL,
    PRIMARY KEY (root_id, number)
);
CREATE TABLE IF NOT EXISTS case_policy_caps (
    budget_id TEXT NOT NULL,
    ceiling TEXT NOT NULL,
    amount INTEGER NOT NULL,
    PRIMARY KEY (budget_id, ceiling)
);
""" + CLOCK_HOLD_SCHEMA


def observed(db, task_id: str) -> PlatformObserved | None:
    root = db.execute("""
        SELECT * FROM platform_roots WHERE task_id = ? ORDER BY rowid DESC LIMIT 1
    """, (task_id,)).fetchone()
    if root is None:
        return None
    roots = db.execute("SELECT * FROM platform_roots WHERE task_id = ? ORDER BY rowid", (task_id,)).fetchall()
    requests, tools, prior_outputs = [], [], []
    for attempt in roots:
        requests.extend(PlatformRequest.model_validate_json(row[0]) for row in db.execute(
            "SELECT record FROM platform_requests WHERE root_id = ? ORDER BY number", (attempt["id"],),
        ))
        tools.extend(PlatformToolActivity.model_validate_json(row[0]) for row in db.execute(
            "SELECT record FROM platform_tool_attempts WHERE root_id = ? ORDER BY number", (attempt["id"],),
        ))
        if original_output := json.loads(attempt["controls"]).get("pre_correction_output"):
            if original_output != attempt["partial_output"]:
                prior_outputs.append(original_output)
        if attempt["id"] != root["id"] and attempt["partial_output"]:
            prior_outputs.append(attempt["partial_output"])
    if len(roots) > 1:
        requests = [item.model_copy(update={"number": number}) for number, item in enumerate(requests, 1)]
        tools = [item.model_copy(update={"number": number}) for number, item in enumerate(tools, 1)]
    return PlatformObserved(
        requests=requests, tools=tools, playbook=root["playbook"], partial_output=root["partial_output"],
        prior_partial_outputs=prior_outputs,
        accounted_microusd=sum(item.accounted_microusd for item in requests),
        unconfirmed_microusd=sum(item.accounted_microusd for item in requests if item.usage is None),
        **json.loads(roots[0]["controls"]),
    )


def configured_case_caps(limits) -> dict[str, int | None]:
    return {"case_starts": limits.case_starts, "case_turns": limits.case_turns, "case_tools": limits.case_tools,
            "case_ai_microusd": limits.case_microusd}


def case_caps(db, budget_id, limits) -> dict[str, int | None]:
    """The case's pinned allowances. With no configured dollar cap the case has none, whatever was pinned."""
    caps = configured_case_caps(limits)
    caps.update((row["ceiling"], row["amount"]) for row in db.execute(
        "SELECT ceiling, amount FROM case_policy_caps WHERE budget_id = ?", (budget_id,),
    ) if row["ceiling"] in caps and not (row["ceiling"] == "case_ai_microusd" and limits.case_microusd is None))
    return caps


def balances(db, workspace_id, budget_id, limits: PlatformLimits, now: datetime) -> dict[str, Any]:
    """Remaining allowances; a dollar allowance is None when no cap is configured."""
    args = (workspace_id, budget_id)
    requests, spent = db.execute("""
        SELECT count(*), coalesce(sum(accounted), 0)
        FROM platform_requests r JOIN platform_roots p ON p.id = r.root_id
        WHERE p.workspace_id = ? AND p.budget_id = ?
    """, args).fetchone()
    starts = db.execute("""
        SELECT count(DISTINCT task_id) FROM platform_roots
        WHERE workspace_id = ? AND budget_id = ? AND playbook <> 'peer_consultation'
    """, args).fetchone()[0]
    tools = db.execute("""
        SELECT count(*) FROM platform_tool_attempts t JOIN platform_roots p ON p.id = t.root_id
        WHERE p.workspace_id = ? AND p.budget_id = ?
    """, args).fetchone()[0]
    caps = case_caps(db, budget_id, limits)
    day = now.astimezone(UTC).date().isoformat()
    cap = workspace_cap(db, workspace_id, day, limits)
    workspace_remaining = None if cap is None else cap - workspace_spent(db, workspace_id, day)
    case_ai = caps["case_ai_microusd"]
    return {
        "case_starts_remaining": caps["case_starts"] - starts,
        "case_requests_remaining": caps["case_turns"] - requests,
        "case_tools_remaining": caps["case_tools"] - tools,
        "case_ai_microusd_remaining": None if case_ai is None else case_ai - spent,
        "workspace_today_ai_microusd_remaining": workspace_remaining,
    }


def check_case_breach(db, workspace_id, budget_id, limits):
    """A request billed past its reservation stops a capped case; an uncapped case only records it."""
    if limits.case_microusd is None:
        return
    row = db.execute("""
        SELECT 1 FROM platform_requests r JOIN platform_roots p ON p.id = r.root_id
        WHERE p.workspace_id = ? AND p.budget_id = ?
            AND (json_extract(r.record, '$.usage_over_reserve') OR r.accounted > json_extract(r.record, '$.reserved_microusd'))
        LIMIT 1
    """, (workspace_id, budget_id)).fetchone()
    if row:
        raise DiagnosisHalt("usage_over_reserve", "Case AI spending is blocked after a provider usage breach.")


def remaining_attempt_limits(db, task, limits, now, *, tree_tools=False):
    original = db.execute("SELECT controls FROM platform_roots WHERE task_id = ? ORDER BY rowid LIMIT 1",
                          (task.id,)).fetchone()
    if not original:
        return limits, False
    budget = json.loads(original["controls"])
    turns, tools, seconds = db.execute("""
        SELECT coalesce(sum((SELECT count(*) FROM platform_requests WHERE root_id = p.id)), 0),
               coalesce(sum((SELECT count(*) FROM platform_tool_attempts WHERE root_id = p.id)), 0),
               coalesce(sum(json_extract(p.controls, '$.elapsed_reasoning_seconds')), 0)
        FROM platform_roots p WHERE task_id = ?
    """, (task.id,)).fetchone()
    turns = min(limits.root_turns, budget["root_model_limit"]) - turns
    tools = min(limits.root_tools, budget["root_tool_limit"]) - tools
    seconds = min(limits.root_seconds, budget["root_seconds"]) - seconds
    if task.deadline:
        time_until_deadline = (task.deadline - now).total_seconds()
        if time_until_deadline <= 0:
            raise DiagnosisHalt("timeout", "The original case step deadline elapsed before Resume.")
        seconds = min(seconds, time_until_deadline)
    if min(turns, tools, seconds) <= 0:
        raise DiagnosisHalt("root_limit", "The original task request, tool or reasoning-time allowance is exhausted.")
    # Chat's gateway counts the full original tree, including interrupted
    # attempts and children. Other gateways count the current attempt only.
    if tree_tools:
        tools = min(limits.root_tools, budget['root_tool_limit'])
    return replace(limits, root_turns=turns, root_tools=tools, root_seconds=seconds), True


def record_elapsed(db, task_id):
    root = db.execute("SELECT id, controls, started_at FROM platform_roots WHERE task_id = ? AND outcome IS NULL",
                      (task_id,)).fetchone()
    if root is None:
        return
    limit = json.loads(root["controls"])["root_seconds"]
    elapsed = (datetime.now(UTC) - datetime.fromisoformat(root["started_at"])).total_seconds()
    db.execute("UPDATE platform_roots SET controls = json_set(controls, '$.elapsed_reasoning_seconds', ?) WHERE id = ?",
               (min(limit, elapsed) if elapsed >= 0 else limit, root["id"]))


class CaseReservationRefusal(DiagnosisHalt):
    def __init__(self, required_microusd, detail="The next request would exceed the case AI allowance."):
        super().__init__("case_limit", detail)
        self.required_microusd = required_microusd


def check_case_reservation(remaining, amount):
    if remaining["case_ai_microusd_remaining"] is not None and amount > remaining["case_ai_microusd_remaining"]:
        raise CaseReservationRefusal(amount)


def spend_step_allowance(db, root_id, allowance):
    """Persist the single retry or output correction across attempts of a step."""
    key = f'$.{allowance}'
    return bool(db.execute('''
        UPDATE platform_roots AS active SET controls = json_set(controls, ?, 1)
        WHERE id = ? AND outcome IS NULL AND NOT EXISTS (
            SELECT 1 FROM platform_roots prior WHERE prior.task_id = active.task_id
            AND json_extract(prior.controls, ?) = 1
        )
    ''', (key, root_id, key)).rowcount)


def check_start_budget(db, workspace_id, budget_id, remaining, limits, now, *, resuming=False, required=None):
    check_case_breach(db, workspace_id, budget_id, limits)
    check_workspace_breach(db, workspace_id, now.date().isoformat(), limits)
    if (remaining["case_starts_remaining"] <= 0 and not resuming) or remaining["case_requests_remaining"] <= 0:
        raise DiagnosisHalt("case_limit", "The original case execution allowance is exhausted.")
    check_case_tools(remaining)
    if limits.root_tools <= 0:
        raise DiagnosisHalt("tool_limit", "The original diagnostic tool-attempt allowance is exhausted.")
    case_ai, workspace = remaining["case_ai_microusd_remaining"], remaining["workspace_today_ai_microusd_remaining"]
    if case_ai is not None and case_ai <= 0:
        raise CaseReservationRefusal(required or reservation_charge(limits, 0, limits.response_reserve),
                                     "The original case AI allowance is exhausted.")
    if workspace is not None and workspace <= 0:
        raise DiagnosisHalt("workspace_limit", "Today's workspace AI allowance is exhausted.")
    if required is not None:
        check_case_reservation(remaining, required)
        if workspace is not None and required > workspace:
            raise DiagnosisHalt("workspace_limit", "The next request would exceed today's workspace AI allowance.")


def check_start(db, workspace_id, budget_id, remaining, limits, now, *, resuming=False, required=None):
    # Set the lifetime allowance on the first execution decision. Subsequent
    # deployment defaults apply to new cases and new UTC days.
    db.executemany("INSERT OR IGNORE INTO case_policy_caps VALUES (?, ?, ?)",
                   ((budget_id, key, value) for key, value in configured_case_caps(limits).items() if value is not None))
    pin_workspace_cap(db, workspace_id, now.astimezone(UTC).date().isoformat(), limits)
    check_start_budget(db, workspace_id, budget_id, remaining, limits, now, resuming=resuming, required=required)
    # An inspection order yields its inference root while the job is pending.
    # Use one terminal task outcome per executed order and place it when the
    # result committed, even when other steps ran after that order was booked.
    # Both timestamp sources are UTC. Normalize their suffixes without losing precision.
    outcomes = db.execute("""
        WITH steps AS (
            SELECT r.rowid AS sequence, r.playbook,
                   CASE WHEN r.playbook = 'inspection_order'
                        THEN json_extract(t.record, '$.last_outcome.code') ELSE r.outcome END AS outcome,
                   CASE WHEN r.playbook = 'inspection_order'
                        THEN json_extract(t.record, '$.last_outcome.recorded_at') ELSE r.started_at END AS occurred_at
            FROM platform_roots r
            LEFT JOIN case_tasks t ON t.id = r.task_id AND r.playbook = 'inspection_order'
            WHERE r.workspace_id = ? AND r.budget_id = ? AND r.playbook <> 'peer_consultation'
              AND NOT (r.outcome IS 'interrupted' AND json_extract(r.controls, '$.restart_interrupted') IS 1)
              AND (r.playbook <> 'inspection_order'
                   OR (t.state IN ('done', 'blocked') AND r.rowid = (
                       SELECT max(prior.rowid) FROM platform_roots prior WHERE prior.task_id = r.task_id
                   )))
        )
        SELECT outcome FROM steps WHERE outcome IN (
            'validated', 'missing_input', 'invalid_output', 'provider_refusal', 'provider_unavailable',
            'context_limit', 'output_limit', 'timeout', 'root_limit', 'tool_limit', 'repeat_limit',
            'out_of_scope', 'interrupted', 'provider_error'
        ) OR (playbook IN ('manager_decision', 'inspection_order', 'inspection_interpretation', 'inspection_synthesis')
              AND outcome NOT IN ('validated', 'stopped', 'superseded', 'paused', 'case_hold',
                                  'case_limit', 'workspace_limit', 'usage_over_reserve'))
        ORDER BY replace(rtrim(occurred_at, 'Z'), '+00:00', '') DESC, sequence DESC LIMIT ?
    """, (workspace_id, budget_id, limits.consecutive_failures)).fetchall()
    if len(outcomes) == limits.consecutive_failures and all(row[0] != "validated" for row in outcomes):
        raise DiagnosisHalt("failure_breaker", "Consecutive unsuccessful case steps require operator review.")


def reserve_request(db, scope, limits, receipt: PlatformRequest):
    now = datetime.now(UTC)
    remaining = balances(db, scope.workspace_id, scope.budget_id, limits, now)
    original_next = db.execute("SELECT count(*) + 1 FROM platform_requests WHERE root_id = ?",
                               (scope.root_id,)).fetchone()[0]
    if receipt.number != original_next or original_next > limits.root_turns:
        raise DiagnosisHalt("root_limit", "The original diagnostic model-turn allowance is exhausted.")
    if remaining["case_requests_remaining"] <= 0:
        raise DiagnosisHalt("case_limit", "The original case model-request allowance is exhausted.")
    if original_next == 1:
        check_case_tools(remaining)
    check_case_breach(db, scope.workspace_id, scope.budget_id, limits)
    check_case_reservation(remaining, receipt.reserved_microusd)
    reserve_workspace(db, scope.workspace_id, scope.root_id, receipt.number, limits, receipt.reserved_microusd, now)
    db.execute("INSERT INTO platform_requests VALUES (?, ?, ?, ?)", (
        scope.root_id, receipt.number, receipt.accounted_microusd, receipt.model_dump_json(),
    ))


def update_request(db, scope, receipt: PlatformRequest):
    db.execute("""
        UPDATE platform_requests SET accounted = ?, record = ? WHERE root_id = ? AND number = ?
    """, (receipt.accounted_microusd, receipt.model_dump_json(), scope.root_id, receipt.number))
    if receipt.usage is not None:
        settle_workspace(db, scope.workspace_id, scope.root_id, receipt.number, receipt.accounted_microusd,
                         breached=receipt.usage_over_reserve)


def check_case_tools(remaining):
    if remaining["case_tools_remaining"] <= 0:
        raise DiagnosisHalt("case_limit", "The original case tool-attempt allowance is exhausted.")


def next_tool_number(db, root_id):
    return db.execute("SELECT count(*) + 1 FROM platform_tool_attempts WHERE root_id = ?", (root_id,)).fetchone()[0]


def check_next_tool(db, scope, limits):
    number = next_tool_number(db, scope.root_id)
    tree_id = getattr(scope, "tool_tree_id", None)
    tree_count = number - 1
    if tree_id:
        tree_count = db.execute("""
            SELECT count(*) FROM platform_tool_attempts a JOIN platform_roots p ON p.id = a.root_id
            WHERE p.task_id = (SELECT task_id FROM platform_roots WHERE id = ?)
            OR p.task_id IN (SELECT task_id FROM peer_consultations
                             WHERE root_task_id = (SELECT task_id FROM platform_roots WHERE id = ?))
        """, (tree_id, tree_id)).fetchone()[0]
    if tree_count >= limits.root_tools:
        raise DiagnosisHalt("tool_limit", "The original diagnostic tool-attempt allowance is exhausted.")
    check_case_tools(balances(db, scope.workspace_id, scope.budget_id, limits, datetime.now(UTC)))
    return number


def begin_tool(db, scope, limits, operation: str) -> PlatformToolActivity:
    now = datetime.now(UTC)
    number = check_next_tool(db, scope, limits)
    attempt = PlatformToolActivity(number=number, operation=operation[:80], status="running", recorded_at=now)
    db.execute("INSERT INTO platform_tool_attempts VALUES (?, ?, ?)",
               (scope.root_id, number, attempt.model_dump_json()))
    return attempt


def update_tool(db, root_id, attempt: PlatformToolActivity):
    db.execute("UPDATE platform_tool_attempts SET record = ? WHERE root_id = ? AND number = ?",
               (attempt.model_dump_json(), root_id, attempt.number))


def end_open_tools(db, task_id, code):
    rows = db.execute("""
        SELECT t.root_id, t.record FROM platform_tool_attempts t
        JOIN platform_roots r ON r.id = t.root_id WHERE r.task_id = ? AND r.outcome IS NULL
            AND json_extract(t.record, '$.status') = 'running'
    """, (task_id,)).fetchall()
    cancelled = []
    for row in rows:
        tool = PlatformToolActivity.model_validate_json(row["record"])
        tool.status = "cancelled"
        tool.code = code
        tool.detail = "The diagnostic ended before this read returned."
        if code == "source_revoked" and tool.operation == READ_SUPABASE:
            tool.status = "failed"
            tool.detail = "The grant changed before the connector read returned. Its result is unconfirmed."
        update_tool(db, row["root_id"], tool)
        cancelled.append(tool)
    return cancelled


def save_task(db, task):
    db.execute("UPDATE case_tasks SET state = ?, record = ? WHERE id = ?",
               (task.state, task.model_dump_json(), task.id))


def terminate_root(db, task_id, code):
    cancelled = end_open_tools(db, task_id, code)
    db.execute("DELETE FROM platform_clock_hold WHERE root_id IN (SELECT id FROM platform_roots WHERE task_id = ?)",
               (task_id,))
    db.execute("UPDATE platform_roots SET outcome = ? WHERE task_id = ? AND outcome IS NULL", (code, task_id))
    return cancelled
