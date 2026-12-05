"""Public contracts for operator-reviewed tools on a remote MCP server."""

from typing import Annotated, Any, Literal

from pydantic import AwareDatetime, Field, SecretStr, StringConstraints

from .connector_contracts import AssetID, ConnectorFailure, ConnectorInput, Label, SnapshotGrant

PREFIX = "tool"
RemoteID = Annotated[str, StringConstraints(pattern=r"^tool-[a-f0-9]{32}$")]
ToolName = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_.-]{1,64}$")]
Endpoint = Annotated[str, StringConstraints(min_length=1, max_length=500)]
Auth = Literal["none", "bearer", "api_key"]
MAX_APPROVED = 32


def secret_field():
    return Field(default=None, min_length=1, max_length=512, json_schema_extra={"writeOnly": True})


class RemoteMCPConfig(ConnectorInput):
    name: Label
    kind: Literal["remote_mcp"]
    endpoint: Endpoint
    auth: Auth = "none"


class RemoteMCPSetup(ConnectorInput):
    """Any Streamable HTTP MCP server the operator can reach."""
    name: Label
    kind: Literal["remote_mcp"]
    endpoint: Endpoint
    auth: Auth = "none"
    secret: SecretStr | None = secret_field()


class RemoteTool(ConnectorInput):
    name: ToolName
    description: str
    input_schema: dict[str, Any]
    read_only: bool
    grantable: bool
    review: str
    fingerprint: str


class RemoteMCPTest(ConnectorInput):
    revision: int
    configuration_revision: int
    tested_at: AwareDatetime
    passed: bool
    server_name: str | None = None
    server_version: str | None = None
    protocol: str | None = None
    tools: list[RemoteTool] = Field(default_factory=list)
    discovered_assets: list[AssetID] = Field(default_factory=list)
    issue: ConnectorFailure | None = None


class RemoteMCPConnector(ConnectorInput):
    id: RemoteID
    name: str
    kind: Literal["remote_mcp"]
    revision: int
    configuration_revision: int
    config: RemoteMCPConfig
    enabled: bool
    health: Literal["untested", "healthy", "failed"]
    capabilities: list[ToolName]
    resources: list[AssetID]
    grants: list[SnapshotGrant]
    last_test: RemoteMCPTest | None
    runtime_issue: ConnectorFailure | None = None
