"""Remote MCP connector lifecycle: write-only credentials, reviewed tools and farm-wide agent grants."""

import json
from datetime import UTC, datetime

from . import connector_store as registry
from .connector_contracts import ConnectorError, ConnectorFailure
from .connector_secrets import load_secret, valid_secret
from .remote_mcp_contracts import (
    MAX_APPROVED, PREFIX, RemoteMCPConfig, RemoteMCPConnector, RemoteMCPSetup, RemoteMCPTest,
)
from .remote_mcp_protocol import allowed_endpoint, discover
from .seed import PLANT_SCOPE


def source_details(db, source_id):
    return db.execute("SELECT * FROM remote_mcp_configurations WHERE source_id = ?", (source_id,)).fetchone()


def serialize(db, row):
    details = source_details(db, row["id"])
    config = RemoteMCPConfig.model_validate_json(row["config"])
    tested = RemoteMCPTest.model_validate_json(row["test_result"]) if row["test_result"] else None
    issue = ConnectorFailure.model_validate_json(details["runtime_issue"]) if details["runtime_issue"] else None
    return RemoteMCPConnector(
        id=row["id"], name=config.name, kind=config.kind, config=config, revision=row["revision"],
        configuration_revision=row["configuration_revision"], enabled=bool(row["enabled"]),
        health="failed" if issue or (tested and not tested.passed) else "healthy" if tested else "untested",
        capabilities=json.loads(details["capabilities"]), resources=json.loads(row["resources"]),
        grants=json.loads(row["grants"]), last_test=tested, runtime_issue=issue,
    )


def config_for(setup):
    if isinstance(setup, RemoteMCPSetup):
        return RemoteMCPConfig(name=setup.name, kind="remote_mcp", endpoint=setup.endpoint, auth=setup.auth)
    raise ConnectorError(422, "invalid_source_type", "Use an MCP server configuration for this connector.")


def configure(secrets, setup, current=None, ref=None):
    config = config_for(setup)
    if current and current.kind != config.kind:
        raise ConnectorError(422, "invalid_source_type", "Keep this connector's type. Add a new connector for another type.")
    if not allowed_endpoint(config.endpoint, config.kind):
        raise ConnectorError(422, "endpoint_not_allowed", "Use an HTTPS MCP endpoint without credentials in the URL.")
    secret = setup.secret.get_secret_value() if setup.secret is not None else None
    if (secret is not None and not valid_secret(secret)) or (secret and config.auth == "none"):
        raise ConnectorError(422, "invalid_credential", "Enter a single printable credential for the selected authentication mode.")
    same_auth = current and (config.endpoint, config.auth) == (current.endpoint, current.auth)
    effective = secret if secret is not None else load_secret(secrets.path, ref) if same_auth else None
    if config.auth != "none" and not effective:
        raise ConnectorError(422, "credential_required", "Supply the access token for this server.")
    if effective and any(effective in value for value in (config.name, config.endpoint)):
        raise ConnectorError(422, "invalid_credential", "Keep the credential in the write-only credential field.")
    changed = not same_auth or secret is not None
    if changed:
        ref = secrets.replace(ref, secret)
    return config, ref, changed


def create(db, workspace, setup, secrets):
    config, ref, _ = configure(secrets, setup)
    source_id = registry.create_row(db, workspace, config, PREFIX)
    db.execute("INSERT INTO remote_mcp_configurations(source_id, secret_ref) VALUES (?, ?)", (source_id, ref))
    return serialize(db, registry.require_source(db, workspace, source_id))


def edit(db, workspace, source_id, command, secrets):
    row = registry.require_source(db, workspace, source_id)
    registry.expect_revision(row, command.revision)
    current = serialize(db, row)
    if command.replace_snapshot:
        raise ConnectorError(422, "invalid_source_type", "This source is a remote MCP connector.")
    ref = source_details(db, source_id)["secret_ref"]
    config, changed = current.config, False
    if command.config is not None:
        config, ref, changed = configure(secrets, command.config, current.config, ref)
    test = None if changed else current.last_test
    passed = bool(test and test.passed)
    capabilities = command.capabilities if command.capabilities is not None else ([] if changed else current.capabilities)
    grants = command.grants if command.grants is not None else ([] if changed else current.grants)
    if len(set(capabilities)) != len(capabilities) or len(capabilities) > MAX_APPROVED:
        raise ConnectorError(422, "ambiguous_access", "Select each tool once.")
    grantable = {tool.name for tool in test.tools if tool.grantable} if test and test.passed else set()
    if not set(capabilities) <= grantable:
        raise ConnectorError(422, "tool_not_grantable", "Approve only tools that a successful Test marked as available.")
    resources = [PLANT_SCOPE] if capabilities and grants else []
    if command.resources is not None and command.resources not in ([], [PLANT_SCOPE]):
        raise ConnectorError(422, "invalid_resources", "Remote MCP tools are granted for the whole plant.")
    registry.validate_access(resources, grants, passed, [PLANT_SCOPE])
    enabled = command.enabled if command.enabled is not None else current.enabled and not changed
    if enabled and not passed:
        raise ConnectorError(409, "test_required", "Pass the connection Test before enabling this configuration.")
    if enabled and not (capabilities and grants):
        raise ConnectorError(409, "access_required", "Approve at least one tool and one agent before enabling.")
    db.execute("""
        UPDATE snapshot_connectors SET revision = revision + 1, configuration_revision = configuration_revision + ?,
            config = ?, enabled = ?, test_result = ?, resources = ?, grants = ? WHERE id = ?
    """, (int(changed), config.model_dump_json(), enabled, test.model_dump_json() if test else None,
          json.dumps(resources), json.dumps([grant.model_dump() for grant in grants]), source_id))
    db.execute("""
        UPDATE remote_mcp_configurations SET secret_ref = ?, capabilities = ?,
            runtime_issue = CASE WHEN ? THEN NULL ELSE runtime_issue END WHERE source_id = ?
    """, (ref, json.dumps(capabilities), changed, source_id))
    registry.grants_for(db, source_id, resources, grants, enabled)
    return serialize(db, registry.require_source(db, workspace, source_id))


def remove(db, workspace, source_id, revision, secrets):
    registry.remove(db, workspace, source_id, revision)
    secrets.replace(source_details(db, source_id)["secret_ref"], None)
    db.execute("UPDATE remote_mcp_configurations SET secret_ref = NULL WHERE source_id = ?", (source_id,))


async def probe(path, row, ref):
    config = RemoteMCPConfig.model_validate_json(row["config"])
    result = RemoteMCPTest(revision=row["revision"] + 1, configuration_revision=row["configuration_revision"],
                           tested_at=datetime.now(UTC), passed=False)
    try:
        protocol, name, version, tools = await discover(config, load_secret(path, ref))
    except ConnectorError as exc:
        return result.model_copy(update={"issue": ConnectorFailure(code=exc.code, detail=str(exc))})
    issue = None if tools else ConnectorFailure(code="unsupported_capability", detail="The server advertised no tools.")
    return result.model_copy(update={
        "passed": bool(tools), "protocol": protocol, "server_name": name, "server_version": version, "tools": tools,
        "discovered_assets": [PLANT_SCOPE] if tools else [], "issue": issue,
    })


def save_test(db, workspace, source_id, result):
    row = registry.require_source(db, workspace, source_id)
    registry.expect_revision(row, result.revision - 1)
    current = serialize(db, row)
    grantable = {tool.name for tool in result.tools if tool.grantable} if result.passed else set()
    kept = [name for name in current.capabilities if name in grantable and any(
        tool.name == name and old.name == name and tool.fingerprint == old.fingerprint
        for tool in result.tools for old in (current.last_test.tools if current.last_test else []))]
    enabled = bool(row["enabled"] and result.passed and kept)
    db.execute("UPDATE snapshot_connectors SET revision = ?, test_result = ?, enabled = ? WHERE id = ?",
               (result.revision, result.model_dump_json(), enabled, source_id))
    # A changed or failed tool needs a fresh approval; unchanged approvals survive a re-test.
    db.execute("UPDATE remote_mcp_configurations SET runtime_issue = NULL, capabilities = ? WHERE source_id = ?",
               (json.dumps(kept), source_id))
    resources = json.loads(row["resources"]) if kept else []
    grants = list(current.grants) if kept else []
    if not kept:
        db.execute("UPDATE snapshot_connectors SET resources = '[]' WHERE id = ?", (source_id,))
    registry.grants_for(db, source_id, resources, grants, enabled)


def save_runtime_issue(db, source_id, exc):
    data = ConnectorFailure(code=exc.code, detail=str(exc)).model_dump_json() if exc else None
    change = db.execute("UPDATE remote_mcp_configurations SET runtime_issue = ? WHERE source_id = ? AND runtime_issue IS NOT ?",
                        (data, source_id, data))
    if change.rowcount:
        db.execute("UPDATE snapshot_connectors SET revision = revision + 1 WHERE id = ?", (source_id,))
