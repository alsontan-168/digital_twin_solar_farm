"""Public contracts for the read-only Supabase database connector."""

from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, SecretStr, StringConstraints

from .connector_contracts import AssetID, ConnectorFailure, ConnectorInput, Label, SnapshotGrant
from .connector_contracts import MCPCapability

PREFIX = "supabase"
READ_SUPABASE = "query_supabase"
EVIDENCE_PREFIX = "supabase-result-"
# Tools the backend reviewed against the documented Supabase database feature group.
REVIEWED_TOOLS = ("list_tables", "execute_sql")
MAX_SQL = 4000

SupabaseID = Annotated[str, StringConstraints(pattern=r"^supabase-[a-f0-9]{32}$")]
ProjectRef = Annotated[str, StringConstraints(pattern=r"^[a-z]{20}$")]


class SupabaseConfig(ConnectorInput):
    name: Label
    kind: Literal["supabase"]
    project_ref: ProjectRef | None = Field(default=None, description="Chosen after sign-in from the account's projects.")
    auth: Literal["oauth", "token"] = "oauth"


class SupabaseSetup(SupabaseConfig):
    """Setup input. A personal access token is write-only and never serialized back."""

    token: SecretStr | None = Field(default=None, min_length=1, max_length=512, json_schema_extra={"writeOnly": True})


class SupabaseTest(ConnectorInput):
    revision: int
    configuration_revision: int
    tested_at: AwareDatetime
    passed: bool
    server_name: Annotated[str, StringConstraints(max_length=64)] | None = None
    server_version: Annotated[str, StringConstraints(max_length=64)] | None = None
    protocol: str | None = None
    capabilities: list[MCPCapability] = Field(default_factory=list)
    tables: list[Annotated[str, StringConstraints(max_length=128)]] = Field(default_factory=list, max_length=50)
    issue: ConnectorFailure | None = None


class SupabaseConnector(ConnectorInput):
    id: SupabaseID
    name: str
    kind: Literal["supabase"] = "supabase"
    revision: int
    configuration_revision: int
    config: SupabaseConfig
    endpoint: str
    signed_in: bool
    enabled: bool
    health: Literal["untested", "healthy", "failed"]
    resources: list[AssetID]
    assets: list[AssetID] = Field(description="The farm and its top-level assets that a grant can name.")
    grants: list[SnapshotGrant]
    last_test: SupabaseTest | None
    runtime_issue: ConnectorFailure | None = None


class SupabaseProject(ConnectorInput):
    """One project the signed-in account can see, offered when choosing what to connect."""

    ref: ProjectRef
    name: Annotated[str, StringConstraints(max_length=128)]
    region: Annotated[str, StringConstraints(max_length=64)] | None = None
    status: Annotated[str, StringConstraints(max_length=64)] | None = None


class SupabaseSignIn(ConnectorInput):
    authorization_url: str


class SupabaseQuery(ConnectorInput):
    source_id: SupabaseID | None = None
    asset_id: AssetID
    sql: Annotated[str, StringConstraints(min_length=1, max_length=MAX_SQL)] | None = None


class SupabaseEvidence(ConnectorInput):
    id: str
    source_id: SupabaseID
    asset_id: AssetID
    project_ref: ProjectRef
    configuration_revision: int
    operation: Literal["list_tables", "execute_sql"]
    sql: str | None = None
    result: str
    truncated: bool
    retrieved_at: AwareDatetime
    source_kind: Literal["supabase"] = "supabase"
    provenance: Literal["untrusted_database_content"] = "untrusted_database_content"
