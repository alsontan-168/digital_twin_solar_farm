"""Scenario skills: one per role and situation, written from the platform's call flow (剧本 §2–§8)."""

import json
import re

from backend.agent_definitions import definitions, skill
from backend.storage import connect, initialize
from backend.vsf.config import AGENT_ROLES
from backend.vsf.inbox import Wakeup
from backend.vsf.runtime import RoleRuntime
from backend.vsf.skills import SCENARIOS, latest_recovery, scenarios, skill_for
from backend.vsf.tools import LOCAL_TOOLS, PLATFORM_ROLE_TOOLS
from tests.test_operations import answer
from tests.test_vsf_runtime import LIMITS, call, outputs, provider, pump_until, run_once, settings_for, user_text
from tests.vsf_backend import start_vsf_backend

PE, OPS, MGR = "platform_engineer", "field_ops_manager", "farm_manager"
EVERY_TOOL = frozenset().union(*PLATFORM_ROLE_TOOLS.values()) | LOCAL_TOOLS
# A backticked span that is a bare identifier or an identifier followed by call arguments names a tool.
TOOL_SPAN = re.compile(r"^([a-z][a-z0-9_]*)(?:\(.*\))?$", re.DOTALL)

SOILING = {"incident_id": "INC-0001", "title": "INV-09 strings below baseline", "status": "awaiting_field",
           "targets": [f"INV-09.PV{pv:02d}" for pv in range(7, 13)], "trigger": {"kind": "anomaly", "id": "ANO-0001"},
           "hypotheses": [{"cause": "soiling", "confidence": 0.7}], "root_cause": None}


def text(agent_id, name):
    return skill(agent_id, f"scenarios/{name}")


def wake(role, reason, incident_id: str | None = "INC-0001"):
    return [Wakeup(role, incident_id, reason)]


def test_each_role_holds_the_scenarios_it_acts_in():
    assert scenarios(PE) == ("cloudy-day", "soiling", "soiling-partial", "module-repair", "rain", "shading", "comm-loss",
                             "ess-charging")
    assert scenarios(OPS) == ("soiling", "soiling-partial", "module-repair", "rain", "shading")
    assert scenarios(MGR) == ("soiling", "soiling-partial", "module-repair", "rain", "shading", "daily-report")
    assert {name for agent_id in AGENT_ROLES for name in scenarios(agent_id)} == set(SCENARIOS)
    for agent_id in AGENT_ROLES:
        assert all(f"scenarios/{name}" in definitions()[agent_id].skills for name in scenarios(agent_id))


def test_skills_name_only_role_tools():
    for agent_id, role in AGENT_ROLES.items():
        allowed = PLATFORM_ROLE_TOOLS[role] | LOCAL_TOOLS
        foreign = EVERY_TOOL - allowed
        for name in scenarios(agent_id):
            body = text(agent_id, name)
            named = {match.group(1) for span in re.findall(r"`([^`]+)`", body) if (match := TOOL_SPAN.match(span))}
            assert named, f"{agent_id}/{name} names no tool"
            assert named <= allowed, f"{agent_id}/{name} names tools outside its role: {sorted(named - allowed)}"
            mentioned = {tool for tool in foreign if re.search(rf"\b{tool}\b", body)}
            assert not mentioned, f"{agent_id}/{name} mentions another role's tools: {sorted(mentioned)}"
            assert len(body.splitlines()) <= 60, f"{agent_id}/{name} is longer than 60 lines"
    assert not re.search(r"\bcreate_task\b", "\n".join(text(MGR, name) for name in scenarios(MGR)))


def test_skills_state_platform_limits():
    for agent_id in AGENT_ROLES:
        if "module-repair" in scenarios(agent_id):
            body = text(agent_id, "module-repair")
            assert "technician_arrived" in body and "now < expires_at" in body, agent_id
        if "soiling" in scenarios(agent_id):
            body = text(agent_id, "soiling")
            assert "six" in body and "0.90" in body, agent_id
        if "comm-loss" in scenarios(agent_id):
            assert "null" in text(agent_id, "comm-loss"), agent_id
        for name in scenarios(agent_id):
            assert "Must not" in text(agent_id, name), f"{agent_id}/{name} lacks the 剧本 §11 must-not list"


def test_soiling_incident_gets_soiling_skill():
    assert skill_for(OPS, SOILING, wake("ops", "handoff")) == text(OPS, "soiling")
    assert skill_for(MGR, SOILING, wake("mgr", "approval.requested")) == text(MGR, "soiling")
    # The fresh incident the platform opens for an anomaly has no hypothesis yet: its trigger says soiling.
    fresh = {**SOILING, "status": "open", "hypotheses": None}
    assert skill_for(PE, fresh, wake("pe", "anomaly.detected")) == text(PE, "soiling")


def test_partial_recovery_gets_partial_skill():
    partial = {"anomaly_id": "ANO-0001", "recovered_targets": ["INV-09.PV07", "INV-09.PV09", "INV-09.PV10", "INV-09.PV12"],
               "remaining_targets": ["INV-09.PV08", "INV-09.PV11"], "evidence_at": "2026-12-05T11:15:00+08:00"}
    expected = text(PE, "soiling-partial")
    assert skill_for(PE, SOILING, wake("pe", "anomaly.recovery_progress"), recovery=partial) == expected
    # Ops following up the two remaining strings stays on the partial skill.
    assert skill_for(OPS, SOILING, wake("ops", "handoff"), recovery=partial) == text(OPS, "soiling-partial")
    recovered = {**partial, "recovered_targets": SOILING["targets"], "remaining_targets": []}
    assert skill_for(PE, SOILING, wake("pe", "anomaly.recovery_progress"), recovery=recovered) == text(PE, "soiling")
    assert skill_for(PE, {**SOILING, "status": "resolved"}, wake("pe", "handoff"), recovery=partial) == text(PE, "soiling")


def test_unknown_incident_gets_no_skill():
    unknown = {"incident_id": "INC-0009", "title": "Something odd", "status": "open", "trigger": None,
               "hypotheses": None, "root_cause": None}
    assert skill_for(PE, unknown, wake("pe", "handoff", "INC-0009")) is None
    assert skill_for(PE, None, wake("pe", "routine.startup", None)) is None
    assert skill_for(MGR, None, wake("mgr", "incident.stale")) is None


def test_wake_reason_comes_before_the_incident():
    assert skill_for(MGR, None, wake("mgr", "routine.daily", None)) == text(MGR, "daily-report")
    assert skill_for(PE, SOILING, wake("pe", "optimizer.daily_review")) == text(PE, "module-repair")
    assert skill_for(OPS, None, wake("ops", "vendor_ticket.reply")) == text(OPS, "module-repair")
    assert skill_for(MGR, None, wake("mgr", "isolation.requested")) == text(MGR, "module-repair")
    assert skill_for(PE, None, wake("pe", "module.replacement_completed")) == text(PE, "module-repair")
    # Coalesced plant-wide wakes: the daily review outranks the hourly health check.
    both = [Wakeup("pe", None, "routine.hourly"), Wakeup("pe", None, "optimizer.daily_review")]
    assert skill_for(PE, None, both) == text(PE, "module-repair")
    assert skill_for(PE, None, wake("pe", "routine.hourly", None)) == text(PE, "cloudy-day")


def test_cause_keywords_pick_the_branch():
    def incident(cause=None, hypothesis=None, title="Strings below baseline", trigger=None):
        return {"incident_id": "INC-0002", "title": title, "status": "investigating", "trigger": trigger,
                "root_cause": {"cause": cause, "evidence": ["task:T-0001"]} if cause else None,
                "hypotheses": [{"cause": hypothesis, "confidence": 0.6}] if hypothesis else None}
    handoff = wake("pe", "handoff", "INC-0002")
    assert skill_for(PE, incident(cause="module_hardware_fault"), handoff) == text(PE, "module-repair")
    assert skill_for(PE, incident(hypothesis="Shading from a billboard"), handoff) == text(PE, "shading")
    assert skill_for(PE, incident(hypothesis="soiling (awaiting forecast rain)"), handoff) == text(PE, "rain")
    assert skill_for(PE, incident(hypothesis="Overcast sky, plant-wide"), handoff) == text(PE, "cloudy-day")
    assert skill_for(PE, incident(hypothesis="ESS charging lowers net export"), handoff) == text(PE, "ess-charging")
    # The confirmed root cause outranks the first hypothesis.
    assert skill_for(PE, incident(cause="shading", hypothesis="soiling"), handoff) == text(PE, "shading")
    # A major alarm opens an incident titled by the alarm.
    alarm = incident(title="Device Communication Interrupted", trigger={"kind": "alarm", "id": "ALM-1"})
    assert skill_for(PE, alarm, handoff) == text(PE, "comm-loss")
    assert skill_for(PE, incident(hypothesis="recommended a field check"), handoff) is None
    daily = incident(title="Persistent module deviation", trigger={"kind": "daily_review", "id": None})
    assert skill_for(OPS, daily, wake("ops", "handoff", "INC-0002")) == text(OPS, "module-repair")


def test_a_skill_the_role_does_not_hold_is_not_injected():
    comm = {"incident_id": "INC-0003", "title": "Device Communication Interrupted", "status": "open",
            "trigger": {"kind": "alarm", "id": "ALM-1"}, "hypotheses": None, "root_cause": None}
    assert skill_for(MGR, comm, wake("mgr", "alarm.raised", "INC-0003")) is None
    assert skill_for(OPS, None, wake("ops", "routine.hourly", None)) is None
    assert skill_for(PE, None, wake("pe", "routine.daily", None)) is None


def test_latest_recovery_reads_the_newest_progress_event(tmp_path):
    db_path = tmp_path / "farm.sqlite3"
    initialize(db_path)

    def store(seq, kind, incident_id, data):
        payload = {"seq": seq, "type": kind, "time": "2026-12-05T11:15:00+08:00", "plant_id": "plant-a",
                   "incident_id": incident_id, "data": data}
        db.execute("INSERT INTO vsf_events(seq, type, time, incident_id, payload) VALUES (?, ?, ?, ?, ?)",
                   (seq, kind, payload["time"], incident_id, json.dumps(payload)))
    with connect(db_path) as db:
        store(1, "anomaly.recovery_progress", "INC-0001", {"remaining_targets": ["INV-09.PV08", "INV-09.PV11"]})
        store(2, "anomaly.recovery_progress", "INC-0002", {"remaining_targets": []})
        store(3, "anomaly.recovery_progress", "INC-0001", {"remaining_targets": ["INV-09.PV08"]})
        store(4, "incident.updated", "INC-0001", {"status": "investigating"})
        db.commit()
        assert latest_recovery(db, "INC-0001") == {"remaining_targets": ["INV-09.PV08"]}
        assert latest_recovery(db, "INC-0002") == {"remaining_targets": []}
        assert latest_recovery(db, "INC-0404") is None
        assert latest_recovery(db, None) is None


def test_runtime_injects_the_matched_skill(tmp_path):
    platform = start_vsf_backend(tmp_path / "vsf")
    try:
        settings = settings_for(platform)
        db_path = tmp_path / "farm.sqlite3"
        initialize(db_path)
        platform.clock(advance_minutes=45)
        pump_until(db_path, settings, lambda event: event.type == "anomaly.detected")
        seen = {}

        async def pe(request):
            body = json.loads(request.content)
            incident = re.search(r"INC-\d+", user_text(body))
            seen[incident.group() if incident else None] = body["instructions"]
            if incident and outputs(body) == 0:
                return call(1, "get_incident", {"incident_id": incident.group()})
            return answer(2, "Looked.")

        runtime = RoleRuntime(db_path, settings, PE, provider=provider(pe), limits=LIMITS)
        assert run_once(runtime) and run_once(runtime)
        incident = next(key for key in seen if key)
        assert text(PE, "soiling").strip() in seen[incident]
        # The plant-wide run carries routine.startup, plus routine.hourly once the clock passed an hour mark.
        plant = seen[None]
        assert "# Scenario: soiling" not in plant
        if "routine.hourly" in plant.rsplit("Current wake:", 1)[1]:
            assert text(PE, "cloudy-day").strip() in plant
        else:
            assert "# Scenario" not in plant
    finally:
        platform.stop()

