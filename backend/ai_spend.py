"""Shared real-AI reservations. Simulated work never enters this ledger."""

from datetime import UTC, datetime

from .platform_config import DiagnosisHalt, PlatformLimits

AI_SPEND_SCHEMA = """
CREATE TABLE IF NOT EXISTS workspace_ai_requests (
    workspace_id TEXT NOT NULL,
    execution_id TEXT NOT NULL,
    number INTEGER NOT NULL,
    utc_day TEXT NOT NULL,
    pricing_version TEXT NOT NULL,
    reserved INTEGER NOT NULL,
    accounted INTEGER NOT NULL,
    usage_confirmed INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (workspace_id, execution_id, number)
);
CREATE INDEX IF NOT EXISTS workspace_ai_requests_day ON workspace_ai_requests(workspace_id, utc_day);
CREATE TABLE IF NOT EXISTS workspace_ai_daily_caps (
    workspace_id TEXT NOT NULL,
    utc_day TEXT NOT NULL,
    microusd INTEGER NOT NULL,
    PRIMARY KEY (workspace_id, utc_day)
);
CREATE TABLE IF NOT EXISTS workspace_ai_breaches (
    workspace_id TEXT NOT NULL,
    execution_id TEXT NOT NULL,
    number INTEGER NOT NULL,
    PRIMARY KEY (workspace_id, execution_id, number),
    FOREIGN KEY (workspace_id, execution_id, number)
        REFERENCES workspace_ai_requests(workspace_id, execution_id, number)
);
"""


def workspace_spent(db, workspace_id: str, day: str) -> int:
    return db.execute("""
        SELECT coalesce(sum(accounted), 0) FROM workspace_ai_requests WHERE workspace_id = ? AND utc_day = ?
    """, (workspace_id, day)).fetchone()[0]


def workspace_cap(db, workspace_id, day, limits) -> int | None:
    """Today's cap, pinned at the day's first request; None when the deployment sets no cap."""
    if limits.workspace_microusd is None:
        return None
    row = db.execute("SELECT microusd FROM workspace_ai_daily_caps WHERE workspace_id = ? AND utc_day = ?",
                     (workspace_id, day)).fetchone()
    return row[0] if row else limits.workspace_microusd


def pin_workspace_cap(db, workspace_id, day, limits):
    if limits.workspace_microusd is None:
        return
    db.execute("INSERT OR IGNORE INTO workspace_ai_daily_caps VALUES (?, ?, ?)",
               (workspace_id, day, limits.workspace_microusd))


def check_workspace_breach(db, workspace_id: str, day: str, limits: PlatformLimits):
    """A request billed past its reservation stops a capped day's spending; an uncapped day only records it."""
    if limits.workspace_microusd is None:
        return
    row = db.execute("""
        SELECT 1 FROM workspace_ai_requests r
        LEFT JOIN workspace_ai_breaches b USING (workspace_id, execution_id, number)
        WHERE r.workspace_id = ? AND r.utc_day = ? AND (r.accounted > r.reserved OR b.number IS NOT NULL)
        LIMIT 1
    """, (workspace_id, day)).fetchone()
    if row:
        raise DiagnosisHalt("usage_over_reserve", "Today's workspace AI spending is blocked after a provider usage breach.")


def reserve_workspace(db, workspace_id, execution_id, number, limits: PlatformLimits, amount, now: datetime):
    day = now.astimezone(UTC).date().isoformat()
    pin_workspace_cap(db, workspace_id, day, limits)
    check_workspace_breach(db, workspace_id, day, limits)
    cap = workspace_cap(db, workspace_id, day, limits)
    if cap is not None and amount > cap - workspace_spent(db, workspace_id, day):
        raise DiagnosisHalt("workspace_limit", "The next request would exceed today's workspace AI allowance.")
    db.execute("INSERT INTO workspace_ai_requests VALUES (?, ?, ?, ?, ?, ?, ?, 0)", (
        workspace_id, execution_id, number, day, limits.pricing_stamp, amount, amount,
    ))


def settle_workspace(db, workspace_id, execution_id, number, accounted, *, breached=False):
    key = (workspace_id, execution_id, number)
    row = db.execute("""
        UPDATE workspace_ai_requests SET accounted = ?, usage_confirmed = 1
        WHERE workspace_id = ? AND execution_id = ? AND number = ? AND usage_confirmed = 0
        RETURNING reserved
    """, (accounted, *key)).fetchone()
    if row and (breached or accounted > row["reserved"]):
        db.execute("INSERT OR IGNORE INTO workspace_ai_breaches VALUES (?, ?, ?)", key)
        return True
    return False


def rates(limits, input_tokens) -> tuple[int, int]:
    """Microdollars per input and output token: the long-context rates once input passes the threshold."""
    if input_tokens > limits.long_context_tokens:
        return limits.long_input_usd_per_million, limits.long_output_usd_per_million
    return limits.input_usd_per_million, limits.output_usd_per_million


def reservation_charge(limits, input_ceiling, output_ceiling):
    input_rate, output_rate = rates(limits, input_ceiling + limits.safety_margin)
    return (input_ceiling + limits.safety_margin) * input_rate + output_ceiling * output_rate


def accounted_usage(limits, input_tokens, output_tokens, total_tokens):
    if (input_tokens is None or input_tokens <= 0 or output_tokens is None or output_tokens < 0
            or total_tokens != input_tokens + output_tokens):
        return None
    input_rate, output_rate = rates(limits, input_tokens)
    return input_tokens * input_rate + output_tokens * output_rate
