"""Human-authored role settings; task grants and verified memory remain separate."""

import json
from dataclasses import replace
from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, Field

from .agent_definitions import definitions, memory, shared, soul
from .peer_contracts import AgentID
from .platform_config import PlatformLimits

# The models an operator can give an agent, all served by the local CLI Proxy, with the thinking levels each accepts
# (docs/architecture.md, J). All four share gpt-6.2-sol's measured input window, so one input budget holds for them.
ModelID = Literal["gpt-6.1-terra", "gpt-6-luna", "gpt-6.2-sol", "gpt-6.2-astra"]
Effort = Literal["low", "medium", "high", "xhigh", "max"]
MODELS = dict(zip(get_args(ModelID), ("Terra", "Luna", "Sol", "Astra"), strict=True))
EFFORTS: tuple[str, ...] = get_args(Effort)

SCHEMA = """
CREATE TABLE IF NOT EXISTS agent_settings (
    workspace_id TEXT NOT NULL,
    role_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    soul TEXT NOT NULL,
    memory TEXT NOT NULL,
    disabled_tools TEXT NOT NULL,
    model TEXT,
    effort TEXT,
    PRIMARY KEY (workspace_id, role_id)
);
"""



class SettingsDocuments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=0)
    soul: str = Field(min_length=1, max_length=16000)
    memory: str = Field(max_length=8000)
    disabled_tools: list[str] = Field(max_length=64)


class SettingsEdit(SettingsDocuments):
    # Left out, the agent keeps the model and thinking level it has.
    model: ModelID | None = None
    effort: Effort | None = None


class SettingsTool(BaseModel):
    name: str
    description: str


class ModelOption(BaseModel):
    id: str
    label: str


class AgentSettings(SettingsDocuments):
    role_id: AgentID
    tools: list[SettingsTool]
    # With no choice saved, the model the endpoint is configured with (OPENAI_MODEL), which may be none of MODELS.
    model: str
    effort: str
    models: list[ModelOption]
    efforts: list[str]


# Tools a role's run serves locally, next to the platform tools it reads and writes the farm with.
LOCAL_TOOLS = {
    "consult_peer": "Delegate a scoped question to another specialist.",
    "query_supabase": "List tables or run a read-only SQL query on a granted Supabase project.",
    "schedule_recheck": "Ask the platform to wake this role again later about the same incident.",
    "search_chat_history": "Search this conversation and the role's verified outcome facts.",
    "get_selected_frames": "Read the inspection frames the operator selected for this task.",
}


def tool_catalog(role):
    """The role's tools from agent.json, each with a short description. Settings only subtract from it."""
    from .vsf.tools import READ_TOOLS

    return {name: LOCAL_TOOLS.get(name) or ("Read the Solar-Farm platform." if name in READ_TOOLS
                                            else "Act on the Solar-Farm platform.")
            for name in definitions()[role].tools}


def documents(db, workspace, role):
    row = db.execute("SELECT * FROM agent_settings WHERE workspace_id = ? AND role_id = ?", (workspace, role)).fetchone()
    if row:
        return {"revision": row["revision"], "soul": row["soul"], "memory": row["memory"],
                "disabled_tools": json.loads(row["disabled_tools"]),
                "model": row["model"] if row["model"] in MODELS else None,
                "effort": row["effort"] if row["effort"] in EFFORTS else None}
    return {"revision": 0, "soul": soul(role), "memory": memory(role), "disabled_tools": [], "model": None, "effort": None}


def chosen(value, default: PlatformLimits):
    """The model and thinking level a role runs on: its saved choice, else the deployment's default."""
    return value["model"] or default.model, value["effort"] or default.effort


def read_settings(db, workspace, role):
    value = documents(db, workspace, role)
    model, effort = chosen(value, PlatformLimits.configured())
    return AgentSettings(role_id=role, **{**value, "model": model, "effort": effort},
                         tools=[SettingsTool(name=name, description=text) for name, text in tool_catalog(role).items()],
                         models=[ModelOption(id=key, label=label) for key, label in MODELS.items()],
                         efforts=list(EFFORTS))


def role_limits(path, workspace, role, limits: PlatformLimits, default: PlatformLimits) -> PlatformLimits:
    """The limits for one of the role's runs, on the model and thinking level the operator chose for it.

    A role with no choice runs on the deployment's default, never on the model of whoever asked it: a consultation's
    limits are copied from the asking role's run.
    """
    from .storage import connect

    with connect(path) as db:
        model, effort = chosen(documents(db, workspace, role), default)
    return replace(limits, model=model, effort=effort)


def save_settings(db, workspace, role, edit):
    from .operations_store import ChatError

    if not edit.soul.strip() or len(edit.soul.encode()) > 32000 or len(edit.memory.encode()) > 16000:
        raise ChatError(422, "Use a non-empty soul up to 32 KB and memory notes up to 16 KB.")
    if set(edit.disabled_tools) - tool_catalog(role).keys():
        raise ChatError(422, "Choose tools from this agent's catalog.")
    current = documents(db, workspace, role)
    if current["revision"] != edit.revision:
        raise ChatError(409, "Settings changed in another window. Reload the latest settings before saving.")
    db.execute("""INSERT INTO agent_settings (workspace_id, role_id, revision, soul, memory, disabled_tools, model, effort)
                  VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                  ON CONFLICT (workspace_id, role_id) DO UPDATE SET
                  revision=excluded.revision, soul=excluded.soul, memory=excluded.memory,
                  disabled_tools=excluded.disabled_tools, model=excluded.model, effort=excluded.effort""",
               (workspace, role, edit.revision + 1, edit.soul, edit.memory, json.dumps(sorted(set(edit.disabled_tools))),
                edit.model or current["model"], edit.effort or current["effort"]))
    return read_settings(db, workspace, role)


def instructions(db, workspace, role):
    value = documents(db, workspace, role)
    if not value["memory"].strip():
        return value["soul"]
    return value["soul"] + "\n\n" + shared("memory-notes") + "\n" + json.dumps(value["memory"])


def role_instructions(path, workspace, role):
    from .storage import connect

    with connect(path) as db:
        return instructions(db, workspace, role)


def disabled_tools(db, workspace, role):
    row = db.execute("SELECT disabled_tools FROM agent_settings WHERE workspace_id = ? AND role_id = ?",
                     (workspace, role)).fetchone()
    return set(json.loads(row[0])) if row else set()
