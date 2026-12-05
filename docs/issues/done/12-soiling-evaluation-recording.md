# SOL-12: Measure and replay the first real soiling run

**Mode:** AFK

**GitHub:** https://github.com/CJYik/digital_twin_solar_farm/issues/12

**Status:** verified after consolidated acceptance fixes

**Blocking issue numbers:** 11

<!-- solar-v1:SOL-12 source-sha256:a2837aa871f9aa4f63f63cdab7b1e9dbea25d98734277e21791eea380dc7d818 -->
## What to build

Review a scored real soiling execution and play it back with its actual evidence, calls, costs and failures clearly labeled as recorded.

**Build phase:** Core recovery loop

## Acceptance criteria

- [x] Freeze evaluator-only seed/cause/footprint/onset/action/gate expectations before evaluation, inaccessible to agent tools. Score only after the decision trace is fixed.
- [x] Start with an authored soiling seed, held-out soiling and no-fault controls plus partial/ineffective-cleaning and no-window checks. Separate deterministic fixture validation from paid live runs.
- [x] Report farm-time detection delay, false/missed cases, supported localization/abstention, unnecessary action cost, net simulated value, recovery/false closure and real model calls/cost/wall latency with denominators.
- [x] Capture versioned role/model/playbook/catalog, clock, evidence, task/tool/action and sanitized SDK trace references. Retain invalid outputs and actual failures; do not overwrite them with a successful story.
- [x] Add recorded-run selection and playback of captured events/images/model outputs with a prominent Recorded execution label. Disable effectful controls; playback produces no calls, jobs or charges.
- [x] Record the actual integration outcome and fixture limitations. A small reused media pool does not establish real-farm accuracy, savings or vision generalization.

## Verification

Compare a recording against its original ledger/evidence and assert zero execution during playback. Run the small suite, save measured scores and report failing conditions before expanding scenarios.

[SOL-12 evidence and regression commands](../../evidence/sol12/README.md) record the archived recovery, held-out survey failure, SDK timeout, scored controls and combined acceptance checks.

## Blocked by

- #11 — Skip idle farm time without skipping evidence or decisions

## Scope boundary

Ten seeds per scenario, production benchmarks and broader media generalization are deferred.

## Specification

[Architecture](https://github.com/CJYik/digital_twin_solar_farm/blob/main/architecture.md), sections **H.3–H.4, F.2–F.3, E.5**; [project context](https://github.com/CJYik/digital_twin_solar_farm/blob/main/project.md).

Section H is authoritative for hackathon v1. Numerical values remain proposed demo defaults; acceptance checks are untested until implementation evidence is recorded. Implement this end-to-end slice with its relevant API, UI, persisted state and verification; source-research patterns in section G do not add deferred requirements.

`ready-for-agent` means the specification is ready. Work starts only when every blocker is complete.
