"""The demo workspace: two personas, the three agent roles and the personas' source grants."""

import sqlite3

from .agent_definitions import definitions

WORKSPACE_ID = "solar-demo"
INSPECTION_TASK = "farm-inspection"
# Connector grants name the whole plant with this scope, or a platform device ID below it (INV-09.PV07).
PLANT_SCOPE = "PLANT"
# Sources of the removed built-in simulator. Older workspaces may still hold grants to them.
RETIRED_SOURCES = frozenset({"farm-topology", "synthetic-telemetry", "field-resources", "field-ops-fixtures"})
GRANTS = (
    # Imported inspection media (decision D6). Every persona joins the conversation source in operations_store.
    ("operator", "inspection-media"),
)


def seed_demo(db: sqlite3.Connection, *, only_missing: bool = False) -> None:
    insert = "INSERT OR IGNORE" if only_missing else "INSERT"
    db.execute(f"{insert} INTO demo_workspace VALUES (?, 'Solar Operations', 'controlled_demo')", (WORKSPACE_ID,))
    db.executemany(f"{insert} INTO demo_personas VALUES (?, ?, ?, ?)", [
        ("alice", WORKSPACE_ID, "Operator Alice", "operator"),
        ("bob", WORKSPACE_ID, "Engineer Bob", "engineer"),
    ])
    db.executemany(f"{insert} INTO agent_roles VALUES (?, ?)",
                   [(role, definition.label) for role, definition in definitions().items()])
    db.executemany(f"{insert} INTO demo_grants VALUES (?, ?, ?, ?)",
                   [(WORKSPACE_ID, role, INSPECTION_TASK, source) for role, source in GRANTS])
