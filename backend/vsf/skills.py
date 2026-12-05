"""README §3.5: pick the one scenario skill (剧本 §2–§8) a platform run starts with, or none."""

import json
import re
import sqlite3
from collections.abc import Sequence

from ..agent_definitions import definitions, skill
from .inbox import Wakeup

SCENARIOS = ("cloudy-day", "soiling", "soiling-partial", "module-repair", "rain", "shading", "comm-loss",
             "ess-charging", "daily-report")
PREFIX = "scenarios/"

# Wakes whose event type alone names the scenario; the first rule any coalesced wake matches wins.
REASON_RULES: tuple[tuple[str, frozenset[str]], ...] = (
    ("daily-report", frozenset({"routine.daily"})),
    ("module-repair", frozenset({"optimizer.daily_review", "module.replacement_completed", "isolation.requested",
                                 "isolation.decided", "isolation.expired"})),
)
# Cause keywords, checked in order within one text; specific branches come before the soiling they often mention.
CAUSE_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("module-repair", re.compile(r"module_hardware_fault|\bhardware\b|\bmicro-?crack|\bcrack")),
    ("shading", re.compile(r"\bshad(?:e|ed|ing|ow)")),
    ("comm-loss", re.compile(r"\bcomm(?:s|unications?)?\b|\bcomm[_-]loss")),
    ("rain", re.compile(r"\brain")),
    ("cloudy-day", re.compile(r"\bcloud|\bovercast")),
    ("ess-charging", re.compile(r"\bess\b|\bcharg|\bbatter")),
    ("soiling", re.compile(r"\bsoil|\bdust|\bdirt")),
)
TRIGGER_RULES = {"anomaly": "soiling", "daily_review": "module-repair"}
CLOSED = frozenset({"resolved", "closed"})


def scenarios(agent_id: str) -> tuple[str, ...]:
    """The scenario skills an agent acts in, as listed in its agent.json."""
    return tuple(name.removeprefix(PREFIX) for name in definitions()[agent_id].skills if name.startswith(PREFIX))


def latest_recovery(db: sqlite3.Connection, incident_id: str | None) -> dict | None:
    """The data of the newest anomaly.recovery_progress event stored for an incident."""
    if not incident_id:
        return None
    row = db.execute("""SELECT payload FROM vsf_events WHERE type = 'anomaly.recovery_progress' AND incident_id = ?
                        ORDER BY seq DESC LIMIT 1""", (incident_id,)).fetchone()
    return json.loads(row["payload"]).get("data") if row else None


def _texts(incident: dict) -> list[str]:
    root = incident.get("root_cause") or {}
    hypotheses = incident.get("hypotheses") or [{}]
    texts = [root.get("cause"), hypotheses[0].get("cause"), incident.get("title")]
    return [text.lower() for text in texts if isinstance(text, str)]


def _scenario(incident: dict | None, wakes: Sequence[Wakeup], recovery: dict | None) -> str | None:
    reasons = {wake.reason for wake in wakes}
    for name, matching in REASON_RULES:
        if reasons & matching or (name == "module-repair" and any(r.startswith("vendor_ticket.") for r in reasons)):
            return name
    if incident is not None:
        if recovery and recovery.get("remaining_targets") and incident.get("status") not in CLOSED:
            return "soiling-partial"
        for text in _texts(incident):
            for name, pattern in CAUSE_RULES:
                if pattern.search(text):
                    return name
        trigger = incident.get("trigger") or {}
        if trigger.get("kind") in TRIGGER_RULES:
            return TRIGGER_RULES[trigger["kind"]]
        return None
    return "cloudy-day" if "routine.hourly" in reasons else None


def skill_for(agent_id: str, incident: dict | None, wakes: Sequence[Wakeup], *,
              recovery: dict | None = None) -> str | None:
    """The scenario skill text for this run, or None when nothing matches or the agent does not act in it.

    Order: wake reason, then partial recovery (the newest recovery_progress still lists remaining_targets),
    then cause keywords in root_cause, the first hypothesis and the title, then the incident's trigger kind,
    and for plant-wide runs the hourly health check.
    """
    name = _scenario(incident, wakes, recovery)
    if name is None or name not in scenarios(agent_id):
        return None
    return skill(agent_id, PREFIX + name)
