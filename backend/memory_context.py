"""Scoped memory input and revision lineage for prompt and reply boundaries."""

import json

from .agent_definitions import shared
from .role_memory import facts, private_preferences

FACT_PREFIX = "Optional scoped factual data\n"
FACT_POLICY = shared("memory-policy")


def field_data(value):
    return FACT_PREFIX + json.dumps(value, ensure_ascii=False, separators=(",", ":")).replace(
        "<", "\\u003c",
    ).replace(">", "\\u003e").replace("&", "\\u0026")


def fact_excerpt(fact):
    # The profile and the canonical source case retain the unabridged provenance.
    return fact.model_dump(mode="json", include={
        "id", "revision", "role_id", "case_id", "run_id", "asset_id", "affected_footprint", "action", "result",
        "service_target_id",
        "cause_status", "verified_at", "validity", "status", "configuration", "verdict_id", "contract_id",
    }) | {"calculation_id": fact.calculation.get("id")}


def select_facts(db, workspace, role, asset, sources, run_id):
    if not asset:
        return []
    return [fact for fact in facts(db, workspace, role, sources, asset_id=asset)
            if fact.status == "verified" and fact.run_id == run_id][:2]


def prompt_facts(db, owner, workspace, role, asset, sources, run_id, *, persona=None):
    selected = select_facts(db, workspace, role, asset, sources, run_id)
    preferences = private_preferences(db, workspace, role, persona) if persona else []
    bind_dependencies(db, owner, workspace, role, selected, preferences, persona)
    return prompt_data(selected, preferences), {source for item in selected for source in item.source_ids}


def prompt_data(selected, preferences=()):
    if not selected and not preferences:
        return None
    return field_data({
        "verified_historical_outcomes": [fact_excerpt(fact) for fact in selected],
        "private_preferences": [pref.model_dump(mode="json") for pref in preferences],
    })


def bind_dependencies(db, owner, workspace, role, selected, preferences=(), persona=None):
    db.executemany("INSERT OR IGNORE INTO memory_dependencies VALUES (?, ?, ?, ?, ?, ?)", [
        (owner, workspace, role, "", item.id, item.revision) for item in selected
    ] + [
        (owner, workspace, role, persona, item.id, item.revision) for item in preferences
    ])


def inherit_dependencies(db, owner, previous_ids):
    db.executemany("""
        INSERT OR IGNORE INTO memory_dependencies
        SELECT ?, workspace_id, role_id, persona_id, fact_id, revision FROM memory_dependencies WHERE owner_id = ?
    """, ((owner, prior) for prior in previous_ids))


def uses_private_preferences(db, owner):
    return bool(db.execute("""
        SELECT 1 FROM memory_dependencies WHERE owner_id = ? AND persona_id <> '' LIMIT 1
    """, (owner,)).fetchone())


def valid_dependencies_sql(owner, *, conversation=False):
    private_scope = """
        OR NOT EXISTS (
            SELECT 1 FROM conversation_turns turn
            WHERE turn.id = dep.owner_id AND turn.workspace_id = dep.workspace_id
              AND turn.audience = dep.persona_id AND turn.caller_id = dep.persona_id AND turn.recipient_id = dep.role_id
        )
    """ if conversation else "OR 1"
    return f"""NOT EXISTS (
        SELECT 1 FROM memory_dependencies dep
        LEFT JOIN role_memory fact ON dep.persona_id = '' AND fact.id = dep.fact_id
            AND fact.workspace_id = dep.workspace_id AND fact.role_id = dep.role_id
        LEFT JOIN private_role_preference pref ON dep.persona_id <> '' AND pref.id = dep.fact_id
            AND pref.workspace_id = dep.workspace_id AND pref.role_id = dep.role_id AND pref.persona_id = dep.persona_id
        WHERE dep.owner_id = {owner} AND (
            (dep.persona_id = '' AND (fact.revision IS NULL OR fact.revision <> dep.revision OR fact.active = 0))
            OR (dep.persona_id <> '' AND (pref.text IS NULL OR pref.revision <> dep.revision {private_scope}))
        )
    )"""
