"""A workspace written before the simulator was removed starts on the platform-era schema."""

import sqlite3

from backend import connector_store

# Before e924677..c05bb34 a grant's asset_id had to name a simulator asset, and a view read the table.
LEGACY = """
CREATE TABLE assets (id TEXT PRIMARY KEY, parent_id TEXT);
CREATE TABLE demo_workspace (id TEXT PRIMARY KEY);
CREATE TABLE snapshot_connectors (
    id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL REFERENCES demo_workspace(id), revision INTEGER NOT NULL,
    configuration_revision INTEGER NOT NULL, config TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 0,
    removed INTEGER NOT NULL DEFAULT 0, test_result TEXT, resources TEXT NOT NULL DEFAULT '[]',
    grants TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE snapshot_authorities (
    source_id TEXT NOT NULL REFERENCES snapshot_connectors(id),
    asset_id TEXT NOT NULL REFERENCES assets(id),
    role TEXT NOT NULL,
    identity TEXT NOT NULL,
    generation TEXT NOT NULL,
    PRIMARY KEY (source_id, asset_id, role, identity)
);
CREATE VIEW snapshot_human_source_grants AS
SELECT c.workspace_id, a.identity, a.source_id || ':' || a.asset_id || ':' || a.role AS source_key
FROM snapshot_authorities a JOIN snapshot_connectors c ON c.id = a.source_id
WHERE c.enabled = 1 AND c.removed = 0 AND a.identity IN ('alice', 'bob');
INSERT INTO assets VALUES ('SITE', NULL), ('B01', 'SITE');
INSERT INTO demo_workspace VALUES ('w');
INSERT INTO snapshot_connectors (id, workspace_id, revision, configuration_revision, config, enabled)
    VALUES ('src', 'w', 1, 1, '{}', 1);
INSERT INTO snapshot_authorities VALUES ('src', 'B01', 'platform_engineer', 'alice', 'g1');
"""


def test_legacy_grants_drop_the_asset_reference_and_keep_their_view(tmp_path):
    path = tmp_path / "farm.sqlite3"
    with sqlite3.connect(path) as db:
        db.executescript(LEGACY)

    connector_store.initialize(path)

    with sqlite3.connect(path) as db:
        keys = db.execute("PRAGMA foreign_key_list(snapshot_authorities)").fetchall()
        assert {key[2] for key in keys} == {"snapshot_connectors"}
        assert db.execute("SELECT identity, source_key FROM snapshot_human_source_grants").fetchall() == [
            ("alice", "src:B01:platform_engineer")]
