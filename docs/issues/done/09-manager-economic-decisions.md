# SOL-09: Let Farm Manager choose a justified next action

**Mode:** AFK

**GitHub:** https://github.com/CJYik/digital_twin_solar_farm/issues/9

**Status:** verified implementation in the worker checkout

**Blocking issue numbers:** 7, 8

<!-- solar-v1:SOL-09 source-sha256:a2837aa871f9aa4f63f63cdab7b1e9dbea25d98734277e21791eea380dc7d818 -->
## What to build

Farm Manager receives decision-ready evidence, compares inspection/test/clean/wait options and creates a scoped, budgeted field objective or a justified wait.

**Build phase:** Core recovery loop

## Acceptance criteria

- [x] Implement Manager's authored soul, task/output contract, authority-limited capabilities and attributed decision card. Wake only for actual decisions/escalations/user requests/reports, not every telemetry sample or routine completion.
- [x] Compare alternatives using a numerical service with incremental recoverable export, clipping/curtailment, intervention/downtime costs, already-incurred costs, uncertainty and break-even horizon. Missing inputs remain incomplete.
- [x] Separate the 24-farm-hour reconsideration cadence from proposed cleaning benefit up to 30 days and service benefit up to 90 days. Compare on a common timeline; distinguish forecast evidence from extrapolation and possible rain/re-soiling.
- [x] Read catalog quotes, resource availability and remaining assignment/case/workspace limits. Manager cannot raise operator caps. Include action/quantity/target/expiry/completion boundaries in each assignment.
- [x] Require a validated preregistered recovery contract before restorative authorization; inspections use an evidence objective. Only implemented capabilities may be dispatched; future catalog entries cannot appear as working actions.
- [x] Persist the chosen option and assumptions/version, schedule finite event/time waits and dispatch permitted inspection work through SOL-08. The UI explains why more evidence, a test, action or waiting was chosen.

## Verification

Run a real decision after Platform triage; demonstrate inspection dispatch and a wait decision with different evidence/economics. Reject an over-budget assignment and restoration without a valid contract.

Live CLI Proxy runs recorded a Manager-authored USD 60 simulated inspection and a justified wait with a 24-farm-hour trigger. The authorized ground visit completed with verified RGB delivery, attributed Field Ops evidence and Platform synthesis. Controlled checks covered over-cap, out-of-scope and stale objectives, missing and forged recovery contracts, unsupported service capabilities, and the exact SOL-07 closure footprint. [Receipts, screenshots and reproduction commands](../../evidence/sol09/README.md)

## Blocked by

- #7 — Predeclare and inspect numerical recovery verdicts
- #8 — Complete an authorized simulated inspection

## Scope boundary

No production financial claims or real spending; cleaning execution is the next slice.

## Specification

[Architecture](https://github.com/CJYik/digital_twin_solar_farm/blob/main/architecture.md), sections **1.1–1.6, A.3, B.3, D.5, E.1–E.3**; [project context](https://github.com/CJYik/digital_twin_solar_farm/blob/main/project.md).

Section H is authoritative for hackathon v1. Numerical values remain proposed demo defaults; acceptance checks are untested until implementation evidence is recorded. Implement this end-to-end slice with its relevant API, UI, persisted state and verification; source-research patterns in section G do not add deferred requirements.

`ready-for-agent` means the specification is ready. Work starts only when every blocker is complete.
