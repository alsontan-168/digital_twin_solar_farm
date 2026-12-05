"""The role gateway exposes exactly the platform's tools for a role, over that role's MCP endpoint."""

import asyncio
import json

import pytest

from backend.agent_definitions import definitions
from backend.agent_settings import LOCAL_TOOLS as CHAT_TOOLS
from backend.platform_config import PlatformLimits
from backend.vsf.client import VsfError
from backend.vsf.config import AGENT_ROLES, VsfSettings
from backend.vsf.gateway import VsfGateway, role_session
from backend.vsf.tools import LOCAL_TOOLS, PLATFORM_ROLE_TOOLS, READ_TOOLS, WRITE_TOOLS


class Halt(Exception):
    def __init__(self, code, detail):
        super().__init__(f"{code}: {detail}")
        self.code = code


class RecordingTrace:
    def __init__(self, limits=None):
        self.limits = limits or PlatformLimits()
        self.calls = []

    def check_time(self):
        pass

    def fail(self, code, detail):
        return Halt(code, detail)

    def record(self, name, arguments, result):
        self.calls.append((name, arguments, result))


def settings_for(vsf_backend):
    return VsfSettings.load({"SOLAR_VSF_URL": vsf_backend.url,
                             "SOLAR_VSF_CREDENTIALS_FILE": str(vsf_backend.credentials_file)})


def with_gateway(settings, role, mode, action, trace=None):
    async def run():
        async with VsfGateway(trace or RecordingTrace(), settings, role, mode=mode) as gateway:
            return await action(gateway)
    return asyncio.run(run())


def test_write_and_read_sets_partition_the_platform_tools():
    every = frozenset().union(*PLATFORM_ROLE_TOOLS.values())
    assert len(every) == 35 and len(WRITE_TOOLS) == 12 and len(READ_TOOLS) == 23
    assert READ_TOOLS == every - WRITE_TOOLS
    assert {role: len(tools) for role, tools in PLATFORM_ROLE_TOOLS.items()} == {"pe": 27, "ops": 24, "mgr": 27}


@pytest.mark.parametrize("role", ["pe", "ops", "mgr"])
def test_contract_pin(vsf_backend, role):
    async def names(gateway):
        return {tool.name for tool in await gateway.sdk_tools()}
    assert with_gateway(settings_for(vsf_backend), role, "case", names) == PLATFORM_ROLE_TOOLS[role]


@pytest.mark.parametrize("role", ["pe", "ops", "mgr"])
def test_chat_mode_exposes_no_write_tools(vsf_backend, role):
    async def names(gateway):
        return {tool.name for tool in await gateway.sdk_tools()}
    exposed = with_gateway(settings_for(vsf_backend), role, "chat", names)
    assert exposed & WRITE_TOOLS == set()
    assert exposed == PLATFORM_ROLE_TOOLS[role] & READ_TOOLS


def test_ops_token_cannot_open_mgr_endpoint(vsf_backend):
    async def open_wrong():
        async with role_session(settings_for(vsf_backend), "mgr", token_role="ops"):
            pass
    with pytest.raises(VsfError) as raised:
        asyncio.run(open_wrong())
    assert raised.value.status == 403


def test_ok_false_is_returned_not_raised(vsf_backend):
    trace = RecordingTrace()

    async def missing(gateway):
        return json.loads(await gateway.call("get_incident", {"incident_id": "INC-9999"}))
    result = with_gateway(settings_for(vsf_backend), "pe", "case", missing, trace)
    assert result["ok"] is False and result["error"]["code"] == "not_found"
    assert [name for name, _, _ in trace.calls] == ["get_incident"]


def test_chat_mode_refuses_a_write_call_without_forwarding(vsf_backend):
    trace = RecordingTrace()

    async def write(gateway):
        return json.loads(await gateway.call("log_step", {"incident_id": "INC-0001", "kind": "note", "text": "x"}))
    result = with_gateway(settings_for(vsf_backend), "pe", "chat", write, trace)
    assert result["ok"] is False and result["error"]["code"] == "not_allowed"


def test_tool_budget_and_repeats_stop_the_run(vsf_backend):
    async def spin(gateway):
        for _ in range(5):
            await gateway.call("get_incident", {"incident_id": "INC-9999"})
    with pytest.raises(Halt) as raised:
        with_gateway(settings_for(vsf_backend), "pe", "case", spin)
    assert raised.value.code == "repeat_limit"
    with pytest.raises(Halt) as raised:
        with_gateway(settings_for(vsf_backend), "pe", "case", spin, RecordingTrace(PlatformLimits(root_tools=1)))
    assert raised.value.code == "tool_limit"


def test_agent_json_tools_are_known():
    for agent_id, definition in definitions().items():
        role = AGENT_ROLES[agent_id]
        assert set(definition.tools) <= PLATFORM_ROLE_TOOLS[role] | LOCAL_TOOLS | set(CHAT_TOOLS), agent_id
        assert PLATFORM_ROLE_TOOLS[role] <= set(definition.tools), agent_id
        assert "vsf-platform" in definition.sources, agent_id


def test_a_third_identical_result_asks_the_agent_to_finish_and_a_fourth_stops_the_run(vsf_backend):
    # Live 2026-12-04: the Farm Manager re-read plant status after its decision; the third identical read killed
    # the run. Now the third tells it to finish with what it has, and only a fourth stops the run.
    replies = []

    async def reread(gateway):
        for _ in range(4):
            replies.append(json.loads(await gateway.call("get_plant_status", {"plant_id": "plant-a"})))
    with pytest.raises(Halt) as raised:
        with_gateway(settings_for(vsf_backend), "mgr", "case", reread)
    assert raised.value.code == "repeat_limit"
    assert [reply["ok"] for reply in replies] == [True, True, False]
    assert replies[2]["error"]["code"] == "repeated_result"
    assert "finish" in replies[2]["error"]["message"].lower()


def test_the_history_rule_names_ids_and_metrics_the_platform_accepts(vsf_backend):
    # Live 2026-12-04: all three refused platform calls were query_history for "plant-a" or metric ghi_w_m2.
    from backend.vsf.prompts import PLATFORM_RULES

    async def history(gateway, ids, metrics):
        return json.loads(await gateway.call("query_history", {
            "ids": ids, "metrics": metrics, "start_time": "2026-12-05T09:00:00+08:00",
            "end_time": "2026-12-05T09:45:00+08:00", "interval": "15m", "agg": None, "window": None,
            "comparable_only": None}))
    settings = settings_for(vsf_backend)
    assert with_gateway(settings, "pe", "case", lambda g: history(g, ["plant-a"], ["ac_power_kw"]))["ok"] is False
    for device, metric in (("METER-01", "active_power_kw"), ("EMI-01", "irradiance_w_m2")):
        assert with_gateway(settings, "pe", "case", lambda g, device=device, metric=metric: history(g, [device], [metric]))["ok"] is True
        assert f"{device} {metric}" in PLATFORM_RULES
    assert "never plant-a" in PLATFORM_RULES
