"""Explicit human corrections. This module is never registered as a model tool."""

import re
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .peer_contracts import AgentID, Identifier
from .role_memory import PRIVATE_BYTES, OutcomeFact, PrivatePreference, private_preferences, private_usage, row_fact


class SharedCorrection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: Literal["shared"]
    fact_id: Identifier
    expected_revision: int = Field(ge=1, strict=True)
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=800)]


class PrivateCorrection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: Literal["private"]
    fact_id: Identifier
    expected_revision: int = Field(ge=0, strict=True)
    text: Annotated[str, StringConstraints(min_length=1, max_length=4000)] | None


MemoryCorrection = Annotated[SharedCorrection | PrivateCorrection, Field(discriminator="scope")]


class MemoryAudit(BaseModel):
    message_id: str
    actor_id: str
    role_id: AgentID
    scope: Literal["shared", "private"]
    recorded_at: datetime
    before: OutcomeFact | PrivatePreference | None
    after: OutcomeFact | PrivatePreference
    reason: str | None = None


class CorrectionError(Exception):
    def __init__(self, status, detail):
        super().__init__(detail)
        self.status = status


def correct(db, command, group, caller, role_id, message_id, now, sources):
    identity = caller.persona.id
    workspace_id = caller.workspace_id
    required_sources = set()
    if command.scope == "private":
        if group.audience != identity:
            raise CorrectionError(403, "Use your private DM with the selected role to record a preference.")
        before, after = update_preference(db, command, workspace_id, role_id, identity)
    else:
        if group.audience != "workspace" or caller.persona.role != "operator":
            raise CorrectionError(403, "The operator can retract a shared fact in Solar Operations.")
        row = db.execute("""
            SELECT * FROM role_memory WHERE workspace_id = ? AND role_id = ? AND id = ?
        """, (workspace_id, role_id, command.fact_id)).fetchone()
        if row is None or not set((before := row_fact(row)).source_ids) <= sources:
            raise CorrectionError(404, "No fact is available at that ID in the selected scope.")
        if before.revision != command.expected_revision or before.status != "verified":
            raise CorrectionError(409, "The fact revision changed. Review the current profile before correcting it.")
        db.execute("""
            UPDATE role_memory SET active = 0, revision = revision + 1
            WHERE workspace_id = ? AND role_id = ? AND id = ?
        """, (workspace_id, role_id, before.id))
        after = before.model_copy(update={"revision": before.revision + 1, "status": "retracted"})
        required_sources.update(before.source_ids)
    audit = MemoryAudit(
        message_id=message_id, actor_id=identity, role_id=role_id, scope=command.scope, recorded_at=now,
        before=before, after=after, reason=command.reason if command.scope == "shared" else None,
    )
    db.execute("INSERT INTO memory_correction_audit VALUES (?, ?, ?, ?, ?)",
               (message_id, workspace_id, identity, role_id, audit.model_dump_json()))
    return audit, required_sources


def update_preference(db, command, workspace_id, role_id, identity):
    key = (workspace_id, role_id, identity, command.fact_id)
    row = db.execute("""
        SELECT id, revision, text FROM private_role_preference
        WHERE workspace_id = ? AND role_id = ? AND persona_id = ? AND id = ?
    """, key).fetchone()
    before = PrivatePreference(**dict(row)) if row else None
    if command.expected_revision != (before.revision if before else 0) or (not before and command.text is None):
        raise CorrectionError(409, "The preference revision changed. Review the current DM profile.")
    if command.text is not None and not command.text.strip():
        raise CorrectionError(422, "Enter preference text or explicitly withdraw it.")
    after = PrivatePreference(id=command.fact_id, revision=command.expected_revision + 1, text=command.text)
    current = private_preferences(db, workspace_id, role_id, identity)
    proposed = [item for item in current if item.id != command.fact_id] + [after]
    if private_usage(proposed) > PRIVATE_BYTES:
        raise CorrectionError(409, "This persona and role have reached the 4,000 UTF-8 byte preference limit.")
    db.execute("""
        INSERT INTO private_role_preference VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(workspace_id, role_id, persona_id, id) DO UPDATE
        SET revision = excluded.revision, text = excluded.text
    """, (*key, after.revision, after.text))
    return before, after


MEMORY_REQUEST = re.compile(
    r"^(?:(?:please|can you|could you|would you)\s+)*(?:remember\b|forget\b|"
    r"(?:correct|update|change|edit|save|delete|retract)\b.{0,80}\b(?:memory|preference|learned fact)\b)",
    re.IGNORECASE,
)
CLARIFICATION = "Please clarify which fact or preference, its scope and current revision using the memory correction command."
