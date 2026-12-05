# Backend integration: Solar Farm Agents on the Virtual Solar Farm platform

Status: **draft for review**. Date 2026-12-03.

This document is the design for connecting our three agents to the Virtual Solar Farm platform
([khkam/Solar-Farm](https://github.com/khkam/Solar-Farm), "the platform"). It also covers removing
our own simulator and scenarios once the platform replaces them. The plan that implements it is
[plan.md](plan.md). The keep/rewrite/delete list is [cleanup-inventory.md](cleanup-inventory.md).

The contract we build against is the platform team's integration manual (`docs/前端与 AI Agent API
MCP 接入手册.md`) and its scenario call flow (`docs/剧本 MCP 调用流程.md`), both at platform commit
`95427ca4c054ab4f2c19d5adb2a2363413f4ffa7`. Where this document says "manual §N" it means that file.

## 1. Why

Today this repo runs a whole farm by itself. It includes:

- a seeded topology (`FARM-01`, 4 blocks × 8 inverters);
- a deterministic physics replay;
- a detector that opens cases;
- a case store, economics, inspection jobs with synthetic drone frames, and recovery verification;
- four scenario presets (soiling, string-fault, inverter-trip, weather-drop).

The platform team has built the same responsibilities as a shared service. It has one plant
(`plant-a`, 98 days of 5-minute data), its own detection, incidents, tasks, approvals, vendor
tickets, isolations and reports, and its own scenario branches (main, partial, rain, shading,
comm, ess_bait).

Running both means two farms, two sets of IDs and two truths. After this work:

- **The platform owns** farm data, physics, detection, incidents, tasks, approvals, the simulated
  clock and scenario branches.
- **This repo owns** the agents: their souls, memory, skills, model calls and event-driven
  scheduling. It also owns the operator UI, chat/DMs and the read-only evidence connectors.
- **Deleted:** every piece of our simulator and scenario machinery that the platform replaces.

## 2. What the platform gives us (facts, not assumptions)

| Surface | Detail | Source |
|---|---|---|
| Base URL | `http://<host>:8001`; `/health` has no auth | manual §1 |
| Auth | `Authorization: Bearer <role token>`; the token decides the role. Roles `pe`, `ops`, `mgr`, `human`. Tokens are created by `python -m vsf_platform init` into `var/credentials.json` as `{role: token}` | `config.py:30`, `__main__.py:46` |
| MCP | Streamable HTTP, stateless, JSON responses, at `/mcp/pe/`, `/mcp/ops/`, `/mcp/mgr/`. There is no human MCP. 35 tools: pe 27, ops 24, mgr 27 | `app.py:117-131`, `contracts.py:80-91` |
| REST | 50 routes. 34 mirror the tools; 16 are REST-only (plants, incident list, task cancel, approval detail, agent status, SSE, clock) | manual §3 |
| Envelope | `{ok, summary, as_of, data}` / `{ok:false, error:{code,message,hint}}`. MCP returns it as `structuredContent`, with `isError` mirroring `!ok` | manual §1.3 |
| Events | `GET /api/v1/events?plant_id=plant-a&since=<seq>` sends SSE `id/event/data`, `: heartbeat`, and resumes by `since` (not Last-Event-ID) | manual §5 |
| Clock | `POST /admin/clock` (human only): `paused`, `speed`, `advance_minutes`, `set_time`. It cannot go backwards | manual A50 |
| CORS | None. Browsers must go through a same-origin gateway | manual §1 |
| Host check | MCP has DNS-rebinding protection; other hosts are added via `VSF_ALLOWED_HOSTS` | `app.py:40` |

What it **does not** do (manual §7), which our runtime must therefore do:

1. Consume SSE durably, queue work, wake the right agent, and execute handoffs. `handoff` only
   records a handoff and emits an event.
2. Wait in **simulated** time. There is no wait tool, so reminders are keyed to `telemetry.tick`.
3. Avoid duplicate incidents and tasks across days, reconnects and startup. The platform does not
   dedupe on target.
4. Enforce vendor arrival before isolation, and a repair duration before
   `complete_module_replacement`. The backend does not enforce either.
5. Route `anomaly.recovery_progress` and recovery-type `incident.updated`. The platform's example
   router misses them.
6. Index tasks, vendor tickets and isolations. There is no `list_tasks` / `list_vendor_tickets`,
   so the index is built from `get_incident.linked` plus create responses.

## 3. Target architecture

```text
 Browser (our React UI)
    │  same-origin /api/*            (no platform token ever reaches the browser)
    ▼
 Our FastAPI (backend/api.py)
    ├── /api/vsf/*  gateway ──────────── REST (human token) ──────────┐
    ├── chat / DMs / agent settings / connectors (kept)               │
    └── Agent runtime (backend/vsf/)                                  │
          EventPump ── SSE (human token, since=seq) ─────────────────┤
             │ persists event + cursor in one transaction            │
             ▼                                                        │
          vsf_inbox (SQLite) ── route() ── Wakeup(role, incident)     │
             │                                                        ▼
          RoleRuntime[pe|ops|mgr] ── Agent(tools=VsfGateway.sdk_tools()) ── MCP client ──► platform /mcp/<role>/
             │  OpenAI Agents SDK, local CLI proxy, SOUL + MEMORY + scenario skill
             └── POST /api/v1/agents/<role>/status (role token)
```

### 3.1 Role mapping

| Our agent (`backend/agents/<id>`) | Platform role | Persona in the platform docs | Case-run tools | Chat/DM tools |
|---|---|---|---|---|
| `platform_engineer` | `pe` | Wei Jie | all 27 pe tools | pe read tools only |
| `field_ops_manager` | `ops` | Ravi | all 24 ops tools | ops read tools only |
| `farm_manager` | `mgr` | Aisyah | all 27 mgr tools | mgr read tools only |
| operator persona (`alice`) | `human` | owner/operator | via UI only: human approvals, isolation decisions, clock, task cancel | n/a |

Read tools are the 23 non-mutating tools in manual §4, from `get_plant_status` through
`list_reports`, minus the 12 write tools. The read set is stored once in code as
`READ_TOOLS: frozenset[str]` and checked against the platform's `roles.json` by a test.

### 3.2 Event routing

This implements manual §5 and 剧本 §9. Events carry `{seq, type, time, plant_id, incident_id, data}`.

| Event | Wake | Rule |
|---|---|---|
| `anomaly.detected` | pe | Carries `incident_id`; the agent must not `create_incident` again (guarded, §3.4) |
| `anomaly.recovery_progress` | pe | Missing from the platform's example router; we route it |
| `incident.updated` with `data.status == "recovery_observed"` | pe | Any other `incident.updated` wakes nobody |
| `optimizer.daily_review` with non-empty findings | pe | Map targets to an open incident first (target→incident index) |
| `alarm.raised` | major → pe; critical → pe + mgr | minor/warning wake nobody |
| `alarm.cleared` | owner of the linked incident | — |
| `handoff` | `data.to` | — |
| `task.waiting`, `task.completed`, `task.failed` | ops (task creator); on `task.completed` also schedule a pe recovery check | — |
| `approval.requested` | `approver_role == "mgr"` → mgr; anything else → **operator queue** in the UI | Unknown approver means human |
| `approval.decided` | owner of the incident | — |
| `isolation.requested` | mgr | — |
| `isolation.decided`, `isolation.expired` | ops + incident owner | — |
| `vendor_ticket.*` | ops + incident owner | — |
| `module.replacement_completed` | pe, as a reminder for the next comparable interval | — |
| `incident.stale` | mgr | — |
| `routine.startup` / `hourly` / `daily` / `weekly` | `data.agent` | — |
| `incident.step`, `agent.status`, `report.submitted`, `telemetry.tick`, `string.status_changed`, `command.*` | nobody (UI only) | `telemetry.tick` only fires due reminders (§3.3) |

Self-echo rule: an event caused by role R's own tool call (`incident.step` by R, R's own handoff
echo) never wakes R. Wakeups are keyed `(role, incident_id)`. One run per key at a time, and further
wakeups for the same key coalesce into the next run.

### 3.3 Simulated-time reminders

`vsf_reminders(id, role, incident_id, due_at_sim, reason, fired_at)` is our substitute for a wait
tool. A reminder is created in two ways:

- by the runtime, after `task.completed` or `module.replacement_completed`: "check recovery after
  the next N comparable intervals";
- by an agent, through one local tool `schedule_recheck(incident_id, after_minutes, reason)`. This
  is the only local tool a case run has besides the platform MCP.

Each `telemetry.tick` fires the reminders whose `due_at_sim <= tick.time`, exactly once.

### 3.4 Runtime guards (code, not prompt)

Our runtimes already wrap every tool through `ToolGateway`, which supplies the per-run tool budget,
the three-identical-results guard (`ToolAllowance`) and tracing (`platform_runtime.py:38-140`).
`backend/vsf/gateway.py` adds `VsfGateway` in the same pattern. It discovers the role's tools from
the platform MCP (`mcp.client.streamable_http`) and exposes them through `sdk_tools()`. Each call
is checked before it is forwarded. A refused call returns a normal tool result, `{ok:false,
error:{code:"runtime_guard", ...}}`, so the model sees why.

| Guard | Refuses |
|---|---|
| `create_incident` | a target that already has an open incident in our index, or that is covered by one |
| `create_task` | same `type` and the same target set while a task for it is `pending_approval`/`queued`/`in_progress` |
| `request_isolation` | no linked vendor ticket with `status == "technician_arrived"` (剧本 §4.4) |
| `complete_module_replacement` | earlier than `REPAIR_MINUTES` (60) simulated minutes after the isolation `started_at`, or `now >= expires_at` |
| any write tool | a missing `idempotency_key` where the schema has one. The runtime fills in `"{run_id}:{seq}:{tool}:{sorted targets}"` so a retried run reuses the key |

### 3.5 Prompts and skills

Each role prompt is SOUL + MEMORY + the role's platform rules (units, MYT, null ≠ 0, ID levels,
manual §1.4–1.5) + **one** scenario skill matched to the incident, as today's `manager_guides`
does.

The old playbooks (`soiling`, `string-mppt`, `inverter`, `coverage`, `weather`) are replaced by
skills written from 剧本 §2–§8:

`cloudy-day`, `soiling`, `soiling-partial`, `module-repair`, `rain`, `shading`, `comm-loss`,
`ess-charging`, `daily-report`.

A test checks that every tool a skill names is in that role's tool list.

### 3.6 Gateway for the UI

`/api/vsf/*` is a thin allow-listed proxy. It uses the **human** token held server-side, because
the human role can read everything. The browser never sees a token.

- **GET allow-list:** plants, devices, realtime, strings, optimizers, history, energy, alarms,
  anomalies, incidents (list and detail), tasks, commands, approvals (list and detail), vendor
  tickets, isolations, reports, forecast, assets, health.
- **POST allow-list:** `approvals/{id}/decision`, `isolations/{id}/decision`, `tasks/{id}/cancel`,
  `admin/clock`. Only the operator persona may call these.
- **SSE relay:** `/api/vsf/events?since=` streams the platform's events through unchanged.

The demo persona switch is still not real authentication (architecture H.2). Anyone who can open
the UI can act as the operator. The README states this; it is acceptable for a shared demo only.

### 3.7 Configuration and secrets

| Variable | Meaning | Default |
|---|---|---|
| `SOLAR_VSF_URL` | platform base URL | `http://127.0.0.1:8001` |
| `SOLAR_VSF_CREDENTIALS_FILE` | path to the platform's `credentials.json` (`{role: token}`) | required |
| `SOLAR_VSF_PLANT_ID` | plant | `plant-a` |
| `SOLAR_VSF_HOLD_CLOCK` | pause the platform clock while any agent run is active | `0` |

Tokens are loaded into `SecretStr` and never logged, and they are never returned by any route. The
credentials file stays outside git. AGENTS.md's hard rule already covers this.

**Clock hold.** With `SOLAR_VSF_HOLD_CLOCK=1`, `backend/vsf/clock_hold.py` counts active agent runs
across all three roles in the process. The first run to start posts `/admin/clock {"paused": true}`
with the human token. The last run to finish resumes the clock, even if that run failed or was
cancelled. The clock is the operator's, so the hold yields to them:

- If the operator had already paused the clock, the hold leaves it paused.
- If the operator changes the clock while the hold is active (resumes, steps or changes speed), the
  hold neither resumes nor re-pauses it.

If the pause call fails, the run goes ahead unheld and a warning is logged.

**Joint checkpoints.** The platform's `checkpoint`/`restore` commands snapshot only its own
database (the platform's `DUMMY-V2.md`, 完整检查点). Our inbox, SSE cursor and runs must be captured at the same moment, or a
restore replays or skips events. `scripts/vsf-checkpoint.mjs` does both, with the app and the
platform stopped:

- `save <name>` copies `SOLAR_DB_PATH` with the SQLite backup API to `<dir>/<name>.agents.sqlite3`.
  It then runs the platform's `checkpoint --runtime runtime.json --require-runtime` into
  `<dir>/<name>/`. The runtime companion is the platform's hook for external agent runtimes. It
  records the platform SHA, our commit and the digest of our copy. The platform checks it against
  the snapshot's source identity and replay clock, and refuses any credential keys in it.
- `restore <name> --yes` requires the operator's confirmation flag, like the platform's own
  `restore --yes`. It refuses when the installed platform SHA differs from the checkpoint's or our
  copy fails its digest. It refuses while the app still answers. Otherwise it runs the platform's
  `restore --require-runtime --yes`, then copies our database back.

The script reads no credentials and prints no tokens. [The demo runbook](../vsf-demo.md) walks through
a rehearsal and a checkpoint.

## 4. Decisions taken by default (change any before execution)

| # | Decision | Default | Why |
|---|---|---|---|
| D1 | How the platform is brought in | **A separate service at a pinned SHA**, not vendored. Dev and tests clone it into git-ignored `.vendor/solar-farm` | It is another team's repo; it imports `mock-northbound` by a sibling path, so it is not pip-installable alone |
| D2 | Cleanup order | **Strangler.** Phase 0 deletes what nothing running needs. The simulator is deleted in Phase 5, after the UI and agents read the platform | Deleting the simulator first breaks ~54 test files and leaves the app with no data, which violates "tests pass at every handoff" |
| D3 | Who decides human-only approvals | The operator in our UI, via the gateway | The platform has no human MCP; the human token must stay server-side |
| D4 | Chat/DM agents | Read-only platform tools (tool filter) | Writes must come from event-driven case runs that have guards and idempotency |
| D5 | Synthetic inspection frames (`backend/media/*`, Field Ops F-017/F-041) | **Delete** | The platform's drone results are structured with no images (`image_url` may be null). Synthetic frames would be a second, fake truth |
| D6 | User-imported inspection media, Supabase, remote read-only MCP connectors | **Keep** as chat evidence sources | These are real external data, not dummy data |
| D7 | Telemetry snapshot import and custom demo-meter MCP | **Delete** | Both are keyed to `FARM-01`/`GRID-01` IDs that disappear. The demo meter is dummy |
| D8 | v1 evaluation (`evaluation/`), recordings (`docs/evidence/`), recorded-run playback | **Delete** after tagging `v1-simulator-final` | They score our simulator and cannot be re-run against the platform. The tag keeps them recoverable |
| D9 | Open issue SOL-28 (Windows proof of the v1 demo) | Close as superseded | The v1 demo it validates is being replaced |
| D10 | The platform repo's own trash | **Not touched by us.** Listed in [cleanup-inventory.md §3](cleanup-inventory.md#3-upstream-platform-repo-not-ours-to-change) as a suggestion for the platform team | Its scenario engine and out-v3 data are load-bearing; we only consume it |

## 5. Testing strategy

- **Real platform, small data.** `tests/vsf_backend.py` starts the pinned platform on a free
  loopback port. It uses a generated CSV bundle based on the platform's own test fixture (INV-09 +
  EMI-01, 4 days, PV07–PV12 soiled on 2026-11-29) and fixed tokens `test-<role>`. It runs paused,
  and tests drive it with `POST /admin/clock`. This follows `docs/agents/execution.md`: we do not
  mock the platform, only the model provider and time.
- **Model calls** use the existing `httpx.MockTransport` scripted-provider pattern. Scripted
  responses call real platform MCP tools.
- **Live acceptance** uses the local CLI proxy against out-v3 `main` and `partial`, judged by the
  pass criteria in 剧本 §11.

## 6. Risks

| Risk | Mitigation |
|---|---|
| Approvals expire (120 sim min) while a model thinks at a high clock speed | `SOLAR_VSF_HOLD_CLOCK=1` pauses the clock for the duration of each run, plus a UI badge for pending human approvals |
| The platform changes its contract | Pin the SHA. `test_contract_pin` compares the live `roles.json` with our `READ_TOOLS` and tool lists |
| The first platform start can take minutes (out-v3 load) | The runtime waits for `/health` `status == "ready"` before opening SSE, and the UI shows "platform starting" |
| A checkpoint restores the platform but not our inbox and cursors | `scripts/vsf-checkpoint.mjs` snapshots both together (manual §7.3) |
| Model cost is unbounded across many events | Keep `PlatformLimits` budgets per run and per incident; coalesce wakeups |
