"""The workspace event stream (/api/events): conversation activity each persona may see."""

import json
import sqlite3

from .contracts import FarmEvent
from .demo import FarmReadScope, resolve_inspection_scope
from .operations_access import group_access_stamp, permitted_sources_sql
from .storage import connect


def event_rows(db: sqlite3.Connection, scope: FarmReadScope, after: int, newest_first: bool):
    if not scope.source_ids:
        return []
    placeholders = ", ".join("?" for _ in scope.source_ids)
    order = "DESC" if newest_first else "ASC"
    limit = 1 if newest_first else 100
    # Older workspaces still hold the removed simulator's events; only conversation activity is served.
    return db.execute(f"""
        SELECT * FROM farm_events
        WHERE workspace_id = ? AND id > ? AND kind = 'conversation.activity' AND audience IN ('workspace', ?, ?)
            AND source_id IN ({placeholders}) AND EXISTS (
                SELECT 1 FROM conversation_members AS member
                JOIN workspace_context AS context ON context.workspace_id = member.workspace_id
                WHERE member.workspace_id = farm_events.workspace_id AND member.kind = 'human' AND member.member_id = ?
                  AND member.conversation_id = json_extract(payload, '$.conversation_id')
                  AND context.run_id = json_extract(payload, '$.run_id')
                  AND context.context_epoch = json_extract(payload, '$.context_epoch')
            )
            AND {permitted_sources_sql("farm_events.entity_id", "farm_events.workspace_id",
                                       "json_extract(farm_events.payload, '$.conversation_id')")}
        ORDER BY id {order}
        LIMIT ?
    """, (scope.workspace_id, after, scope.persona.role, scope.persona.id, *scope.source_ids, scope.persona.id, limit))


def event_cursor(db: sqlite3.Connection, scope: FarmReadScope) -> int:
    return next((row["id"] for row in event_rows(db, scope, after=0, newest_first=True)), 0)


def stream_batch(path, initial_scope, after):
    scope = resolve_inspection_scope(path, initial_scope.persona.id)
    if scope is None or scope.workspace_id != initial_scope.workspace_id:
        return [], ()
    with connect(path) as db:
        db.execute("BEGIN")
        stamp = group_access_stamp(db, scope)
        events = []
        for row in event_rows(db, scope, after, newest_first=False):
            data = dict(row)
            data["payload"] = json.loads(data["payload"])
            events.append(FarmEvent(**data))
        return events, stamp
