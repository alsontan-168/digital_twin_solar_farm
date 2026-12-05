"""README §3.2: the pure map from a platform event to the role wakeups it causes."""

from collections.abc import Callable
from typing import Protocol, cast

from .config import Role
from .events import VsfEvent
from .inbox import WakeRole, Wakeup

AGENTS: frozenset[str] = frozenset({"pe", "ops", "mgr"})


class IncidentIndex(Protocol):
    def owner(self, incident_id: str) -> Role | None: ...
    def open_incident_for(self, target: str) -> str | None: ...
    def author_of(self, seq: int) -> Role | None: ...


Handler = Callable[[VsfEvent, IncidentIndex], list[tuple[WakeRole, str | None]]]


def _agent(value: object) -> WakeRole | None:
    return cast(WakeRole, value) if value in AGENTS else None


def _owner(event: VsfEvent, index: IncidentIndex) -> list[tuple[WakeRole, str | None]]:
    if not event.incident_id:
        return []
    owner = index.owner(event.incident_id)
    if owner == "human":
        return [("operator", event.incident_id)]
    agent = _agent(owner)
    return [(agent, event.incident_id)] if agent else []


def _to(role: WakeRole) -> Handler:
    return lambda event, _index: [(role, event.incident_id)]


def _ops_and_owner(event: VsfEvent, index: IncidentIndex) -> list[tuple[WakeRole, str | None]]:
    return [("ops", event.incident_id), *_owner(event, index)]


def _recovery_observed(event: VsfEvent, _index: IncidentIndex) -> list[tuple[WakeRole, str | None]]:
    return [("pe", event.incident_id)] if event.data.get("status") == "recovery_observed" else []


def _daily_review(event: VsfEvent, index: IncidentIndex) -> list[tuple[WakeRole, str | None]]:
    findings = event.data.get("findings") or []
    targets = [finding.get("device_id") for finding in findings if isinstance(finding, dict)]
    return [("pe", index.open_incident_for(target) if isinstance(target, str) else None) for target in targets]


def _alarm(event: VsfEvent, _index: IncidentIndex) -> list[tuple[WakeRole, str | None]]:
    severity = event.data.get("severity")
    if severity == "critical":
        return [("pe", event.incident_id), ("mgr", event.incident_id)]
    return [("pe", event.incident_id)] if severity == "major" else []


def _handoff(event: VsfEvent, _index: IncidentIndex) -> list[tuple[WakeRole, str | None]]:
    target = _agent(event.data.get("to"))
    return [(target, event.incident_id)] if target else []


def _task(event: VsfEvent, _index: IncidentIndex) -> list[tuple[WakeRole, str | None]]:
    # The creator follows its task; a cancelled task carries no creator, and field tasks belong to ops.
    return [(_agent(event.data.get("created_by")) or "ops", event.incident_id)]


def _approval(event: VsfEvent, _index: IncidentIndex) -> list[tuple[WakeRole, str | None]]:
    # Unknown approvers mean a human must decide.
    return [("mgr" if event.data.get("approver_role") == "mgr" else "operator", event.incident_id)]


def _routine(event: VsfEvent, _index: IncidentIndex) -> list[tuple[WakeRole, str | None]]:
    agent = _agent(event.data.get("agent"))
    return [(agent, None)] if agent else []


HANDLERS: dict[str, Handler] = {
    "anomaly.detected": _to("pe"),
    "anomaly.recovery_progress": _to("pe"),
    "incident.updated": _recovery_observed,
    "optimizer.daily_review": _daily_review,
    "alarm.raised": _alarm,
    "alarm.cleared": _owner,
    "handoff": _handoff,
    "task.waiting": _task,
    "task.completed": _task,
    "task.failed": _task,
    "approval.requested": _approval,
    "approval.decided": _owner,
    "isolation.requested": _to("mgr"),
    "isolation.decided": _ops_and_owner,
    "isolation.expired": _ops_and_owner,
    "module.replacement_completed": _to("pe"),
    "incident.stale": _to("mgr"),
    "routine.startup": _routine,
    "routine.hourly": _routine,
    "routine.daily": _routine,
    "routine.weekly": _routine,
}


def _author(event: VsfEvent, index: IncidentIndex) -> str | None:
    if author := index.author_of(event.seq):
        return author
    if event.type == "handoff":
        return event.data.get("from")
    if event.type in ("incident.step", "agent.status"):
        return event.data.get("agent")
    return None


def route(event: VsfEvent, index: IncidentIndex) -> list[Wakeup]:
    handler = HANDLERS.get(event.type)
    if handler is None and event.type.startswith("vendor_ticket."):
        handler = _ops_and_owner
    if handler is None:
        return []
    author = _author(event, index)
    wakeups: list[Wakeup] = []
    for role, incident_id in handler(event, index):
        wake = Wakeup(role, incident_id, event.type)
        if role != author and wake not in wakeups:
            wakeups.append(wake)
    return wakeups

