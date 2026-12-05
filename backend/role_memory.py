"""Canonical fact storage and after-commit, shared-only Markdown projections."""

import json
import logging
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal

from pydantic import BaseModel

from .peer_contracts import AgentID
from .seed import PLANT_SCOPE

ROLE_BYTES = 12_000
ROLE_ENTRIES = 40
PRIVATE_BYTES = 4_000
ROLE_IDS = ("farm_manager", "platform_engineer", "field_ops_manager")
TEMPLATE_VERSION = "verified-outcome-v1"

SCHEMA = """
CREATE TABLE IF NOT EXISTS role_memory (
    workspace_id TEXT NOT NULL REFERENCES demo_workspace(id),
    role_id TEXT NOT NULL REFERENCES agent_roles(id),
    id TEXT NOT NULL,
    case_id TEXT NOT NULL REFERENCES operational_cases(id),
    record TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    active INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (workspace_id, role_id, id),
    UNIQUE (workspace_id, role_id, case_id)
);
CREATE TABLE IF NOT EXISTS role_memory_outcomes (
    case_id TEXT NOT NULL REFERENCES operational_cases(id),
    role_id TEXT NOT NULL REFERENCES agent_roles(id),
    outcome TEXT NOT NULL CHECK (outcome IN ('learned', 'full', 'ineligible')),
    PRIMARY KEY (case_id, role_id)
);
CREATE TABLE IF NOT EXISTS role_memory_projection_due (
    workspace_id TEXT NOT NULL,
    role_id TEXT NOT NULL,
    PRIMARY KEY (workspace_id, role_id)
);
CREATE TABLE IF NOT EXISTS private_role_preference (
    workspace_id TEXT NOT NULL REFERENCES demo_workspace(id),
    role_id TEXT NOT NULL REFERENCES agent_roles(id),
    persona_id TEXT NOT NULL REFERENCES demo_personas(id),
    id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    text TEXT,
    PRIMARY KEY (workspace_id, role_id, persona_id, id)
);
CREATE TABLE IF NOT EXISTS memory_correction_audit (
    message_id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES demo_workspace(id),
    actor_id TEXT NOT NULL REFERENCES demo_personas(id),
    role_id TEXT NOT NULL REFERENCES agent_roles(id),
    record TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS memory_dependencies (
    owner_id TEXT NOT NULL,
    workspace_id TEXT NOT NULL,
    role_id TEXT NOT NULL,
    persona_id TEXT NOT NULL,
    fact_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    PRIMARY KEY (owner_id, workspace_id, role_id, persona_id, fact_id, revision)
);
CREATE TRIGGER IF NOT EXISTS role_memory_project_insert AFTER INSERT ON role_memory BEGIN
    INSERT OR IGNORE INTO role_memory_projection_due VALUES (new.workspace_id, new.role_id);
END;
CREATE TRIGGER IF NOT EXISTS role_memory_project_update AFTER UPDATE ON role_memory BEGIN
    INSERT OR IGNORE INTO role_memory_projection_due VALUES (new.workspace_id, new.role_id);
END;
"""


class OutcomeCause(BaseModel):
    hypothesis_id: str
    diagnostic_task_id: str
    author_id: AgentID
    revision: int
    disposition: Literal["supported", "inconclusive"]
    evidence_for: list[str]
    evidence_against: list[str]


class OutcomePayload(BaseModel):
    case_id: str
    run_id: str
    asset_id: str
    affected_footprint: list[str]
    action: str
    service_target_id: str | None = None
    contract_id: str
    verdict_id: str
    interpretation_task_id: str | None = None
    closure_task_id: str | None = None
    closure_decision_id: str | None = None
    result: Literal["recovered", "consistent"]
    cause_status: Literal["supported", "inconclusive"]
    cause_attributions: list[OutcomeCause] = []
    verified_at: str
    evidence_ids: list[str]
    source_ids: list[str]
    observation_source_ids: list[str] = []
    configuration: dict[str, str]
    # The removed simulator's recovery calculation, kept verbatim for facts learned before the platform.
    calculation: dict
    limitations: list[str]
    validity: Literal["historical_outcome"] = "historical_outcome"


class OutcomeFact(OutcomePayload):
    id: str
    role_id: AgentID
    revision: int
    status: Literal["verified", "retracted"]


class MemoryUsage(BaseModel):
    entries: int
    bytes: int
    max_entries: int = ROLE_ENTRIES
    max_bytes: int = ROLE_BYTES
    full_cases: int


class PrivatePreference(BaseModel):
    id: str
    revision: int
    text: str | None


class RoleMemory(BaseModel):
    facts: list[OutcomeFact]
    usage: MemoryUsage
    private_preferences: list[PrivatePreference]
    private_bytes: int
    private_max_bytes: int = PRIVATE_BYTES


def private_preferences(db, workspace_id, role_id, persona_id):
    return [PrivatePreference(**dict(row)) for row in db.execute("""
        SELECT id, revision, text FROM private_role_preference
        WHERE workspace_id = ? AND role_id = ? AND persona_id = ? AND text IS NOT NULL
        ORDER BY id
    """, (workspace_id, role_id, persona_id))]


def private_usage(preferences):
    # Count the stored key and text. Withdrawn records retain revision
    # tombstones for concurrent edits, while the active preference uses zero bytes.
    return sum(len(preference.id.encode("utf-8")) + len(preference.text.encode("utf-8"))
               for preference in preferences if preference.text is not None)


def usage(db, workspace_id, role_id):
    # Length of the exact UTF-8 JSON payload, including all provenance, with
    # SQLite row metadata (key, revision, active flag) held in separate columns.
    entries, bytes_used = db.execute("""
        SELECT count(*), coalesce(sum(length(CAST(record AS BLOB))), 0)
        FROM role_memory WHERE workspace_id = ? AND role_id = ?
    """, (workspace_id, role_id)).fetchone()
    full_cases = db.execute("""
        SELECT count(*) FROM role_memory_outcomes m
        WHERE m.role_id = ? AND m.outcome = 'full' AND EXISTS (SELECT 1 FROM demo_workspace w WHERE w.id = ?)
    """, (role_id, workspace_id)).fetchone()[0]
    return MemoryUsage(entries=entries, bytes=bytes_used, full_cases=full_cases)


def row_fact(row):
    return OutcomeFact(**json.loads(row["record"]), id=row["id"], role_id=row["role_id"],
                       revision=row["revision"], status="verified" if row["active"] else "retracted")


def facts(db, workspace_id, role_id, sources, *, asset_id=None):
    rows = db.execute("""
        SELECT * FROM role_memory WHERE workspace_id = ? AND role_id = ?
        ORDER BY rowid DESC
    """, (workspace_id, role_id))
    return [
        fact for row in rows if set((fact := row_fact(row)).source_ids) <= sources
        and (not asset_id or asset_id == PLANT_SCOPE or asset_id in fact.affected_footprint or asset_id == fact.asset_id)
    ]


def ensure_projections(db):
    db.execute("""
        INSERT OR IGNORE INTO role_memory_projection_due
        SELECT w.id, r.id FROM demo_workspace w CROSS JOIN agent_roles r
        WHERE r.id IN ('farm_manager', 'platform_engineer', 'field_ops_manager')
    """)


def flush_projections(db, root: Path):
    if not db.execute("SELECT 1 FROM role_memory_projection_due LIMIT 1").fetchone():
        return
    # Reopen a transaction after the case/correction commits. Hold the writer
    # lock during the small atomic replacements so an old projection can't win.
    with db:
        db.execute("BEGIN IMMEDIATE")
        for workspace_id, role_id in db.execute("SELECT workspace_id, role_id FROM role_memory_projection_due").fetchall():
            if role_id not in ROLE_IDS:
                continue
            directory = root / "agents" / role_id
            rows = db.execute("""
                SELECT * FROM role_memory WHERE workspace_id = ? AND role_id = ? ORDER BY rowid
            """, (workspace_id, role_id))
            payload = [row_fact(row).model_dump(mode="json") for row in rows]
            projection = (
                "# Verified outcome memory\n\n"
                "SQLite export. These historical observations carry no authority to schedule work.\n\n"
                + "\x60\x60\x60\x60json\n" + json.dumps(payload, ensure_ascii=False, indent=2) + "\n\x60\x60\x60\x60\n"
            )
            temp = None
            try:
                directory.mkdir(parents=True, exist_ok=True)
                with NamedTemporaryFile(dir=directory, mode="w", encoding="utf-8", delete=False) as target:
                    temp = Path(target.name)
                    target.write(projection)
                temp.replace(directory / "memory.md")
            except OSError:
                logging.getLogger(__name__).warning("Could not regenerate the %s memory projection", role_id)
                if temp is not None:
                    temp.unlink(missing_ok=True)
                continue
            db.execute("DELETE FROM role_memory_projection_due WHERE workspace_id = ? AND role_id = ?",
                       (workspace_id, role_id))
