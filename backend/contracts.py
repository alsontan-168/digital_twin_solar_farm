from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from .operations_contracts import ChatEvent, OperationsGroup

# operations-group: the team conversation and DMs. inspection-media: operator-imported inspection snapshots.
# vsf-platform: the Solar-Farm platform, which owns every farm reading.
SourceID = Literal["operations-group", "inspection-media", "vsf-platform"]


class Workspace(BaseModel):
    id: str
    label: str
    mode: Literal["controlled_demo"]


class Persona(BaseModel):
    id: str
    label: str
    role: Literal["operator", "engineer"]


class Role(BaseModel):
    id: str
    label: str


class Scope(BaseModel):
    task_id: str
    source_ids: list[SourceID]


class Bootstrap(BaseModel):
    workspace: Workspace
    personas: list[Persona]
    selected: Persona
    roles: list[Role]
    conversations: list[OperationsGroup]
    scope: Scope
    context_epoch: int
    revision: int
    event_cursor: int


class FarmEvent(BaseModel):
    """A workspace event on /api/events. Farm events come from the platform on /api/vsf/events."""

    id: int
    workspace_id: str
    kind: Literal["conversation.activity"]
    audience: Literal["workspace", "operator", "alice", "bob"]
    source_id: SourceID
    entity_id: str
    entity_revision: int
    workspace_revision: int
    farm_time: datetime
    wall_time: datetime
    payload: ChatEvent


class ApiError(BaseModel):
    detail: str
