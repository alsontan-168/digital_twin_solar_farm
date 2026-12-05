"""Typed task and result contracts for read-only specialist consultation."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .platform_contracts import PlatformObserved

AgentID = Literal["farm_manager", "platform_engineer", "field_ops_manager"]
ConversationAudience = Literal["workspace", "alice", "bob"]
Identifier = Annotated[str, StringConstraints(min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9:_-]+$")]
Purpose = Literal["diagnosis", "field_evidence", "coverage", "verification", "operational_advice"]
ResultContract = Literal["specialist_finding_v1"]
PeerState = Literal["running", "blocked", "done", "cancelled"]


class Rework(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prior_task_id: Identifier
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]


class ConsultPeer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recipient_id: AgentID
    purpose: Purpose
    brief: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1600)]
    evidence_ids: list[Identifier] = Field(min_length=1, max_length=4)
    result_contract: ResultContract
    rework: Rework | None = None


class EvidenceScope(BaseModel):
    asset_id: str
    run_id: str
    context_epoch: int
    tick: int | None = None
    case_revision: int | None = None
    evidence_ids: list[str]
    version: str


class PeerTask(BaseModel):
    id: str
    parent_task_id: str
    root_task_id: str
    requester_id: AgentID
    recipient_id: AgentID
    origin_conversation_id: str
    audience: ConversationAudience
    case_id: str | None = None
    evidence_scope: EvidenceScope
    source_ids: list[str]
    role_revision: str
    depth: int
    purpose: Purpose
    brief: str
    result_contract: ResultContract
    rework: Rework | None = None
    started_at: datetime
    original_root_deadline: datetime
    deadline: datetime
    state: PeerState = "running"
    revision: int = 1
    code: str | None = None
    detail: str | None = None


class SpecialistClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    statement: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=260)]
    evidence_ids: list[Identifier] = Field(min_length=1, max_length=3)


class SpecialistFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=450)]
    claims: list[SpecialistClaim] = Field(max_length=3)
    uncertainty: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    suggested_next_step: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class AssigneeAccount(SpecialistFinding):
    validation: Literal["validated"] = "validated"


class PeerResult(BaseModel):
    task: PeerTask
    assignee_account: AssigneeAccount | None = None
    runtime_observed: PlatformObserved | None = None
