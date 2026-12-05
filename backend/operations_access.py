"""Source dependencies of group context, replies and persisted tool results."""

import json

from .memory_context import inherit_dependencies, valid_dependencies_sql

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversation_source_uses (
    message_id TEXT PRIMARY KEY REFERENCES conversation_turns(id),
    sources TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS conversation_source_origins (
    message_id TEXT NOT NULL REFERENCES conversation_turns(id),
    origin_message_id TEXT NOT NULL REFERENCES conversation_turns(id),
    PRIMARY KEY (message_id, origin_message_id)
);
"""


def member_sources_sql(message, workspace, conversation):
    return f"""NOT EXISTS (
        SELECT 1 FROM conversation_source_uses used JOIN json_each(used.sources) source
        JOIN conversation_members member ON member.workspace_id = {workspace}
            AND member.conversation_id = {conversation} AND member.kind = 'human'
        LEFT JOIN demo_personas persona ON persona.workspace_id = member.workspace_id AND persona.id = member.member_id
        WHERE used.message_id = {message} AND NOT EXISTS (
            SELECT 1 FROM demo_grants grant_row WHERE grant_row.workspace_id = persona.workspace_id
              AND grant_row.role = persona.role AND grant_row.task_id = 'farm-inspection'
              AND grant_row.source_id = source.value
        ) AND NOT EXISTS (
            SELECT 1 FROM snapshot_human_source_grants snapshot
            WHERE snapshot.workspace_id = member.workspace_id AND snapshot.identity = member.member_id
              AND snapshot.source_key = source.value
        )
    )"""


def permitted_run_sources_sql(message):
    return f"""NOT EXISTS (
        SELECT 1 FROM conversation_source_uses used JOIN json_each(used.sources) source
        WHERE used.message_id = {message} AND (source.value GLOB 'mcp-*' OR source.value GLOB 'supabase-*' OR source.value GLOB 'tool-*' OR source.value GLOB 'media-*') AND NOT EXISTS (
            SELECT 1 FROM snapshot_run_receipts receipt WHERE receipt.root_id = ? AND receipt.source_key = source.value
        )
    )"""


def current_frozen_sources_sql(message, workspace):
    return f"""NOT EXISTS (
        SELECT 1 FROM conversation_source_uses used JOIN json_each(used.sources) source
        JOIN conversation_turns source_turn ON source_turn.id = used.message_id
        WHERE used.message_id = {message} AND (source.value GLOB 'mcp-*' OR source.value GLOB 'supabase-*' OR source.value GLOB 'tool-*' OR source.value GLOB 'media-*') AND NOT EXISTS (
            SELECT 1 FROM snapshot_run_receipts receipt JOIN snapshot_connectors connector ON connector.id = receipt.source_id
            WHERE receipt.root_id = source_turn.task_id AND receipt.source_key = source.value
              AND connector.workspace_id = {workspace} AND connector.enabled = 1 AND connector.removed = 0
              AND {origin_caller_sql("source_turn")}
              AND receipt.configuration_revision = connector.configuration_revision
              AND NOT EXISTS (
                SELECT 1 FROM conversation_members viewer WHERE viewer.workspace_id = {workspace}
                  AND viewer.conversation_id = source_turn.conversation_id AND viewer.kind = 'human'
                  AND (NOT EXISTS (SELECT 1 FROM json_each(receipt.authorities) pinned WHERE pinned.key = viewer.member_id)
                    OR (source.value GLOB 'media-*' AND NOT EXISTS (
                        SELECT 1 FROM demo_personas p JOIN demo_grants g ON g.workspace_id = p.workspace_id AND g.role = p.role
                        WHERE p.id = viewer.member_id AND p.workspace_id = viewer.workspace_id
                          AND g.task_id = 'farm-inspection' AND g.source_id = 'inspection-media'
                    )))

              )
              AND NOT EXISTS (
                SELECT 1 FROM json_each(receipt.authorities) pinned
                WHERE NOT EXISTS (
                    SELECT 1 FROM snapshot_authorities current
                    WHERE current.source_id = receipt.source_id AND current.asset_id = receipt.asset_id
                      AND current.role = receipt.role AND current.identity = pinned.key AND current.generation = pinned.value
                )
              )
        )
    )"""


def origin_caller_sql(turn):
    return f"""EXISTS (
        SELECT 1 FROM conversation_members author WHERE author.workspace_id = {turn}.workspace_id
          AND author.conversation_id = {turn}.conversation_id AND author.kind = 'human'
          AND author.member_id = {turn}.caller_id
    )"""


def conversation_humans(db, workspace, conversation):
    return {row[0] for row in db.execute("""
        SELECT member_id FROM conversation_members WHERE workspace_id = ? AND conversation_id = ? AND kind = 'human'
    """, (workspace, conversation))}


def permitted_sources_sql(message, workspace, conversation):
    # A borrowed peer result keeps the originating audience and author's
    # authority, including when it is referenced through another exchange.
    return f"""({member_sources_sql(message, workspace, conversation)}
    AND {current_frozen_sources_sql(message, workspace)}
    AND {valid_dependencies_sql(message, conversation=True)} AND NOT EXISTS (
        WITH RECURSIVE origins (id) AS (
            SELECT link.origin_message_id FROM conversation_source_origins link WHERE link.message_id = {message}
            UNION
            SELECT link.origin_message_id FROM conversation_source_origins link JOIN origins ON origins.id = link.message_id
        )
        SELECT 1 FROM origins JOIN conversation_turns origin ON origin.id = origins.id
        WHERE origin.workspace_id <> {workspace}
           OR (origin.conversation_id <> {conversation} AND origin.audience <> 'workspace')
           OR NOT {origin_caller_sql("origin")}
           OR NOT {member_sources_sql("origin.id", "origin.workspace_id", "origin.conversation_id")}
           OR NOT {valid_dependencies_sql("origin.id", conversation=True)}
           OR NOT {current_frozen_sources_sql("origin.id", "origin.workspace_id")}
           OR EXISTS (
                SELECT 1 FROM conversation_members recipient
                WHERE recipient.workspace_id = {workspace} AND recipient.conversation_id = {conversation}
                  AND recipient.kind = 'human' AND NOT EXISTS (
                    SELECT 1 FROM conversation_members shared WHERE shared.workspace_id = origin.workspace_id
                      AND shared.conversation_id = origin.conversation_id AND shared.kind = 'human'
                      AND shared.member_id = recipient.member_id
                )
           )
    ))"""


def record_peer_origin(db, message_id, origin_message_id):
    if message_id != origin_message_id:
        db.execute("INSERT OR IGNORE INTO conversation_source_origins VALUES (?, ?)", (message_id, origin_message_id))
        record_sources(db, message_id, source_uses(db, origin_message_id))
        inherit_dependencies(db, message_id, [origin_message_id])


def inherit_peer_origins(db, message_id, previous_ids):
    db.executemany("""
        INSERT OR IGNORE INTO conversation_source_origins
        SELECT ?, source.origin_message_id FROM conversation_source_origins source
        WHERE source.message_id = ? AND source.origin_message_id <> ?
    """, ((message_id, prior, message_id) for prior in previous_ids))
    inherit_dependencies(db, message_id, previous_ids)
    db.executemany("""
        INSERT OR IGNORE INTO conversation_source_origins
        SELECT ?, prior.message_id FROM conversation_source_uses prior
        WHERE prior.message_id = ? AND prior.message_id <> ?
          AND EXISTS (SELECT 1 FROM json_each(prior.sources) source WHERE source.value GLOB 'mcp-*' OR source.value GLOB 'supabase-*' OR source.value GLOB 'tool-*' OR source.value GLOB 'media-*')
    """, ((message_id, prior, message_id) for prior in previous_ids))


def source_uses(db, message_id):
    row = db.execute("SELECT sources FROM conversation_source_uses WHERE message_id = ?", (message_id,)).fetchone()
    return set(json.loads(row[0])) if row else set()


def record_sources(db, message_id, sources):
    combined = source_uses(db, message_id) | sources
    db.execute("""
        INSERT INTO conversation_source_uses VALUES (?, ?)
        ON CONFLICT(message_id) DO UPDATE SET sources = excluded.sources
        WHERE conversation_source_uses.sources <> excluded.sources
    """, (message_id, json.dumps(sorted(combined))))


def group_access_stamp(db, scope):
    """Compare current membership and grants without sending either over SSE."""
    audience = tuple(map(tuple, db.execute("""
        SELECT m.conversation_id, m.member_id, g.source_id FROM conversation_members m
        LEFT JOIN demo_personas p ON p.workspace_id = m.workspace_id AND p.id = m.member_id
        LEFT JOIN demo_grants g ON g.workspace_id = p.workspace_id AND g.role = p.role
          AND g.task_id = 'farm-inspection'
        WHERE m.workspace_id = ? AND m.kind = 'human' AND EXISTS (
            SELECT 1 FROM conversation_members viewer
            WHERE viewer.workspace_id = m.workspace_id AND viewer.conversation_id = m.conversation_id
              AND viewer.member_id = ? AND viewer.kind = 'human'
        )
        ORDER BY m.conversation_id, m.member_id, g.source_id
    """, (scope.workspace_id, scope.persona.id))))
    memory = tuple(map(tuple, db.execute("""
        SELECT role_id, id, revision FROM role_memory WHERE workspace_id = ?
        UNION ALL
        SELECT role_id, id, revision FROM private_role_preference WHERE workspace_id = ? AND persona_id = ?
        ORDER BY role_id, id, revision
    """, (scope.workspace_id, scope.workspace_id, scope.persona.id))))
    sources = tuple(map(tuple, db.execute("""
        SELECT current.identity, current.source_id, current.asset_id, current.role, current.generation,
            connector.configuration_revision, connector.revision
        FROM snapshot_authorities current
        JOIN snapshot_authorities viewer ON viewer.source_id = current.source_id
            AND viewer.asset_id = current.asset_id AND viewer.role = current.role AND viewer.identity = ?
        JOIN snapshot_connectors connector ON connector.id = current.source_id
        WHERE connector.workspace_id = ? AND connector.enabled = 1 AND connector.removed = 0
            AND current.identity IN ('alice', 'bob')
            AND (connector.id GLOB 'supabase-*' OR connector.id GLOB 'tool-*' OR EXISTS (
                SELECT 1 FROM snapshot_ingestions ingestion WHERE ingestion.source_id = connector.id
                  AND ingestion.configuration_revision = connector.configuration_revision
            ))
        ORDER BY current.identity, current.source_id, current.asset_id, current.role
    """, (scope.persona.id, scope.workspace_id))))
    # A read and its revocation can both commit between stream batches. Keep
    # the connector revision for runs this viewer could already have seen,
    # even after the current-authority rows disappear.
    received_sources = tuple(map(tuple, db.execute("""
        SELECT DISTINCT connector.id, connector.revision FROM snapshot_run_receipts receipt
        JOIN snapshot_connectors connector ON connector.id = receipt.source_id
        JOIN conversation_turns origin ON origin.task_id = receipt.root_id AND origin.recipient_id = receipt.role
        JOIN workspace_context clock ON clock.workspace_id = origin.workspace_id AND clock.run_id = origin.run_id
            AND clock.context_epoch = origin.context_epoch
        JOIN conversation_members viewer ON viewer.workspace_id = origin.workspace_id
            AND viewer.conversation_id = origin.conversation_id AND viewer.kind = 'human'
        WHERE origin.workspace_id = ? AND viewer.member_id = ?
          AND EXISTS (SELECT 1 FROM json_each(receipt.authorities) pinned WHERE pinned.key = viewer.member_id)
        ORDER BY connector.id, connector.revision
    """, (scope.workspace_id, scope.persona.id))))
    staged_media = ()
    if scope.persona.id == "alice" and scope.persona.role == "operator" and "inspection-media" in scope.source_ids:
        staged_media = tuple(map(tuple, db.execute("""
            SELECT id, revision FROM snapshot_connectors
            WHERE workspace_id = ? AND removed = 0 AND id GLOB 'media-*' ORDER BY id
        """, (scope.workspace_id,))))
    return audience, sources, memory, received_sources, staged_media
