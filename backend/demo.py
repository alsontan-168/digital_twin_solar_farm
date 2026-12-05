import sqlite3
from dataclasses import dataclass
from pathlib import Path

from .contracts import Bootstrap, Persona, Role, Scope, SourceID, Workspace
from .seed import INSPECTION_TASK
from .storage import connect
from .workspace_context import read_clock


@dataclass(frozen=True)
class FarmReadScope:
    """Resolved on the server for this request. Browser input selects only a demo persona."""

    workspace_id: str
    persona: Persona
    task_id: str
    source_ids: frozenset[SourceID]

    def allows(self, workspace_id: str, source: SourceID) -> bool:
        return self.workspace_id == workspace_id and self.task_id == INSPECTION_TASK and source in self.source_ids


def resolve_inspection_scope(path: Path, persona_id: str) -> FarmReadScope | None:
    with connect(path) as db:
        return read_inspection_scope(db, persona_id)


def read_inspection_scope(db: sqlite3.Connection, persona_id: str) -> FarmReadScope | None:
    identity = db.execute("SELECT * FROM demo_personas WHERE id = ?", (persona_id,)).fetchone()
    if identity is None:
        return None
    grants = db.execute("""
        SELECT source_id FROM demo_grants WHERE workspace_id = ? AND role = ? AND task_id = ?
    """, (identity["workspace_id"], identity["role"], INSPECTION_TASK))
    return FarmReadScope(
        workspace_id=identity["workspace_id"],
        persona=Persona(**dict(identity)),
        task_id=INSPECTION_TASK,
        source_ids=frozenset(grant["source_id"] for grant in grants),
    )


def inspect_bootstrap(db: sqlite3.Connection, scope: FarmReadScope, event_cursor: int) -> Bootstrap:
    from .operations_store import list_conversations

    return Bootstrap(
        workspace=Workspace(**dict(db.execute(
            "SELECT id, label, mode FROM demo_workspace WHERE id = ?", (scope.workspace_id,),
        ).fetchone())),
        personas=[Persona(**dict(row)) for row in db.execute(
            "SELECT id, label, role FROM demo_personas WHERE workspace_id = ? ORDER BY id", (scope.workspace_id,),
        )],
        selected=scope.persona,
        roles=[Role(**dict(row)) for row in db.execute("SELECT * FROM agent_roles ORDER BY rowid")],
        conversations=list_conversations(db, scope.workspace_id, scope.persona.id),
        scope=Scope(task_id=scope.task_id, source_ids=sorted(scope.source_ids)),
        context_epoch=read_clock(db, scope.workspace_id).context_epoch,
        revision=db.execute("SELECT revision FROM farm_state WHERE workspace_id = ?", (scope.workspace_id,)).fetchone()[0],
        event_cursor=event_cursor,
    )
