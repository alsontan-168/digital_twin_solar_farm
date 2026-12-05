"""The platform's role tool contract, read from each agent's agent.json (backend/agents/<id>/).

The lists there copy agent-tools/roles.json at the pinned SHA (scripts/vsf-platform.json). test_contract_pin checks
them against the running platform; bump both together.
"""

from collections.abc import Mapping

from ..agent_definitions import AgentDefinition, definitions
from ..agent_settings import LOCAL_TOOLS as SERVED_LOCALLY
from .config import AGENT_ROLES, Role


def platform_role_tools(agents: Mapping[str, AgentDefinition]) -> dict[Role, frozenset[str]]:
    """Each platform role's grant: its agent's listed tools, less the ones this app serves itself."""
    return {AGENT_ROLES[agent_id]: frozenset(agents[agent_id].tools) - SERVED_LOCALLY.keys() for agent_id in AGENT_ROLES}


PLATFORM_ROLE_TOOLS: dict[Role, frozenset[str]] = platform_role_tools(definitions())

# Manual §4: the tools that change platform state. Everything else a role holds is a read.
WRITE_TOOLS: frozenset[str] = frozenset({
    "create_incident", "update_incident", "log_step", "handoff", "create_task", "propose_command", "decide_approval",
    "create_vendor_ticket", "request_isolation", "decide_isolation", "complete_module_replacement", "submit_report",
})
READ_TOOLS: frozenset[str] = frozenset().union(*PLATFORM_ROLE_TOOLS.values()) - WRITE_TOOLS

# Tools this app serves itself next to the platform's (the platform owns search_history).
LOCAL_TOOLS: frozenset[str] = frozenset({"consult_peer", "query_supabase", "schedule_recheck"})

# The write tools whose schema accepts idempotency_key (README §3.4: the gateway fills it when absent).
IDEMPOTENT_TOOLS: frozenset[str] = WRITE_TOOLS - {"update_incident", "log_step", "decide_approval"}
