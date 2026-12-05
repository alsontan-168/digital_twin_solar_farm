"""One access policy for connector grants and run-scoped connector reads."""

import json

from .seed import PLANT_SCOPE

AUTHORITY_SQL = """
    SELECT a.*, c.configuration_revision, c.revision FROM snapshot_authorities a
    JOIN snapshot_connectors c ON c.id = a.source_id
    WHERE c.workspace_id = ? AND c.enabled = 1 AND c.removed = 0
"""


def persona_exists(db, workspace, identity):
    return db.execute("SELECT 1 FROM demo_personas WHERE workspace_id = ? AND id = ?",
                      (workspace, identity)).fetchone() is not None


def within(column):
    """SQL for: the asset in `column` is the bound scope or below it (platform IDs nest with dots)."""
    return f"(? = '{PLANT_SCOPE}' OR {column} = ? OR {column} GLOB ? || '.*')"


def scope_params(asset_id):
    return (asset_id, asset_id, asset_id)


def snapshot_run_grants(db, root_id, workspace, role, identities, asset_id):
    """Freeze only authorities granted to every identity at the assigned asset or its descendants."""
    db.executemany("INSERT INTO snapshot_run_receipts VALUES (?, ?, ?, ?, ?, ?, ?, ?)", [
        (root_id, f"{source}:{asset}:{agent}", source, asset, agent, config_revision, revision, json.dumps(generations))
        for (source, asset, agent, config_revision, revision), generations
        in snapshot_scope_grants(db, workspace, role, identities, asset_id)
    ])


def snapshot_scope_grants(db, workspace, role, identities, asset_id):
    """Resolve the same audience and initial role scope for a root or its profile."""
    if not identities or any(identity != "farm-service" and not persona_exists(db, workspace, identity)
                             for identity in identities):
        return []
    params = (workspace, *scope_params(asset_id), json.dumps(identities))
    rows = db.execute(AUTHORITY_SQL + f"""
        AND ({within("a.asset_id")} OR a.source_id GLOB 'tool-*') AND a.identity IN (SELECT value FROM json_each(?))
        ORDER BY a.source_id, a.asset_id, a.identity
    """, params)
    grouped = {}
    for row in rows:
        key = (row["source_id"], row["asset_id"], row["role"], row["configuration_revision"], row["revision"])
        grouped.setdefault(key, {})[row["identity"]] = row["generation"]
    audience = set(identities)
    # Pin potential specialists only on resource pairs the initiating role can read.
    parent_resources = {(source, asset) for (source, asset, agent, _, _), grants in grouped.items()
                        if agent == role and grants.keys() == audience}
    return [(key, grants) for key, grants in grouped.items()
            if key[:2] in parent_resources and grants.keys() == audience]


def tool_run_receipts(db, root_id, role):
    """Farm-wide remote MCP grants pinned when this task started."""
    return db.execute("""
        SELECT * FROM snapshot_run_receipts WHERE root_id = ? AND role = ? AND source_id GLOB 'tool-*' ORDER BY source_id
    """, (root_id, role)).fetchall()


def receipt_is_current(db, workspace, receipt):
    generations = json.loads(receipt["authorities"])
    current = {row["identity"]: row["generation"] for row in db.execute(AUTHORITY_SQL + """
        AND a.source_id = ? AND a.asset_id = ? AND a.role = ? AND c.configuration_revision = ?
          AND a.identity IN (SELECT value FROM json_each(?))
    """, (workspace, receipt["source_id"], receipt["asset_id"], receipt["role"],
          receipt["configuration_revision"], json.dumps(list(generations))))}
    return generations == current and all(identity == "farm-service" or persona_exists(db, workspace, identity)
                                          for identity in generations)


def inherited_snapshot_versions(db, origin_id, sources):
    return [tuple(row) for row in db.execute("""
        SELECT source_key, configuration_revision, authorities FROM snapshot_run_receipts
        WHERE root_id = ? AND source_key IN (SELECT value FROM json_each(?))
        ORDER BY source_key
    """, (origin_id, json.dumps(sorted(sources))))]


def used_snapshots_current(db, workspace, root_id, sources):
    for source in sources:
        if source.startswith(("mcp-", "supabase-", "media-", "tool-")):
            receipt = db.execute("SELECT * FROM snapshot_run_receipts WHERE root_id = ? AND source_key = ?",
                                 (root_id, source)).fetchone()
            if receipt is None or not receipt_is_current(db, workspace, receipt):
                return False
    return True
