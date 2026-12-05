# SOL-06: Run Platform diagnosis from a detected case

**Mode:** AFK

**GitHub:** https://github.com/CJYik/digital_twin_solar_farm/issues/6

**Status:** verified implementation in the worker checkout

**Blocking issue numbers:** 2, 4

<!-- solar-v1:SOL-06 source-sha256:a2837aa871f9aa4f63f63cdab7b1e9dbea25d98734277e21791eea380dc7d818 -->
## What to build

A detected case automatically starts Platform, which checks the evidence, records competing explanations and exposes a supported next step in the timeline.

**Build phase:** Core recovery loop

## Acceptance criteria

- [x] Add Platform's authored soul, output contract and restricted numerical/read capabilities through the shared farm service/Solar MCP. Implement bounded data quality, weather, peer, expected-output, loss and meter-versus-inverter reconciliation reads.
- [x] Build fresh task-scoped context from SQLite checkpoints and explicit evidence, with static playbooks selected by observed symptoms. Use compact typed reads and approximately 8–10 relevant schemas rather than exposing every capability at once.
- [x] Enforce A.2 input budgeting before every request, including image/schema/tool-result cost, response reserves and protected current instructions. Optional history can be trimmed; protected overflow returns context-limit. Do not introduce SQLiteSession, compaction or a summarizer.
- [x] Run the bounded SDK loop with B.2 deadlines, B.3 root/tool/case/workspace accounting, one permitted read retry/schema repair and typed refusal outcomes. Hold the farm clock while an active decision uses its snapshot and release in finally, including timeout/Stop.
- [x] Persist hypotheses with evidence for/against, uncertainty and next discriminating test. Separate the model's assignee_account from ledger-derived runtime_observed; malformed output remains unvalidated and cannot unblock action.
- [x] Validated initial assessment moves the case to decision_ready and queues Manager. Expose attributed analysis, useful tool activity, limits and partial/inconclusive results; idle agents make no calls.

## Verification

Run a real soiling triage and a data-gap fixture. Assert no Manager relay, no hidden-state reads, bounded prompts, correct meter coverage and a visible blocked result on forced timeout or invalid output.

Implementation commit `47938fb` passed 82 backend and 11 Chromium tests. Both opt-in Platform Chromium fixtures passed using the real CLI Proxy and produced validated assessments. The data-gap fixture showed 31/32 meter coverage. Controlled stream failures retained partial or unvalidated analysis and kept the decision prerequisite blocked. The proxy returned `default` when requests asked for `fast`. [Verification log](../../../progress.txt) · [Live browser evidence and receipts](../../evidence/sol06/README.md)

Review fix `7558764` passed 29 focused regressions, 111 integrated backend tests, 11 Chromium tests, and both fresh live CLI Proxy diagnoses. [Review verification and live receipts](../../evidence/sol06/review-7558764/README.md)

## Blocked by

- #2 — Prove real Field Ops vision through Solar MCP
- #4 — Turn production concerns into correlated cases

## Scope boundary

Manager decisions and physical interventions are subsequent slices; runtime controls introduced here remain mandatory throughout.

## Specification

[Architecture](https://github.com/CJYik/digital_twin_solar_farm/blob/main/architecture.md), sections **2.1–2.6, A.1–A.3, B.1–B.5, D.3, D.6, E.2**; [project context](https://github.com/CJYik/digital_twin_solar_farm/blob/main/project.md).

Section H is authoritative for hackathon v1. Numerical values remain proposed demo defaults; acceptance checks are untested until implementation evidence is recorded. Implement this end-to-end slice with its relevant API, UI, persisted state and verification; source-research patterns in section G do not add deferred requirements.

`ready-for-agent` means the specification is ready. Work starts only when every blocker is complete.
