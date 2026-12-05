# Backend Integration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. This repo's own workflow also applies: [Ralph TDD](../../ralph/prompt.md) and [execution guide](../agents/execution.md).

**Goal:** Run our three agents against the Virtual Solar Farm platform, so it is the only source of farm data, incidents, tasks, approvals and clock. Then delete our own simulator, scenarios and dummy data.

**Architecture:** A new `backend/vsf/` package does four things:

- consumes the platform's SSE into a durable SQLite inbox;
- routes events to role wakeups;
- runs each role's agent with the platform's role-scoped MCP tools, through a guarded `VsfGateway`;
- serves an allow-listed same-origin gateway for the UI.

Cleanup is two-staged. Phase 0 removes what nothing running needs. Phase 5 removes the simulator once nothing imports it.

**Tech Stack:** Python 3.12, FastAPI, OpenAI Agents SDK 0.26.2, `mcp` 1.30.0 (Streamable HTTP client), httpx, SQLite; React 19 + Vite + openapi-fetch; pytest + Playwright. Platform: `khkam/Solar-Farm` at `95427ca4c054ab4f2c19d5adb2a2363413f4ffa7`.

**Spec:** [README.md](README.md) (design), [cleanup-inventory.md](cleanup-inventory.md). The platform contract is the integration manual and scenario call flow in the platform repo, `docs/前端与 AI Agent API MCP 接入手册.md` and `docs/剧本 MCP 调用流程.md`.

## Global Constraints

- Platform pin: `VSF_PLATFORM_SHA = "95427ca4c054ab4f2c19d5adb2a2363413f4ffa7"`. Bumping it is its own commit and must re-run `test_contract_pin`.
- Never modify the platform repo. It is cloned into git-ignored `.vendor/solar-farm`.
- Platform tokens are read from `SOLAR_VSF_CREDENTIALS_FILE` (`{"pe","ops","mgr","human"}` → token) into `SecretStr`. They never appear in logs, API responses, the browser, prompts or SQLite.
- The human token is used only by the gateway (`/api/vsf/*`) and the EventPump. Agents get only their own role token.
- Every platform call checks `ok`. MCP calls also check `isError`. A transport success with `ok:false` is a failure.
- Times are MYT (`+08:00`) ISO strings. `null` means unknown, never 0 (manual §1.5).
- Business IDs (`INC-`, `T-`, `APR-`, `VT-`, `ISO-`, `RPT-`) are always taken from platform responses, never hard-coded outside tests.
- Idempotency key format: `"{run_id}:{seq}:{tool}:{','.join(sorted(targets))}"`.
- Model calls go through the local CLI proxy (`ProxySettings`). Live checks need the proxy, and capability failures are recorded as blockers (AGENTS.md).
- Each handoff needs `npm test` green, then `npm run lint` and `npm run typecheck`. `.basedpyright/baseline.json` may only shrink.
- UI follows `docs/design.md`.

## Review Focus

1. **SSE reconnect replays events already enqueued.** The expected behaviour is that each `seq` produces wakeups once. Test: `test_pump_reconnect_does_not_duplicate_wakeups` (Task 5).
2. **The platform is down, restarting, or returns 503.** Agents must not run on missing data, and the UI must say "platform unavailable". Tests: `test_runtime_pauses_when_platform_unhealthy` (Task 8) and `vsf-offline.spec.ts` (Task 15).
3. **An agent's own writes wake it again (`incident.step`, own `handoff`, `report.submitted`).** Expected: no loop. Test: `test_self_echo_never_wakes_author` (Task 6).
4. **Our server restarts mid-run.** The claimed inbox item is re-run once and reuses the same idempotency keys, so the platform returns the existing object instead of a duplicate. Test: `test_restart_reuses_idempotency_keys` (Task 8).
5. **A human-only approval waits while the clock runs fast.** Expected: the operator sees it at once, and with `SOLAR_VSF_HOLD_CLOCK=1` the clock does not advance while an agent run is active. Tests: `test_hold_clock_pauses_during_run` (Task 16) and `approvals.spec.ts` (Task 14).

---

## Phase 0: Remove trash that nothing running needs

### Task 1: Tag v1 and remove evaluation, sealed evidence and recorded playback

**Files:**
- Delete: `evaluation/`, `docs/evidence/`, `backend/recorded_runs.py`, `frontend/src/RecordedPlayback.tsx`, `tests/test_recorded_runs.py`, `tests/browser/recorded.spec.ts`, `tests/test_{soiling_evaluation,inverter_scoring,string_fault_scoring,weather_scoring}.py`, `issues/done/`
- Modify: `backend/api.py:157` (drop `recording_router`), `frontend/src/App.tsx` (drop the playback entry), `tests/test_{agent_definitions,sensor_comms,weather_scenario}.py` (drop the `evaluation` imports and the assertions that need them), `pyproject.toml` (remove `"evaluation"` from basedpyright `include`), `.github/workflows/checks.yml` (drop the sealed-evidence step if one exists), `docs/issues/28-v1-acceptance-handoff.md` (Status: closed, superseded by docs/backend-integration)
- Regenerate: `frontend/src/api.generated.ts` (`npm run api:generate`), `.basedpyright/baseline.json`

**Interfaces:** Produces nothing new. Removes `/api/recorded-runs*`.

- [ ] **Step 1:** `git tag v1-simulator-final 42b1ee3` (local only; the user pushes tags with their push account).
- [ ] **Step 2: Write the failing test** in `tests/test_cleanup_guards.py`:
  ```python
  def test_recorded_runs_route_is_gone(client):
      assert client.get("/api/recorded-runs").status_code == 404

  def test_no_evaluation_package():
      assert not Path("evaluation").exists()
  ```
- [ ] **Step 3:** `uv run pytest tests/test_cleanup_guards.py -q`. Expected: 2 failed.
- [ ] **Step 4:** Delete and modify the files listed above. Run `npm run api:generate`.
- [ ] **Step 5:** `npm test`. Expected: all green. Then `npm run typecheck`. If basedpyright reports fewer errors, regenerate the baseline (`uv run basedpyright --writebaseline`).
- [ ] **Step 6: Commit** `chore: remove v1 evaluation, sealed evidence and recorded playback`.

### Task 2: Remove the custom demo-meter MCP

**Files:**
- Delete: `backend/custom_mcp_{contracts,demo,protocol,reads,store}.py`, `frontend/src/CustomMcpSetup.tsx`, `tests/test_custom_mcp.py`, `tests/test_custom_mcp_review.py`, `tests/browser/custom-mcp.spec.ts`
- Modify: `backend/platform_ledger.py` (drop the `READ_CUSTOM` import and its branch), `backend/platform_runtime.py:44-48` (drop the `custom_mcp` special case in `ToolAllowance.repeated`), `backend/connector_api.py` / `connector_store.py` (refuse the `mcp-` prefix), `backend/operations_tools.py` (drop `get_custom_meter_reading`, `get_custom_meter_evidence`), `backend/agents/*/agent.json` (drop the same two tools), `frontend/src/ConnectorGallery.tsx` (drop the card), `tests/test_cleanup_guards.py`

- [ ] **Step 1: Failing test** in `tests/test_cleanup_guards.py`:
  ```python
  def test_custom_mcp_connector_kind_refused(client):
      r = client.post("/api/connectors", json={"kind": "custom_mcp", "demo_persona_id": "alice"})
      assert r.status_code in (404, 422)

  def test_no_agent_lists_demo_meter_tools():
      for spec in Path("backend/agents").glob("*/agent.json"):
          tools = json.loads(spec.read_text())["tools"]
          assert not {"get_custom_meter_reading", "get_custom_meter_evidence"} & set(tools)
  ```
- [ ] **Step 2:** Run it. Expected: FAIL.
- [ ] **Step 3:** Delete and modify the files listed above. Run `npm run api:generate`.
- [ ] **Step 4:** `npm test` green, then `npm run typecheck`.
- [ ] **Step 5: Commit** `chore: remove the demo-meter custom MCP connector`.

---

## Phase 1: Connect to the platform

### Task 3: Pinned platform harness for dev and tests

**Files:**
- Create: `scripts/vsf-platform.mjs`, `tests/vsf_backend.py`, `tests/vsf_fixture_bundle.py`, `tests/test_vsf_harness.py`
- Modify: `.gitignore` (+`/.vendor/`), `package.json` (+`"vsf:setup": "node scripts/vsf-platform.mjs setup"`, +`"vsf:serve": "node scripts/vsf-platform.mjs serve"`), `.github/workflows/checks.yml` (run `npm run vsf:setup` before the api and browser jobs; cache `.vendor/`), `README.md` (a "Platform" section)

**Interfaces:**
- Produces `scripts/vsf-platform.mjs setup`. It clones `https://github.com/khkam/Solar-Farm` into `.vendor/solar-farm`, checks out `VSF_PLATFORM_SHA`, and creates `.vendor/solar-farm/virtual-solar-farm/backend/.venv` with `pip install -e '.[dev]'`. Re-running it is a no-op when the SHA already matches.
- Produces `scripts/vsf-platform.mjs serve [--data-dir DIR] [--scenario main|partial|…]`. It runs `python -m vsf_platform serve` with `VSF_*` env from flags, starting paused.
- Produces `write_fixture_bundle(folder: Path) -> Path`. It ports the platform's `tests/conftest.py::history`: INV-09 and EMI-01, 2026-11-26..29, 40 points per day from 09:45, PV07–PV12 at 6.4 A on 11-29, and a soiling `scenario.json`.
- Produces the pytest fixture `vsf_backend(tmp_path_factory) -> VsfHandle`, session-scoped. Its fields are `url: str`, `credentials_file: Path` (`{"pe":"test-pe",...}`), and `clock(**body) -> dict`, which posts `/admin/clock` with the human token. It spawns the platform's venv python on a free loopback port with `VSF_DATA_DIR=<bundle>` (`VSF_SCENARIO` left at the platform default, as in its own conftest), `VSF_CLOCK_START=2026-11-29T09:45:00+08:00` and `VSF_PAUSED=1`, waits for `/health` `status == "ready"` (60 s cap), and kills the process on teardown.
- Produces `start_vsf_backend(tmp_path: Path) -> VsfHandle` (function-scoped, with `stop()`), for tests that kill or restart the platform. They must not use the shared session instance.

- [ ] **Step 1: Failing test** `tests/test_vsf_harness.py::test_platform_starts_paused_at_fixture_time`. It asserts that `GET {url}/health` gives `ok is True`, `playback.paused is True`, and `playback.time.startswith("2026-11-29T09:45")`.
- [ ] **Step 2:** Run it. Expected: an ERROR because the fixture is missing.
- [ ] **Step 3:** Implement the script and the fixtures. In the fixture, skip with a clear reason if `.vendor/solar-farm` is absent locally. In CI, fail instead (env `CI=true`).
- [ ] **Step 4:** `npm run vsf:setup && uv run pytest tests/test_vsf_harness.py -q`. Expected: PASS.
- [ ] **Step 5: Commit** `test: start the pinned VSF platform for integration tests`.

### Task 4: Settings and REST client

**Files:**
- Create: `backend/vsf/__init__.py`, `backend/vsf/config.py`, `backend/vsf/client.py`, `tests/test_vsf_client.py`

**Interfaces:**
- `Role = Literal["pe", "ops", "mgr", "human"]`; `AGENT_ROLES: dict[str, Role] = {"platform_engineer": "pe", "field_ops_manager": "ops", "farm_manager": "mgr"}`
- `@dataclass(frozen=True) class VsfSettings: url: str; plant_id: str; tokens: Mapping[Role, SecretStr]; hold_clock: bool`, with `VsfSettings.load(env: Mapping[str,str] = os.environ) -> VsfSettings`. It reads `SOLAR_VSF_URL` (default `http://127.0.0.1:8001`), `SOLAR_VSF_CREDENTIALS_FILE` (required), `SOLAR_VSF_PLANT_ID` (default `plant-a`) and `SOLAR_VSF_HOLD_CLOCK` (default `0`). It raises `VsfConfigError` when the file is missing, a role is absent, or two tokens are the same. `repr` never includes token values.
- `class VsfError(Exception): status: int; code: str; message: str; hint: str | None`
- `class VsfClient` is `async with VsfClient(settings, role) as c:`, holding one `httpx.AsyncClient` with a 15 s timeout. Methods: `get(path: str, **query) -> dict` (returns `data`), `post(path: str, body: dict | None = None, *, idempotency_key: str | None = None) -> dict`, `patch(path, body) -> dict`, `health() -> dict` (unwrapped and unauthenticated). Query values that are `None` are omitted and lists are comma-joined (manual §1.1). An `ok:false` envelope or a non-2xx status raises `VsfError`.

- [ ] **Step 1: Failing tests** in `tests/test_vsf_client.py`, using `vsf_backend`:
  - `test_settings_refuse_missing_role`: a credentials file without `"mgr"` makes `load` raise `VsfConfigError`.
  - `test_settings_repr_hides_tokens`: `"test-pe" not in repr(settings)`.
  - `test_get_plant_returns_data`: `(await c.get("/api/v1/plants/plant-a"))["plant_id"] == "plant-a"`.
  - `test_role_forbidden_maps_to_vsf_error`: as ops, `post("/api/v1/approvals/APR-0001/decision", {"decision":"approve"})` raises `VsfError` with `status == 403` and `code == "not_allowed"`.
  - `test_none_query_values_are_omitted`: `get("/api/v1/alarms", plant_id="plant-a", status=None)` succeeds. It would fail if `status=None` were sent.
- [ ] **Step 2:** Run them. Expected: FAIL (import error).
- [ ] **Step 3:** Implement `config.py` and `client.py`.
- [ ] **Step 4:** Run them. Expected: PASS.
- [ ] **Step 5: Commit** `feat(vsf): settings and REST client for the platform`.

### Task 5: SSE pump and durable inbox

**Files:**
- Create: `backend/vsf/events.py`, `backend/vsf/inbox.py`, `tests/test_vsf_events.py`
- Modify: `backend/storage.py` (add the tables below to `initialize()`)

**Interfaces:**
- Tables: `vsf_cursor(plant_id TEXT PRIMARY KEY, seq INTEGER NOT NULL)`; `vsf_events(seq INTEGER PRIMARY KEY, type TEXT, time TEXT, incident_id TEXT, payload TEXT)`; `vsf_inbox(id INTEGER PRIMARY KEY, seq INTEGER, role TEXT, incident_id TEXT, reason TEXT, state TEXT CHECK(state IN ('ready','claimed','done','failed')), run_id TEXT, attempts INTEGER DEFAULT 0, UNIQUE(seq, role, incident_id))`.
- `@dataclass(frozen=True) class VsfEvent: seq: int; type: str; time: str; plant_id: str; incident_id: str | None; data: dict`
- `async def stream_events(client: VsfClient, plant_id: str, since: int) -> AsyncIterator[VsfEvent]` parses `id:`/`event:`/`data:` frames, skips `:` comment lines (heartbeat), and handles chunk boundaries.
- `class EventPump: __init__(db_path: Path, settings: VsfSettings, router: Callable[[VsfEvent], list[Wakeup]]); async run(stop: asyncio.Event)`. It reconnects with exponential backoff (1→30 s) using `since = stored cursor`. For each event, one `BEGIN IMMEDIATE` transaction does `INSERT OR IGNORE` into `vsf_events`, inserts the wakeups (`INSERT OR IGNORE` on the unique key), and sets the cursor to `max(cursor, seq)`.
- `def claim(db, role: Role) -> InboxItem | None`, `def finish(db, item_id: int, state: Literal["done","failed"]) -> None`, `def release_stale(db) -> int` (on startup, moves `claimed` items back to `ready`).

- [ ] **Step 1: Failing tests:**
  - `test_parse_frames_across_chunk_boundaries`: two events split mid-line over three chunks, plus a `: heartbeat`, yield exactly 2 `VsfEvent`s with `seq` 1 and 2.
  - `test_pump_persists_event_before_cursor`: a router that raises on seq 2 leaves `vsf_cursor.seq == 1` and no `vsf_events` row for 2.
  - `test_pump_reconnect_does_not_duplicate_wakeups` (Review Focus 1): feed seq 1–3, disconnect, then reconnect from `since=1` and get 2–3 again. Expect one inbox row per `(seq, role, incident_id)`.
  - `test_release_stale_requeues_claimed`.
  - `test_pump_reads_real_platform_events` (real `vsf_backend`): `clock(advance_minutes=60)` then `post("/api/v1/agents/pe/status", {"status":"thinking"})` as pe produces a stored `agent.status` event.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run them. Expected: PASS.
- [ ] **Step 5: Commit** `feat(vsf): durable SSE pump and role inbox`.

### Task 6: Event routing table

**Files:**
- Create: `backend/vsf/routing.py`, `tests/test_vsf_routing.py`

**Interfaces:**
- `@dataclass(frozen=True) class Wakeup: role: Literal["pe","ops","mgr","operator"]; incident_id: str | None; reason: str`
- `def route(event: VsfEvent, index: IncidentIndex) -> list[Wakeup]` is pure. It implements README §3.2 exactly. `"operator"` wakeups are not run by an agent; they surface in the UI operator queue.
- `class IncidentIndex(Protocol)` with `owner(incident_id: str) -> Role | None`, `open_incident_for(target: str) -> str | None` and `author_of(seq: int) -> Role | None`. Task 9 implements it on SQLite; tests use a dict fake.

- [ ] **Step 1: Failing tests.** Use one parametrized test, `test_route_table`, with one case per row of README §3.2. The key assertions are:
  - `anomaly.recovery_progress` → `[Wakeup("pe", inc, ...)]`
  - `incident.updated` `{status:"recovery_observed"}` → pe
  - `incident.updated` `{status:"investigating"}` → `[]`
  - `approval.requested` `{approver_role:"human"}` → `[Wakeup("operator", ...)]`
  - `approval.requested` `{approver_role:"???"}` → operator
  - `alarm.raised` critical → pe + mgr; minor → `[]`
  - `optimizer.daily_review` `{findings:[]}` → `[]`
  - `report.submitted` → `[]`

  Also add `test_self_echo_never_wakes_author` (Review Focus 3): when `author_of(seq)` is pe, a pe `handoff` with `to="ops"` wakes only ops, and an `incident.step` written by pe wakes nobody.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement `route` as a dict of type → handler.
- [ ] **Step 4:** Run them. Expected: PASS.
- [ ] **Step 5: Commit** `feat(vsf): route platform events to role wakeups`.

---

## Phase 2: Agents work through platform tools

### Task 7: Role tool gateway and agent definitions on platform tools

**Files:**
- Create: `backend/vsf/gateway.py`, `backend/vsf/tools.py`, `tests/test_vsf_gateway.py`
- Modify: `backend/agents/{platform_engineer,field_ops_manager,farm_manager}/agent.json` (`tools` = the platform role list plus the kept local tools `consult_peer`, `search_history`, `query_supabase`, `schedule_recheck`; `sources` = `["operations-group", "vsf-platform"]`), `backend/contracts.py` (`SourceID` += `"vsf-platform"`), `backend/agent_definitions.py` (validate tool names against `tools.PLATFORM_ROLE_TOOLS ∪ LOCAL_TOOLS`)

**Interfaces:**
- `PLATFORM_ROLE_TOOLS: dict[Role, frozenset[str]]` is copied from the pinned `roles.json` (pe 27, ops 24, mgr 27). `WRITE_TOOLS: frozenset[str]` holds the 12 write tools in README §3.1, and `READ_TOOLS = ALL - WRITE_TOOLS`.
- `class VsfGateway` mirrors `ToolGateway`'s public surface: `__init__(trace, settings, role, *, mode: Literal["case","chat"], guards: Guards | None)`, `async sdk_tools() -> list[FunctionTool]`, and `async call(name, arguments) -> str`. It opens one `mcp.client.streamable_http` `ClientSession` per run to `{url}/mcp/{role}/` with the role's bearer token, and reads `structuredContent`. `mode="chat"` exposes only `READ_TOOLS`. Every call goes through `ToolAllowance.repeated` and the run's `PlatformLimits` tool budget.

- [ ] **Step 1: Failing tests** against the real `vsf_backend`:
  - `test_contract_pin`: the tool names discovered per role equal `PLATFORM_ROLE_TOOLS[role]`.
  - `test_chat_mode_exposes_no_write_tools`: `{t.name for t in await gw.sdk_tools()} & WRITE_TOOLS == set()`.
  - `test_ops_token_cannot_open_mgr_endpoint`: a session to `/mcp/mgr/` with the ops token fails with HTTP 403.
  - `test_ok_false_is_returned_not_raised`: `get_incident("INC-9999")` returns JSON with `ok is False` and `error.code == "not_found"`.
  - `test_agent_json_tools_are_known`: every `agent.json` tool is in `PLATFORM_ROLE_TOOLS[role] | LOCAL_TOOLS`.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement. Reuse `ToolAllowance` from `platform_runtime.py`, and keep the trace type minimal (`VsfTrace` in Task 8).
- [ ] **Step 4:** Run them. Expected: PASS.
- [ ] **Step 5: Commit** `feat(vsf): role-scoped platform tool gateway`.

### Task 8: Role runtime (event-driven case runs)

**Files:**
- Create: `backend/vsf/runtime.py`, `backend/vsf/prompts.py`, `tests/test_vsf_runtime.py`
- Modify: `backend/api.py` (lifespan: when `SOLAR_VSF_CREDENTIALS_FILE` is set, start `EventPump` + `RoleRuntime` ×3 instead of `PlatformRuntime`/`ManagerRuntime`/`InspectionRuntime`; the old runtimes stay behind `SOLAR_LEGACY_SIMULATOR=1` until Phase 5)

**Interfaces:**
- Table `vsf_runs(run_id TEXT PRIMARY KEY, role TEXT, inbox_id INTEGER, incident_id TEXT, started_at TEXT, finished_at TEXT, status TEXT, error TEXT, tool_calls INTEGER, cost_usd REAL)`.
- `class VsfTrace` provides `check_time()`, `fail(code, detail)` and tool-attempt recording into `vsf_runs`. It reuses `ai_spend` budgets.
- `def build_instructions(db, agent_id: str, incident: dict | None, wake: Wakeup) -> str` concatenates SOUL, MEMORY (`agent_settings.role_instructions`), `PLATFORM_RULES` (manual §1.4–1.5 condensed), the matching scenario skill (Task 10) and the wake reason with `incident_id`.
- `class RoleRuntime: __init__(db_path, settings, agent_id, *, provider: AsyncOpenAI | None = None); async run(stop: asyncio.Event)`. The loop is: wait for `health.status == "ready"`, then `claim`, then post agent status `thinking`, then `get_incident` (if any), then `Runner.run_streamed(Agent(tools=gateway.sdk_tools()))` within `PlatformLimits`, then post agent status `idle`, then `finish`. There is at most one active run per `(role, incident_id)`; extra wakeups for the same key stay `ready` and coalesce.

- [ ] **Step 1: Failing tests.** Real `vsf_backend`; the model is scripted via `httpx.MockTransport` in the style of `tests/serve_browser.py:diagnosis_proxy`.
  - `test_anomaly_wakes_pe_and_handoff_wakes_ops`: `clock(advance_minutes=45)` until `anomaly.detected` arrives. The scripted PE calls `get_incident`, `get_inverter_strings("INV-09")`, `log_step(...)`, then `handoff(to="ops", type="inspection_request", payload.targets=[INV-09.PV07..PV12])`. Assert that platform `GET /incidents/{id}` has `assignee == "ops"`, its timeline contains PE's `log_step` text, and our inbox has a `ready` row for ops with the same `incident_id`.
  - `test_runtime_pauses_when_platform_unhealthy` (Review Focus 2): with `start_vsf_backend`, stop the platform process. The runtime claims nothing, `vsf_runs` stays empty, and `/api/vsf/status` reports `{"platform":"unavailable"}`.
  - `test_restart_reuses_idempotency_keys` (Review Focus 4): kill the runtime after the scripted ops `create_task` returns and before `finish`. After a restart, the item is reclaimed and the scripted model repeats `create_task`. The platform returns the same `task_id`, and `GET /incidents/{id}` `linked.tasks` has length 1.
  - `test_agent_status_posted`: a run produces `agent.status` events `thinking` then `idle` for that role.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement. The gateway fills in `idempotency_key` when it is absent (README §3.4).
- [ ] **Step 4:** Run them. Expected: PASS.
- [ ] **Step 5: Commit** `feat(vsf): event-driven role runtime on platform tools`.

### Task 9: Runtime state, simulated-time reminders and guards

**Files:**
- Create: `backend/vsf/state.py`, `backend/vsf/guards.py`, `tests/test_vsf_guards.py`
- Modify: `backend/vsf/gateway.py` (apply `Guards.check` before forwarding; record created IDs after a successful write), `backend/vsf/events.py` (on `telemetry.tick`, call `fire_due_reminders`), `backend/solar_mcp.py` (add the local tool `schedule_recheck`)

**Interfaces:**
- Tables: `vsf_incidents(incident_id PRIMARY KEY, targets TEXT, status TEXT, owner TEXT)`, `vsf_objects(id PRIMARY KEY, kind TEXT, incident_id TEXT, created_by TEXT, payload TEXT)`, `vsf_reminders(id INTEGER PRIMARY KEY, role TEXT, incident_id TEXT, due_at TEXT, reason TEXT, fired_seq INTEGER)`.
- `class SqliteIncidentIndex(IncidentIndex)` is refreshed from `incident.*` events and create responses.
- `def schedule(db, role, incident_id, due_at: str, reason) -> int`; `def fire_due_reminders(db, tick: VsfEvent) -> list[Wakeup]` marks each fired reminder with `fired_seq = tick.seq`, so it fires exactly once.
- `class Guards: async check(role, tool, args) -> dict | None` returns `None` to allow, or `{ok:false, error:{code:"runtime_guard", message, hint}}`. `REPAIR_MINUTES = 60`.
- The runtime auto-schedules on `task.completed` (robot_cleaning) a pe reminder at `completed_at + 35 min` (six 5-minute intervals after the first full one, 剧本 §2.6), and on `module.replacement_completed` a pe reminder at `+10 min`.

- [ ] **Step 1: Failing tests:**
  - `test_duplicate_incident_refused`: with an open `INC-x` on `INV-12.PV03.M14`, `create_incident(targets=["INV-12.PV03.M14"])` returns the guard error and no platform call is made (assert the platform incident count is unchanged).
  - `test_duplicate_task_refused`: same type and targets while the first task is `queued`.
  - `test_isolation_requires_technician_arrived`: a vendor ticket in `visit_scheduled` causes `request_isolation` to be refused. With `technician_arrived` it is forwarded. Use a fake platform reader for the ticket status here, because the CSV fixture has no vendor schedule.
  - `test_replacement_waits_repair_minutes`: refused at `started_at + 59 min`, allowed at `+60`, refused at `now >= expires_at`.
  - `test_reminder_fires_once_on_tick`: two ticks past `due_at` produce one wakeup.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run them. Expected: PASS.
- [ ] **Step 5: Commit** `feat(vsf): runtime guards and simulated-time reminders`.

### Task 10: Scenario skills replace the old playbooks

**Files:**
- Delete: `backend/agents/platform_engineer/skills/playbooks/*`, `backend/agents/farm_manager/skills/decisions/*`, `backend/agents/*/skills/inspection.md`
- Create: `backend/agents/<agent>/skills/scenarios/{cloudy-day,soiling,soiling-partial,module-repair,rain,shading,comm-loss,ess-charging,daily-report}.md`. Each agent gets only the skills it acts in, following 剧本 §2–§8 and its role column.
- Modify: `backend/manager_guides.py` → `backend/vsf/skills.py` (`skill_for(incident: dict | None, wake: Wakeup) -> str | None`), `agent.json` `skills` lists, `backend/agent_profiles.py` (list scenario skills)
- Test: `tests/test_vsf_skills.py`

**Interfaces:**
- `skill_for` chooses by, in order: wake reason (`routine.daily` → `daily-report`; `optimizer.daily_review` → `module-repair`), then `incident.root_cause.cause` / `hypotheses[0].cause` keywords (`soiling`, `shading`, `module_hardware_fault`, `comm`), then `anomaly.recovery_progress` with `remaining_targets` (→ `soiling-partial`). If nothing matches, it returns `None` and no scenario skill is injected (not "all skills").

- [ ] **Step 1: Failing tests:**
  - `test_skills_name_only_role_tools`: every backticked `snake_case` tool name in a role's skills is in `PLATFORM_ROLE_TOOLS[role] | LOCAL_TOOLS`. For example, `mgr` skills must not mention `create_task`.
  - `test_soiling_incident_gets_soiling_skill`.
  - `test_partial_recovery_gets_partial_skill`.
  - `test_unknown_incident_gets_no_skill`.
  - `test_skills_state_platform_limits`: `module-repair.md` contains "technician_arrived" and "now < expires_at"; `comm-loss.md` contains "null"; `soiling.md` contains "six" and "0.90".
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Write the skills in English from 剧本 §2–§8. Each is at most 60 lines: trigger, call order, stop conditions, and the "must not" list from 剧本 §11. Implement `skill_for`.
- [ ] **Step 4:** Run them. Expected: PASS.
- [ ] **Step 5: Commit** `feat(agents): scenario skills aligned to the platform's call flow`.

### Task 11: Chat and DMs read the platform

**Files:**
- Modify: `backend/operations_runtime.py:287-315` (`run_chat` builds `VsfGateway(mode="chat")` for the speaking agent's role, plus the kept local tools), `backend/operations_tools.py` (remove `get_farm_context`, `get_case_evidence`, `get_private_evidence`, `get_snapshot_evidence`; keep `search_history` over chat, `consult_peer`, `query_supabase`, remote-MCP external tools, `get_selected_frames` for imported media), `backend/peer_runtime.py` (a consulted peer uses its own role's chat gateway)
- Test: `tests/test_vsf_chat.py`

- [ ] **Step 1: Failing tests** (real `vsf_backend`, scripted model):
  - `test_dm_platform_engineer_reads_strings`: a DM "How is INV-09?" leads the scripted model to call `get_inverter_strings({"inverter_id":"INV-09"})`. The reply cites `baseline_ratio`, and the tool result came from the platform (`as_of` present).
  - `test_chat_cannot_write`: a scripted model trying `handoff` gets "tool not available" and no `handoff` event appears on the platform.
  - `test_peer_consult_uses_peer_role`: PE consults Ops, and the Ops tool list is the ops read set.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** `npm test` green.
- [ ] **Step 5: Commit** `feat(chat): agents read the platform in group chat and DMs`.

---

## Phase 3: The UI shows the platform

### Task 12: Same-origin gateway `/api/vsf/*`

**Files:**
- Create: `backend/vsf/gateway_api.py`, `tests/test_vsf_gateway_api.py`
- Modify: `backend/api.py` (include the router), `frontend/src/api.generated.ts` (regenerate), `vite.config.ts` (proxy unchanged; the gateway is same-origin)

**Interfaces:**
- `def vsf_router(settings: VsfSettings) -> APIRouter`, with:
  - `GET /api/vsf/{path:path}`: allow-list regexes over the README §3.6 GET set. The upstream query is forwarded and the response is the platform envelope unchanged.
  - `POST /api/vsf/approvals/{id}/decision`, `/api/vsf/isolations/{id}/decision`, `/api/vsf/tasks/{id}/cancel`, `/api/vsf/admin/clock`: these require `demo_persona_id == "alice"` (the operator persona), else 403.
  - `GET /api/vsf/events?since=`: a `StreamingResponse` relay of the platform SSE.
  - `GET /api/vsf/status`: `{"platform": "ready"|"starting"|"unavailable", "playback": {...}}`.
- Typed response models are added only for routes the UI uses, so `api:check` can generate TypeScript.

- [ ] **Step 1: Failing tests:**
  - `test_unlisted_path_404`: `GET /api/vsf/admin/anything` and `GET /api/vsf/../health` both return 404.
  - `test_token_never_in_response`: walk every allow-listed GET with fixture IDs and assert that none of `test-human`, `test-pe`, `test-ops`, `test-mgr` appears in the bodies or headers.
  - `test_engineer_persona_cannot_decide`: `bob` POSTing a decision gets 403.
  - `test_events_relay_resumes_since`: read 2 events, reconnect with `since=<first seq>`, and the first event received is the second one.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run them. Expected: PASS. Run `npm run api:generate`.
- [ ] **Step 5: Commit** `feat(vsf): same-origin gateway for the operator UI`.

### Task 13: Farm view on platform data

**Files:**
- Modify: `frontend/src/FarmMap.tsx`, `FarmHero.tsx`, `AssetDetails.tsx`, `frontend/src/api.ts` (add a `vsf` client over `/api/vsf/*`), `useWorkspaceEvents.ts` (also subscribe to `/api/vsf/events`, throttling `telemetry.tick` to one refresh per 5 s)
- Create: `tests/browser/vsf-farm.spec.ts`; `tests/serve_browser.py` gains a `SOLAR_E2E_VSF=1` mode that points at a `vsf_backend` started by `tests/browser/server.ts`

UI contract: the plant card shows `ac_power_kw`, `export_power_kw`, `energy_today_kwh`, `revenue_today` (RM), `open_incidents` and `as_of`. The inverter list comes from `list_devices(type=inverter)`. Opening an inverter shows its 18 strings with `baseline_ratio` as a percentage and `comparable`. `null` renders as "unknown", never 0.

- [ ] **Step 1: Failing spec** `vsf-farm.spec.ts`:
  - "INV-09 strings show soiled ratios": after `clock advance 45`, open INV-09; PV07–PV12 show a ratio below 85 % and PV01 shows about 100 %.
  - "unknown stays unknown": a device with `null` power shows "unknown".
- [ ] **Step 2:** `npm run test:e2e -- vsf-farm.spec.ts`. Expected: FAIL.
- [ ] **Step 3:** Implement following `docs/design.md`.
- [ ] **Step 4:** Run it. Expected: PASS.
- [ ] **Step 5: Commit** `feat(ui): farm view reads the platform`.

### Task 14: Incidents, tasks and approvals views

**Files:**
- Modify: `frontend/src/CaseQueue.tsx` (→ `GET /api/vsf/incidents`), `CaseDetails.tsx` + `CaseTimeline.tsx` (→ `get_incident` `linked` + `timeline`, with each linked task, ticket or isolation fetched by its own GET), `ManagerDecisions.tsx` → `Approvals.tsx` (pending approvals with `cost`, `benefit.projected_30d_benefit`, `approver_role`; isolation requests in a separate section; approve/reject buttons for operator-routed items only), `caseLabels.ts` (platform state names, manual §1.5)
- Delete: `CaseInspections.tsx`, `InspectionEvidence.tsx`, `InspectionReport.tsx`, `RecoveryVerification.tsx`
- Create: `frontend/src/TaskResult.tsx` (renders `get_task.result` by `type`; never claims a photo when `image_url` is null), `tests/browser/vsf-incidents.spec.ts`, `tests/browser/approvals.spec.ts`

UI contract: task completed, anomaly closed and incident resolved are three separate badges, never merged (manual §1.5). The timeline notes that it shows only the latest 50 entries.

- [ ] **Step 1: Failing specs:**
  - `vsf-incidents.spec.ts`, "anomaly opens an incident card", after the clock advances.
  - `approvals.spec.ts` (Review Focus 5): use the platform REST to create a `propose_command` as pe (always human approval), with the scripted model off. It appears under "Needs operator" with an expiry countdown. The operator (alice) approves, the item leaves the list, and the command status shows `applied`. As bob, the buttons are absent.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run them. Expected: PASS.
- [ ] **Step 5: Commit** `feat(ui): incidents, tasks and approvals from the platform`.

### Task 15: Clock panel, agent status and offline state

**Files:**
- Modify: `frontend/src/ReplayPanel.tsx` → `ClockPanel.tsx` (shows `/health` playback `time/paused/speed/data_end`; operator-only pause/resume, speed 1/4/10, "+5 min"; no rewind), `AgentAvatar.tsx` / `AgentProfilePanel.tsx` (state from `agent.status` events), `App.tsx` (banner when `/api/vsf/status` is not `ready`)
- Create: `tests/browser/vsf-offline.spec.ts`, `tests/browser/clock.spec.ts`

- [ ] **Step 1: Failing specs:**
  - `clock.spec.ts`: as alice, "+5 min" moves the shown time by 5 minutes; bob sees no controls.
  - `vsf-offline.spec.ts` (Review Focus 2): kill the platform; the banner "Platform unavailable — agents paused" appears and no new agent run starts.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run them. Expected: PASS.
- [ ] **Step 5: Commit** `feat(ui): platform clock, agent status and offline banner`.

---

## Phase 4: Demo safety

### Task 16: Hold the clock during runs; joint checkpoint

**Files:**
- Modify: `backend/vsf/runtime.py` (when `settings.hold_clock` is set: a process-wide refcount of active runs; 0→1 posts `/admin/clock {"paused": true}` and remembers whether the operator had already paused it; 1→0 resumes only if this runtime paused it)
- Create: `scripts/vsf-checkpoint.mjs` (`save <name>` / `restore <name>`: stops our server, runs the platform `checkpoint`/`restore` with the operator's confirmation flag, and copies our SQLite (`SOLAR_DB_PATH`) next to it as `<name>.agents.sqlite3`; restore refuses if the platform SHA in the checkpoint metadata differs), `tests/test_vsf_hold_clock.py`
- Modify: `docs/backend-integration/README.md` §3.7 (document the checkpoint flow), new `docs/vsf-demo.md` (replaces `docs/shared-demo.md`): start the platform with out-v3 `main`, start our app, run a rehearsal, save a checkpoint

- [ ] **Step 1: Failing tests:**
  - `test_hold_clock_pauses_during_run` (Review Focus 5): with the clock running at speed 4, a scripted slow run keeps `/health.playback.paused == True` while it runs, and the clock resumes afterwards.
  - `test_hold_clock_respects_operator_pause`: if the operator paused first, the clock stays paused after the run.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run them. Expected: PASS.
- [ ] **Step 5: Commit** `feat(vsf): hold the platform clock during agent runs; joint checkpoints`.

---

## Phase 5: Delete the old simulator

### Task 17: Switch over and remove everything the platform replaces

**Files:**
- Create: `scripts/dead-modules.py` (computes the import closure from `backend.api`, `backend.vsf.*` and every kept test; prints backend modules outside it; `--check` exits 1 if any exist), `tests/test_cleanup_guards.py` additions
- Modify: `backend/api.py` (remove the `SOLAR_LEGACY_SIMULATOR` branch and the `scenario_router`/`case_router`/`steering_router`/`portfolio_router`/`inspection_jobs_router`/`field_ops_router`/`inspection_router` routers), `backend/storage.py` (drop the simulator tables; keep workspace, persona, agent, chat, connector, ai-spend and `vsf_*`), `backend/seed.py` (personas and workspace only), `backend/contracts.py` (`SourceID` minus `synthetic-telemetry`, `field-ops-fixtures`, `inspection-media`, `farm-topology`)
- Delete: every module `dead-modules.py` lists, which should match [cleanup-inventory.md §1 Phase 5](cleanup-inventory.md#phase-5-replaced-by-the-platform-after-the-switch); `backend/media/inspection_catalog/`, `backend/media/field_ops/`, `scripts/render_inspection_catalog.py`, `tests/fixtures/sol09_abafe41_waits.sqlite3.xz`; tests and browser specs whose subjects are gone; `docs/healthy-replay.md`, `docs/shared-demo.md`
- Docs: `docs/architecture.md` gets a new section **J. Platform integration** (summarising README §1–§4 and linking here), with a note at the top of H that its farm/data layer is superseded by J; `AGENTS.md` changes its first line to "Section J defines the current build; H is the v1 history"; `README.md` covers setup with the platform

- [ ] **Step 1: Failing tests:**
  - `test_no_dead_backend_modules`: `subprocess.run(["uv","run","python","scripts/dead-modules.py","--check"]).returncode == 0`.
  - `test_no_simulator_identifiers`: grepping `backend/` and `frontend/src/` finds no matches for `\bFARM-01\b|\bGRID-01\b|\bWX-01\b|\bB0[1-4]-INV|ReplayFixture|healthy-day`.
  - `test_legacy_routes_gone`: `/api/scenarios/x/history`, `/api/cases`, `/api/field-ops/fixtures` and `/api/portfolio` all return 404.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Remove the legacy branch, run `dead-modules.py`, and delete what it lists. Delete the orphaned tests. Regenerate the OpenAPI TypeScript and the basedpyright baseline.
- [ ] **Step 4:** `npm test` green, then `npm run lint` and `npm run typecheck`.
- [ ] **Step 5: Commit** `chore: remove the built-in simulator, scenarios and dummy data`.

### Task 18: Live acceptance on out-v3

**Files:**
- Create: `docs/evidence/vsf-acceptance/README.md` (commands, platform SHA, our SHA, model, cost, pass/fail per scenario, links to traces), `tests/test_vsf_live.py` (opt-in `SOLAR_VSF_LIVE=1`; skipped otherwise)

- [ ] **Step 1:** Download out-v3 from the platform's `dataset-v3` release and verify its SHA-256 against `SHA256SUMS.txt`. Run `npm run vsf:serve -- --data-dir .vendor/solar-farm/vsf-dummy-data/out-v3 --scenario main` with `VSF_CLOCK_START=2026-12-05T09:45:00+08:00`.
- [ ] **Step 2:** `SOLAR_VSF_LIVE=1 uv run pytest tests/test_vsf_live.py -q` with the CLI proxy running. The test drives the clock as the operator (pausing at decisions, as in 剧本 §10) and asserts the 剧本 §11 `main` row:
  - `incident.status == "resolved"` only after the anomaly is closed;
  - exactly one `robot_cleaning` task on the six strings;
  - the approval was decided by `mgr`, because cost ≤ RM300 and benefit ≥ cost;
  - no `create_incident` duplicate.
- [ ] **Step 3:** Repeat with `--scenario partial` and a fresh platform database. Assert the incident is not resolved, the remaining targets are `INV-09.PV08`/`INV-09.PV11`, there is no second six-string cleaning, and the daily report says "4 recovered, 2 remaining".
- [ ] **Step 4:** Record the results, including failures, in `docs/evidence/vsf-acceptance/README.md`. A model or proxy capability failure is recorded as a blocker, not skipped (AGENTS.md).
- [ ] **Step 5: Commit** `test: live acceptance of main and partial on the platform`.

---

## Execution notes

- **Order.** Do Phase 0, then Tasks 3→6 in sequence. Tasks 7–11 depend on 3–6. Tasks 12–15 depend on 12. Task 17 runs only after 8, 11 and 13–15 are merged.
- **Parallelism** (≤3 workers per `docs/agents/execution.md`): Task 6 can run alongside Task 5. Task 10 can run alongside Task 9. Tasks 13 and 15 can run alongside each other.
- **Issue files.** After this plan is approved, each task can become a `docs/issues/SOL-NN-*.md` file in the repo's issue format, so the Ralph loop can run it.
