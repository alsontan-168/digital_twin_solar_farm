from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

MAX_CONNECTORS = 32
MAX_RESOURCES = 50


class ConnectorError(ValueError):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status = status
        self.code = code

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
# The whole plant (seed.PLANT_SCOPE) or a platform device ID such as INV-09.PV07 or INV-09.PV07.M03.
AssetID = Annotated[str, StringConstraints(pattern=r"^[A-Z0-9][A-Z0-9.-]{0,63}$")]
AgentRole = Literal["farm_manager", "platform_engineer", "field_ops_manager"]
Identity = Literal["alice", "bob", "farm-service"]


class ConnectorInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SnapshotGrant(ConnectorInput):
    role: AgentRole
    identities: list[Identity] = Field(min_length=1, max_length=3)


class MCPCapability(ConnectorInput):
    name: str
    reviewed: bool


class PreviewIssue(BaseModel):
    row: int | None = None
    code: str
    detail: str


class SnapshotIngestion(BaseModel):
    configuration_revision: int
    committed_at: datetime
    row_count: int


class ConnectorFailure(BaseModel):
    code: str
    detail: str


class ConnectorApiError(BaseModel):
    detail: ConnectorFailure
