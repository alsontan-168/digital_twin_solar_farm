"""One runtime per agent role: wait for a wakeup, run the agent on the role's platform tools, record the run."""

import asyncio
import hashlib
import json
import logging
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic
from typing import cast
from uuid import uuid4

from agents import Agent, ModelSettings, OpenAIResponsesModel, RunConfig, Runner
from openai import AsyncOpenAI, DefaultAsyncHttpxClient
from openai.types.responses import ResponseCompletedEvent
from openai.types.shared import Reasoning, ReasoningEffort

from ..agent_definitions import definitions
from ..agent_settings import role_limits
from ..compaction import compaction_filter
from ..ai_spend import accounted_usage, reservation_charge, reserve_workspace, settle_workspace
from ..model_proxy import ProxySettings
from ..platform_config import DiagnosisHalt, PlatformLimits
from ..platform_model import input_ceiling
from ..seed import WORKSPACE_ID
from ..storage import connect
from .client import VsfClient, VsfError
from .clock_hold import ClockHold
from .farm_clock import FarmClock
from .config import AGENT_ROLES, Role, VsfSettings
from .gateway import VsfGateway
from .inbox import InboxItem, Wakeup, claim_key, finish
from .prompts import build_instructions, wake_message
from .skills import latest_recovery, skill_for

logger = logging.getLogger(__name__)

POLL_SECONDS = 1.0
IDENTITY_FIELDS = ("incident_id", "to", "type", "target", "targets", "isolation_id", "module_id", "date", "decision")


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def idempotency_key(prefix: str, tool: str, arguments: dict) -> str:
    """Stable for the same wakeup, tool and target identity, so a re-run after a crash repeats the same write."""
    identity = {name: arguments.get(name) for name in IDENTITY_FIELDS if arguments.get(name) is not None}
    payload = arguments.get("payload")
    if isinstance(payload, dict) and payload.get("targets"):
        identity["payload_targets"] = payload["targets"]
    for name in ("targets", "payload_targets"):
        value = identity.get(name)
        if isinstance(value, list):
            identity[name] = sorted(map(str, value))
    digest = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()[:16]
    return f"{prefix}:{tool}:{digest}"


class VsfHalt(Exception):
    def __init__(self, code: str, detail: str):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


class VsfTrace:
    """Deadline, failure and tool accounting for one run."""

    def __init__(self, db_path: Path, run_id: str, limits: PlatformLimits):
        self.db_path = db_path
        self.run_id = run_id
        self.limits = limits
        self.deadline = monotonic() + limits.root_seconds
        self.requests = 0

    def check_time(self) -> None:
        if monotonic() > self.deadline:
            raise self.fail("timeout", "The run exceeded its time allowance.")

    def fail(self, code: str, detail: str) -> VsfHalt:
        return VsfHalt(code, detail)

    def record(self, name: str, arguments: dict, result: dict) -> None:
        with connect(self.db_path) as db, db:
            db.execute("UPDATE vsf_runs SET tool_calls = tool_calls + 1 WHERE run_id = ?", (self.run_id,))

    def reserve(self, input_tokens: int) -> int:
        """Reserve this request's input bound and full output allowance against today's workspace cap."""
        if input_tokens > self.limits.input_budget:
            raise self.fail("context_limit", "The run's context exceeds the model input budget.")
        self.requests += 1
        amount = reservation_charge(self.limits, input_tokens, self.limits.response_reserve)
        with connect(self.db_path) as db, db:
            db.execute("BEGIN IMMEDIATE")
            try:
                reserve_workspace(db, WORKSPACE_ID, self.run_id, self.requests, self.limits, amount, datetime.now(UTC))
            except DiagnosisHalt as exc:
                raise self.fail(exc.code, str(exc)) from None
        return self.requests

    def settle(self, number: int, usage) -> None:
        accounted = accounted_usage(self.limits, usage.input_tokens, usage.output_tokens, usage.total_tokens) if usage else None
        if accounted is None:
            return  # The reservation stays charged in full.
        with connect(self.db_path) as db, db:
            db.execute("BEGIN IMMEDIATE")
            settle_workspace(db, WORKSPACE_ID, self.run_id, number, accounted)
            db.execute("UPDATE vsf_runs SET cost_usd = cost_usd + ? WHERE run_id = ?", (accounted / 1_000_000, self.run_id))


class BudgetedResponses(OpenAIResponsesModel):
    """Reserve workspace AI spend before each model request and settle it from the reported usage."""

    def __init__(self, client: AsyncOpenAI, trace: VsfTrace):
        super().__init__(model=trace.limits.model, openai_client=client)
        self.trace = trace

    async def stream_response(self, system_instructions, input, model_settings, tools, *args,  # type: ignore[override]
                              **kwargs) -> AsyncIterator:
        self.trace.check_time()
        # The request carries these three; reservation_charge adds the safety margin for the envelope.
        request = {"instructions": system_instructions, "input": input, "tools": [
            {"name": tool.name, "description": getattr(tool, "description", ""),
             "parameters": getattr(tool, "params_json_schema", None)} for tool in tools]}
        counted = input_ceiling(json.loads(json.dumps(request, default=str)))[0]
        number = await asyncio.to_thread(self.trace.reserve, counted)
        usage = None
        try:
            async for event in super().stream_response(system_instructions, input, model_settings, tools,
                                                       *args, **kwargs):
                if isinstance(event, ResponseCompletedEvent):
                    usage = event.response.usage
                yield event
        finally:
            await asyncio.to_thread(self.trace.settle, number, usage)


def default_provider(limits: PlatformLimits) -> AsyncOpenAI | None:
    proxy = ProxySettings.load()
    if proxy is None:
        return None
    http = DefaultAsyncHttpxClient(timeout=limits.inactivity_seconds, trust_env=False)
    return AsyncOpenAI(base_url=proxy.base_url, api_key=proxy.key, http_client=http, max_retries=0)


class RoleRuntime:
    def __init__(self, db_path: Path, settings: VsfSettings, agent_id: str, *, provider: AsyncOpenAI | None = None,
                 limits: PlatformLimits | None = None, clock_hold: ClockHold | None = None):
        self.db_path = db_path
        self.settings = settings
        self.agent_id = agent_id
        # One hold per process: VsfService shares it between the role runtimes.
        self.clock_hold = clock_hold or ClockHold(settings)
        self.role: Role = AGENT_ROLES[agent_id]
        self.provider = provider
        self.limits = limits or PlatformLimits.configured()
        from .guards import Guards
        self.guards = Guards(db_path, settings)

    async def platform_ready(self) -> bool:
        try:
            async with VsfClient(self.settings, self.role) as client:
                return (await client.health()).get("status") == "ready"
        except VsfError:
            return False

    async def run(self, stop: asyncio.Event) -> None:
        while not stop.is_set():
            try:
                worked = await self.run_once()
            except Exception:
                logger.exception("VSF %s runtime iteration failed", self.role)
                worked = False
            if not worked:
                try:
                    await asyncio.wait_for(stop.wait(), timeout=POLL_SECONDS)
                except TimeoutError:
                    pass

    async def run_once(self) -> bool:
        """Run one coalesced wakeup. False when there is no model, no healthy platform, or nothing to do."""
        if self.provider is None or not await self.platform_ready():
            return False
        items = await asyncio.to_thread(self._claim)
        if not items:
            return False
        async with self.clock_hold.held():
            await self._execute(items)
        return True

    def _claim(self) -> list[InboxItem]:
        with connect(self.db_path) as db:
            return claim_key(db, self.role)

    async def _status(self, client: VsfClient, status: str, incident_id: str | None) -> None:
        try:
            await client.post(f"/api/v1/agents/{self.role}/status",
                              {"status": status, **({"incident_id": incident_id} if incident_id else {})})
        except VsfError as exc:
            logger.warning("VSF %s status %s not published: %s", self.role, status, exc.code)

    async def _execute(self, items: list[InboxItem]) -> None:
        first = items[0]
        incident_id = first.incident_id
        run_id = f"vsf_{uuid4().hex}"
        with connect(self.db_path) as db, db:
            db.execute("INSERT INTO vsf_runs(run_id, role, inbox_id, incident_id, started_at, status) VALUES (?, ?, ?, ?, ?, 'running')",
                       (run_id, self.role, first.id, incident_id, now_iso()))
            db.executemany("UPDATE vsf_inbox SET run_id = ? WHERE id = ?", [(run_id, item.id) for item in items])
        trace = VsfTrace(self.db_path, run_id, role_limits(self.db_path, WORKSPACE_ID, self.agent_id, self.limits, self.limits))
        wakes = [Wakeup(item.role, item.incident_id, item.reason) for item in items]
        status, error = "failed", None
        async with VsfClient(self.settings, self.role) as client:
            await self._status(client, "thinking", incident_id)
            try:
                async with asyncio.timeout(self.limits.root_seconds):
                    await self._agent_run(trace, client, incident_id, wakes, f"vsf:{first.id}:{first.seq}")
                status = "done"
            except VsfHalt as exc:
                error = exc.code
            except TimeoutError:
                error = "timeout"
            except asyncio.CancelledError:
                raise  # Killed mid-run: the wakeup stays claimed and is released at the next startup.
            except Exception as exc:
                logger.exception("VSF %s run %s failed", self.role, run_id)
                error = type(exc).__name__
            await self._status(client, "idle", incident_id)

        def close():
            with connect(self.db_path) as db:
                with db:
                    db.execute("UPDATE vsf_runs SET finished_at = ?, status = ?, error = ? WHERE run_id = ?",
                               (now_iso(), status, error, run_id))
                for item in items:
                    finish(db, item.id, "done" if status == "done" else "failed")
        await asyncio.to_thread(close)

    async def _agent_run(self, trace: VsfTrace, client: VsfClient, incident_id: str | None, wakes: list[Wakeup],
                         key_prefix: str) -> None:
        incident = None
        if incident_id:
            try:
                incident = await client.get(f"/api/v1/incidents/{incident_id}")
            except VsfError as exc:
                logger.warning("VSF incident %s unreadable: %s", incident_id, exc.code)

        def instructions():
            with connect(self.db_path) as db:
                scenario = skill_for(self.agent_id, incident, wakes, recovery=latest_recovery(db, incident_id))
                return build_instructions(db, self.agent_id, incident, wakes, skill=scenario)
        assert self.provider is not None
        async with VsfGateway(trace, self.settings, self.role, mode="case", guards=self.guards,
                              idempotency_prefix=key_prefix) as gateway:
            agent = Agent(
                name=definitions()[self.agent_id].label, instructions=await asyncio.to_thread(instructions),
                tools=list(await gateway.sdk_tools()), model=BudgetedResponses(self.provider, trace),
                model_settings=ModelSettings(
                    parallel_tool_calls=False, max_tokens=trace.limits.response_reserve, store=False,
                    reasoning=Reasoning(effort=cast(ReasoningEffort, trace.limits.effort)), extra_body={"service_tier": trace.limits.tier}),
            )
            result = Runner.run_streamed(
                agent, [{"role": "user", "content": wake_message(incident_id, wakes, incident)}],
                max_turns=self.limits.root_turns, run_config=RunConfig(
                    tracing_disabled=True, trace_include_sensitive_data=False,
                    call_model_input_filter=compaction_filter(self.limits.input_budget, trace.run_id)))
            try:
                async for _event in result.stream_events():
                    trace.check_time()
            finally:
                result.cancel()


class VsfService:
    """The event pump plus one runtime per agent role, for the app lifespan."""

    def __init__(self, db_path: Path, settings: VsfSettings, *, provider: AsyncOpenAI | None = None,
                 limits: PlatformLimits | None = None):
        self.db_path = db_path
        self.settings = settings
        self.limits = limits or PlatformLimits.configured()
        self.provider = provider if provider is not None else default_provider(self.limits)
        self.clock_hold = ClockHold(settings)
        self.farm_clock = FarmClock()

    async def run(self) -> None:
        from .events import EventPump
        from .inbox import release_stale
        from .routing import route
        from .state import SqliteIncidentIndex, apply_event

        def recover():
            with connect(self.db_path) as db:
                return release_stale(db)
        released = await asyncio.to_thread(recover)
        if released:
            logger.info("Released %d VSF wakeups claimed before the restart", released)
        index = SqliteIncidentIndex(self.db_path)
        stop = asyncio.Event()
        try:
            async with asyncio.TaskGroup() as tasks:
                tasks.create_task(EventPump(self.db_path, self.settings, lambda event: route(event, index),
                                           on_commit=apply_event).run(stop))
                for agent_id in AGENT_ROLES:
                    runtime = RoleRuntime(self.db_path, self.settings, agent_id, provider=self.provider, limits=self.limits,
                                          clock_hold=self.clock_hold)
                    tasks.create_task(runtime.run(stop))
        finally:
            stop.set()

    async def status(self) -> dict:
        try:
            async with VsfClient(self.settings, "human") as client:
                health = await client.health()
            platform = health.get("status", "unavailable")
            playback = health.get("playback")
            self.farm_clock.observe(playback)
        except VsfError:
            platform, playback = "unavailable", None
        return {"platform": platform, "plant_id": self.settings.plant_id, "playback": playback,
                "model": "configured" if self.provider is not None else "missing"}
