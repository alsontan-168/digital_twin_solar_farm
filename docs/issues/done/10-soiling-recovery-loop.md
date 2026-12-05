# SOL-10: Finish dirty-panel detection through verified cleaning recovery

**Mode:** AFK

**GitHub:** https://github.com/CJYik/digital_twin_solar_farm/issues/10

**Status:** verified implementation in the worker checkout

**Blocking issue numbers:** 9

<!-- solar-v1:SOL-10 source-sha256:a2837aa871f9aa4f63f63cdab7b1e9dbea25d98734277e21791eea380dc7d818 -->
## What to build

Run the first complete autonomous scenario: agents detect loss, inspect actual images, choose a cleaning test/clean/wait action and verify the resulting production change.

**Build phase:** Core recovery loop

## Acceptance criteria

- [x] Implement cleaning_test_section and cleaning_block with D.1 costs/durations and exactly scoped complete/partial/ineffective transmission effects. Field Ops chooses within Manager's allowed objective; tests cannot authorize a whole-farm clean.
- [x] Extend the existing atomic job/action ledger and calendar, retaining quote/quantity/contract versions, one effect/charge per logical action and per-case/per-replay caps.
- [x] Connect Platform → Manager → Field Ops inspection → Platform synthesis/contract → Manager service decision → Field Ops service using real calls and the existing typed case/task dependencies.
- [x] Successful restorative completion enters awaiting_verification directly in code; no Field Ops/Manager relay call is needed. Qualifying-window verdict wakes Platform, then Manager decides closure or further investigation.
- [x] Show live role activity, before/after images, measured/expected output at the affected footprint, competing hypotheses, five milestones, costs, recovery calculations and remaining uncertainty on the map/timeline.
- [x] Preserve Stop/holds, deadline/budget limits and partial effects. Cleaner-looking imagery, a finished job or a persuasive agent statement cannot bypass verification or fabricate recovery.

## Verification

Run the real seeded soiling loop and save its trace. Repeat with ineffective and partial cleaning using deterministic service/gate fixtures; require truthful non-recovery/inconclusive outcomes and no repeated charge.

## Blocked by

- #9 — Let Farm Manager choose a justified next action

## Scope boundary

This is the first usable scenario, not completion of all v1 collaboration or other faults.

## Specification

[Architecture](https://github.com/CJYik/digital_twin_solar_farm/blob/main/architecture.md), sections **1–3, D.1, D.4–D.5, E.1–E.3, F.2, F.4**; [project context](https://github.com/CJYik/digital_twin_solar_farm/blob/main/project.md).

Section H is authoritative for hackathon v1. Numerical values remain proposed demo defaults; acceptance checks are untested until implementation evidence is recorded. Implement this end-to-end slice with its relevant API, UI, persisted state and verification; source-research patterns in section G do not add deferred requirements.

`ready-for-agent` means the specification is ready. Work starts only when every blocker is complete.

## Evidence

The live replay recovered B02 at the verified AC boundary and the Manager committed closure. The controlled partial and ineffective trials remained open after their numerical verdicts. The tested source is `81161e1f9edc1c969b7c563fe012ad8f6fee6e23`. [SOL-10 verification and retained traces](../../evidence/sol10/README.md)
