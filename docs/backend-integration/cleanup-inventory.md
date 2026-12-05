# Cleanup inventory

This file lists what happens to each part of this repo when the platform becomes the farm (design:
[README.md](README.md)). The lists below are the **expected** outcome, taken from a survey at
`main` `42b1ee3`. The final word on deletion is `scripts/dead-modules.py` (plan Task 17). It
computes the import closure from `backend.api` and the kept tests, and any backend module outside
that closure goes.

Most modules are coupled through `case_contracts`, `seed.FARM_ID`, `demo.FarmReadScope` and
`replay`. A hand-picked delete list would miss edges, so the closure decides.

Legend: **Delete**: removed. **Rewrite**: the module survives with a platform-backed body.
**Keep**: unchanged or trimmed.

## 1. This repo: delete

### Phase 0: not used by the running app (safe now)

| Path | Why it is trash | Also delete |
|---|---|---|
| `evaluation/sol12`–`sol16` | They score our simulator's presets against frozen expectations, and cannot run against the platform | `tests/test_{soiling_evaluation,inverter_scoring,string_fault_scoring,weather_scoring}.py`; the `evaluation` imports in `tests/test_{agent_definitions,sensor_comms,weather_scenario}.py`; `"evaluation"` in `[tool.basedpyright].include` |
| `docs/evidence/sol01`–`sol28`, `docs/evidence/progress-log-2026-12.txt` | Sealed v1 recordings of the simulator | `backend/recorded_runs.py`, its router in `api.py:157`, `frontend/src/RecordedPlayback.tsx`, `tests/test_recorded_runs.py`, `tests/browser/recorded.spec.ts`, the sealed-evidence checks in tests and CI (`fetch-depth: 0` only if nothing else needs it) |
| `backend/custom_mcp_{contracts,demo,protocol,reads,store}.py` | Demo meter that accepts only `read_demo_meter` on `GRID-01` | `frontend/src/CustomMcpSetup.tsx`, `tests/test_custom_mcp{,_review}.py`, `tests/browser/custom-mcp.spec.ts`, the tools `get_custom_meter_reading`/`get_custom_meter_evidence` in `agent.json`, `SOLAR_DEMO_MCP_*` env handling |
| `issues/done/` (empty folder at repo root) | Leftover | — |
| `OPENAI_MODEL` in `.env` | No code reads it; the model is hard-coded in `platform_config.py:13` | Note in README only; `.env` is the user's file and is not edited |

Before deleting, create the tag `v1-simulator-final` on the commit that still contains everything,
so it can be recovered with `git checkout v1-simulator-final -- <path>`.

### Phase 5: replaced by the platform (after the switch)

| Group | Modules (`backend/`) | Replaced by |
|---|---|---|
| Simulator and replay | `replay.py`, `replay_{attention,contracts,fixture,history,measurements,physics,recovery}.py`, `cleaning_replay.py`, `inverter_replay.py`, `string_fault_replay.py`, `weather_replay.py`, `weather_store.py`, `inverter_physics.py`, `inverter_protocol.py`, `solar_day.py`, `scenarios.py` | Platform telemetry and clock (`/health`, `/admin/clock`) |
| Seeded farm | topology and observation parts of `seed.py`, `observations.py`, `observation_contracts.py`, `sensor_observations.py`, `farm.py` | `GET /plants`, `/devices`, `/devices/{id}/realtime`, `/strings/{id}` |
| Detection | `detector.py`, `detector_{equipment,mppt,quality,references,weather}.py`, `detection_replay.py` | `anomaly.detected`, `optimizer.daily_review`, `alarm.raised` |
| Cases | `case_{contracts,control,correlation,holds,initial_context,routes,steering,store}.py`, `operations_cases.py`, `steering_api.py`, `steering_contracts.py` | Platform incidents (`GET /incidents`, `get_incident.linked/timeline`). Stop/Resume of agent runs moves to `vsf/runtime.py` |
| Diagnostics | `platform_reads.py`, `platform_numerics.py`, `platform_store.py` (playbook choice), `platform_contracts.py` | Platform analytics tools (`rank_strings`, `query_history`, `estimate_loss`, …) |
| Recovery verification | `recovery_{checks,contracts,interpretation,numerics,platform,service,store}.py`, `electrical_recovery.py`, `sensor_recovery.py`, `inspection_recovery.py` | Platform anomaly recovery (six comparable intervals) and module-repair checks |
| Inspection jobs and synthetic media | `inspection_{api,capture,catalog,claims,contracts,jobs,jobs_api,jobs_catalog,jobs_contracts,job_evidence,job_lifecycle,job_tools,runtime,workflow}.py`, `field_ops_{api,contracts,media,runtime}.py`, `backend/media/inspection_catalog/`, `backend/media/field_ops/`, `scripts/render_inspection_catalog.py` | `create_task(drone_inspection)` + `get_task.result` |
| Manager economics | `manager_{contracts,economics,planning,store,tools}.py` (`SERVICE_QUOTES` is simulated) | `list_approvals` (`cost`, `benefit`, `policy`), `decide_approval`, `decide_isolation` |
| Portfolio | `portfolio_{api,contracts,event,priorities,reports,schedule,scope,store}.py` | `get_energy_report`, `submit_report`, `list_reports` |
| Telemetry import | `snapshot_import.py`, the observation half of `connector_reads.py` | The platform is the telemetry source (decision D7) |
| Outcome learning bound to old cases | `outcome_learning.py` (imports `case_contracts`, `inspection_jobs`) | Rewritten against platform incident outcomes, or dropped if the closure says so |

UI (`frontend/src/`), deleted or rebuilt in Phase 3/5: `ReplayPanel.tsx` (rebuilt),
`CaseInspections.tsx`, `InspectionEvidence.tsx`, `InspectionReport.tsx`, `FieldOps.tsx`,
`RecoveryVerification.tsx`, `WeatherEvidence.tsx` (rebuilt as a forecast view), `Portfolio.tsx`
(rebuilt as reports + energy), `SnapshotEvidence.tsx`, `SnapshotSetup.tsx`, `farmScene.ts` (if
FarmMap no longer needs it).

Tests: any test whose subject is deleted goes with it. Expect most of `tests/test_*.py` that use
`ReplayFixture`, the `B0x`/`FARM-01`/`GRID-01`/`WX-01` IDs, or F-017/F-041, and the matching
`tests/browser/*.spec.ts`. `tests/fixtures/sol09_abafe41_waits.sqlite3.xz` goes too.
`.basedpyright/baseline.json` shrinks, which is allowed, and must be regenerated, not hand-edited.

Agent files: `backend/agents/platform_engineer/skills/playbooks/*`,
`backend/agents/farm_manager/skills/decisions/*`, and the old `inspection.md` skills are replaced by
platform scenario skills (plan Task 10).

Docs: `docs/healthy-replay.md`, `docs/inspection-snapshots.md` (only its synthetic-catalog part)
and `docs/shared-demo.md` are rewritten or deleted. `docs/architecture.md` gets a new section J
that supersedes H for the farm/data layer. `AGENTS.md` points at section J.

## 2. This repo: keep or rewrite

| Area | Modules | Fate |
|---|---|---|
| App shell | `api.py`, `storage.py`, `events.py`, `export_openapi.py`, `contracts.py`, `demo.py` | **Rewrite**: the lifespan starts the platform runtime; storage keeps workspace/persona/agent/chat/connector tables and adds `vsf_*` tables; `SourceID` gains `"vsf-platform"` and loses `synthetic-telemetry`, `field-ops-fixtures`, `inspection-media` (synthetic) |
| Agents | `agent_definitions.py`, `agent_settings.py`, `agent_profiles.py`, `backend/agents/*/{agent.json,SOUL.md,MEMORY.md}` | **Rewrite** tool lists to platform names; keep SOUL/MEMORY editing |
| Model plumbing | `platform_config.py` (model, limits), `platform_model.py`, `field_ops_model.py` (`ProxySettings`), `ai_spend.py`, `platform_ledger.py` | **Keep**; remove the custom-MCP import from `platform_ledger.py` in Phase 0 |
| Runtimes | `platform_runtime.py`, `manager_runtime.py`, `operations_runtime.py`, `peer_runtime.py` | **Rewrite** into `backend/vsf/runtime.py` (case runs). Chat keeps `operations_runtime.run_chat` on the platform's read tools. Peer consultation stays |
| Chat and memory | `operations_{access,api,context,contracts,facts,history,store,tasks,tools}.py`, `peer_{contracts,store}.py`, `role_memory.py`, `memory_context.py`, `memory_corrections.py` | **Keep**, swapping the `ChatReads` farm reads to the platform; `operations_facts.FARM_ID` becomes the platform plant ID |
| In-process MCP | `solar_mcp.py` | **Rewrite**: it keeps serving chat-only local tools (`search_history` over chat, `consult_peer`, connector evidence, `schedule_recheck`); farm reads come from the platform MCP |
| Connectors | `connector_{api,contracts,store}.py`, `remote_mcp_*.py`, `supabase_*.py`, `inspection_import_*.py`, `inspection_transport.py` | **Keep** (decision D6); trim `connector_store.SIMULATOR` card |

## 3. Upstream platform repo (not ours to change)

The platform's simulator is load-bearing:

- `vsf_platform/data.py:20-24` imports `mock-northbound/vsf_sim` at module load.
- `Simulator("demo")` reads `mock-northbound/config/scenarios.json` on every start.
- `scenario.py` (`Scene`) drives every write tool.

None of that is trash. The following are, and could be offered to the platform team as a cleanup
PR. We do not change them ourselves (decision D10):

| Path | Evidence it is unused |
|---|---|
| `docs/validation/**`, `docs/architecture-checks/*.png`, `browser-results.json` | Linked from READMEs only; no code reads them |
| `docs/superpowers/**`, `virtual-solar-farm/docs/superpowers/**` | Old plans and progress notes |
| `docs/剧本 MCP 调用流程.md` | Duplicates the manual's appendix (`接入手册.md:1688-1972`); only heading levels differ |
| `vsf-dummy-data/{audit,physics}-{before,after}.json`, `reproducibility-v3.json`, `validation*.txt` | Referenced only by `AUDIT-V3.md` and `vsf-dummy-data/README.md` |
| `vsf-dummy-data/gen/{compare_dataset,finalize_alarm_text,test_dataset_audit}.py` | No references anywhere; `finalize_alarm_text` is a one-off patch |
| `virtual-solar-farm/pitch-deck/*.html` | README link only |
| `virtual-solar-farm/frontend-3d/**` | Standalone animation; makes no API or SSE calls |
| `virtual-solar-farm/backend/vsf_platform/baseline.py` | Imported at `data.py:18` but never called; only `tests/test_bundle_source.py:14` uses it |
| `backend/examples/{verify_dummy_v2,verify_story_extension,verify_reference,demo_loop,export_story_examples}.py` | Docs-only scripts; `verify_story_extension.py:22` hard-codes the out-v3 path |
| `mock-northbound/{server.py,generate.py,examples/,requirements.txt}` | The backend imports only `vsf_sim/*` and `config/*.json` |

Keep upstream: `examples/watch_events.py`, which `tests/test_watch_events.py:2` imports, and
`examples/check_connection.py` / `connect_agent.py`, which are useful client references.
