"""Model window, long-context pricing and spend caps (2026-12-04: the user removed the dollar caps)."""

from datetime import UTC, datetime

import pytest

from backend.ai_spend import accounted_usage, reservation_charge, reserve_workspace, settle_workspace
from backend.platform_config import DiagnosisHalt, PlatformLimits
from backend.platform_ledger import check_case_reservation, check_start_budget
from backend.storage import connect, initialize


def test_limits_use_the_measured_window():
    # The CLI Proxy accepted 899,891 input tokens of gpt-6.2-sol and refused 939,931 (context_too_large).
    limits = PlatformLimits()
    assert (limits.context_window, limits.input_target, limits.input_budget) == (1_050_000, 922_000, 922_000)


def test_input_past_272k_is_priced_at_the_long_context_rate():
    limits = PlatformLimits()
    assert accounted_usage(limits, 200_000, 1_000, 201_000) == 200_000 * 15 + 1_000 * 90
    assert accounted_usage(limits, 300_000, 1_000, 301_000) == 300_000 * 30 + 1_000 * 135
    assert reservation_charge(limits, 300_000, 3_200) == (300_000 + 2_048) * 30 + 3_200 * 135
    assert limits.pricing_version == "cli-proxy-conservative-ceiling-v3"


def test_no_spend_cap_unless_configured(monkeypatch):
    assert (PlatformLimits().case_microusd, PlatformLimits().workspace_microusd) == (None, None)
    monkeypatch.setenv("SOLAR_PLATFORM_WORKSPACE_MICROUSD", "25000000")
    assert PlatformLimits.configured().workspace_microusd == 25_000_000
    with pytest.raises(ValueError):
        PlatformLimits(case_microusd=-1)


def test_uncapped_workspace_keeps_reserving_past_old_marks_and_overruns(tmp_path):
    db_path = tmp_path / "farm.sqlite3"
    initialize(db_path)
    now, limits = datetime.now(UTC), PlatformLimits()
    with connect(db_path) as db, db:
        # A day pinned at the old USD 25 cap, already USD 30 spent, and a request billed past its reservation.
        db.execute("INSERT INTO workspace_ai_daily_caps VALUES ('w', ?, 25000000)", (now.date().isoformat(),))
        reserve_workspace(db, "w", "run-1", 1, limits, 1_000_000, now)
        settle_workspace(db, "w", "run-1", 1, 30_000_000)
        reserve_workspace(db, "w", "run-2", 1, limits, 9_000_000, now)
        assert db.execute("SELECT count(*) FROM workspace_ai_requests").fetchone()[0] == 2
    remaining = {"case_starts_remaining": 1, "case_requests_remaining": 1, "case_tools_remaining": 1,
                 "case_ai_microusd_remaining": None, "workspace_today_ai_microusd_remaining": None}
    with connect(db_path) as db:
        check_case_reservation(remaining, 50_000_000)
        check_start_budget(db, "w", "budget", remaining, limits, now, required=50_000_000)


def test_a_configured_workspace_cap_still_refuses(tmp_path):
    db_path = tmp_path / "farm.sqlite3"
    initialize(db_path)
    limits, now = PlatformLimits(workspace_microusd=2_000_000), datetime.now(UTC)
    with connect(db_path) as db, db, pytest.raises(DiagnosisHalt) as refused:
        reserve_workspace(db, "w", "run-1", 1, limits, 3_000_000, now)
    assert refused.value.code == "workspace_limit"
