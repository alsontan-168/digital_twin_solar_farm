from typing import get_args

import pytest

from backend import agent_definitions
from backend.agent_definitions import AGENTS_DIR, SHARED, AgentDefinition, definitions, memory, shared, skill, soul
from backend.agent_settings import LOCAL_TOOLS, documents, tool_catalog
from backend.operations_store import CHAT_SOURCE, ROLE_IDS
from backend.operations_tasks import ROLE_SOURCES, ROLES
from backend.peer_contracts import AgentID
from backend.vsf.config import AGENT_ROLES
from backend.vsf.tools import PLATFORM_ROLE_TOOLS, platform_role_tools

KNOWN_SOURCES = {CHAT_SOURCE, "vsf-platform"}


def test_each_agent_folder_holds_a_profile_soul_memory_and_skills():
    folders = sorted(path.name for path in AGENTS_DIR.iterdir() if path.is_dir() and path.name != SHARED)
    assert folders == sorted(get_args(AgentID)) == sorted(ROLE_IDS)
    for role in folders:
        files = {path.name for path in (AGENTS_DIR / role).iterdir()}
        assert {"agent.json", "SOUL.md", "MEMORY.md", "skills"} <= files, role
        assert files <= {"agent.json", "SOUL.md", "MEMORY.md", "skills"}, f"{role} has unexpected files {files}"
        assert soul(role).strip(), role
        assert definitions()[role].id == role


def test_agent_json_names_only_real_tools_sources_and_skills():
    for role, definition in definitions().items():
        platform = PLATFORM_ROLE_TOOLS[AGENT_ROLES[role]]
        # Every platform tool of the role is listed, plus only the local tools its runs add.
        assert platform <= set(definition.tools) <= platform | set(LOCAL_TOOLS), role
        assert set(tool_catalog(role)) == set(definition.tools), role
        assert all(tool_catalog(role).values()), role
        assert len(definition.tools) == len(set(definition.tools)), role
        assert set(definition.sources) <= KNOWN_SOURCES, role
        listed = {f"{name}.md" for name in definition.skills}
        on_disk = {str(path.relative_to(AGENTS_DIR / role / "skills")) for path in (AGENTS_DIR / role / "skills").rglob("*.md")}
        assert listed == on_disk, role


def test_runtime_reads_labels_sources_prompts_and_skills_from_the_folders():
    assert ROLES == {role: definition.label for role, definition in definitions().items()}
    assert ROLE_SOURCES == {role: set(definition.sources) for role, definition in definitions().items()}
    for role in definitions():
        defaults = documents_without_edits(role)
        assert defaults["soul"] == soul(role)
        assert defaults["memory"] == memory(role)
        # Skills are the platform scenarios each role follows, plus the role's own task instructions.
        for name in definitions()[role].skills:
            assert name.startswith(("scenarios/", "inspection/")) and skill(role, name).strip(), (role, name)


def test_agent_json_is_the_source_of_each_platform_role_and_its_tool_grants():
    assert AGENT_ROLES == {role: definition.platform_role for role, definition in definitions().items()}
    # The runtimes start in the platform's role order.
    assert list(AGENT_ROLES.values()) == ["pe", "ops", "mgr"]
    for role, definition in definitions().items():
        assert PLATFORM_ROLE_TOOLS[definition.platform_role] == set(definition.tools) - set(LOCAL_TOOLS), role
    manager = definitions()["farm_manager"]
    without_report = manager.model_copy(update={"tools": tuple(t for t in manager.tools if t != "submit_report")})
    granted = platform_role_tools({**definitions(), "farm_manager": without_report})
    assert "submit_report" not in granted["mgr"]
    assert granted["pe"] == PLATFORM_ROLE_TOOLS["pe"] and granted["ops"] == PLATFORM_ROLE_TOOLS["ops"]


def test_standing_prompt_text_is_authored_under_the_agents_folder():
    from backend.memory_context import FACT_POLICY
    from backend.vsf.prompts import PLATFORM_RULES

    assert sorted(path.name for path in (AGENTS_DIR / SHARED).iterdir()) == [
        "chat-rules.md", "consultation.md", "memory-notes.md", "memory-policy.md", "platform-rules.md"]
    assert PLATFORM_RULES == shared("platform-rules") and PLATFORM_RULES.startswith("Platform rules (Solar-Farm")
    assert FACT_POLICY == shared("memory-policy")
    assert shared("consultation").startswith("Read-only specialist consultation.")
    assert "get_selected_frames" in skill("field_ops_manager", "inspection/imported-frames")
    with pytest.raises(KeyError):
        skill("farm_manager", "inspection/imported-frames")
    # The Python sources assemble these documents and hold none of their sentences.
    sentences = [text.split(". ")[0] for text in (
        *(shared(path.stem) for path in (AGENTS_DIR / SHARED).iterdir()),
        skill("field_ops_manager", "inspection/imported-frames"),
    )]
    for path in AGENTS_DIR.parent.rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        assert not [sentence for sentence in sentences if sentence[:60] in source], path


@pytest.mark.parametrize("change", [
    {"unknown": 1},
    {"id": "night_watch"},
    {"label": ""},
    {"platform_role": "human"},
])
def test_agent_json_schema_rejects_unknown_fields_ids_and_empty_labels(change):
    valid = definitions()["farm_manager"].model_dump()
    with pytest.raises(ValueError):
        AgentDefinition.model_validate({**valid, **change})


def test_a_folder_whose_id_disagrees_with_its_name_is_refused(tmp_path, monkeypatch):
    for role in get_args(AgentID):
        folder = tmp_path / role
        (folder / "skills").mkdir(parents=True)
        payload = definitions()[role].model_dump(mode="json")
        if role == "platform_engineer":
            payload["id"] = "farm_manager"
        (folder / "agent.json").write_text(AgentDefinition.model_validate(payload).model_dump_json())
    monkeypatch.setattr(agent_definitions, "AGENTS_DIR", tmp_path)
    agent_definitions.definitions.cache_clear()
    try:
        with pytest.raises(ValueError, match="platform_engineer"):
            agent_definitions.definitions()
    finally:
        agent_definitions.definitions.cache_clear()


def test_two_folders_that_claim_one_platform_role_are_refused(tmp_path, monkeypatch):
    for role in get_args(AgentID):
        folder = tmp_path / role
        (folder / "skills").mkdir(parents=True)
        payload = definitions()[role].model_dump(mode="json")
        if role == "field_ops_manager":
            payload["platform_role"] = "pe"
        (folder / "agent.json").write_text(AgentDefinition.model_validate(payload).model_dump_json())
    monkeypatch.setattr(agent_definitions, "AGENTS_DIR", tmp_path)
    agent_definitions.definitions.cache_clear()
    try:
        with pytest.raises(ValueError, match="platform role"):
            agent_definitions.definitions()
    finally:
        agent_definitions.definitions.cache_clear()


def documents_without_edits(role):
    import sqlite3

    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute("CREATE TABLE agent_settings (workspace_id TEXT, role_id TEXT, revision INTEGER, soul TEXT, memory TEXT, "
               "disabled_tools TEXT)")
    return documents(db, "workspace", role)
