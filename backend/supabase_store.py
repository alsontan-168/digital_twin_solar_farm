"""Supabase source lifecycle over the connector registry and authority generations."""

import json
import os
import stat
from datetime import UTC, datetime

from . import connector_store as registry
from .connector_contracts import ConnectorError, ConnectorFailure
from .connector_secrets import secret_changes, secret_path, valid_secret
from .seed import PLANT_SCOPE
from .storage import connect
from .supabase_contracts import PREFIX, SupabaseConfig, SupabaseConnector, SupabaseSetup, SupabaseTest
from .supabase_oauth import needs_refresh, refresh
from .supabase_protocol import endpoint, exchange, list_projects, table_names

MAX_BLOB = 16 * 1024


def details(db, source_id):
    return db.execute("SELECT * FROM supabase_configurations WHERE source_id = ?", (source_id,)).fetchone()


def read_secret(path, ref, limit):
    if not ref or len(ref) != 32 or any(char not in "0123456789abcdef" for char in ref):
        return None
    try:
        with os.fdopen(os.open(secret_path(path, ref), os.O_RDONLY | os.O_NOFOLLOW), encoding="ascii") as file:
            if stat.S_IMODE(os.fstat(file.fileno()).st_mode) != 0o600:
                return None
            value = file.read(limit + 1)
            return value if 0 < len(value) <= limit else None
    except (OSError, UnicodeError):
        return None


def load_credential(path, ref, auth):
    """Return a raw access token, or the stored OAuth token record."""
    if auth == "token":
        value = read_secret(path, ref, 512)
        return value if value and valid_secret(value) else None
    value = read_secret(path, ref, MAX_BLOB)
    try:
        blob = json.loads(value) if value else None
    except ValueError:
        return None
    return blob if isinstance(blob, dict) and isinstance(blob.get("access_token"), str) else None


def display_endpoint(config):
    try:
        return endpoint(config.project_ref)
    except ConnectorError:
        return ""


def grantable_assets(db):
    """The whole plant is offered by default; the operator may also type a platform device ID (INV-09)."""
    return [PLANT_SCOPE]


def serialize(db, row):
    info = details(db, row["id"])
    config = SupabaseConfig.model_validate_json(row["config"])
    tested = SupabaseTest.model_validate_json(row["test_result"]) if row["test_result"] else None
    issue = ConnectorFailure.model_validate_json(info["runtime_issue"]) if info["runtime_issue"] else None
    return SupabaseConnector(
        id=row["id"], name=config.name, config=config, endpoint=display_endpoint(config), signed_in=bool(info["secret_ref"]),
        revision=row["revision"], configuration_revision=row["configuration_revision"], enabled=bool(row["enabled"]),
        health="failed" if issue or (tested and not tested.passed) else "healthy" if tested else "untested",
        resources=json.loads(row["resources"]), assets=grantable_assets(db), grants=json.loads(row["grants"]),
        last_test=tested, runtime_issue=issue,
    )


def configure(secrets, setup, current=None, ref=None):
    if not isinstance(setup, SupabaseSetup):
        raise ConnectorError(422, "invalid_source_type", "Use a Supabase project configuration for this connector.")
    config = SupabaseConfig.model_validate(setup.model_dump(exclude={"token"}))
    token = setup.token.get_secret_value() if setup.token is not None else None
    if token is not None and (config.auth != "token" or not valid_secret(token)):
        raise ConnectorError(422, "invalid_credential", "Paste one access token, or choose Sign in with Supabase instead.")
    if token and token in config.name:
        raise ConnectorError(422, "invalid_credential", "Keep the access token in the write-only token field.")
    same_auth = current is not None and config.auth == current.auth
    if config.auth == "token" and token is None and not (same_auth and ref):
        raise ConnectorError(422, "credential_required", "Paste a scoped Supabase access token with Database read access.")
    changed = current is None or config.auth != current.auth or token is not None or config.project_ref != current.project_ref
    if not same_auth or token is not None:
        # The sign-in belongs to the account, so choosing another project keeps it. A new
        # sign-in method or token retires the old credential; OAuth then waits for sign-in.
        ref = secrets.replace(ref, token)
    return config, ref, changed


def create(db, workspace, setup, secrets):
    config, ref, _ = configure(secrets, setup)
    source_id = registry.create_row(db, workspace, config, PREFIX)
    db.execute("INSERT INTO supabase_configurations(source_id, secret_ref) VALUES (?, ?)", (source_id, ref))
    return serialize(db, registry.require_source(db, workspace, source_id))


def known_assets(db, resources):
    # AssetID already holds each resource to the platform ID syntax. The platform owns the topology itself.
    if PLANT_SCOPE in resources and len(resources) > 1:
        raise ConnectorError(422, "invalid_resources", "Grant the whole plant or individual platform devices, not both.")


def edit(db, workspace, source_id, command, secrets):
    row = registry.require_source(db, workspace, source_id)
    registry.expect_revision(row, command.revision)
    current = serialize(db, row)
    if command.replace_snapshot or command.capabilities is not None:
        raise ConnectorError(422, "invalid_source_type", "Supabase grants cover the reviewed read-only database tools.")
    ref = details(db, source_id)["secret_ref"]
    config, changed = current.config, False
    if command.config is not None:
        config, ref, changed = configure(secrets, command.config, config, ref)
    test = None if changed else current.last_test
    passed = test is not None and test.passed
    enabled = command.enabled if command.enabled is not None else current.enabled and not changed
    resources = command.resources if command.resources is not None else ([] if changed else current.resources)
    grants = command.grants if command.grants is not None else ([] if changed else current.grants)
    if enabled and (not passed or (not current.enabled and current.runtime_issue)):
        raise ConnectorError(409, "test_required", "Pass the connection Test before enabling this Supabase project.")
    registry.validate_access(resources, grants, True, resources)
    known_assets(db, resources)
    if enabled and not current.enabled and not (resources and grants):
        raise ConnectorError(409, "access_required", "Select at least one farm asset and agent identity for this project.")
    db.execute("""
        UPDATE snapshot_connectors SET revision = revision + 1, configuration_revision = configuration_revision + ?,
            config = ?, enabled = ?, test_result = ?, resources = ?, grants = ? WHERE id = ?
    """, (int(changed), config.model_dump_json(), enabled, test.model_dump_json() if test else None,
          json.dumps(resources), json.dumps([grant.model_dump() for grant in grants]), source_id))
    db.execute("""
        UPDATE supabase_configurations SET secret_ref = ?, runtime_issue = CASE WHEN ? THEN NULL ELSE runtime_issue END
        WHERE source_id = ?
    """, (ref, changed, source_id))
    registry.grants_for(db, source_id, resources, grants, enabled)
    return serialize(db, registry.require_source(db, workspace, source_id))


def remove(db, workspace, source_id, revision, secrets):
    registry.remove(db, workspace, source_id, revision)
    secrets.replace(details(db, source_id)["secret_ref"], None)
    db.execute("UPDATE supabase_configurations SET secret_ref = NULL WHERE source_id = ?", (source_id,))


def require_oauth(db, workspace, source_id):
    row = registry.require_source(db, workspace, source_id)
    config = SupabaseConfig.model_validate_json(row["config"])
    if config.auth != "oauth":
        raise ConnectorError(422, "invalid_source_type", "This project uses an access token. Choose Sign in with Supabase first.")
    return row, config


def save_sign_in(db, pending, blob, secrets):
    """Store a completed sign-in. A new credential always needs a fresh Test."""
    row, _config = require_oauth(db, pending.workspace_id, pending.source_id)
    registry.expect_revision(row, pending.configuration_revision, "configuration_revision")
    ref = secrets.replace(details(db, pending.source_id)["secret_ref"], blob)
    db.execute("""
        UPDATE snapshot_connectors SET revision = revision + 1, configuration_revision = configuration_revision + 1,
            enabled = 0, test_result = NULL WHERE id = ?
    """, (pending.source_id,))
    db.execute("UPDATE supabase_configurations SET secret_ref = ?, runtime_issue = NULL WHERE source_id = ?",
               (ref, pending.source_id))
    registry.grants_for(db, pending.source_id, [], [], False)


async def bearer(path, workspace, source_id):
    """Return a usable access token, refreshing and re-storing an expiring sign-in."""
    with connect(path) as db:
        row = registry.require_source(db, workspace, source_id)
        config = SupabaseConfig.model_validate_json(row["config"])
        ref = details(db, source_id)["secret_ref"]
    credential = load_credential(path, ref, config.auth)
    if credential is None:
        return config, None
    if isinstance(credential, str):
        return config, credential if config.auth == "token" else None
    if not needs_refresh(credential):
        return config, credential["access_token"]
    fresh = await refresh(credential)
    with secret_changes(path) as secrets, connect(path) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if details(db, source_id)["secret_ref"] == ref:
            db.execute("UPDATE supabase_configurations SET secret_ref = ? WHERE source_id = ?",
                       (secrets.replace(ref, fresh), source_id))
    return config, json.loads(fresh)["access_token"]


async def projects(path, workspace, source_id):
    _config, token = await bearer(path, workspace, source_id)
    return await list_projects(token)


async def probe(path, workspace, row):
    result = SupabaseTest(revision=row["revision"] + 1, configuration_revision=row["configuration_revision"],
                          tested_at=datetime.now(UTC), passed=False)
    try:
        config, token = await bearer(path, workspace, row["id"])
        (name, version), protocol, capabilities, text, _ = await exchange(config.project_ref, token)
        return result.model_copy(update={
            "passed": True, "server_name": name, "server_version": version, "protocol": protocol,
            "capabilities": capabilities, "tables": table_names(text),
        })
    except ConnectorError as exc:
        return result.model_copy(update={"issue": ConnectorFailure(code=exc.code, detail=str(exc))})


def save_test(db, workspace, source_id, result):
    row = registry.require_source(db, workspace, source_id)
    registry.expect_revision(row, result.revision - 1)
    db.execute("UPDATE snapshot_connectors SET revision = ?, test_result = ?, enabled = ? WHERE id = ?",
               (result.revision, result.model_dump_json(), bool(row["enabled"] and result.passed), source_id))
    db.execute("UPDATE supabase_configurations SET runtime_issue = NULL WHERE source_id = ?", (source_id,))
    if not result.passed:
        registry.grants_for(db, source_id, [], [], False)


def save_runtime_issue(db, source_id, exc):
    data = ConnectorFailure(code=exc.code, detail=str(exc)).model_dump_json() if exc else None
    change = db.execute("UPDATE supabase_configurations SET runtime_issue = ? WHERE source_id = ? AND runtime_issue IS NOT ?",
                        (data, source_id, data))
    if change.rowcount:
        db.execute("UPDATE snapshot_connectors SET revision = revision + 1 WHERE id = ?", (source_id,))
