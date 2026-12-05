# SOL-07: Predeclare and inspect numerical recovery verdicts

**Mode:** AFK

**GitHub:** https://github.com/CJYik/digital_twin_solar_farm/issues/7

**Status:** verified implementation in the worker checkout

**Blocking issue numbers:** 6

<!-- solar-v1:SOL-07 source-sha256:a2837aa871f9aa4f63f63cdab7b1e9dbea25d98734277e21791eea380dc7d818 -->
## What to build

Inspect a frozen pre-action verification contract and a code-computed verdict that distinguishes real recovery from insufficient or misleading evidence.

**Build phase:** Core recovery loop

## Acceptance criteria

- [x] Let Platform register a versioned affected-footprint contract with healthy-history/unaffected-peer reference, baseline, observation boundary, estimator/calibration, effect, tolerances, quality criteria, component checks and deadline before any restoration.
- [x] Implement the exact proposed D.4 baseline-relative rules, including noise/effective-sample handling, 80% deficit restoration, minimum gain and required tests. Keep all defaults configurable/versioned and clearly synthetic.
- [x] Apply the proposed 10 pre-action samples, 5-minute settling, 15 eligible post-action samples and 24-farm-hour deadline; exclude ineligible/clipped AC evidence or use a preregistered electrical/DC contract.
- [x] Support recovered/not recovered/inconclusive with immutable contract/verdict/sample/calculation IDs. Freeze criteria before action; revised criteria create a new version preserving the old result.
- [x] Show reference/before/after values, rejected samples, footprint, limitations and distinct work/return/verification milestones. Cleaning a test section cannot establish block recovery; sensor correction cannot claim new export energy.
- [x] Emit readiness/expiry once, queue Platform interpretation and then Manager decision_ready. Only a passing recovery/non-fault gate plus Manager's supported decision and cleared holds may resolve a case.

## Verification

Use deterministic contract fixtures to pass healthy PI 0.96 restored to 0.96 and reject/inconclude ineffective cleaning, wrong scope, weak/noisy gain, missing references, clipping and deadline expiry. These fixtures exercise gates without inventing a live job.

The integrated-base suite passed 142 backend and 12 Chromium tests with the opt-in live vision check skipped. Build, generated API types and diff checks passed. The controlled SDK tests validate bounded interpretation and dependency transitions. [Verification log](../../../progress.txt) · [Evidence and integration boundary](../../evidence/sol07/README.md)

## Blocked by

- #6 — Run Platform diagnosis from a detected case

## Scope boundary

No model-written recovered flag or universal post-PI threshold; physical service integration arrives in SOL-10.

## Specification

[Architecture](https://github.com/CJYik/digital_twin_solar_farm/blob/main/architecture.md), sections **2.5–2.6, D.4, E.1–E.2, E.5**; [project context](https://github.com/CJYik/digital_twin_solar_farm/blob/main/project.md).

Section H is authoritative for hackathon v1. Numerical values remain proposed demo defaults; acceptance checks are untested until implementation evidence is recorded. Implement this end-to-end slice with its relevant API, UI, persisted state and verification; source-research patterns in section G do not add deferred requirements.

`ready-for-agent` means the specification is ready. Work starts only when every blocker is complete.
