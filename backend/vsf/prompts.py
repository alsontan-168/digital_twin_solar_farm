"""The instructions one platform run starts from."""

import json
import sqlite3
from collections.abc import Sequence

from ..agent_definitions import shared
from ..agent_settings import instructions as role_instructions
from ..seed import WORKSPACE_ID
from .inbox import Wakeup

# Manual §1.4–1.5, condensed to what changes an agent's tool calls.
PLATFORM_RULES = shared("platform-rules")


def build_instructions(db: sqlite3.Connection, agent_id: str, incident: dict | None, wakes: Sequence[Wakeup], *,
                       skill: str | None = None) -> str:
    parts = [role_instructions(db, WORKSPACE_ID, agent_id), PLATFORM_RULES]
    if skill:
        parts.append(skill)
    incident_id = incident.get("incident_id") if incident else next((wake.incident_id for wake in wakes if wake.incident_id), None)
    reasons = ", ".join(dict.fromkeys(wake.reason for wake in wakes))
    parts.append(f"Current wake: {reasons}" + (f" for {incident_id}." if incident_id else " (plant-wide)."))
    return "\n\n".join(parts)


def wake_message(incident_id: str | None, wakes: Sequence[Wakeup], incident: dict | None) -> str:
    reasons = ", ".join(dict.fromkeys(wake.reason for wake in wakes))
    lines = [f"Wake: {reasons}" + (f" for {incident_id}." if incident_id else " (plant-wide).")]
    if incident is not None:
        lines.append("Incident as of this wake:\n" + json.dumps(incident, separators=(",", ":"))[:6000])
    lines.append("Decide what your role must do now, act with your tools, then reply with one short summary.")
    return "\n".join(lines)
