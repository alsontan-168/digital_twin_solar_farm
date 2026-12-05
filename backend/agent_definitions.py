"""Authored agent folders: backend/agents/<id>/{agent.json, SOUL.md, MEMORY.md, skills/}.

An agent's folder is its whole definition: who it is, which platform role it acts as, the tools it is granted,
and every instruction it reads. backend/agents/shared/ holds the standing rules all three read.
"""

from functools import cache
from pathlib import Path
from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, Field

from .peer_contracts import AgentID

AGENTS_DIR = Path(__file__).parent / "agents"
SHARED = "shared"


class AgentDefinition(BaseModel):
    """agent.json. Operator edits to the soul and memory live in SQLite; this file is the authored default."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: AgentID
    label: str = Field(min_length=1, max_length=64)
    # The platform role whose token and MCP endpoint the agent acts through.
    platform_role: Literal["pe", "ops", "mgr"]
    sources: tuple[str, ...]
    # The grant: the platform tools the role may call, and the local tools its runs add (agent_settings.LOCAL_TOOLS).
    tools: tuple[str, ...]
    skills: tuple[str, ...] = ()


@cache
def definitions() -> dict[str, AgentDefinition]:
    found = {}
    for role in get_args(AgentID):
        definition = AgentDefinition.model_validate_json((AGENTS_DIR / role / "agent.json").read_text(encoding="utf-8"))
        if definition.id != role:
            raise ValueError(f"backend/agents/{role}/agent.json declares id {definition.id!r}.")
        if taken := next((other for other in found.values() if other.platform_role == definition.platform_role), None):
            raise ValueError(f"backend/agents/{role}/agent.json claims platform role "
                             f"{definition.platform_role!r}, which {taken.id} holds.")
        found[role] = definition
    return found


def soul(role: str) -> str:
    return (AGENTS_DIR / role / "SOUL.md").read_text(encoding="utf-8")


def memory(role: str) -> str:
    return (AGENTS_DIR / role / "MEMORY.md").read_text(encoding="utf-8")


def skill(role: str, name: str) -> str:
    if name not in definitions()[role].skills:
        raise KeyError(f"{role} has no skill {name!r} in agent.json.")
    return (AGENTS_DIR / role / "skills" / f"{name}.md").read_text(encoding="utf-8")


@cache
def shared(name: str) -> str:
    """A standing instruction every agent reads, from backend/agents/shared/<name>.md."""
    return (AGENTS_DIR / SHARED / f"{name}.md").read_text(encoding="utf-8").strip()
