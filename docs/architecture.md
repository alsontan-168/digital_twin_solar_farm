# Solar Agents — Three-Agent Anatomy and Architecture

Status: agreed product direction with the approved independent-review **Hackathon v1 Build Cut**. Sections 1–3 and A–F specify v1 unless explicitly deferred; H separates the build from post-hackathon hardening. Numerical defaults are **proposed**, not measured site characteristics or industry standards. Implementation and acceptance checks remain **untested**. Updated: 2 December 2026. Section J (4 December 2026) describes the current build on the Virtual Solar Farm platform and supersedes the simulated farm, detection, case and inspection layer in D, E and H. The connectors in D.6–D.8 remain.

The system has three agents: **Farm Manager, Platform Engineer, and Field Ops Manager**. This document defines each agent's anatomy first, followed by the shared runtime that makes them work together.

Each agent has its own **soul.md, memory.md, role definition, permitted tools, scoped prompts, and model/tool execution loop**. They share a Python runtime and operational database. Their loops run when there is work; they do not continuously call the model while idle.

Users interact through a React/TypeScript web application on Windows or macOS. The Python/FastAPI backend uses the OpenAI Agents SDK. Agent and selected-frame vision calls are real; farm readings, drone flights, and maintenance effects are synthetic/simulated as described in [project.md](project.md).

The primary interface is a **farm map, case queue and case timeline**, with the **Solar Operations** group, three agent DMs and **+ Add connector** alongside it. Agents communicate through structured backend tasks. React sends HTTP commands and receives attributed activity/state through SSE; C, D and F define the contracts. V1 uses a demo persona switcher to show operator conflicts and DM filtering.

All file paths and tool names below are proposed implementation contracts. This architecture document does not itself create the agent files or implement the runtime.

Read the three role sections for agent anatomy; A for context/memory/playbooks; B for execution limits; C for delegation and authority; D for the farm, simulator, detection, verification, and connectors; E for durable state/recovery; F for frontend/backend integration; G for source-checked inspiration; H for build order/evaluation; I for review-item coverage.

## 1. Farm Manager agent

### 1.1 Role and responsibility

**Mission:** coordinate solar-farm operations from an unexplained production concern to a supported decision and verified outcome.

Farm Manager owns the investigation, priorities, specialist assignments, next steps, and communication with the operator. It combines specialist evidence; it does not replace electrical analysis or field inspection with its own guesses.

Its operational objective is **estimated financial benefit after intervention costs**, with recovered energy, costs, and uncertainty shown separately. Reconsider open economic decisions on a **24-hour farm-time cadence**, or sooner when relevant evidence changes. Evaluate each action over its own benefit lifetime, not just the next day: cleaning benefits persist until forecast re-soiling/rain removes the incremental advantage; service uses its modeled operating benefit period. Section D defines the proposed horizons and uncertainty rules. Costs, export values, and forecast assumptions are explicitly labeled simulated; absent inputs produce an incomplete estimate, not an invented profitable action.

Platform supplies recoverable-energy estimates; Field Ops supplies feasible work options and service cost/duration inputs; a numerical service compares them. Manager selects and explains the decision. Costs already incurred remain in the case total; future choices compare incremental costs to avoid paying for the same investigation twice in the estimate. Record the horizon, assumptions, estimate version, and option chosen for later comparison with actual simulated outcomes.

It provides incident updates and summaries for elapsed simulated farm days while a scenario is running, plus reports explicitly requested by a user. A reporting request does not automatically authorize unrelated investigations or maintenance. Scenario lifecycle is defined in Section D.2.

The same role can respond in a DM, lead the operations group, or execute a persistent case step. A conversation response and a case investigation are separate assignments with separate contexts.

### 1.2 Its soul.md, memory.md, and context

| Component | Planned location or content |
| --- | --- |
| SOUL.md | backend/agents/farm_manager/SOUL.md (agent.json holds its label, platform role, sources, tool grants and skills) |
| memory.md | data/workspaces/{workspace_id}/agents/farm_manager/memory.md |
| Agent definition | Python configuration for model, instructions, tools, output schema, and budgets |
| Current context | The request, case state, affected assets, specialist findings, pending jobs, priorities, and relevant scoped history |

Manager's context prioritizes the latest case checkpoint, unresolved decisions, option economics, assignment/spending limits, and any operator conflict. Detailed measurements and images remain retrievable through their evidence IDs. It uses Section A's per-call context budget and bounded prompt selection.

**soul.md contains:**

- Identity as the operations coordinator and the decisions this role owns.
- Rules for consulting Platform and assigning Field Ops.
- Evidence requirements for choosing action, waiting, or closing a case.
- The financial objective, planning horizon, assignment limits, and operator-conflict rules.
- A concise communication style that distinguishes facts, hypotheses, and unresolved questions.
- Completion, delegation, and stop rules.
- The requirement that work completion alone does not prove production recovery.

**memory.md contains:** workspace-shareable operating priorities, reporting conventions, and reusable lessons from confirmed cases, with sources and dates. Current case status and live job state are fetched from SQLite rather than copied into permanent memory.

Private user preferences remain in the relevant DM's scoped memory. They are not automatically placed in Farm Manager's shared memory.md.

### 1.3 What wakes it up

- An unaddressed question in the operations group or a Farm Manager DM.
- An explicit user case request or an escalation requiring a Manager decision; detector-created cases start with Platform.
- A decision_ready assessment/verdict, failed or blocked job, or explicit escalation.
- A due follow-up or scheduled daily report.
- A user correction, steering instruction, or explicit request to resume.

The scheduler deduplicates repeated triggers. Detector triage goes directly to Platform; successful job completions advance through code. A telemetry sample or routine inspection completion does not wake Manager.

### 1.4 Tools and delegation

| Tool/capability | Purpose |
| --- | --- |
| read_case / read_asset_context | Retrieve current investigation and farm context |
| list_open_cases / get_asset_history / search_past_cases | Prioritize the portfolio and inspect recurring, properly scoped evidence using indexed records |
| consult_peer | Ask a bounded read-only question and receive a specialist result |
| request_case | Create or attach to the existing investigation from a chat |
| compare_action_options / get_weather_forecast | Compare action-specific net benefit, waiting, and forecast uncertainty |
| get_resource_calendar / get_remaining_budgets | Check shared drone/crew availability and operator-set case/workspace limits |
| assign_case_task | Assign an objective with target assets, allowed actions, quantities, spending limit, and completion criteria |
| record_case_decision | Save the selected next step and supporting evidence |
| request_operator_decision | Record conflicting instructions or a decision outside delegated authority and notify the designated operator |
| schedule_followup | Persist the time/event that should resume work |
| publish_case_update / compose_report | Explain progress and outcomes to the appropriate audience |
| request_case_resolution | Request closure with a verification or supported non-fault assessment |

These are capability names, consolidated/filtered per task as defined in A.3; static playbooks are injected by the context builder. Domain reads use the farm service/MCP where appropriate. Case-changing tools require ownership of the active case step. A Manager chat cannot bypass an already-running case workflow.

Farm Manager delegates electrical analysis and verification to Platform, and field evidence/work to Field Ops. It does not directly manipulate telemetry or mark an intervention successful without the required records.

**Interface and source access:** its contact/profile shows the coordination role, soul.md, scoped memory, active cases, permitted sources, and current task. It is the group's default responder. Its source grants cover farm/case history, evidence summaries, forecasts, economic comparisons, resources and budgets needed for coordination; specialist raw-analysis and field-action access is not automatically inherited by the Manager.

### 1.5 Its execution loop

~~~mermaid
flowchart TD
    Wake["Message, case event, or due report"] --> Context["Load soul, scoped memory, checkpoint and relevant conversation"]
    Context --> Assess["Identify the question and missing evidence"]
    Assess --> Decide{"Enough evidence for this decision?"}
    Decide -->|No| Delegate["Consult or assign the appropriate specialist"]
    Delegate --> Return{"Immediate result or pending job?"}
    Return -->|Result| Assess
    Return -->|Pending| Wait["Persist next trigger and end this run"]
    Decide -->|Yes| Act["Record decision, publish update, or request resolution"]
    Act --> End["Persist result and end this run"]
~~~

For a maintenance case, the typical sequence is:

1. Read the latest case version and existing attempts.
2. Obtain Platform's assessment of the discrepancy and competing causes.
3. Compare justified inspection, action, further-test, and wait options using expected net benefit and uncertainty.
4. Before authorizing a maintenance intervention, obtain a versioned recovery contract from Platform and code validation of its baseline and criteria. A non-restorative inspection instead has an evidence objective and completion contract.
5. Assign Field Ops the justified objective with explicit action/spending scope and the required contract attached.
6. After work, application dependencies automatically schedule qualifying-window checks and Platform's interpretation of the code-computed verdict.
7. Decide closure, changed investigation, or further work when a decision is needed. Routine job/status forwarding does not require another Manager model call.

A long assignment returns a job/task ID. The Manager ends its current run and resumes on a later event. It does not keep asking whether the crew has finished.

### 1.6 Output and stop conditions

**Result:** decision, concise rationale, evidence references, estimated energy/cost/net benefit with horizon and assumptions, task/job IDs, case status, unresolved questions, and next trigger.

The Manager stops its current loop when:

- It has answered the question or completed the requested report.
- It has returned its decision/result to the caller.
- It has scheduled work or a future check and cannot advance until that event.
- Essential information is missing and no available tool can obtain it.
- Conflicting human instructions require the designated operator's decision.
- Further immediate steps would repeat the same unsupported action.
- The B.2 root-step deadline, budget, error, or cancellation rule applies.

**Ending the run does not close the case.** Resolution requires the deterministic recovery/non-fault gates, required evidence, and a Manager closure decision. Platform explains the gate result; a persuasive agent report cannot override a failing or inconclusive gate.

## 2. Platform Engineer agent

### 2.1 Role and responsibility

**Mission:** determine whether a production discrepancy is real, narrow its electrical scope, distinguish plausible causes, and independently verify the effect of maintenance.

Platform is responsible for telemetry interpretation, weather and data-quality checks, electrical comparisons, expected-output analysis, and recovery assessment.

It must distinguish missing data from measured zero; weather from unexplained loss; clipping/curtailment from faulty equipment; and an available inverter from a fully productive array.

Platform does not book physical work or declare a whole case closed. It returns evidence and recommendations to the caller or Farm Manager.

### 2.2 Its soul.md, memory.md, and context

| Component | Planned location or content |
| --- | --- |
| SOUL.md | backend/agents/platform_engineer/SOUL.md (agent.json holds its label, platform role, sources, tool grants and skills) |
| memory.md | data/workspaces/{workspace_id}/agents/platform_engineer/memory.md |
| Agent definition | Analytical tool set, model, output/verification schemas, and run limits |
| Current context | Assignment, electrical topology, relevant measurement interval, quality flags, operating limits, prior analysis, and requested outcome |

Platform's context prioritizes topology, bounded measurement summaries, data quality, competing explanations, and the baseline/verification window. Raw series remain in the evidence store and are fetched in bounded slices. It uses Section A's bounded prompt selection independently of Manager's conversation history.

**soul.md contains:**

- Identity as the electrical/performance analyst and independent verifier.
- Requirements to check units, timestamps, sensor quality, operating limits, and comparison validity.
- Rules for preserving alternative explanations and uncertainty.
- The boundary between measured observations and model estimates.
- Criteria for asking for inspection/testing and returning an inconclusive result.
- A prohibition on inferring an exact failed panel from insufficient aggregate data.

**memory.md contains:** validated sensor/configuration caveats, applicable reference-model assumptions, and confirmed diagnostic lessons. Entries refer to the affected assets, evidence, and validity period.

Raw telemetry and active diagnostic hypotheses remain in the case/evidence database. A memory note does not override a newer configuration or measurement.

### 2.3 What wakes it up

- A Platform DM or explicit group mention.
- A bounded consultation from another agent, including a delegated specialist within the permitted depth.
- A diagnostic assignment from the case workflow.
- Relevant new data or a requested verification window becoming available.
- A post-maintenance recovery assignment.

Monitoring commits a case in triage and directly schedules Platform's diagnostic task. After validated analysis, code marks decision_ready for Manager; routine samples alone do not wake an LLM (D.3).

### 2.4 Tools and delegation

| Tool/capability | Purpose |
| --- | --- |
| get_asset / get_electrical_topology | Establish which circuit and equipment the data represent |
| query_telemetry / get_alarm_history | Retrieve bounded measurements and event sequences |
| get_weather / get_weather_forecast / get_operating_limits | Establish measured conditions, issue-time forecast assumptions, and commanded restrictions |
| get_data_quality / reconcile_irradiance_references | Compare POA-East/West, GHI/geometry and quality; distinguish spatial cloud gradients from biased references |
| reconcile_meter_vs_inverters | Align/export-sum intervals, include collection losses, report missing coverage and comms-loss evidence |
| compare_peer_assets / estimate_expected_output | Compare suitable peers and a documented reference |
| estimate_recoverable_loss | Quantify an estimate with assumptions and uncertainty |
| read_test_result / read_inspection_evidence | Reconcile electrical and field evidence |
| register_verification_contract / evaluate_recovery_window | Record pre-action baseline/criteria; retrieve the deterministic verdict and calculations |
| read_hypothesis_ledger / update_hypothesis / get_asset_history / search_past_cases | Track competing causes, supporting/contradictory evidence, test limitations, and recurrence |
| consult_peer / request_case | Obtain read-only specialist advice or request a persistent investigation |

The numerical service performs calculations. Platform chooses the analysis and explains it. A.3 consolidates reads into compact schemas and injects static playbooks; these rows describe capabilities.

**Interface and source access:** its profile shows the analytical role, soul.md, scoped memory, current analysis/verification task, and granted telemetry, alarm, weather, topology, and evidence sources. Its group messages identify the measurements and uncertainty behind a conclusion. It has no cleaning/service execution grant.

Platform may directly consult Field Ops about existing images in a DM, group turn, or delegated analysis. The shared consultation rules allow bounded nesting with cycle prevention and shared budgets. A request for new inspection or repair returns to Manager's case workflow; a read-only peer consultation cannot create field work.

### 2.5 Its execution loop

~~~mermaid
flowchart TD
    Wake["Question, analysis assignment, or verification event"] --> Context["Load role, memory, checkpoint, assets and interval"]
    Context --> Quality{"Data and baseline usable?"}
    Quality -->|No| Missing["Obtain a justified missing input or return a data gap"]
    Missing --> Available{"Can resolve it now?"}
    Available -->|Yes| Quality
    Available -->|No| Yield["Return requirement or wait trigger; end run"]
    Quality -->|Yes| Compare["Check weather, limits, peers, and electrical behavior"]
    Compare --> Evidence{"Enough evidence for the assigned question?"}
    Evidence -->|No| Next["Select another useful read or request a field check"]
    Next --> Available
    Evidence -->|Yes| Result["Return diagnosis or recovery assessment; end run"]
~~~

For diagnosis, Platform localizes the discrepancy, updates the structured hypothesis ledger, and identifies the next discriminating observation. Before intervention it registers a verification contract; after intervention numerical code selects qualifying observations and computes the verdict. Platform explains the result, checks limitations, and proposes the next discriminating test when needed. Section D defines the gates and arrival trigger.

Rising output after clouds clear does not by itself prove cleaning worked. A normal inverter status does not establish that every string recovered.

### 2.6 Output and stop conditions

**Diagnostic result:** affected assets, findings, evidence IDs, candidate causes, estimated loss and assumptions, uncertainty, and the next useful check.

**Verification interpretation:** explanation of a code-computed recovered, not recovered, or inconclusive verdict; immutable contract/verdict IDs; observation windows; calculation version; quality checks; and evidence references. Keep the model's explanation separate from the numerical verdict. It cannot change that verdict or close the case.

Platform stops when:

- The assigned analysis or verification question is answered with sufficient evidence.
- A field observation or electrical test is needed and has been requested through the parent/case.
- The available measurements are inadequate and it has specified what is missing.
- The verification window is not ready and a follow-up has been registered.
- Additional immediate calls would repeat the same data without improving the assessment.
- A shared runtime stop condition applies.

It must be allowed to return **inconclusive**. A limit or missing measurement must never be converted into a confident diagnosis.

## 3. Field Ops Manager agent

### 3.1 Role and responsibility

**Mission:** obtain and interpret useful field evidence, select justified interventions, and execute assigned inspection/maintenance work in the simulator.

Field Ops connects observations to physical assets and their electrical circuits. It manages selected drone frames, inspection/test requests, cleaning tests, cleaning jobs, and simulated service.

It distinguishes a visible deposit from measured energy loss, a hotspot from a unique diagnosis, and completed work from verified recovery. Platform performs the independent production check.

### 3.2 Its soul.md, memory.md, and context

| Component | Planned location or content |
| --- | --- |
| SOUL.md | backend/agents/field_ops_manager/SOUL.md (agent.json holds its label, platform role, sources, tool grants and skills) |
| memory.md | data/workspaces/{workspace_id}/agents/field_ops_manager/memory.md |
| Agent definition | Vision-capable model/configuration, evidence tools, assignment-scoped action tools, and output schema |
| Current context | Diagnostic question, asset mapping, capture conditions, images/tests, previous visits, applicable procedures, and assigned action scope |

Field Ops' context prioritizes the inspection objective, exact asset/frame mapping, capture conditions, relevant electrical findings, prior actions, and remaining assignment budget. Load selected image pixels only when needed; preserve frame references and limitations in the checkpoint. It follows Section A's bounded prompt and evidence-selection rules.

**soul.md contains:**

- Identity as the field investigation and maintenance specialist.
- Rules for preserving asset identity, capture conditions, and evidence provenance.
- Requirements to acknowledge image limitations and consider ground checks or electrical tests.
- Criteria for choosing inspection, a cleaning test, cleaning, service, or a justified wait.
- The rule that all physical effects in this project are simulated.
- The requirement to return work outcomes for independent verification.

**memory.md contains:** confirmed inspection-quality issues, recurring access constraints, and applicable cleaning/service lessons with manufacturer or case evidence.

A bad image does not become a permanent “faulty panel” memory. In-progress jobs and temporary conditions stay in operational records.

### 3.3 What wakes it up

- A Field Ops DM or explicit group mention.
- A read-only peer consultation about existing evidence.
- An inspection, test, or maintenance assignment from the case workflow.
- A completed inspection/test requiring interpretation; successful restorative completion goes directly to code-managed verification.

It does not repeatedly inspect or clean a block simply because the conversation remains open.

### 3.4 Tools and delegation

| Tool/capability | Purpose |
| --- | --- |
| get_asset / get_electrical_topology | Identify the physical target and connected circuit |
| list_inspections / get_selected_frames | Retrieve relevant images and capture metadata |
| Image input/vision capability | Analyze actual selected frame pixels alongside their context |
| read_test_result / get_job / get_resource_calendar | Inspect test findings, event-backed work status, and available drone/crew slots |
| request_inspection | Submit one of D.1's seven typed inspection/test jobs with target, quote, assignment and action ID |
| request_service | Submit one of D.1's eight typed service jobs, including cleaning_test_section / cleaning_block, with the appropriate contract |
| get_farm_context | Read the finite test/service catalog, resource calendar and static procedure |
| consult_peer / request_case | Seek electrical advice or submit work into the case workflow |
| record_field_result | Return observations, work performed, and actual outcome |

A.3 consolidates reads and injects static playbooks. A consultation exposes read-only tools. Action-capable case tasks receive only the mutation tools appropriate to their assignment. Manager assigns an objective with target assets, allowed action types, quantity/spending limits, expiry, and completion criteria. Field Ops chooses the next useful action within that scope; the runtime and farm service enforce it.

For example, an assignment can allow inspection and one cleaning test for Block B within a simulated spending cap. It does not permit cleaning the whole farm. Additional maintenance, extra quantities, or a higher cap require Manager to record a new or revised assignment; ordinary permitted work remains autonomous. Reserve costs atomically when jobs are accepted so concurrent jobs cannot overspend the same allowance.

In its own DM, Field Ops can consult Platform to assess whether visible contamination corresponds to meaningful recoverable loss. It retains ownership of the DM answer. A long inspection/cleaning request becomes a persistent case job managed through Farm Manager.

The same bounded read-only consultation is available during an assigned field task. It returns a result to the current task; it does not transfer the maintenance assignment or expand its authority.

Vision is a capability of Field Ops, not a fourth managerial agent. A specialized image model can later be added as a tool without changing case ownership.

**Interface and source access:** its profile shows the field role, soul.md, scoped memory, inspection/job state, and granted media, procedures, and simulator capabilities. Selected frames and simulated work appear as evidence/job cards in the originating conversation. A source grant alone cannot authorize maintenance outside an assigned case task.

### 3.5 Its execution loop

~~~mermaid
flowchart TD
    Wake["Question, field assignment, or job result"] --> Context["Load role, memory, target assets, and prior attempts"]
    Context --> Inspect["Read existing frames and test evidence"]
    Inspect --> Need{"What is justified next?"}
    Need -->|Enough to answer| Report["Return observations and limitations; end run"]
    Need -->|More evidence| Request["Request permitted inspection/test or return request to parent"]
    Need -->|Assigned intervention| Action["Submit one validated, deduplicated job"]
    Request --> Wait["Persist job or follow-up; end run"]
    Action --> Wait
    Done["Simulator commits job completion"] --> Kind{"Job type?"}
    Kind -->|Inspection or test| Interpret["Wake Field Ops for pixels/findings"]
    Interpret --> Analysis["Code schedules Platform synthesis"]
    Kind -->|Restorative success| Verify["Code enters awaiting_verification; no relay run"]
    Kind -->|Failed or blocked| Escalate["Code escalates to Manager"]
~~~

The service checks asset identity, assignment, existing actions, and job state before accepting a mutation. Field Ops receives a job ID and waits through the scheduler, not through repeated model polling.

The simulator records work, costs and timestamps. Inspection/test completion wakes Field Ops for vision/evidence interpretation, then Platform synthesizes it. Restorative success enters awaiting_verification directly in code without a Field Ops/Manager relay. Failed/blocked jobs escalate to Manager; failed cleaning is not an automatic repeat order.

### 3.6 Output and stop conditions

**Result:** observations and limitations, frame/test references, proposed or performed action, job/action IDs, execution outcome, estimated/actual simulated costs, remaining assignment allowance, and additional evidence needed.

Field Ops stops when:

- Its inspection/advice question is answered.
- A job has been accepted and further progress depends on completion.
- It has recorded and returned the completed work result.
- Required imagery, access, or test evidence is unavailable.
- An intervention fails and repeating it lacks a new justification.
- A shared runtime stop condition applies.

It cannot close the farm case or label electrical recovery based only on cleaner-looking panels or a successful job status.

## Shared implementation reference — applies to all three agents

The sections below define the common execution contract. Each agent uses these mechanisms with the role-specific files, tools, and responsibilities above.

### A. Context, memory, playbooks, and replay isolation — v1

#### A.1 One context system

Application SQLite stores complete attributed conversations, cases/hypotheses, tasks, jobs/actions, evidence references, budgets and checkpoints. Artifacts hold large data/images. Each agent's authored soul.md defines policy; its memory.md projects bounded reusable facts. The checkpoint is a deterministic projection of operational records, never their replacement.

**V1 uses no SQLiteSession, separate SDK-session database, native Responses compaction or model summarizer.** For every case step, group reply, DM reply and consultation, build a fresh prompt from the relevant records. Within that bounded run, the SDK retains its current model/tool exchange, and model-free compaction (A.6) shortens its older tool results when the run nears its input budget. Older chat is retrieved explicitly when needed; the UI can show more history than the model sees.

#### A.2 Prompt construction and window limit

Build: soul/role → farm identity and observation limits → current task/authority → case checkpoint → relevant static playbook and scoped memory → recent attributed messages → selected evidence/pixels. The checkpoint includes simulation-run/case versions, hypotheses and contrary evidence, current constraints, pending jobs, action outcomes, verification criteria/verdicts, remaining budgets, holds and next trigger.

**Proposed chat window:** at most the latest 12 messages, bounded to 8,000 text tokens, selected by workspace, persona/conversation, agent and context epoch. Include only complete exchanges; tool traces are separate evidence, not half-copied chat messages. Preserve the current request and explicit unresolved instructions/corrections outside that rolling window. Case steps and peer consultations receive their brief and relevant facts rather than a copied group/DM transcript.

Before each model request, including another tool-loop turn, enforce:

`input_budget = min(configured_input_target, model_context_limit - response_reserve - safety_margin)`.

Count instructions, exposed schemas, messages, retrieved data and images. Reserve response/reasoning capacity and bounded tool-result space. Use model-aware counting/conservative estimates. [Context window](https://developers.openai.com/api/docs/guides/conversation-state#managing-the-context-window), [token counting](https://developers.openai.com/api/docs/guides/token-counting).

Tools return bounded aggregates/excerpts and source IDs. Images are limited to the relevant wide/detail views. If the input is too large, remove optional old messages/retrieval first; if protected task/authority/evidence still will not fit, return a context-limit result and retain the checkpoint. No summary call is needed. Rebuilding context retains all case budgets and holds.

Python runtime context carries trusted dependencies, scope and budget handles; these are not automatically visible to the model. Child prompts are freshly scoped. [SDK context](https://openai.github.io/openai-agents-python/context/#local-context).

#### A.3 Compact tool surface and static playbooks

Role tables list **capabilities**, not a requirement to expose each read as a separate schema. Proposed target: about 8–10 schemas per role/task. Use typed consolidated reads such as `get_case_snapshot` (case, hypotheses, budgets, jobs), `get_farm_context` (topology, conditions, resource availability), `get_evidence` (bounded telemetry/images/tests), and `search_history` (permitted past cases/messages). Keep numerical analysis, consultation and effectful job submission explicit. A typed operation enum must retain operation-specific permission checks; consolidation cannot broaden access.

The context builder injects a small common data-quality checklist and a relevant authored playbook from `backend/agents/platform_engineer/skills/playbooks/`: soiling/clean-test-wait, string/MPPT fault, inverter issue or weather false alarm. Selection uses observed symptoms/task purpose, never hidden fault labels. A short index allows an explicit `get_evidence(kind="playbook", id=...)` read when another procedure is needed. There is no three-level skill loader in v1.

Playbooks state when to use, observations, procedure, blind spots, verification and sources/version. They carry project.md's domain knowledge without loading the whole research document into every call. Agents cannot edit soul/playbook instructions. Progressive loading and learned procedure updates are deferred.

#### A.4 Small factual memory — v1; richer learning deferred

SQLite entries are canonical; regenerate each role's memory.md projection after a committed change. Proposed active bound: 12,000 UTF-8 bytes / 40 entries per role, with a separate 4,000-byte private preference scope per persona/role. Entries include source case/evidence, scope, configuration, validity/status and revision. If full, refuse additional learned entries while retaining the case record; automatic ageing/consolidation is deferred.

Keep automatic eligible learning simple: after a code-verified recovery/non-fault case closes, code can append a **templated structured outcome fact** to the relevant role memories, using recorded cause status, action, footprint, measured result and limitations. No extra LLM pass or free-form instruction text is stored. A claimed cause is preserved as supported/inconclusive, not promoted to proven merely because power recovered. Closed-unresolved cases remain searchable but cannot generate verified lessons. Original evidence and absence of unresolved contradiction are eligibility requirements.

Operational and consultation runs have no memory-write/proposal/file-edit tools. A human memory correction uses an explicit attributed correction command in chat, with scope/revision checks and a before/after record; ambiguous free-form requests require clarification. Private text never becomes shared memory automatically. Imported documents, MCP descriptions and peer prose are evidence, not instructions or automatically learned text.

Use SQLite FTS5 through `search_history` over scoped case/transcript records; label historical/stale evidence. Read only applicable memory entries into context, escaped and delimited as facts. Automatic template updates preserve the agreed learning direction without making factual-validation claims about arbitrary prose.

**Deferred (H.2):** the separate four-iteration LLM learning pass, threat-pattern quarantine, 14/30-day ageing, batch consolidation and optional memory-approval UI/API. Automatic eligible updates remain the default direction; approval remains an optional later feature.

#### A.5 Replay and audience isolation

Key transcript selection by workspace, conversation, persona audience, agent and context epoch. Tasks/cases/evidence carry simulation-run IDs. Reset stops old work, creates a new run/epoch and leaves it ready for explicit Start. Exclude old episode diagnoses, pending actions and live asset assumptions; preserve applicable general facts and authored playbooks. Retrieve old cases only as historical examples.

DM filtering is enforced by the backend for the selected demo persona (F.5); this demonstrates audience separation, not production authentication. Shared operational facts use C.4's promotion path. Late results from an old run cannot change the new farm.

#### A.6 Context window and compaction

Each role runs on the model and thinking level an operator picks for it in Helio's Settings (`agent_settings.model` and `effort`): gpt-6.1-terra, gpt-6-luna, gpt-6.2-sol or gpt-6.2-astra, at low, medium, high, xhigh or max (all four accept these; Sol and Astra refuse `none`). A role with no choice runs on the deployment's default, `OPENAI_MODEL` or else gpt-6.2-sol, at high; a consulted role uses its own choice, not the asker's. The input budget is 922,000 tokens, set by gpt-6.2-sol: a 1,050,000-token window that takes at most 922,000 input tokens and 128,000 output tokens. The CLI Proxy, measured on 2026-12-04, accepted 899,891 input tokens on gpt-6.2-sol and refused 939,931 with `context_too_large`; on 2026-12-05 the other three accepted 899,707 and refused about 940,000, the same bracket, so the one budget holds for all four. Input is counted from above at two UTF-8 bytes per token. A request whose input passes 272,000 tokens is billed at twice the input rate and 1.5 times the output rate, and reservations and receipts price it that way.

**Model-free compaction is in v1** (moved from H.2 on 2026-12-04). One owner, `backend/compaction.py`, runs before every model request of a chat or case run. Once counted input passes 80% of the budget, it replaces the oldest tool results, one at a time, with a stub until input is under 60%. A stub holds the summary, status, code and IDs. It keeps every ID a closure, approval or recovery step cites (incident, task, approval, anomaly, vendor-ticket and evidence/artifact IDs) and at most 24 others, with the count left out. The two newest tool results and every non-tool message stay whole. Original records stay in SQLite and the platform, and the agent calls a tool again when it needs a full result back. The log records the run, the number pruned and the counted tokens before and after, nothing else. Model summaries, native Responses compaction and provider continuation strategies remain post-hackathon work.

### B. Execution loops and limits — v1

The SDK owns the model/tool loop. Application code owns case transitions, task dependencies and wake events. Idle agents make no model calls; routine completion/verification transitions require no relay conversation.

#### B.1 One bounded run

1. Claim a ready task; check scenario/holds/budgets and build fresh context.
2. Run `Runner.run_streamed`, recording actual messages/tools and usage.
3. Before each tool, enforce schema, role/persona scope, assignment/version, cancellation and allowance. Persist simulated job intent before effects.
4. Return observations or typed errors, then recheck input/cost/time limits.
5. Validate the final result; retain the assignee account separately from runtime observations, persist the checkpoint and release the clock barrier in a finally path.

Reads can run concurrently; mutations use atomic services. Keep network/model waits outside SQLite transactions. [SDK run lifecycle](https://openai.github.io/openai-agents-python/running_agents/).

#### B.2 Demo timeouts

**Proposed v1 defaults:** 60 seconds without useful stream/response activity per API, vision or MCP request; 120 seconds total per tool/model request, configurable up to 180; **900 seconds hard elapsed time per root case step including descendants** (raised from 300 with the 50-turn limit on 2026-12-04; chat keeps 12 turns). Local SQLite reads should finish in seconds. A child deadline is `min(parent deadline, child start + 180 seconds)`; it never extends the parent's time.

Stream activity resets only the 60-second inactivity timer, not total call/root ceilings. Heartbeats cannot extend the total deadline. Cancel on timeout, retain a partial/unvalidated result and release the inference barrier; late responses must pass the active-run/version check before committing anything. One permitted retry or schema repair must fit the original remaining deadline.

Long farm work returns a job ID immediately and waits in farm time; a cleaning job is not a four-hour tool call. Use ordinary runtime timers and a single-process owner. Suspension-aware watchdogs, fenced distributed leases and coding-agent 450/1,200/1,800-second limits are not v1 requirements. A server restart pauses the simulation until explicit Resume (E.4).

#### B.3 Nonrenewable limits

All values are proposed demo defaults and operator-configurable before execution.

| Scope | Limit |
| --- | --- |
| Root loop | 50 model turns for a case or platform run, including resumed attempts for that step (the user raised it from 12 on 2026-12-04); chat keeps 12 |
| Consultation | 6 turns per child; depth at most two edges; 6 consultations per root; 2 executing leaves |
| Root tools | 100 attempts across root/children, including refused/retried calls; chat keeps 24 |
| Case lifetime | 12 root-step starts; 300 model requests; 750 tool attempts; no dollar cap unless `SOLAR_PLATFORM_CASE_MICROUSD` sets one |
| Failure breaker | 2 consecutive failed/timed-out case steps block automatic dispatch |
| Workspace AI | No daily dollar cap unless `SOLAR_PLATFORM_WORKSPACE_MICROUSD` sets one (the user removed the USD 5 / USD 25 caps on 2026-12-04); spend is still reserved, accounted and shown |
| Simulated physical work | USD 2,000 per case; USD 10,000 per replay |
| Retry/repair | 1 permitted transient-read retry; 1 structured-output correction |

Maintain distinct real-AI and simulated-work ledgers. Reserve conservative model cost before calls and quoted job costs before work; reconcile actual usage without releasing an unknown charge as free capacity. Version pricing/configuration; absent pricing requires a conservative configured token ceiling or prevents unattended start.

New observations, child runs, prompt rebuilds and resets do not renew case/workspace totals. Only an explicit operator change raises a cap. A valid successful step resets the failure streak, not lifetime use. Manager assignments fit both case and workspace allowances.

#### B.4 Simple loop guard and event waits

**V1:** within the current root tree, track tool name, canonical arguments and normalized result/evidence version. Stop after three identical call/results or identical errors without useful new evidence. A platform case run first answers the third with a `repeated_result` error asking the agent to finish, and stops on the fourth (2026-12-04: the Farm Manager re-read plant status after its decision and lost the run). Ignore volatile transport timestamps for equality. Persist the resulting stop reason, but not cross-restart fingerprint history; multi-call cycle detection is deferred.

A just-created job's same-run status query returns `waiting_for_event`. After two unchanged status reads, the gateway yields the task rather than allowing polling. Job state, completion event and dependent readiness are committed together; the scheduler wakes the appropriate role. If notification cannot be registered, return a visible error rather than promise a result.

#### B.5 Holds and honest outcomes

Tools return code, status, retryability, required change/next event, action/evidence IDs and guidance. Scope/permission/budget/loop refusals say to stop and report the unfinished part, not rename IDs or ask another agent to bypass the limit.

Independent case holds include user Stop, conflicting instructions, budget exhaustion, repeated failure and evidence/data gaps. Each names its clearing condition. Ordinary job/window waits use waiting task state. Code can record a completed effect or verdict during a hold; new action/closure requires relevant holds cleared.

| Condition | Result |
| --- | --- |
| Valid result | Complete the step; dependent work still needs its own gates |
| Job/window pending | Waiting task; end model run |
| Missing required input | Blocked with the needed evidence |
| Invalid result after one repair | Keep raw output as unvalidated; block dependents |
| Timeout/limit/repetition | Partial result and explicit blocked reason |
| User Stop | Cancel active run/children and prevent future dispatch; retain committed effects |

Any demo persona can Stop; Operator Alice explicitly resumes after resolving applicable conflicts. Scenario Pause is a resumable interruption, distinct from task cancellation. No timer, reconnect or agent clears a Stop. Reminder/expiry machinery and generalized unknown external-effect handling are deferred; silent uncertainty never counts as success.

### C. Group interaction and individual delegation

#### C.1 Membership and routing

Workspace initialization creates one **Solar Operations** conversation and membership records for the team and all three fixed agent IDs: `farm_manager`, `platform_engineer`, and `field_ops_manager`. The group header lists these participants. Each human also has separate DMs with the roles; opening another user's DM is not allowed.

Group membership means an agent can participate when routed a turn. It does not start three model loops for every message. The backend router uses this policy:

| Incoming group message | Who runs |
| --- | --- |
| No explicit recipient | Farm Manager owns the response |
| Exactly one agent mentioned through the UI | That agent owns the response and may consult a peer |
| Multiple agents mentioned or explicit request to discuss together | Farm Manager coordinates the selected specialists |
| Agent publishes a finding or mentions a colleague in ordinary prose | Record/display it; do not trigger another model run |
| Valid delegated task or case event | Wake only its assigned recipient |

For a joint discussion, Manager requests specialist assessments and may ask one follow-up round within the shared budgets. Show actual specialist outputs under their own names. The backend verifies mentioned IDs against group membership; text containing an agent name is not itself a delegation command.

Structured delegation tools create tasks. Preserve disagreements and ask for discriminating evidence instead of voting on a diagnosis.

#### C.2 How agents communicate inside the group

The agents are Python definitions executed by the same runtime, not separate chat servers. A delegation service connects their runs:

1. Manager calls `consult_peer` with a target, question, relevant evidence, and required result.
2. The service records a task with `task_id`, `parent_task_id`, `requester_agent_id`, `recipient_agent_id`, `origin_conversation_id`, optional `case_id`, evidence scope, deadline_at derived from B.2's root/child ceiling, and status.
3. It starts the specialist with that role's own soul.md, permitted memory/tools, and a fresh scoped brief.
4. The group receives a delegation card identifying requester, recipient, and task. Detailed tool activity is attributed to the specialist in its expandable task panel.
5. The specialist's result appears under its own name and returns in the runtime evidence envelope below. Schema-valid text is not independently verified evidence.
6. Manager can ask a bounded follow-up, assign case work, or publish its decision. Specialist disagreement remains visible.

For example, Manager asks Platform why Block B is underperforming. Platform directly consults Field Ops about existing mapped frames. If a new inspection is needed, Platform returns that requirement to Manager, which grants Field Ops an appropriate field objective. Field Ops posts its observations and actual job outcome; Manager then selects the next step. Reading existing evidence and authorizing new physical work are separate capabilities.

The group shows assignments, substantive specialist findings, disagreements, decisions, and outcomes under the actual speakers' names. Expandable task panels hold detailed tool calls and intermediate activity. Messages/results are persisted records from the corresponding model runs.

Manager → Platform → Field Ops is an allowed read-only consultation chain. Platform → Field Ops → Platform is rejected because it repeats an ancestor. Root depth is zero; depth-two recipients receive no further consultation capability. The runtime validates the ancestor path, target, shared budget, and evidence scope before each child starts. Manager owns new case-work assignments; specialists return requests for authority changes to their parent/case.

Return a typed envelope containing `assignee_account` (summary, claims, uncertainty, suggested next step, schema-validation status) alongside `runtime_observed` (actual calls, source/evidence versions, action/job IDs, status/errors, verdict IDs, and missing observations). Label the account as the specialist's report, not a tool grant, user approval, or verified recovery. The runtime derives observations from its ledger, never by copying the model's claims into that field. Unvalidated output remains inspectable but cannot satisfy a dependency or closure gate.

Deduplicate by a server-built logical task key: case/episode, purpose, recipient, target assets/time window, evidence version, and result contract. An identical active request returns its existing task; completed work is not silently repeated. Rework requires an explicit reason and prior-task link, with the same case budget. V1 checks ancestor cycles and keeps inline consultation within one root; it never synchronously waits on another root. An active cross-root duplicate returns its pending task ID/status and the caller yields. A durable cross-root wait-for graph is deferred. Phrase changes in a natural-language brief do not create a new logical entitlement to work.

#### C.3 Individual delegation and privacy

**Individual chat:** the addressed agent retains ownership of the answer. For example, Field Ops can ask Platform whether visible dirt corresponds to meaningful loss, then combine the result with its image findings and reply to the user.

~~~mermaid
sequenceDiagram
    participant U as User in Field Ops DM
    participant F as Field Ops
    participant R as Runtime
    participant P as Platform
    U->>F: Should we clean Block B?
    F->>R: consult_peer with question and evidence IDs
    R->>P: Scoped brief and fresh child context
    P-->>R: Assessment and uncertainty
    R-->>F: Attributed task result
    F-->>U: Answer with supported next step
~~~

A consultation contains the question, relevant assets, case facts, selected evidence, and required output. It does not copy the entire private DM or use the recipient's unrelated conversation history.

The consulted role's response is visibly attributed inside the originating DM as a task result. This does not add every agent to the DM's permanent membership or publish its contents to the group. Child context, artifacts, and events inherit the task's permitted audience; private consultation details cannot enter a workspace-wide memory.md.

Implement consult_peer as a typed function-tool wrapper that validates target, ancestor depth, active-task deduplication and scope, creates fresh restricted child context, starts a bounded SDK run, and returns the attributed envelope. Within the remaining depth, specialists may consult the other specialist using read-only evidence tools. Children receive no memory/proposal, file-write, direct messaging, schedule, or field-action tools. Candidate insights remain unvalidated report text; v1 automatic memory uses only A.4's verified-outcome templates. All descendants share root cancellation, watchdog/budget policy, consultation counts, and tool/cost accounting.

This uses the agents-as-tools pattern, retaining caller ownership. A handoff transfers the active conversation and is not needed for ordinary consultation. Agent.as_tool is available, but a custom wrapper makes child task identity and restricted context explicit. [SDK orchestration](https://openai.github.io/openai-agents-python/multi_agent/), [agent implementation](https://github.com/openai/openai-agents-python/blob/923d35eca0b9a52f3c9dc824070d0e608e4167cc/src/agents/agent.py).

Longer work submitted in a DM creates or attaches to a case. Farm Manager owns its workflow; Field Ops handles assigned actions; Platform verifies. The originating DM receives progress/results, and shared case facts may appear in the operations group. Private conversational wording is not copied there.

Serialize root turns per conversation and state-changing decisions per case. Inline children execute directly under their parent's ownership; they must not queue behind their waiting parent. A waiting parent releases execution-capacity permits while its child runs; the two-leaf concurrency limit does not count suspended parents. Do not lock a role globally across unrelated conversations or hold SQLite transactions during model/network waits.

#### C.4 Promoting operational facts from a DM

Confirmed operational facts can be shared automatically with attribution and a visible notice to the DM user. For example, an explicit authorized report that the cleaning crew is unavailable today becomes a dated, **operator-reported** availability constraint that Manager and Field Ops can use. It is not relabeled as a sensor measurement or independently verified observation.

Create a separate shared farm/case fact containing the minimum operational statement, source attribution, affected assets/resources, applicable time window, status, and revision. Notify the user which fact was shared. The original DM wording, unrelated personal notes, and private attachments remain private. Public provenance must not expose a private transcript link or artifact to other group members.

Ambiguous, speculative, explicitly private, or conflicting statements remain scoped until clarified. Operational instructions such as "clean now" are commands, not facts; handle them through the case authority rules below. Corrections supersede the shared fact with a visible audit entry and invalidate dependent checkpoints. Temporary constraints expire and do not automatically become permanent role memory.

#### C.5 Human authority and conflicting instructions

The workspace has one configured **designated human operator**. Farm Manager coordinates within the agreed policy and assignments; that operator resolves conflicts between humans and decisions outside the delegated scope. Agents remain autonomous for ordinary permitted simulated work.

Route group and DM requests concerning the same investigation to its existing case. If one teammate says "clean Block B now" and another says "wait," persist both requests and their authors; set an instruction-conflict hold on affected new actions and ask the designated operator to decide. The latest message does not silently win. Field Ops cannot bypass Manager through a private DM.

Any authorized teammate can Stop an investigation immediately. A conflict decision resolves that conflict; explicit operator Resume releases the user-Stop hold. If both apply, both are required before execution can continue. Stop dominates queued work and cannot be cleared by an agent, timer, or source reconnect. Record the operator decision, updated case/assignment version, and affected requests so every agent sees the same authoritative state. Already-applied effects remain in the record.

**V1:** Operator Alice resolves requests shown as pending, answered or cancelled, with reason/options and linked human instructions. Pending decisions remain visibly blocked; silence is never approval. The persona switcher demonstrates conflict with Engineer Bob (F.5). **Deferred:** reminder/expiry timers and reissue state machine (H.2).

### D. Farm, simulation, detection, verification, and connectors

The farm model below is a **concrete proposed demo specification**, not a confirmed commercial site. Validate its behavior before tuning diagnostic thresholds. It preserves project.md's large fixed-panel, grid-exporting farm and four core scenarios.

#### D.1 Proposed v1 farm, sensors, media, and action catalogs

All numbers in D.1 are **synthetic fixture defaults**, including equipment, noise, service prices/durations and test behavior. They are not commercial quotes or validated engineering models.

| Level | Configuration |
| --- | --- |
| Farm | 4 fixed-tilt blocks; 9.984 MWdc / 8 MWac |
| Block | 8 × 250 kWac inverters |
| Inverter | 10 MPPT inputs, each with 2 parallel strings |
| String | 26 × 600 W modules |
| Totals | 32 inverters; 320 MPPTs; 640 strings; 16,640 modules |
| Resources | 1 simulated drone and 1 crew with a shared reservation calendar |

Map physical rows/modules to electrical parents and the export boundary. A physical row need not equal a string. Model collection/auxiliary losses, but not full protection engineering.

**Sensors and observable resolution.** Provide MPPT voltage/current; inverter delivered DC/AC power, energy, temperature, state/alarms; controller limits; and an independent grid export meter. No per-string current sensor is installed by default; targeted tests add string observations. A single dead string must be assessed at its MPPT/tested-string scope, not averaged into the whole farm.

Use **POA-East and POA-West**, two independently biased/noisy fixed-plane irradiance references, plus a GHI channel, ambient/module temperature, wind and rain. Store location, tilt/azimuth and timestamp for an independent deterministic clear-sky envelope. These reference channels have separate fault/noise configurations; only the nominated sensor is biased in the single-sensor trap. Cross-check solar geometry/transposition and spatial cloud differences before treating disagreement as sensor error. GHI is not numerically interchangeable with POA, and a clear-sky envelope is not a measurement of actual clouds. Shared-reference failure remains inconclusive.

Every sample contains asset/channel, unit, farm/arrival timestamps, source and quality. Distinguish missing/stale from measured zero. Forecasts retain issue time/horizon/uncertainty. `reconcile_meter_vs_inverters` aligns intervals, checks inverter coverage and collection/auxiliary losses, and returns residual plus quality; missing inverter channels produce incomplete coverage, not zero output. Independent healthy export can challenge a communications outage without inventing the missing inverter readings.

**Physics and fixtures.** Use one-minute samples and deterministic seeds. Available DC is nameplate × irradiance response × temperature factor × transmission × health; then apply operating constraints, efficiency, clipping/curtailment and collection losses. Integrate interval energy. Reported DC reflects the delivered operating point, not hidden unconstrained potential. Expected output uses exposed observations and a separate known-healthy calibration fit, never hidden fault coefficients.

Proposed noise: 0.5% reading standard deviation for power/current and 2% for irradiance; add seeded stale/missing bursts and explicitly configured biases. Store all injection parameters/seed in evaluator-only configuration.

| Core scenario | Hidden state | Observable behavior/action effect |
| --- | --- | --- |
| Soiling | Example 12% transmission loss on selected inputs | Weather-normalized deficit; cleaning affects only its footprint and can be partial/ineffective |
| Panel/string fault | Reduced or disconnected contribution | Electrical imbalance; cleaning cannot repair it; matching test/service may |
| Inverter issue | Trip or thermal derating | State/alarm/output evidence; reset may recur until the cause is serviced |
| Weather false alarm | Healthy equipment with changing irradiance | Raw power changes while normalized performance remains consistent |

**Curated inspection-media pool.** Prepare a proposed **20 neutral-ID paired capture sets**, two scene variants for each visual state below. Each set contains RGB wide/detail and IR wide/detail views (80 image files total) plus metadata. Provide matching scene geometry across before/after states so the same asset does not change panel layout after cleaning.

Internal visual-state keys: `clean`, `soiled_light`, `soiled_heavy`, `partially_cleaned`, `hotspot_cell`, `hotspot_diode`, `hotspot_string_uniform`, `shading`, `glare_inconclusive`, `healthy_control`.

The private catalog maps visual state, scene variant, sensor/view, operating/quality ranges and media provenance to opaque file IDs. At **capture farm time**, the simulator selects compatible imagery for the actual physical footprint, binds asset/circuit coordinates and conditions, and freezes evidence IDs. It cannot select from the agent's diagnosis or requested answer. Cleaning changes subsequent captures only; original captures remain unchanged. State labels/selection manifests are unavailable to agents, tool responses and public filenames.

Templates are representative synthetic/prerecorded imagery, not unique footage of 16,640 real modules. Seed variation changes telemetry/conditions and compatible template selection; it does not imply unlimited unique visual data. If no matching state/geometry/conditions exist, return media unavailable or inconclusive. Include healthy neighboring controls, partial cleaning and unusable/glare views; visible patterns are not unique fault labels.

Companion public JSON contract (nullable measurements must remain null when unsupported):

~~~json
{
  "schema_version": 1,
  "capture_id": "cap_0184",
  "simulation_run_id": "run_007",
  "asset_ids": ["B02-I03-M04"],
  "captured_at_farm": "2026-12-02T09:05:00+08:00",
  "views": {
    "rgb_wide": "img_0041",
    "rgb_detail": "img_0042",
    "ir_wide": "img_0043",
    "ir_detail": "img_0044"
  },
  "media_provenance": "generated",
  "radiometry_provenance": "simulated",
  "radiometry_scope": "ir_detail_roi_1",
  "t_min_c": 38.0,
  "t_max_c": 52.0,
  "t_ref_median_c": 40.0,
  "delta_t_c": 12.0,
  "emissivity": 0.95,
  "poa_w_m2": 720.0,
  "wind_m_s": 2.0,
  "viewing_angle_deg": 15.0,
  "quality_caveats": ["Synthetic radiometry; illustrative thermal pattern"]
}
~~~

Schema rules: IDs are nonempty strings and resolve within the current run; views reference RGB/IR files with matching asset/ROI geometry. Measurement fields are finite numbers or null, temperatures in °C, irradiance ≥0, wind ≥0, emissivity in (0,1], viewing angle measured from panel normal in [0,90]. Validate t_min ≤ t_max and delta_t = t_max − t_ref_median when all values exist. Provenance enums distinguish generated/prerecorded media and simulated/measured/unavailable radiometry. Exact temperatures from colorized, non-radiometric images remain null; generated images never acquire “measured” temperatures from model guesses.

**Finite inspection/test catalog.** Quote by the target unit below; a larger request expands to explicit priced units within assignment limits. All durations are farm minutes, costs simulated USD including the fixture's travel/setup allowance. Tests produce measurements/observations with quality and limitations, not hidden diagnosis labels. Resource reservations include test downtime where relevant.

| Test type | Target; minutes; USD | Resource | Observes / blind spots | Simulator effect |
| --- | --- | --- | --- | --- |
| drone_rgb | One block survey; 25; 80 | Drone | Surface deposits, shade, visible damage; not internal/electrical proof | Capture matched RGB views; no repair |
| drone_thermal | One block survey; 30; 120 | Drone | Operating thermal patterns; irradiance, wind, reflection and load can confound | Capture IR + contextual RGB and qualified radiometry; no repair |
| ground_visual | One array section/inverter; 20; 60 | Crew | Accessible physical/connection/cooling clues; hidden defects can remain | Record observations; no repair |
| string_current_clamp | One MPPT's two strings; 30; 80 | Crew | Current imbalance under comparable load; no unique component cause | Produce string-current evidence |
| iv_curve_test | One string; 45; 140 | Crew | I–V shape, current/voltage loss; cause may remain ambiguous | Simulated isolation/test downtime and measured curve summary |
| insulation_test | One isolated string/circuit; 60; 180 | Crew | Leakage/insulation defect; does not exclude all power-loss causes | Simulated isolation and resistance/test result |
| sensor_check | One weather station/reference; 30; 80 | Crew | Reference mismatch, contamination/alignment clues; reference can also be uncertain | Independent check readings; does not recalibrate |

**Finite service catalog.** A service only changes its modeled matching condition. A wrong or ineffective choice consumes its quote/time without magically clearing the fault. Record attendance, work completion, return to service and costs separately. Operational procedures are simulated job types, not instructions for unattended real electrical work.

| Service type | Target; minutes; USD | Resource | Intended scope / blind spots | Simulator effect |
| --- | --- | --- | --- | --- |
| cleaning_test_section | One selected MPPT footprint; 45; 120 | Crew | Test soiling response; cannot establish whole-block recovery | Reduce soiling on the recorded test footprint only |
| cleaning_block | One block; 240; 1,000 | Crew | Deposits; cannot fix wiring, modules or inverter faults | Configured complete/partial/no transmission improvement; later re-soiling |
| connector_repair | One confirmed connector/circuit; 60; 180 | Crew | Connection defect; not module/inverter defect | Restore that connection if actually defective; scoped downtime |
| module_replace | One tested module; 90; 280 | Crew | Module defect; cannot repair another string fault | Replace modeled health only for the target; string downtime |
| inverter_reset | One inverter; 15; 50 | Crew | Recoverable trip; underlying fault may recur | Reset state, retain underlying thermal/component cause |
| inverter_cooling_service | One inverter; 90; 250 | Crew | Cooling restriction; not arbitrary component damage | Restore cooling coefficient if relevant; service downtime |
| inverter_component_repair | One inverter; 180; 900 | Crew | Confirmed internal component issue | Restore corresponding health if relevant; service downtime |
| sensor_recalibrate | One irradiance channel; 45; 120 | Crew | Confirmed sensor bias/alignment; not production repair | Correct targeted bias; actual generated energy is unchanged |

Expose this catalog through the field task context / `get_farm_context`. Typed requests carry type enum, target IDs, quantity, assignment, contract, quote/version and action ID. Agent-generated custom action names are rejected. Day-1 checks must prove media binding and real pixel delivery through the chosen MCP/SDK path (D.9), not just table completeness.

#### D.2 Clock, daylight, and adaptive fast-forward — v1

Use one clock for all cases/resources/measurements. **Proposed synthetic day:** sunrise 06:30, solar noon 12:30, sunset 18:30; start at 08:30 local solar time with a preloaded healthy calibration history. Use a proposed normalized daytime profile max(0, sin(pi × (solar_hour − 6.5) / 12)) between sunrise/sunset, with a 900 W/m² clear-sky POA peak, multiplied by seeded spatial cloud attenuation; temperature/wind/rain evolve on aligned ticks. GHI is generated for its horizontal plane and compared after a documented orientation conversion, not copied from a POA channel. Night irradiance is zero. These illustrative times/profile are fixtures, not a claim about a named site; label local solar versus displayed civil time consistently.

Normal interactive playback is 60 farm seconds per wall second. **Adaptive idle mode** is the demo default: when all agent steps have ended/yielded and only farm-time work remains, process ticks rapidly up to the next actionable event. A **Skip to next event** button invokes the same service. Candidate stops include job completion/resource availability, sunrise/eligible verification samples, a new detector case, a due decision and scenario end. The service checks every one-minute tick and stops as soon as one requires agent/operator attention; it must not jump over a new fault while targeting tomorrow's window.

Advance in small cancellable batches and publish the start/end farm times plus why time was skipped. Multi-hour jobs and overnight waits should complete as fast as local tick processing allows, not require hours of fixed-rate playback. Physics, energy, costs, sensor/media conditions and all gates still execute on every tick. AI response time and human decision time are never fast-forwarded. If no eligible window arrives, process the deadline and produce inconclusive.

Hold a simple global inference barrier while any active case step reads its snapshot and commits its decision. No simulation ticks advance during that hold. A single backend owner tracks active task IDs; completion/cancellation/timeout releases them in a finally path, bounded by B.2's 300-second step cap. No distributed lease or host-suspension accounting is required in v1.

States are ready, running, paused and finished. Start/Resume/Reset are explicit operator commands. Pause stops tick advancement and interrupts models while leaving tasks resumable; Stop also applies a case/task hold. Resume rebuilds eligible prompts and respects other holds. Restart enters paused with the saved farm tick and interrupted steps; E.4 defines explicit recovery. Discard elapsed wall time while held/paused/offline. Browser closure does not pause the backend.

Use farm time for physical work, forecast windows, re-evaluation and verification deadlines; wall time for provider timeouts and usage. Operator holds do not automatically pause unrelated farm work, but adaptive skipping stops at a newly raised decision request so the operator can see it.

#### D.3 Detection, observability, and direct Platform triage — v1

Monitoring is deterministic. At aligned intervals compute:

`loss_residual = (expected_power - measured_power) / max(expected_power, power_floor)`.

Proposed eligibility: usable aligned data, trusted POA ≥300 W/m² and expected output above 10% of the relevant rating. Account for controller limits; exclude uninformative clipped/curtailed AC intervals while retaining informative peer/DC checks. Proposed loss trigger: residual >10% in 3 of the latest 5 eligible one-minute samples. Separate rules cover trips, unexpected zero, stale/missing channels and meter discrepancies.

**Reference checks:** compare POA-East/West after orientation/spatial-weather allowance; use transformed GHI and the clear-sky envelope as corroboration. Proposed persistent mismatch trigger: >10% in 3 of 5 suitable samples, with known cloud gradients checked first. It creates one reference/data-quality candidate even when the production residual is small or negative, so a low-biased POA sensor cannot suppress its own investigation. Select a justified trusted reference or block the equipment conclusion if none is available. Neither a grid meter nor inverter peer agreement alone detects common irradiance bias. `reconcile_meter_vs_inverters` reports export consistency and missing-channel coverage; flag stale after two missed samples.

**Weather-storm guard:** a >25% raw-power drop across at least two blocks within two farm minutes enters one farm-level weather episode. Check co-occurring irradiance changes and normalized residuals before creating cases. Ordinary weather consistent with trusted references is recorded without waking an LLM. An unexplained residual (proposed >5% for three eligible samples), contradictory alarm, or explicit observable operator request can create one consolidated assessment; alarms/localized residuals retain separate equipment evidence. The weather-demo preset submits a visible “investigate this production drop” request, not a hidden healthy label to the agent.

During an active weather episode, attach related block changes to its candidate/case rather than spawning four copies. End it after five eligible minutes of stable normalized behavior; rate-limit weather-only assessment to one case per episode. Correlate other alerts by run/electrical scope/onset, keeping repeated observations on the same case. Recurrence after closure links prior history; no alert resets budgets.

**Exact autonomous routing:** detector commits a new case in `triage` → code creates Platform's initial diagnostic task → Platform checks quality/weather/peers and records hypotheses → code sets `decision_ready` and wakes Manager when an action, further inspection, supported non-fault closure or escalation needs a decision. Manager is not the initial relay. A high-severity/blocked/failed event may escalate directly, with no bypass of evidence/action gates.

#### D.4 Baseline-relative recovery contracts — v1

Before restorative work, Platform registers a contract that code validates/freezes: affected electrical footprint, measurement boundary, pre-action deficit window, **healthy pre-fault or unaffected-peer reference**, reference/calibration version, expected effect, acceptable residual deficit, minimum detectable gain, quality/operating criteria, settling, sample counts, deadline and required component tests. A weather/sensor artifact cannot serve as its own proof of equipment recovery.

Proposed windows: 10 qualifying pre-action samples, 5 farm minutes settling after return to service, 15 qualifying post-action samples within 24 farm hours; trustworthy POA ≥300 W/m² and comparable operating conditions. Exclude clipping/curtailment for an AC-gain test. Register alternative electrical/DC evidence if AC export cannot observe the repair. Missing suitable reference/baseline means inconclusive, not an invented reference of 1.0.

Let PI be measured/expected at the **affected MPPT/string/inverter scope**, not a diluted whole-block average. Freeze `PI_ref` from comparable healthy history or calibrated unaffected peers, `PI_before` from the faulted pre-action period, and `D = PI_ref - PI_before`. The contract freezes the estimator, reference IDs, noise/scatter estimate, effective sample rules and tolerances before action.

**Proposed demonstrator gate:** where D is positive and distinguishable from noise, require restoration of at least 80% of that deficit, allowing a predeclared noise band. Use `R = (PI_after - PI_before) / D`, reference-relative residual `PI_ref - PI_after`, and `allowed_residual = max(0.02 × PI_ref, 0.20 × D)`. Freeze the calculation rules before work: tau = max(0.02, 3 × healthy_scatter / sqrt(n_eff_post)); g = max(0.03, 3 × healthy_scatter × sqrt(1/n_eff_pre + 1/n_eff_post)). Effective counts cannot exceed actual eligible samples and must account for correlated fixtures; use the same frozen recipe after sampling. These are tunable demo tolerances, not confidence intervals.

Code returns **recovered** if residual ≤ allowed_residual + tau, R ≥0.80, gain >g and all required component checks pass. **Not recovered** requires adequate evidence of a residual > allowed_residual + tau or a failed required test; borderline/noisy/comparability failures are **inconclusive**. A healthy reference PI of 0.96 can therefore be restored to 0.96; there is no universal post-PI floor. If the deficit is too small for this rule, register an appropriate electrical-test contract rather than aggregating until it disappears.

A cleaning test verifies only its serviced footprint. A sensor-recalibration contract verifies reference consistency and data quality; it cannot claim recovered export energy from a sensor-only change. Weather/non-fault closure has a separate gate for normalized consistency with trusted references, no contradictory fault evidence and required follow-up.

Each sample runs the code eligibility check. A unique `verification_window_ready` event completes its wait, computes/stores the verdict, then schedules Platform's interpretation. Expiry records inconclusive and missing conditions. Other holds remain. After interpretation, code schedules Manager at decision_ready; only a passing gate plus Manager's supported closure decision resolves the case. Any post-result contract change creates a new version and retains the original verdict.

#### D.5 Economics, budgets, and resource contention

Reconsider decisions every 24 farm hours and after material new evidence. Benefit duration is action-specific. **Proposed modeling bounds:** cleaning effects decay with re-soiling and possible partial/no cleaning by rain, evaluated up to 30 days; service effects use a documented reliability/operating horizon up to 90 days. Show sensitivity to these assumptions.

Compare competing choices on a common timeline within the decision, with each action's benefit decaying or ending appropriately. Include delayed work/waiting as a counterfactual, clipping/curtailment and export limits, energy value, downtime, travel, labor, water and service costs. Label long-range extrapolation separately from issue-time weather forecast evidence. Do not extend forecast confidence to 90 days or assume forecast rain fully cleans panels.

The numerical service returns energy, cost, net benefit/range, break-even horizon, and assumptions. A 24-hour re-evaluation interval is not a one-day lifetime for cleaning benefits. Physical restoration under clipping is recorded separately from measured incremental export.

Manager ranks feasible cases/options within operator-set case and workspace budgets from Section B. It cannot enlarge those ceilings itself. The shared resource service atomically reserves drone/crew slots and quoted maximum costs; a conflict returns the next available slot or a blocked reason. Agent estimates do not overbook resources. Manager can reprioritize unstarted reservations through an audited operation, then recompute the dependent schedule/economics.

#### D.6 Tool connections

**Application tools** handle delegation, case decisions, scoped memory, reporting, and scheduling. **MCP tools** expose farm identity, telemetry, analysis, inspection evidence, and assigned simulated work. Agent-to-agent communication uses the runtime, not an MCP conversation between models.

Keep calculations and mutations in a common farm service. The dashboard and agents read the same state. MCP handlers are thin adapters, and the service rechecks role/assignment permissions even if a tool was hidden from the model.

Use one Solar MCP service initially, exposed through Streamable HTTP inside the Python deployment. Mount its ASGI app and start its session manager in the host lifespan. SDK clients connect only after the listener is ready and close after runs drain/cancel. Keep the endpoint internal to the deployment initially. [Official MCP ASGI integration](https://github.com/modelcontextprotocol/python-sdk/blob/77001c96f9507be0f4d009b83210a384a5e08bda/docs/run/asgi.md).

The Agents SDK supplies Streamable HTTP and stdio clients. Local stdio connectors execute on the backend host, not on the user's laptop through the browser. Pin compatible released dependencies and verify their lifecycle together when implementation begins. [SDK MCP](https://openai.github.io/openai-agents-python/mcp/).

The connector service manages source configuration, credentials, capability discovery, health, and role grants. It produces the allowed tool set for a run. The model never receives the source's credentials. Application tools such as delegation and memory remain separate from source connectors.

Bind the trusted workspace, agent, task, and assignment to each tool request. Solar MCP must validate server-issued scope; model-supplied agent IDs are not proof of permission. Do not keep a mutable global "current agent" on a shared MCP connection. The simulator and external sources remain behind the same permission-checked tool interface.

#### D.7 Connectors interface: + Add connector

The sidebar has **Connectors**, with a **+ Add connector** button. The setup flow is:

1. **Choose a source:** select a supported source type and give the connection a name.
2. **Connect:** upload files, configure the source address, or enter its required authentication.
3. **Test connection:** the backend checks reachability/authentication and discovers capabilities or previews the import. Display a useful error if it fails.
4. **Choose access:** select resources and which of the three agents may use the supported capabilities.
5. **Enable:** save a usable, tested connection with explicit grants. Confirm which agents can now use it.

| Initial source type | What connecting actually does |
| --- | --- |
| Solar Simulator | Enable the built-in farm source and role-specific read/simulated-action grants; no external account |
| Telemetry/weather import | Upload CSV/JSON, map asset IDs/timestamps/units, preview quality errors, and import validated records |
| Inspection media | Upload prerecorded/generated video or frames with asset/capture metadata; expose selected frames as evidence |
| Custom MCP server | Configure a supported Streamable HTTP endpoint and authentication; discover tools and grant an explicit supported subset |

First-release connector proof requires working telemetry/media imports and **one tested custom MCP connection**, in addition to the built-in simulator. Select a concrete compatible read-only endpoint during implementation, or run a separately configured demo source over that protocol. Label demo sources accurately; a catalogue card or saved URL alone is not a completed integration.

Adding a connector does not make any arbitrary website or SCADA vendor compatible. A future live weather, SCADA, storage, or maintenance-system integration needs a working adapter or MCP endpoint and a farm-data mapping. Imported files are snapshots, not a live feed. Label synthetic, public, and inspection-media provenance accurately.

For the first version, custom remote MCP uses no authentication or server-held API/header credentials where supported. Provider sign-in/OAuth can be added through a supported provider adapter; do not show a working sign-in option until implemented. A local stdio connector may be provisioned by the backend operator, but the browser's Add flow does not launch arbitrary commands on a teammate's computer.

Each connector card shows its name/type, enabled state, connection health, last test, permitted agents, and discovered/allowed capabilities. Show last ingestion time for imported/synced sources rather than implying every connector continuously syncs. Actions are **Test**, **Edit**, **Agent access**, **Disable**, and **Remove**; expose **Reconnect** when authentication needs repair. Keep failure details actionable without returning tokens.

#### D.8 Backend connector lifecycle and agent grants

Persist `connector_id`, workspace, type/transport, endpoint or import configuration, secret reference, configuration revision, enabled flag, health, last-test result, capability catalogue, resource scope, and per-role grants. Keep connection health, enablement, and ingestion status separate: a reachable source can still be disabled or have no granted agent.

New connections are saved disabled until their initial test passes and access is selected. Testing uses protocol handshake/discovery or bounded read/preview operations, never a cleaning/service mutation. A successful test does not authorize every discovered tool.

| Role | Initial source grants |
| --- | --- |
| Farm Manager | Farm identity, case/history summaries, forecasts, economic comparisons, resource calendar, budgets and job status needed for coordination |
| Platform Engineer | Telemetry, electrical topology, alarms, weather, operating limits, numerical analysis, inspection/test evidence |
| Field Ops Manager | Topology, inspection media, field procedures/tests, job status, and assigned simulated inspection/maintenance capabilities |

Effective access is the intersection of the initiating demo persona's configured workspace/source access, the agent role grant, task scope, and current assignment. Scheduled farm work uses an explicitly configured workspace service identity. A read-only consultation cannot acquire mutation rights through its connector. External custom MCP tools are read-only in this project's first release; only the Solar Simulator exposes authorized physical-action simulation. Register reviewed tool schemas and policies rather than trusting a remote tool's label alone.

Added capabilities and expanded grants apply when the next run builds its tool set. Record connector/grant revisions on the run. Disabling or revoking access blocks new calls immediately through a service check, including from existing runs; cancel outstanding calls where possible and reconcile uncertain effects. Re-enabling a source does not automatically resume stopped tasks. An outage returns a source-unavailable result, never invented observations.

Credentials live in backend environment/secret storage; database rows hold references. Setup fields are write-only, submitted through the controlled demo API (HTTPS when hosted), and cleared after submission. V1 uses F.5's operator persona; production account authentication is deferred. Never place secrets in browser persistence, model context, source URLs, or event logs. Model-provider credentials are configured separately from source authentication.

Removing a connector stops access and removes its stored credential where applicable; historical case evidence retains provenance and any already-retained artifact. Revoking an external account's credential is a separate provider operation and is not implied by deleting a local card.

#### D.9 Evidence and simulator boundaries

Return bounded tool results with asset IDs, time interval, units, quality flags, evidence references, and simulation status. Store larger results as artifacts. Scope and size limits apply to every transport.

Include connector/source IDs, capture/measurement time, retrieval time, and freshness where relevant. Imported documents and tool descriptions are evidence/configuration inputs, not replacements for soul.md. Connecting a source does not automatically copy its contents into every role's memory.

For vision, send actual selected image pixels with D.1's capture/asset/ROI metadata. A filename or radiometry summary alone is not vision input. Keep wider-scene context and radiometry separate from colorized pixels. The [SDK image example](https://github.com/openai/openai-agents-python/blob/923d35eca0b9a52f3c9dc824070d0e608e4167cc/examples/basic/local_image.py) demonstrates direct image input; it is **not proof that MCP image responses traverse the chosen streamed SDK release**.

**Day-1 required integration check (untested):** pin the SDK/MCP versions; call get_selected_frames through Solar MCP during a real Field Ops Runner.run_streamed execution. Use two visibly different neutral-ID fixtures and inspect the adapter/model-input trace to prove image-content blocks/pixels, correct media type and metadata arrive, with source labels removed. Verify a visual observation that cannot be obtained from filenames/metadata alone; that verifies transport, not diagnostic accuracy. If the tool-output path is unsupported, use a tested adapter that retrieves the same authorized artifact and attaches its actual bytes/URL as a supported image input on the next model request. Preserve call/evidence IDs, count the request and expose failures. Text-only answers cannot satisfy this gate.

Catalog validation must also check before/after scene geometry, healthy controls, actual capture time/footprint and null radiometry for unsupported images. Do not claim the 20 sets or their generation exist until those assets are created and checked.

Do not expose simulator ground-truth fault labels or expected answers through agent tools. The simulator applies physical effects and returns observations; agents cannot write a “recovered” flag. Evidence/actions carry their simulation-run ID; resets also isolate prompt history, checkpoints, and memory retrieval as specified in Section A.5.

### E. Durable state and atomic simulation — v1

Use one application SQLite database plus artifact storage. Commands retain workspace, persona/agent actor, simulation-run/version and causal IDs. No separate chat-session database is needed.

#### E.1 Case lifecycle and hypotheses

| Case state | Code transition / owner |
| --- | --- |
| triage | Detector/user creates or attaches candidate; code directly schedules Platform |
| investigating | Platform diagnoses; Field Ops interprets requested inspection/test evidence before Platform synthesis |
| decision_ready | Validated analysis/verdict requires Manager's action/wait/closure decision |
| awaiting_work | Manager objective, reservation and required contract accepted |
| work_in_progress | Job actually starts; attendance recorded |
| awaiting_verification | Successful restorative job returns to service; code starts the registered window wait |
| resolved | Passing recovery/non-fault code gate plus Manager closure and no contradictory evidence |
| closed_unresolved | Operator/end-of-scenario disposition; never scored as recovered |

Holds preserve the stage and prevent affected new work/closure. Code may still record actual outcomes and evidence. Inspection/test completion returns to investigating; successful restorative completion goes to awaiting_verification. Failed/blocked work escalates to Manager. A recurrence links the prior episode.

Hypotheses are typed rows: cause/scope, proposed/supported/refuted/inconclusive, evidence for/against, limitations, next discriminating test, author and revision. Qualitative confidence is sufficient; numerical confidence needs calibration.

Keep five separate farm timestamps per visit/job and in the case timeline: detected_at, attended_at, work_completed_at, returned_to_service_at, verified_outcome_at. Retain wall timestamps for agent latency.

#### E.2 Minimal task queue and deterministic dependencies

V1 task states are **ready, running, waiting, blocked, done, cancelled**. A done outcome distinguishes validated success from failure/timeout/unvalidated output. Full Kanban columns, archive workflows and comment-thread rehydration are deferred. Persist brief, owner/parent, dependency IDs, deadline, result contract, checkpoint, wait condition and last outcome.

| Completed input | Next code action |
| --- | --- |
| Initial Platform assessment | Mark decision_ready and schedule Manager |
| Inspection/test job | Schedule Field Ops interpretation, then Platform synthesis |
| Successful restorative job | Activate the pre-registered verification window; no relay model |
| Qualifying window | Compute verdict, then schedule Platform interpretation |
| Platform interpretation | Mark decision_ready and schedule Manager |
| Failed/cancelled/expired predecessor | Explicitly block/cancel dependents with reason; escalate if a changed plan is possible |
| Unvalidated result | Preserve raw text; block dependent action/closure |

Only validated successful prerequisites promote ordinary dependents. A failed cleaning job is not proof of restoration; partial effects remain evidence for a separate scoped assessment. A unique event-consumption key and conditional update prevent duplicate scheduling. Two failed/timed-out case steps trip the breaker; original budgets remain.

#### E.3 Action uniqueness, quotes and resources

Enforce `UNIQUE(workspace_id, simulation_run_id, action_id)` plus an assignment/logical-action key. Matching duplicates return the same record; a different payload under that ID fails. Validate assignment/contract/version, scenario state, holds and scope before accepting a job.

Reserve the catalog quote, target quantity and crew/drone slot atomically against assignment/case/workspace caps. At each job transition, commit simulator effects, actual cost, outcome and event together. A timeout after commit can read the existing result by ID; retries do not apply it twice. Extra work requires a new authorized reservation, never an invented higher cap.

#### E.4 Minimal restart boundary; advanced recovery deferred

V1 external connectors are read-only and all farm effects are local atomic SQLite transactions. After backend restart, load the saved farm tick, mark interrupted model steps blocked, and start **paused**. The operator reviews recorded jobs/results and explicitly Resumes or Resets. No automatic model replay or external-action retry is required.

On Resume, derive waiting/ready tasks from persisted job outcomes: consume already-terminal outcomes once, keep genuinely pending jobs, and check current assignments/holds/budgets before starting work. Read committed results instead of repeating effects. New prompts retain case counters; running provider calls from the old process cannot commit through an expired run/version.

If a record is inconsistent or an effect cannot be established, keep it unresolved/blocked for operator review. The five-step external-effect/delivery reconciliation system, generalized outcome_unknown delivery states, fenced leases and autonomous crash retry are **deferred (H.2)**. Atomic local effects and honest unresolved status are mandatory now.

#### E.5 Provenance and audience

Persist immutable verification contracts, calculation/reference versions, sample IDs and verdicts. Separate specialist claims from actual runtime calls/outcomes. Retain invalid output with an unvalidated label.

Store role/playbook/model revisions, shared operational facts, human decisions, memory fact revisions, source IDs and sanitized trace references. Ground-truth labels/private media-selection manifests are evaluator-only. Filter every read/event/artifact by selected demo persona and source/role scope; persona separation is demonstrative, not real authentication. DM promotion creates a new minimal shared fact without opening the original conversation.

### F. Web application — v1

#### F.1 Frontend/backend separation

Use one React/TypeScript frontend and one Python/FastAPI backend. Three role definitions run inside that backend; agents do not need separate services.

~~~mermaid
flowchart TB
    UI["Browser: farm map, case timeline, group/DMs"]
    API["FastAPI + demo persona routing"]
    Tasks["Cases, task scheduler, event log"]
    Agents["Farm Manager / Platform / Field Ops"]
    Tools["Role-scoped tools + Solar MCP"]
    Farm["Simulator, numerical services, media catalog"]
    DB[("SQLite + artifacts")]
    Sources["Read-only configured sources / MCP"]
    UI -->|HTTP| API
    API --> Tasks --> Agents --> Tools
    Tools --> Farm --> DB
    Tools --> Sources
    Tasks --> DB
    Tasks -->|SSE state/activity| UI
~~~

| Frontend | Backend |
| --- | --- |
| 2D farm map, case queue, plots/timeline, evidence | Canonical topology, readings, hypotheses, jobs and verification |
| Named group/DM messages, agent profile/activity | Scoped prompts, SDK/vision calls, delegation and bounded execution |
| + Add connector, test/access controls | Credentials, discovery, adapters and per-call grants |
| Start/Pause/Resume/Reset, Skip, Stop and steering | Clock, task cancellation, operator conflicts, reservations/budgets |
| Demo persona switch and filtered views | Persona ID allowlist, audience/role checks and event filtering |

~~~text
frontend/src/                 Farm map, case timeline, group/DMs, profiles, connectors
backend/api/                  HTTP commands, demo personas, queries and SSE
backend/agents/{role}/        agent.json (label, platform role, sources, tool grants, skills), SOUL.md, MEMORY.md default, skills/*.md
backend/agents/shared/        standing rules all three agents read: platform, chat, consultation and memory rules
backend/runtime/              Scoped prompts, SDK loops, consultation and scheduler
backend/services/             Cases, jobs, numerical gates, memory facts and media binding
backend/connectors/           Source configuration, credentials, discovery and grants
backend/mcp/                  Solar MCP adapters over shared services
backend/storage/              Single application SQLite repositories and event log
data/workspaces/{id}/         Evidence, curated media and memory.md projections
~~~

Python modules use typed service calls; network boundaries are browser/API, model provider and configured MCP sources. SDK loops remain backend-only. A.2 defines prompts from application SQLite; A.3 explains static playbook injection/read access.

#### F.2 Primary views

**Proposed map:** an interactive **2D SVG/Canvas electrical-and-physical farm map**, with stable asset IDs and block → inverter → MPPT → string/module drill-down. Selection links expected/actual plots, case hypotheses, images and jobs. Highlight only observable/supported scope; an MPPT discrepancy cannot become an invented exact-panel failure.

The case timeline separates detection, attendance, work completion, return to service and verified outcome. Show evidence for/against, limitations, costs, budget, reservations and holds. Display farm time, real execution latency and skipped-time ranges separately.

Keep Solar Operations group and three DMs in a collaboration pane. Show actual attributed specialist results, task cards and expandable tool activity; agent prose does not wake every peer. Profiles expose authored soul, scoped factual memory, static playbooks, checkpoint, tools and limits. Initial memory is a viewer with attributed chat corrections; approval/editing/ageing UI is deferred.

Scenario controls show Start, Pause/Resume, Reset, interactive/adaptive clock mode and Skip to next event. Settings include the demo persona, operator, budgets, model/provider status and source configuration. Show simulated labels on physical work and distinguish job completion from verified recovery. Recorded playback has a prominent **Recorded execution** label and disables action controls.

Stop applies immediately; steering queues for the next safe tool/model boundary and displays acknowledgement. Neither steering nor reconnect restarts a stopped case.

#### F.3 Proposed API contracts

Export FastAPI OpenAPI types for the TypeScript client. These are design contracts, not implemented routes.

| API | Contract |
| --- | --- |
| GET /api/bootstrap | Demo personas, selected identity, three roles, conversation memberships and state/cursor |
| GET /api/farm/snapshot; GET /api/cases/{id} | Map/measurements, case hypotheses/timeline, budgets, jobs, checkpoint and verdicts |
| GET /api/cases; GET /api/resources/calendar | Bounded queue/history and resource reservations |
| GET/POST /api/conversations/{id}/messages | Scoped history or new message with client_message_id, mentions, attachments and optional case |
| POST /api/tasks/{id}/steer, /stop, /resume | Versioned steering/cancellation or permitted continuation |
| POST /api/scenarios/{id}/start, /pause, /resume, /reset, /skip | Explicit lifecycle or tick-by-tick skip; return farm time, run/epoch and state |
| POST /api/cases/{id}/operator-decisions | Alice's version-checked conflict decision with linked human requests |
| GET /api/agents/{id}/profile | Role/soul, scoped memory/checkpoint, effective tools and activity |
| GET/POST/PATCH/DELETE /api/connectors | Operator-persona configuration and source access controls |
| POST /api/connectors/{id}/test; POST /api/uploads | Bounded read/discovery or validated telemetry/media import |
| GET /api/evidence/{id}/content | Persona/source-filtered artifact/pixels; no arbitrary filesystem paths |
| GET /api/recorded-runs/{id}; GET /api/events | Read-only recording or persona-filtered SSE with replay cursor |

Message acceptance returns promptly (normally 202) with message/task IDs; model completion arrives through events. Deduplicate retries by workspace/conversation/persona/client_message_id. Runtime authors agent messages; users can select a demo persona, never impersonate an agent speaker. Typed failures expose missing evidence, scope/limit errors and stale revisions without credentials.

Stop bypasses ordinary queueing, cancels descendants and prevents future dispatch for that workflow. Resume checks committed results, holds and remaining budgets and builds a fresh prompt. No memory-proposal approval endpoints or production account endpoints are required in v1.

#### F.4 Primary autonomous loop and chat connection

~~~mermaid
sequenceDiagram
    participant UI as Farm map and timeline
    participant S as Simulator and scheduler
    participant P as Platform
    participant M as Farm Manager
    participant F as Field Ops
    S->>S: Detector creates triage case
    S-->>UI: SSE case candidate and measured evidence
    S->>P: Initial diagnosis, fresh scoped prompt
    P-->>S: Assessment, hypotheses, required next evidence
    S->>M: decision_ready
    M->>F: Authorized inspection objective
    F->>S: Typed inspection job
    S->>S: Idle fast-forward to capture/completion
    S->>F: Pixels and metadata for interpretation
    F-->>S: Observations and limitations
    S->>P: Synthesize evidence and register recovery contract
    P-->>S: Validated analysis/contract
    S->>M: decision_ready: action options
    M->>F: Authorized restorative objective
    F->>S: Typed service job
    S->>S: Complete work; awaiting_verification; advance eligible samples
    S->>S: Compute baseline-relative verdict
    S->>P: Explain verdict and limitations
    P-->>S: Interpretation
    S->>M: decision_ready: closure or changed plan
    M-->>S: Supported decision
    S-->>UI: SSE outcome, costs and verification evidence
~~~

This shows the successful inspection-and-repair path; wait, inconclusive and failure branches keep their actual outcomes. The runtime emits attributed updates at each transition, not only at the end.

Chat uses the same task service: HTTP message → persona/conversation router → addressed role (Manager by default in group) → optional scoped child consultation → named result over SSE. Agent-to-agent calls are backend task invocations, not a browser connection or separate agent HTTP mesh.

#### F.5 Demo personas, events, and hosting boundary

**V1 identity:** seed Operator Alice and Engineer Bob. A visible persona switcher sends the selected non-secret demo_persona_id with API/event requests. Backend validates the fixed IDs and uses them for attribution, audience filtering and Alice-only conflict/budget/connector controls. Switching persona closes the old stream and clears its cached DM/evidence views before loading the new snapshot.

Anyone with access to this demo can choose Alice; **this is not secure multi-user authentication or production DM privacy**. Deploy only as a controlled team demo. Production login, account lifecycle, RBAC, authenticated session/CSRF design and tenant isolation are deferred. Agent/tool/assignment permissions still apply in v1 and cannot be bypassed through persona-generated prose.

Use one SSE stream per open client with event IDs, audience, farm/wall times, entity revisions and typed payloads. Relevant events: messages, tasks, tools, jobs, case/hypothesis updates, verification ready/expired/verdict, scenario clock/skip, connectors, memory facts and operator decisions. Persist final state before publishing; text deltas may be transient. Reconnect replays permitted events or reloads a snapshot; it never changes identity or restarts work. No context.compacted or memory-proposal workflow exists in v1. [MDN SSE](https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events).

Windows/Mac teammates use the same browser app. Shared testing needs one continuously running backend/worker with persistent SQLite/artifacts and one frontend origin; separate localhost instances have separate data. Provider/source credentials remain server-side, never in model context, logs or browser persistence. Closing a tab only closes its stream. Server restart follows E.4's paused recovery.

### G. Source-checked patterns from OpenMausBot and Hermes

**Adoption scope:** source facts/corrections below remain the pinned research record. Some mechanisms describe deferred directions; H.2 governs that status, and A–F define the actual v1 implementation. Upstream behavior/defaults are not v1 requirements.

This is a **source review, not runtime validation**. The initial OpenMaus UI review used repository screenshots/source at [9d085ed](https://github.com/milind-soni/OpenMausBot/commit/9d085ed63d3af3e51db55dd83bd40d507c726b2b). The runtime references below were reopened in the local checkouts at **OpenMausBot 3da6f78e785f40ffd1144743a1c0ac620d052342** and **Hermes a428f5344f777ccafe389c79d5b09384abef1437**. We did not launch either application to prove these behaviors, audit every source file, or validate the proposed solar implementation. Links pin the inspected source; upstream documentation is not treated as proof when code differs.

#### G.1 OpenMaus: collaboration, interfaces, and runtime ownership

| Source pattern | Solar adaptation and evidence |
| --- | --- |
| Contacts, conversation pane, agent details, connected-app/MCP controls | Retain three contacts, group/DMs, role details and + Add connector. Make the farm map/case timeline primary. The [profile screenshot](https://github.com/milind-soni/OpenMausBot/blob/9d085ed63d3af3e51db55dd83bd40d507c726b2b/docs/screenshots/agent-profile-desktop.png) and [settings registry](https://github.com/milind-soni/OpenMausBot/blob/9d085ed63d3af3e51db55dd83bd40d507c726b2b/src/components/bot-settings/sections.ts#L34) support the UI inspiration; screenshots can predate source behavior. |
| Scoped work threads and passive room posts | Use explicit assignments and attributed group results. Thread identity includes recipient/requester/conversation scope; a passive post does not wake another agent. [Thread store](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/server/store.ts#L1980), [room jobs](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/server/host/room-jobs.ts#L70). |
| Report combines an assignee's account with runtime observations | Section C preserves that separation, with numerical verification added by solar code. A specialist report is neither proof nor operator approval. [Envelope construction](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/server/runtime/envelope.ts#L151). |
| Duplicate/rework/wait-cycle guards and same-turn polling refusal | Return an existing matching assignment, require explicit rework and wait on events. V1 uses ancestor checks; the upstream mutual-wait graph is deferred. Upstream duplicate handling is not simply “refuse every repeated brief.” [Coordinator](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/server/runtime-coordinator.ts#L311), [status guard](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/server/index.ts#L13602). |
| Activity watchdog plus nonrenewable unattended caps | Keep liveness separate from useful progress and total budgets. Upstream defaults differ from our proposed solar values: 20 minutes of silence / two hours in a tool, plus unattended caps of 300 turns / five failed handoffs. “Unattended” is determined by origin classification, not whether a person actually watches the screen. [Watchdog configuration](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/server/index.ts#L4921), [activity handling](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/server/turn-watchdog.ts#L223), [caps](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/server/runtime/handoff-limits.ts#L3), [origin classification](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/server/runtime/runtime.ts#L70). |
| Persisted start, restart reconciliation, and cancellation | Existing handed-off children cause a wait; outward effects prevent blind rerun; eligible interrupted work gets one retry, then fails on a second interruption. Section E adds explicit action-level reconciliation. Stop cancels descendants; upstream Resume releases a hold and does not itself restart cancelled work. [Restart branches](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/server/runtime/runtime.ts#L111), [persist before launch](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/server/runtime/runtime.ts#L483), [Stop](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/server/runtime/runtime.ts#L717), [Resume](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/server/routes/bot-holds.ts#L49). |
| Reminders and expiry for unanswered decisions | V1 keeps pending decisions; timed expiry is deferred. Upstream defaults are 24/72 hours and apply to delegated assignments, excluding roots; the earlier solar two/ten-minute reminder proposal is now deferred; v1 keeps visible pending decisions. Neither expiry means approval. [Defaults](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/server/runtime-coordinator.ts#L43), [eligibility](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/server/runtime/runtime.ts#L910). |
| Bounded context with deterministic fallback | V1 selects bounded recent messages and checkpoints without summarization; the upstream fallback pattern is deferred. Upstream retains two recent user exchanges, bounds summaries to 6,000 bytes and times out summary calls after 20 seconds. A user Stop aborts compaction; it does not commit a fallback behind the user's back. [Summary implementation](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/server/compaction-summary.ts#L6), [context bounds](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/server/context-rebuild.ts#L158). |

**Three deliberate connector/identity differences:**

1. **Connection activation:** our sources stay unavailable to agents until a successful test and explicit grant/enablement. OpenMaus can enable a bot-added MCP server immediately at Full access **or** for an eligible public HTTPS remote server below Full access; the enabling branch probes after enabling. Other branches save it disabled and request approval. Upstream supports stdio, Streamable HTTP and legacy SSE, but “all new connections remain disabled” is inaccurate. [Enable branch](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/server/routes/internal-mcp.ts#L235), [transports](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/server/mcp-registry.ts#L231).
2. **Revocation:** our gateway checks authorization on every call for every source. OpenMaus rechecks connected-app grants live, while MCP selection changes on a subsequent turn. Unset grants can be broad; we configure explicit role grants. Upstream also has Team Cloud audience isolation, so its global-memory behavior must not be generalized into “no privacy boundaries.” [Live grants](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/server/index.ts#L14241), [MCP timing](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/server/routes/internal-mcp.ts#L31), [grant defaults](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/server/connector-verdict.ts#L140), [audience layers](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/server/audience.ts#L33).
3. **Soul changes:** our role souls remain authored/versioned and cannot be self-edited in an operational run. OpenMaus conditionally allows direct profile/soul changes with Undo, subject to its access/context checks. [Profile handling](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/server/profile-requests.ts#L29), [apply/Undo](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/server/profile-requests.ts#L339), [direct-apply policy](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/server/direct-apply.ts#L1).

Memory also needs a careful adaptation. OpenMaus's factual-memory requirement is prompt guidance, not a universal semantic validator. Its background dream excludes several nonhuman sources, but optional group capture permits evidenced peer outcomes and approved decisions; a blanket prohibition on all peer-derived memory would misdescribe it. Its 20% tidy limit concerns contradiction supersessions, not every archive/trim operation. A.4 retains closed-case evidence eligibility and bounded factual storage; scanning/quarantine and a separate LLM learning pass are deferred. [Memory guidance](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/server/workspace.ts#L566), [dream filtering](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/server/memory-dream.ts#L73), [group capture](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/server/memory-capture.ts#L104), [tidy limit](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/server/memory-tidy.ts#L43), [escaped recall](https://github.com/milind-soni/OpenMausBot/blob/3da6f78e785f40ffd1144743a1c0ac620d052342/server/recall.ts#L36).

#### G.2 Hermes: playbooks, durable work, learning, and failure handling

| Source pattern | Solar adaptation and evidence |
| --- | --- |
| Skill index, individual skill, then referenced material | V1 injects small static playbooks; progressive loading is deferred. The proposed playbook section names are our writing convention, not an upstream parser requirement. [Skill listing/loading](https://github.com/NousResearch/hermes-agent/blob/a428f5344f777ccafe389c79d5b09384abef1437/tools/skills_tool.py#L305). |
| Memory size guards, threat scanning and optional write approval | Adopt bounded factual entries and automatic eligible template updates; scans and optional approval staging are deferred. Hermes defaults are 2,200/1,375 characters; our byte/entry limits are deliberately different. Its guard applies to writes; oversized externally supplied files can still be read with a warning. Scanning is not factual verification. [Defaults](https://github.com/NousResearch/hermes-agent/blob/a428f5344f777ccafe389c79d5b09384abef1437/hermes_cli/config_defaults.py#L1268), [write checks](https://github.com/NousResearch/hermes-agent/blob/a428f5344f777ccafe389c79d5b09384abef1437/tools/memory_tool_store.py#L403), [oversized reads](https://github.com/NousResearch/hermes-agent/blob/a428f5344f777ccafe389c79d5b09384abef1437/tools/memory_tool_store.py#L251), [approval routing](https://github.com/NousResearch/hermes-agent/blob/a428f5344f777ccafe389c79d5b09384abef1437/tools/write_approval.py#L203). |
| Separate background learning and archival | The post-result LLM learning pass is deferred; v1 uses code-generated outcome facts outside agent execution. Hermes defaults to 16 iterations and a restricted tool set that configuration can extend; the deferred solar proposal allows four and a fixed application whitelist. Unattended destructive changes are staged. Its 14/30-day curator rules use activity/creation and protected exceptions, not exclusively agent-authored items or a pure usage counter. [Learning limit](https://github.com/NousResearch/hermes-agent/blob/a428f5344f777ccafe389c79d5b09384abef1437/agent/background_review.py#L249), [tool filtering](https://github.com/NousResearch/hermes-agent/blob/a428f5344f777ccafe389c79d5b09384abef1437/agent/background_review.py#L1212), [staged changes](https://github.com/NousResearch/hermes-agent/blob/a428f5344f777ccafe389c79d5b09384abef1437/tools/memory_tool.py#L179), [curation](https://github.com/NousResearch/hermes-agent/blob/a428f5344f777ccafe389c79d5b09384abef1437/agent/curator.py#L210). |
| Durable task board distinct from inline delegation | Keep persistent solar case tasks plus read-only consultations. Hermes has nine valid default states: eight visible columns including scheduled, plus archived. It **does have an explicit manual-transition allowlist**, alongside transactional transitions. V1 solar uses its own six-state queue with waiting and separate outcomes; the full board is deferred. The restart brief includes the newest 30 comments, not the entire thread. [Workflow](https://github.com/NousResearch/hermes-agent/blob/a428f5344f777ccafe389c79d5b09384abef1437/hermes_cli/kanban_workflow.py#L114), [context selection](https://github.com/NousResearch/hermes-agent/blob/a428f5344f777ccafe389c79d5b09384abef1437/hermes_cli/kanban_db_context.py#L24). |
| Dependency dispatcher and failure breaker | Code advances eligible tasks, with explicit failed-parent handling. Hermes permits done or archived parents; solar requires validated success and never treats archival as proof. Its default breaker counts two consecutive failures, with configuration/infra-error distinctions. We also use a database uniqueness constraint because a lookup-before-insert can race. [Dependencies](https://github.com/NousResearch/hermes-agent/blob/a428f5344f777ccafe389c79d5b09384abef1437/hermes_cli/kanban_db.py#L2036), [breaker](https://github.com/NousResearch/hermes-agent/blob/a428f5344f777ccafe389c79d5b09384abef1437/hermes_cli/kanban_db_dispatch.py#L1387), [idempotency race note](https://github.com/NousResearch/hermes-agent/blob/a428f5344f777ccafe389c79d5b09384abef1437/hermes_cli/kanban_db.py#L1225). |
| Deterministic completion gates before an auxiliary judge | Solar code computes the recovery verdict; Platform interprets and Manager decides closure within that gate. Hermes also pauses after three unparseable or five failed judge calls. Its judge sees a bounded last response plus goal, optional contract/subgoals and process/delegation context; it receives neither only “goal + last reply” nor the full transcript. [Gate ordering](https://github.com/NousResearch/hermes-agent/blob/a428f5344f777ccafe389c79d5b09384abef1437/hermes_cli/goals.py#L1491), [failure thresholds](https://github.com/NousResearch/hermes-agent/blob/a428f5344f777ccafe389c79d5b09384abef1437/hermes_cli/goals.py#L32), [judge inputs](https://github.com/NousResearch/hermes-agent/blob/a428f5344f777ccafe389c79d5b09384abef1437/hermes_cli/goals.py#L913). |
| Liveness watchdog, loop equivalence and polling suppression | Keep upstream 450/1,200-second watchdog values as source context only. B.2 uses short demo request/root ceilings; persisted cycle guards are deferred. Hermes's third identical repetition is a notice; its unattended default hard stop is five, with short-cycle logic and polling exceptions. Its two-unchanged-poll conversion requires a supported completion-delivery surface. [Watchdog](https://github.com/NousResearch/hermes-agent/blob/a428f5344f777ccafe389c79d5b09384abef1437/tools/delegate_tool_child_run.py#L32), [loop guard](https://github.com/NousResearch/hermes-agent/blob/a428f5344f777ccafe389c79d5b09384abef1437/agent/tool_guardrails.py#L21), [poll policy](https://github.com/NousResearch/hermes-agent/blob/a428f5344f777ccafe389c79d5b09384abef1437/tools/process_registry_wait_policy.py#L1). |
| Persist intent before tools; preserve unknown effects | Use an action ledger and reconcile by stable ID before further effects. Upstream flushes tool intent before execution and marks dangling side effects unknown; this is not a blanket rule against retrying all interrupted reads. [Intent persistence](https://github.com/NousResearch/hermes-agent/blob/a428f5344f777ccafe389c79d5b09384abef1437/agent/turn_tool_round.py#L133), [replay cleanup](https://github.com/NousResearch/hermes-agent/blob/a428f5344f777ccafe389c79d5b09384abef1437/agent/replay_cleanup.py#L23). |
| Child tool restrictions | Explicitly deny child memory, messaging, scheduling and effectful tools. Hermes also blocks recursive delegation; solar permits depth-bounded read-only consultation with ancestor guards; the cross-root mutual-wait graph is deferred. [Child restrictions](https://github.com/NousResearch/hermes-agent/blob/a428f5344f777ccafe389c79d5b09384abef1437/tools/delegate_tool_toolsets.py#L14). |
| Deterministic reduction before optional summaries | Rebuild solar case steps from checkpoints; retain only bounded conversational history. Hermes has non-model pruning and summary-failure fallback, with configuration-dependent abort behavior. Native **Responses** compaction is opt-in with route/model/trust gates; the separate Codex app-server native mode has a different default. This does not establish that every native compaction path is disabled. [Pruning](https://github.com/NousResearch/hermes-agent/blob/a428f5344f777ccafe389c79d5b09384abef1437/agent/context_compressor_prune.py#L105), [fallback](https://github.com/NousResearch/hermes-agent/blob/a428f5344f777ccafe389c79d5b09384abef1437/agent/context_compressor.py#L4863), [distinct defaults](https://github.com/NousResearch/hermes-agent/blob/a428f5344f777ccafe389c79d5b09384abef1437/agent/agent_init.py#L1329), [native gate](https://github.com/NousResearch/hermes-agent/blob/a428f5344f777ccafe389c79d5b09384abef1437/agent/native_compaction.py#L108). |

The OpenAI Agents SDK supplies model/tool execution primitives. Solar roles, permissions, durable scheduling, memory eligibility, case economics and verification are application responsibilities. Source patterns guide the design; dependency/API compatibility and behavioral tests remain implementation work.

### H. Hackathon v1 Build Cut and deferred hardening

> **Superseded in part by [J. Platform integration](#j-platform-integration).** H records the v1 build. Its farm and data layer (simulator, replay, detection, cases, inspections, recovery verification and portfolio) is replaced by the platform and removed from this repo. H.2 still lists deferred hardening.

This section is the authoritative implementation scope. **Agreed:** three web-based agents, group/DM interaction, real model/vision calls, autonomous simulated work and four core scenarios. **Proposed:** numeric farm/catalog/time/budget thresholds and UI defaults. **Untested:** every integration, diagnostic score and claimed outcome until measured. Source patterns in G are research context, not a requirement to implement every upstream mechanism.

#### H.1 Hackathon v1 Build Cut

Build in this order; complete each slice with observable results before expanding:

1. **Day-1 integration gate and deterministic foundation:** prove actual RGB/IR pixel delivery through the selected MCP/SDK path in Runner.run_streamed (D.9). Create the 20-set media pool/metadata validator, topology, independent weather references, typed catalogs, diurnal/idle-skip clock, detector correlation and affected-scope recovery gates.
2. **Case and numerical contracts:** implement direct Platform triage, hypotheses/five milestones, compact read schemas, forecast/economics, meter reconciliation, resource quotes and operator-set caps.
3. **One soiling loop plus visible UI:** three minimal roles/soul files, static playbooks, bounded prompts, real vision, clean-test/clean/wait choice, atomic jobs, code verification, and proposed 2D map/case timeline. Include no-polling, structured reports, Stop and time/budget bounds now.
4. **Evaluation and recorded execution:** score that loop and failure controls; record actual events/results for visibly labeled playback.
5. **Other three core scenarios:** string/panel fault, inverter issue and weather false alarm using the same contracts. Keep ineffective cleaning, reference bias and communication loss as test perturbations.
6. **Complete agreed collaboration/sources:** group and DMs with bounded consultations, demo Alice/Bob conflicts, role/memory viewers, + Add connector, telemetry/media imports and one proven read-only custom MCP connection. Core Solar MCP remains the shared farm interface.
7. **Finish v1 failure proofs:** duplicate action protection, failed dependencies, finite request/step timeouts, paused restart, replay isolation, bounded verified-outcome memory templates and truthful partial/inconclusive results.

V1 retains review items **1–7, 11, 13–16, B, E, F, I, J, K and N**; uses simple static playbooks (8), bounded memory/history (part of 9), a minimal durable task queue (part of 10), short demo timeouts with retained raw output (adapted 12/A), and an in-run three-identical-call guard (part of C). Active-request deduplication/ancestor checks remain; no cross-root synchronous waits are allowed.

#### H.2 Deferred Post-Hackathon Hardening

These are documented future directions, **not v1 completion gates**:

| Deferred mechanism | Review linkage / retained v1 substitute |
| --- | --- |
| Persisted cross-restart fingerprints and two-to-four-call cycle detection | C; use in-run three-identical-call/error guard plus hard totals |
| Five-step crash/external-effect/delivery reconciliation, fenced leases and autonomous retries | D; local atomic SQLite effects, paused restart and explicit operator Resume |
| Operator reminders, timed expiry and reissue state machine | G; visible pending/answered/cancelled request; silence never approves |
| Separate four-iteration LLM learning pass and regex/threat quarantine | H; verified structured outcome templates, no child/operational memory writes |
| 14/30-day ageing, consolidation and memory-approval UI/API | Parts of 9; bounded memory, provenance/eligibility and historical FTS5 search |
| Durable cross-root wait-for graph | L; inline ancestor/depth checks and yielding pending duplicates |
| Five-stage compaction, model summaries and native Responses compaction | M; bounded-message/checkpoint prompts plus v1 model-free tool-result compaction (A.6), no SQLiteSession |
| Full Kanban states/comment-tail rehydration and progressive skill loader | Parts of 8/10; simple task queue and injected static playbooks |
| Suspension-aware watchdog and long coding-agent stall thresholds | A/12; 60-second inactivity, 120–180-second request ceiling, 300-second root cap |
| Production identity, account/RBAC/CSRF/tenant isolation | Demo persona switcher only; real tool/effect permissions still enforced |

Also defer desktop installers, 3D rendering, arbitrary agent creation, general computer control, a connector marketplace, distributed workers and vector memory. An eventual production deployment needs a separate implementation/review of the relevant deferred work; passing the demo does not demonstrate it.

#### H.3 Diagnostic evaluation and recording

Freeze an evaluator-only manifest with injection seed/cause/footprint/onset, observable resolution, media compatibility, valid actions/abstentions and expected gates. Agent tools cannot read it. Evaluate only after the decision trace is fixed.

Start with one authored seed per core scenario plus held-out soiling/no-fault variants; validate deterministic perturbations before adding costly live-agent runs. Expand later to the previously proposed ten seeds per scenario. Repeated use of a small media pool tests integration, not broad vision generalization.

Required checks cover healthy control, ineffective/partial cleaning, clipping-hidden loss, single biased POA with an independent reference, unavailable/shared-bias references, communication loss with healthy export, recurring inverter trip, and no eligible verification weather. Also verify cloud correlation creates one episode rather than four block cases, a normal healthy PI below 0.97 can recover, and a small string fault is evaluated at its observable scope.

Report detection delay in farm time, false/missed cases, supported localization, hypothesis/abstention quality, unnecessary actions and net simulated value, recovery/false-closure rate, real model cost/calls and wall latency. Show denominators; synthetic results do not establish real-farm accuracy or savings.

Capture SDK traces and app task/tool/action/evidence logs with role/model/catalog/playbook versions, seed, clock events and source IDs. Redact private text/secrets and link large artifacts. [SDK tracing](https://openai.github.io/openai-agents-python/tracing/). A recorded-run manifest replays captured events, images and actual model results with **Recorded execution** visible; it creates no calls/jobs and preserves recorded failures.

#### H.4 V1 completion checks — not yet executed

- A real streamed Field Ops run receives distinguishable selected pixels; neutral filenames alone cannot explain its observation. RGB/IR metadata, asset mapping and before/after fixture binding agree.
- Idle skip processes every tick and stops at new faults, jobs, qualifying windows or decisions; night wait/deadline produces a visible outcome without fixed-rate dead time.
- Platform starts directly from triage. Inspection completion requires interpretation; successful maintenance needs no relay model before verification.
- Independent references reveal the nominated sensor bias; meter reconciliation reports incomplete coverage correctly; ordinary farm-wide clouds avoid alert storms.
- Each catalog action has validated target/quantity/quote/resource/contract. Wrong repair or ineffective cleaning consumes time/cost without falsely recovering.
- Baseline-relative gates pass a genuinely restored low-baseline asset and fail/inconclude wrong-scope, weak, missing or contradictory evidence.
- Duplicate/retried actions apply one effect/charge; failed/cancelled/unvalidated parents block dependents. Restart remains paused until explicit recovery.
- Stalled requests hit finite timeouts; root/child budgets cannot renew. Same-turn status polling yields to events; Stop releases the barrier and prevents late commits.
- Group/DM persona views and source grants filter data correctly, while the UI identifies demo identity rather than claiming secure authentication.
- Prompts fit without SDK sessions or summary calls; child tools cannot write memory; Reset excludes prior episode answers.
- The four scenario outcomes, one soiling recording, source connection and case-map/timeline views are reviewable with actual traces. Deferred mechanisms are not silently required.

### I. Review disposition and implementation status

The independent review supersedes the earlier “apply everything to v1” scope. All 30 earlier items remain accounted for below, but advanced mechanisms are explicitly deferred. No application or vision integration test has been run by this documentation revision.

| Earlier item | Current disposition | Reference |
| --- | --- | --- |
| 1 | V1: decision cadence separate from action benefit horizon | 1.1, D.5 |
| 2 | V1: daylight, inference hold and adaptive idle skipping | D.2 |
| 3 | V1: pre-action affected-scope, baseline-relative code verdict | D.4 |
| 4 | V1: topology, sensors, physics, media and action catalogs | D.1–D.3 |
| 5 | V1: small seeded evaluation and recorded execution; larger suite later | H.3 |
| 6 | V1: case lifecycle, hypotheses and five milestones | E.1 |
| 7 | V1: compact tools, forecasts/history, caps and calendar | A.3, role tables, D.5 |
| 8 | V1 static playbooks; progressive loading later | A.3, H.2 |
| 9 | V1 bounded factual memory, eligibility and FTS5; ageing/quarantine/approval later | A.4, H.2 |
| 10 | V1 minimal queue/dependencies; full task board later | E.2 |
| 11 | V1 code gates before interpretation/closure | D.4 |
| 12 | Adapted: short demo timeouts and retained unvalidated output | B.2, B.5 |
| 13 | V1: no SDK sessions; bounded SQLite messages/checkpoints; model-free tool-result compaction | A.1–A.2, A.6 |
| 14 | V1: foundation → one loop/UI → evaluation → expansion | H.1 |
| 15 | V1 code routes triage/completion/verification | 1.3, 3.5, E.2, F.4 |
| 16 | V1 proposed interactive 2D map and case timeline | F.1–F.2 |
| A | Adapted: demo timers; host-suspension watchdog deferred | B.2, H.2 |
| B | V1 nonrenewable case/workspace budgets | B.3 |
| C | V1 in-run identical-call guard; persisted cycles deferred | B.4 |
| D | V1 atomic local effects/paused restart; generalized crash reconciliation deferred | E.4 |
| E | V1 failed-parent branches | E.2 |
| F | V1 assignee account separate from observed evidence | C.2, E.5 |
| G | Pending decisions in v1; reminders/expiry deferred | C.5 |
| H | V1 structured factual memory; separate LLM learning/quarantine deferred | A.4 |
| I | V1 event waits and code no-polling | B.4 |
| J | V1 typed retry/refusal guidance | B.5 |
| K | V1 action uniqueness and atomic quotes/effects | E.3 |
| L | V1 dedupe/ancestor checks; cross-root graph deferred | C.2–C.3 |
| M | V1 model-free compaction; model summaries deferred | A.6 |
| N | V1 child memory/write prohibition | A.4, C.3 |

The new review's five operational links are covered in D.1–D.4/D.9; its four consistency fixes are reflected across the role anatomy, A, C and F. G preserves the source-verified corrections while distinguishing future patterns from the v1 cut. project.md and architecture.backup-2026-12-02.md remain unchanged reference inputs.

### J. Platform integration

This section describes the current build. The agents run against the Virtual Solar Farm platform ([khkam/Solar-Farm](https://github.com/khkam/Solar-Farm)), pinned by SHA in `scripts/vsf-platform.json`. The platform owns farm data, physics, detection, incidents, tasks, approvals, vendor tickets, isolations, reports, the simulated clock and scenario branches. This repo owns the three agents (souls, memory, skills, model calls, event-driven scheduling), the operator UI, chat and DMs, and the read-only evidence connectors. The built-in simulator, replay, detector, case store, inspection jobs, recovery verification and portfolio are removed.

The design is [backend-integration/README.md](backend-integration/README.md) and the task plan is [backend-integration/plan.md](backend-integration/plan.md). Where they differ from this section, this section records what was built. Operating steps are in the [platform demo runbook](vsf-demo.md). The code is in `backend/vsf/`.

#### J.1 Roles and tokens

| Agent | Platform role | Case run | Chat and DMs |
| --- | --- | --- | --- |
| Platform Engineer | `pe` | all `pe` tools | `pe` read tools |
| Field Ops Manager | `ops` | all `ops` tools | `ops` read tools |
| Farm Manager | `mgr` | all `mgr` tools | `mgr` read tools |
| Operator (Alice) | `human` | — | UI only, through the gateway (J.7) |

Each agent's `agent.json` names its platform role and lists its tools. That list is the grant: `backend/vsf/tools.py` reads it, and removing a tool there removes it from the agent's runs. The lists copy the platform's `roles.json` at the pinned SHA. `test_contract_pin` compares them with the running platform, so the pin and the copy are bumped together.

The platform token decides the role. `SOLAR_VSF_CREDENTIALS_FILE` points at the platform's `credentials.json` (`{role: token}` for `pe`, `ops`, `mgr` and `human`). The app refuses a file with a missing role or a token shared by two roles. Tokens are held as `SecretStr`. They never appear in logs, API responses, the browser, prompts or SQLite. Each agent run gets only its own role's token. The `human` token stays on the server. The UI gateway, the event pump, the clock hold, the runtime guards' reads and the status check use it. The file lives in the git-ignored vendor tree or another ignored location and is never committed.

Without `SOLAR_VSF_CREDENTIALS_FILE` the platform runtime does not start, `/api/vsf/status` reports `disabled`, and every other `/api/vsf/*` route answers 503.

#### J.2 Event pump and durable inbox

One `EventPump` follows the platform's SSE stream (`/api/v1/events?plant_id=…&since=<seq>`) with the `human` token. For each event it runs the router, then stores the event, its wakeups and the new cursor in one SQLite transaction (`vsf_events`, `vsf_inbox`, `vsf_cursor`). If routing fails, nothing is stored and the cursor does not move. A dropped stream reconnects from the stored cursor with exponential backoff up to 30 seconds. `UNIQUE(seq, role, incident_id)` makes a replayed event a no-op, so each `seq` produces its wakeups once. Local state (the incident, task, vendor-ticket and isolation index and the reminders) is folded in the same transaction, and only when the event row is new.

#### J.3 Routing

`backend/vsf/routing.py` is a pure map from an event to `(role, incident)` wakeups. It follows the design's routing table (manual §5, 剧本 §9) with these built rules:

- `anomaly.detected`, `anomaly.recovery_progress` and `incident.updated` with `status == "recovery_observed"` wake `pe`. Other `incident.updated` events wake nobody.
- `alarm.raised` wakes `pe` when major and `pe` and `mgr` when critical. Minor alarms wake nobody.
- `task.waiting`, `task.completed` and `task.failed` wake the task's `created_by` agent, or `ops` when the event names none.
- `approval.requested` wakes `mgr` when `approver_role` is `mgr`. Any other approver goes to the operator queue in the UI.
- `handoff` wakes `data.to`. `isolation.requested` and `incident.stale` wake `mgr`. `isolation.*` and `vendor_ticket.*` wake `ops` and the incident owner. `module.replacement_completed` wakes `pe`. `routine.*` wakes `data.agent`.
- `optimizer.daily_review` wakes `pe` for its findings, each attached to the open incident that covers the finding's device when there is one.
- `alarm.cleared` and `approval.decided` wake the incident owner. An owner of `human` goes to the operator queue.
- `incident.step`, `agent.status`, `report.submitted`, `telemetry.tick` and unknown types wake nobody. They reach the UI only.

Self-echo: an event never wakes its author. The platform's events do not name the calling role, so the author is taken from `data.from` (handoff) or `data.agent` (`incident.step`, `agent.status`). An echo whose event carries neither field, such as `task.created`, can wake its author once.

#### J.4 Role runtimes, limits and spend

`VsfService` starts with the app. It runs the pump and one `RoleRuntime` per role. At startup it releases any wakeup that was claimed before a restart, so that wakeup runs again.

A runtime waits until the platform's `/health` reports `ready` and a model is configured. It then claims the oldest ready wakeup for its role together with every other ready wakeup for the same incident, so a burst of events for one incident becomes one run. Runs within a role are sequential; the three roles run in parallel.

A run publishes `thinking` and then `idle` to `/api/v1/agents/<role>/status`. It reads the incident and builds its instructions from SOUL, MEMORY, the platform rules (MYT times, null is unknown, IDs from results, `ok:false` is an answer) and at most one scenario skill (J.6). It then runs the OpenAI Agents SDK against the configured model endpoint, OpenAI's API or a local CLI Proxy. `PlatformLimits` bounds each run: 300 seconds, 12 turns and 24 tool calls by default. Every model request reserves workspace AI spend before it is sent and settles from the reported usage, under the daily workspace allowance. Each run is recorded in `vsf_runs` with its status, error, tool-call count and cost.

#### J.5 Role tool gateway and runtime guards

`VsfGateway` opens one MCP session per run to `/mcp/<role>/` with the role's token. It exposes the role's tools to the SDK with the platform's own schemas. The platform validates arguments and answers invalid ones with an `ok:false` envelope.

- **Case mode** (event-driven runs) offers every tool of the role, plus one local tool, `schedule_recheck`.
- **Chat mode** (chat, DMs and peer consultations) offers only the role's read tools. A chat model that asks for a write tool gets the chat refusal. A read result larger than 24 KiB is refused with `read_result_limit`. Chat reads are not gated by persona source grants, because the persona switch is not authentication.

A result is judged by its `ok` field, so a transport success with `ok:false` is a failure. A refused, failed or out-of-mode call goes back to the model as a normal `{ok:false, error:{code, message, hint}}` result, so the model can see why. The tool budget and the three-identical-outcomes guard end the run instead.

The guards in `backend/vsf/guards.py` run in code before a write is forwarded. A refusal has the code `runtime_guard`.

| Write | Refused when |
| --- | --- |
| `create_incident` | A target is already covered by an open incident in the local index. Coverage is by ID prefix, so an incident on `INV-07.PV02` covers `INV-07.PV02.M03`. Resolved and closed incidents never block. |
| `create_task` | A task with the same type and target set is still `pending_approval`, `queued` or `in_progress`. A retry with the same idempotency key as that task passes. |
| `request_isolation` | No linked vendor ticket on the string has live status `technician_arrived` (剧本 §4.4). |
| `complete_module_replacement` | The isolation is not active, fewer than 60 simulated minutes have passed since it started, or it has expired. |

The guards read "now" from the platform's simulated clock (`/health` playback time), never wall time.

**Simulated-time reminders.** The platform has no wait tool. `schedule_recheck(incident_id, after_minutes, reason)` accepts 5 to 1,440 simulated minutes and stores a reminder in `vsf_reminders`. The runtime also schedules a `pe` recheck 35 simulated minutes after a `robot_cleaning` task completes, and 10 minutes after `module.replacement_completed`. Each `telemetry.tick` fires the due reminders exactly once, recording the `seq` that fired them, and the reminder becomes a wakeup.

**Idempotency keys.** Write tools that take an `idempotency_key` get one filled in when the model leaves it out: `vsf:{inbox_id}:{seq}:{tool}:{digest}`. The digest is a SHA-256 prefix of the call's identity fields (incident, recipient, type, targets, isolation, module, date, decision). The key is derived from the claimed wakeup, not the run, so a wakeup re-run after a restart repeats the same keys and the platform returns the existing object instead of a duplicate. Two genuinely different writes with the same identity inside one wakeup collapse into one.

#### J.6 Scenario skills

The v1 playbooks are replaced by scenario skills written from the platform's call flow (剧本 §2–§8): `cloudy-day`, `soiling`, `soiling-partial`, `module-repair`, `rain`, `shading`, `comm-loss`, `ess-charging` and `daily-report`. Each lives in `backend/agents/<agent>/skills/scenarios/` and is listed in that agent's `agent.json`. Platform Engineer holds all except `daily-report`. Farm Manager holds `soiling`, `soiling-partial`, `rain`, `shading`, `module-repair` and `daily-report`. Field Ops Manager holds `soiling`, `soiling-partial`, `rain`, `shading` and `module-repair`.

`skill_for` picks at most one skill per run, in this order: the wake reason (`routine.daily`, or a module-repair event), then a partial recovery with remaining targets on an open incident, then keywords in the incident's root cause, first hypothesis or title, then the incident's trigger kind, then a plant-wide hourly routine. A skill outside the agent's list is never chosen. A test checks that every tool a skill names belongs to that role.

#### J.7 Same-origin UI gateway

The browser talks only to this app. `/api/vsf/*` is an allow-listed proxy that calls the platform with the server-held `human` token. No browser header is forwarded and no upstream header is returned. Every route needs a known demo persona.

- **Reads:** plants, devices and realtime values, strings, optimizers, history, energy, forecast, alarms, anomalies, assets, incidents, tasks, commands, approvals, vendor tickets, isolations, reports and `/health`. The allow-list is matched against the decoded path.
- **Writes:** approval decisions, isolation decisions, task cancel and the clock. Only the operator persona (Alice) may call them; others get 403. The clock accepts only `paused`, `speed` (0–100) and `advance_minutes` (0–1,440). It never rewinds or jumps to a set time.
- **Events:** `/api/vsf/events?since=` relays the platform's SSE stream unchanged and resumes from `Last-Event-ID` when `since` is absent.
- **Status:** `/api/vsf/status` reports `ready`, `unavailable` or `disabled`, the playback position and whether a model is configured.

In the UI the operator can approve or reject approvals routed to the operator, and pause, resume, set the speed (1×, 4×, 10×) and step the clock forward by five minutes. The UI has no buttons for isolation decisions or task cancel. Those stay with the agents or a direct gateway call. The persona switch is still not authentication (H.2): anyone who can open the UI can act as the operator.

#### J.8 Clock hold and joint checkpoints

With `SOLAR_VSF_HOLD_CLOCK=1`, one `ClockHold` shared by the three runtimes pauses the platform clock when the first run starts and resumes it when the last run ends, including failed and cancelled runs. This keeps a 120-minute approval from expiring while a model is thinking at a high replay speed. The hold yields to the operator. If the clock was already paused, it stays paused. If the operator resumes, steps or re-speeds the clock during the hold, the hold leaves it alone. If the pause call fails, the run goes ahead unheld with a warning. If the resume call fails, the clock stays paused. If the app stops mid-run, the clock can stay paused and the operator resumes it.

Chat messages and replies are stamped with the platform's farm clock, so the operator's chat and the platform events the agents act on share one timeline (Helio's Solar Operations group interleaves them). The app reads `/health` playback at startup and every 5 seconds, and carries the reading forward at the platform's speed while it plays (`backend/vsf/farm_clock.py`). Without a reading, and without the platform, chat uses wall time.

The platform's checkpoint covers only its own database, but our inbox, cursor and runs must match it. `scripts/vsf-checkpoint.mjs` saves and restores both together while the app and the platform are stopped. `save <name>` copies `SOLAR_DB_PATH` with the SQLite backup API and runs the platform's checkpoint with a `runtime.json` companion that records the platform SHA, our commit and our copy's digest. It never overwrites an existing name. `restore <name> --yes` refuses on a different platform SHA, a failed digest or an app that still answers. Otherwise it restores the platform first, then our database. The script reads no credentials.

#### J.9 When the platform is down

- Runtimes check `/health` before each claim. While the platform is unreachable or not `ready`, no agent run starts and wakeups wait in the inbox.
- The pump reconnects from its stored cursor, so no event is lost or routed twice.
- A run that loses the platform mid-call gets `upstream_unavailable` results and ends within its limits.
- Gateway routes answer 503 `upstream_unavailable`. The UI shows "Platform unavailable — agents paused", keeps its last confirmed readings and marks agents paused.
- A chat turn that starts while the platform is unreachable fails with `provider_unavailable` and makes no model call.
- The pump and the runtimes resume by themselves when the platform is back.
