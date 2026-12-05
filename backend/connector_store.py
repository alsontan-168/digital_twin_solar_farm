"""Durable registry, staged previews and immutable snapshot evidence."""

import json
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from .connector_contracts import MAX_CONNECTORS, ConnectorError, SnapshotIngestion
from .seed import PLANT_SCOPE
from .storage import connect

SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshot_connectors (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES demo_workspace(id),
    revision INTEGER NOT NULL,
    configuration_revision INTEGER NOT NULL,
    config TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 0,
    removed INTEGER NOT NULL DEFAULT 0,
    test_result TEXT,
    resources TEXT NOT NULL DEFAULT '[]',
    grants TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS snapshot_ingestions (
    source_id TEXT NOT NULL REFERENCES snapshot_connectors(id),
    configuration_revision INTEGER NOT NULL,
    record TEXT NOT NULL,
    PRIMARY KEY (source_id, configuration_revision)
);
CREATE TABLE IF NOT EXISTS snapshot_authorities (
    source_id TEXT NOT NULL REFERENCES snapshot_connectors(id),
    asset_id TEXT NOT NULL,
    role TEXT NOT NULL,
    identity TEXT NOT NULL,
    generation TEXT NOT NULL,
    PRIMARY KEY (source_id, asset_id, role, identity)
);
CREATE TABLE IF NOT EXISTS snapshot_run_receipts (
    root_id TEXT NOT NULL,
    source_key TEXT NOT NULL,
    source_id TEXT NOT NULL REFERENCES snapshot_connectors(id),
    asset_id TEXT NOT NULL,
    role TEXT NOT NULL,
    configuration_revision INTEGER NOT NULL,
    connector_revision INTEGER NOT NULL,
    authorities TEXT NOT NULL,
    PRIMARY KEY (root_id, source_key)
);
CREATE VIEW IF NOT EXISTS snapshot_human_source_grants AS
SELECT c.workspace_id, a.identity, a.source_id || ':' || a.asset_id || ':' || a.role AS source_key
FROM snapshot_authorities a JOIN snapshot_connectors c ON c.id = a.source_id
WHERE c.enabled = 1 AND c.removed = 0 AND a.identity IN ('alice', 'bob');
CREATE TABLE IF NOT EXISTS remote_mcp_configurations (
    source_id TEXT PRIMARY KEY REFERENCES snapshot_connectors(id),
    secret_ref TEXT,
    capabilities TEXT NOT NULL DEFAULT '[]',
    runtime_issue TEXT
);
CREATE TABLE IF NOT EXISTS supabase_configurations (
    source_id TEXT PRIMARY KEY REFERENCES snapshot_connectors(id),
    secret_ref TEXT,
    runtime_issue TEXT
);
CREATE TABLE IF NOT EXISTS supabase_evidence (
    id TEXT PRIMARY KEY,
    source_key TEXT NOT NULL,
    message_id TEXT NOT NULL REFERENCES conversation_turns(id),
    record TEXT NOT NULL
);
"""

def initialize(path):
    with connect(path) as db:
        with db:
            db.executescript(SCHEMA)
        drop_asset_reference(db, "snapshot_authorities")
        adopt_plant_scope(db)


def adopt_plant_scope(db):
    """Re-key grants on the removed simulator's farm root to the whole plant, once.

    Grants on the simulator's blocks, strings and modules stay as they were. No platform ID matches them, so they
    grant nothing until the operator edits the connector.
    """
    if db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'assets'").fetchone() is None:
        return
    roots = [row[0] for row in db.execute("SELECT id FROM assets WHERE parent_id IS NULL")]
    if not roots:
        return
    marks = ", ".join("?" for _ in roots)
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(f"UPDATE snapshot_authorities SET asset_id = ? WHERE asset_id IN ({marks})", (PLANT_SCOPE, *roots))
        for row in db.execute("SELECT id, resources FROM snapshot_connectors WHERE resources IS NOT NULL").fetchall():
            resources = json.loads(row["resources"])
            adopted = [PLANT_SCOPE if item in roots else item for item in resources]
            if adopted != resources:
                db.execute("UPDATE snapshot_connectors SET resources = ? WHERE id = ?", (json.dumps(adopted), row["id"]))


def drop_asset_reference(db, table):
    """Rebuild a table whose asset_id had to name a row of the removed simulator topology.

    Grants and imports now name platform device IDs, which an older workspace's topology does not hold.
    """
    if not any(key["table"] == "assets" for key in db.execute(f"PRAGMA foreign_key_list({table})")):
        return
    sql = db.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone()[0]
    rebuilt = sql.replace(f"CREATE TABLE {table}", f"CREATE TABLE {table}_upgrade", 1).replace(" REFERENCES assets(id)", "")
    indexes = [row[0] for row in db.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'index' AND tbl_name = ? AND sql IS NOT NULL", (table,))]
    # SQLite refuses the rename while a view still reads the dropped table, so views go and come back
    # around the rebuild (https://www.sqlite.org/lang_altertable.html#otheralter).
    views = db.execute("SELECT name, sql FROM sqlite_master WHERE type = 'view'").fetchall()
    db.execute("PRAGMA foreign_keys = OFF")
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            for name, _ in views:
                db.execute(f'DROP VIEW "{name}"')
            db.execute(rebuilt)
            db.execute(f"INSERT INTO {table}_upgrade SELECT * FROM {table} ORDER BY rowid")
            db.execute(f"DROP TABLE {table}")
            db.execute(f"ALTER TABLE {table}_upgrade RENAME TO {table}")
            for index in indexes:
                db.execute(index)
            for _, sql in views:
                db.execute(sql)
    finally:
        db.execute("PRAGMA foreign_keys = ON")


def source_row(db, workspace, source_id):
    return db.execute("""
        SELECT * FROM snapshot_connectors WHERE id = ? AND workspace_id = ? AND removed = 0
    """, (source_id, workspace)).fetchone()


def require_source(db, workspace, source_id):
    row = source_row(db, workspace, source_id)
    if row is None:
        raise ConnectorError(404, "source_unavailable", "Select a configured connector.")
    return row


def expect_revision(row, revision, column="revision"):
    if row[column] != revision:
        raise ConnectorError(409, "stale_configuration", "Refresh the connector before retrying this change.")


def source_fields(db, row):
    ingestion = db.execute("""
        SELECT record FROM snapshot_ingestions WHERE source_id = ? ORDER BY configuration_revision DESC LIMIT 1
    """, (row["id"],)).fetchone()
    return {
        "resources": json.loads(row["resources"]),
        "grants": json.loads(row["grants"]),
        "ingestion": SnapshotIngestion.model_validate_json(ingestion["record"]) if ingestion else None,
    }


def registry(db, workspace, serializers):
    """The workspace's connectors. An older workspace's telemetry or weather snapshots are no longer served."""
    rows = db.execute("""
        SELECT * FROM snapshot_connectors WHERE workspace_id = ? AND removed = 0 ORDER BY rowid
    """, (workspace,))
    registered: list[Any] = []
    for row in rows:
        kind = row["id"].partition("-")[0]
        if kind in serializers:
            registered.append(serializers[kind](db, row))
    return registered


def create_row(db, workspace, config, prefix):
    count = db.execute("""
        SELECT count(*) FROM snapshot_connectors WHERE workspace_id = ? AND removed = 0
    """, (workspace,)).fetchone()[0]
    if count >= MAX_CONNECTORS:
        raise ConnectorError(409, "connector_limit", f"Remove a connector before exceeding {MAX_CONNECTORS} active records.")
    source_id = f"{prefix}-{uuid4().hex}"
    db.execute("""
        INSERT INTO snapshot_connectors(id, workspace_id, revision, configuration_revision, config)
        VALUES (?, ?, 1, 1, ?)
    """, (source_id, workspace, config.model_dump_json()))
    return source_id


def validate_access(resources, grants, passed, discovered_assets):
    if len(set(resources)) != len(resources) or len({grant.role for grant in grants}) != len(grants) or any(
        len(set(grant.identities)) != len(grant.identities) for grant in grants
    ):
        raise ConnectorError(422, "ambiguous_access", "Select each resource, role and identity once.")
    if resources and (not passed or not set(resources) <= set(discovered_assets)):
        raise ConnectorError(422, "invalid_resources", "Select only asset IDs discovered in a successful test.")


def grants_for(db, source_id, resources, grants, enabled):
    desired = {(asset, grant.role, identity) for asset in resources for grant in grants for identity in grant.identities
               if enabled}
    current = {tuple(row) for row in db.execute("""
        SELECT asset_id, role, identity FROM snapshot_authorities WHERE source_id = ?
    """, (source_id,))}
    db.executemany("""
        DELETE FROM snapshot_authorities WHERE source_id = ? AND asset_id = ? AND role = ? AND identity = ?
    """, [(source_id, *authority) for authority in sorted(current - desired)])
    db.executemany("INSERT INTO snapshot_authorities VALUES (?, ?, ?, ?, ?)",
                   [(source_id, *authority, uuid4().hex) for authority in sorted(desired - current)])


def edit(db, workspace, source_id, command, *, serializer, commit, discard):
    row = require_source(db, workspace, source_id)
    expect_revision(row, command.revision)
    current = serializer(db, row)
    config = command.config or current.config
    changed = config.model_dump(exclude={"name"}) != current.config.model_dump(exclude={"name"}) or command.replace_snapshot
    enabled = command.enabled if command.enabled is not None else current.enabled and not changed
    test = None if changed else current.last_test
    resources = command.resources if command.resources is not None else ([] if changed else current.resources)
    grants = command.grants if command.grants is not None else current.grants
    validate_access(resources, grants, test and test.passed, test.discovered_assets if test else [])
    if enabled:
        if not test or not test.passed:
            raise ConnectorError(409, "test_required", "Test a valid snapshot for this configuration first.")
        if not current.enabled and (not resources or not grants):
            raise ConnectorError(409, "access_required", "Select at least one previewed asset and one agent identity.")
        if current.ingestion is None or current.ingestion.configuration_revision != current.configuration_revision:
            commit(db, current, test)
    if changed:
        discard(db, source_id)
    db.execute("""
        UPDATE snapshot_connectors SET revision = revision + 1, configuration_revision = configuration_revision + ?,
            config = ?, enabled = ?, test_result = ?, resources = ?, grants = ? WHERE id = ?
    """, (int(changed), config.model_dump_json(), enabled, test.model_dump_json() if test else None,
          json.dumps(resources), json.dumps([grant.model_dump() for grant in grants]), source_id))
    grants_for(db, source_id, resources, grants, enabled)
    return serializer(db, require_source(db, workspace, source_id))


def save_ingestion(db, current, row_count):
    receipt = SnapshotIngestion(configuration_revision=current.configuration_revision,
                                committed_at=datetime.now(UTC), row_count=row_count)
    db.execute("INSERT INTO snapshot_ingestions VALUES (?, ?, ?)",
               (current.id, current.configuration_revision, receipt.model_dump_json()))


def remove(db, workspace, source_id, revision, *, discard=None):
    """Tombstone a connector. Imported media passes `discard` to drop its staged uploads."""
    row = require_source(db, workspace, source_id)
    expect_revision(row, revision)
    grants_for(db, source_id, [], [], False)
    if discard:
        discard(db, source_id)
    db.execute("UPDATE snapshot_connectors SET enabled = 0, removed = 1, test_result = NULL WHERE id = ?", (source_id,))
