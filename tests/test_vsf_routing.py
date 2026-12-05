"""README §3.2: which role wakes for which platform event."""

from dataclasses import dataclass, field

import pytest

from backend.vsf.events import VsfEvent
from backend.vsf.inbox import Wakeup
from backend.vsf.routing import route

INC = "INC-0001"


@dataclass
class FakeIndex:
    owners: dict = field(default_factory=lambda: {INC: "pe", "INC-0002": "ops", "INC-0003": "human"})
    open_by_target: dict = field(default_factory=lambda: {"OPT-INV-09-PV07-01": INC})
    authors: dict = field(default_factory=dict)

    def owner(self, incident_id):
        return self.owners.get(incident_id)

    def open_incident_for(self, target):
        return self.open_by_target.get(target)

    def author_of(self, seq):
        return self.authors.get(seq)


def event(kind, data=None, incident=INC, seq=10):
    return VsfEvent(seq=seq, type=kind, time="2026-11-29T10:30:00+08:00", plant_id="plant-a", incident_id=incident,
                    data=data or {})


def roles(wakeups):
    return sorted((wake.role, wake.incident_id) for wake in wakeups)


CASES = [
    ("anomaly.detected", {"anomaly_id": "ANO-0001"}, INC, [("pe", INC)]),
    ("anomaly.recovery_progress", {"anomaly_id": "ANO-0001"}, INC, [("pe", INC)]),
    ("incident.updated", {"status": "recovery_observed"}, INC, [("pe", INC)]),
    ("incident.updated", {"status": "investigating"}, INC, []),
    ("optimizer.daily_review", {"findings": [{"device_id": "OPT-INV-09-PV07-01"}]}, None, [("pe", INC)]),
    ("optimizer.daily_review", {"findings": [{"device_id": "OPT-UNKNOWN"}]}, None, [("pe", None)]),
    ("optimizer.daily_review", {"findings": []}, None, []),
    ("alarm.raised", {"severity": "critical"}, INC, [("mgr", INC), ("pe", INC)]),
    ("alarm.raised", {"severity": "major"}, INC, [("pe", INC)]),
    ("alarm.raised", {"severity": "minor"}, INC, []),
    ("alarm.raised", {"severity": "warning"}, INC, []),
    ("alarm.cleared", {"severity": "major"}, "INC-0002", [("ops", "INC-0002")]),
    ("alarm.cleared", {"severity": "major"}, None, []),
    ("handoff", {"from": "pe", "to": "ops"}, INC, [("ops", INC)]),
    ("task.waiting", {"created_by": "ops"}, INC, [("ops", INC)]),
    ("task.completed", {"created_by": "ops"}, INC, [("ops", INC)]),
    ("task.failed", {"created_by": "pe"}, INC, [("pe", INC)]),
    ("task.failed", {"status": "cancelled"}, INC, [("ops", INC)]),
    ("approval.requested", {"approver_role": "mgr"}, INC, [("mgr", INC)]),
    ("approval.requested", {"approver_role": "human"}, INC, [("operator", INC)]),
    ("approval.requested", {"approver_role": "???"}, INC, [("operator", INC)]),
    ("approval.decided", {"decision": "approve"}, "INC-0002", [("ops", "INC-0002")]),
    ("approval.decided", {"decision": "approve"}, "INC-0003", [("operator", "INC-0003")]),
    ("isolation.requested", {}, INC, [("mgr", INC)]),
    ("isolation.decided", {}, INC, [("ops", INC), ("pe", INC)]),
    ("isolation.expired", {}, "INC-0002", [("ops", "INC-0002")]),
    ("vendor_ticket.created", {}, INC, [("ops", INC), ("pe", INC)]),
    ("vendor_ticket.reply", {}, INC, [("ops", INC), ("pe", INC)]),
    ("vendor_ticket.visit", {}, INC, [("ops", INC), ("pe", INC)]),
    ("vendor_ticket.closed", {}, INC, [("ops", INC), ("pe", INC)]),
    ("module.replacement_completed", {}, INC, [("pe", INC)]),
    ("incident.stale", {"agent": "mgr"}, INC, [("mgr", INC)]),
    ("routine.startup", {"agent": "ops"}, None, [("ops", None)]),
    ("routine.hourly", {"agent": "pe"}, None, [("pe", None)]),
    ("routine.daily", {"agent": "mgr"}, None, [("mgr", None)]),
    ("routine.weekly", {"agent": "mgr"}, None, [("mgr", None)]),
    ("routine.startup", {"agent": "human"}, None, []),
    ("incident.step", {"agent": "ops"}, INC, []),
    ("incident.created", {"status": "open"}, INC, []),
    ("agent.status", {"agent": "pe"}, None, []),
    ("report.submitted", {"created_by": "mgr"}, None, []),
    ("telemetry.tick", {}, None, []),
    ("string.status_changed", {}, None, []),
    ("task.started", {"created_by": "ops"}, INC, []),
    ("command.applied", {}, INC, []),
    ("command.verified", {}, INC, []),
    ("command.failed", {}, INC, []),
    ("something.new", {}, INC, []),
]


@pytest.mark.parametrize(("kind", "data", "incident", "expected"), CASES, ids=[f"{c[0]}-{i}" for i, c in enumerate(CASES)])
def test_route_table(kind, data, incident, expected):
    assert roles(route(event(kind, data, incident), FakeIndex())) == expected


def test_wakeups_carry_the_event_type_as_reason():
    [wake] = route(event("anomaly.recovery_progress"), FakeIndex())
    assert wake == Wakeup("pe", INC, wake.reason) and "anomaly.recovery_progress" in wake.reason


def test_self_echo_never_wakes_author():
    index = FakeIndex(authors={10: "pe"})
    assert roles(route(event("handoff", {"from": "pe", "to": "ops"}), index)) == [("ops", INC)]
    assert route(event("handoff", {"from": "pe", "to": "pe"}), index) == []
    assert route(event("incident.step", {"agent": "pe"}), index) == []
    # pe's own replacement echo does not wake pe, whoever the platform reports.
    assert route(event("module.replacement_completed"), index) == []
    # The handoff's own `from` marks the author even if the index has not seen the call yet.
    assert route(event("handoff", {"from": "ops", "to": "ops"}, seq=11), FakeIndex()) == []
