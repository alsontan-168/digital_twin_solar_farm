# SOL-26: Prove bounded loops, shared budgets and honest failure states

**Mode:** AFK

**GitHub:** https://github.com/CJYik/digital_twin_solar_farm/issues/26

**Status:** implemented and verified

**Blocking issue numbers:** 19, 20, 24, 25

<!-- solar-v1:SOL-26 source-sha256:a2837aa871f9aa4f63f63cdab7b1e9dbea25d98734277e21791eea380dc7d818 -->
## What to build

Exercise the completed agent workflow under stalled calls, repeated tools, malformed outputs and exhausted budgets, with useful blocked/partial results instead of hidden infinite execution.

**Build phase:** Reliability and completion

## Acceptance criteria

- [x] Verify B.2 60-second inactivity, 120-second total request default/configurable to 180 and 300-second root hard cap including descendants. Child deadline is bounded by parent and child start +180; stream heartbeats cannot renew totals.
- [x] Verify root 12 turns, child 6/depth two, six consultations/two leaves, 24 shared tool attempts, case 12 root starts/72 model requests/180 tools/$5 real usage and workspace $25/day; simulated work has separate $2,000/case/$10,000/replay caps.
- [x] Reserve conservative provider costs and simulated quotes before execution; reconcile actual usage, retain unknown charges and handle absent pricing conservatively. Reads, refusals, retries, repairs and children count correctly.
- [x] Stop three identical tool/result or error attempts without new evidence; yield same-run job status and two unchanged polls. Failed notification registration produces a visible failure rather than a false promise.
- [x] After the permitted single structured repair, retain invalid text as unvalidated; two consecutive failed/timed-out case steps block dispatch. Failed/cancelled/unvalidated predecessors cannot satisfy ordinary dependencies.
- [x] Exercise cancellation, stale context/revisions, grant revocation, protected-context overflow and child write restrictions together. Every outcome retains useful observations and stop reason, clears its barrier and prevents late effects.
- [x] Expose budgets, partial outcomes and unmet evidence requirements consistently in the UI, recordings and sanitized trace.

## Verification

Run targeted fault-injection tests with fake provider/tool streams for deterministic limits plus a bounded real integration smoke test. Save the observed results; do not rely on prompts alone for any enforced limit.

## Blocked by

- #19 — Delegate bounded specialist questions in groups and DMs
- #20 — Resolve conflicting human instructions and control active work
- #24 — Connect one working read-only custom MCP source
- #25 — Resume safely after restart and isolate scenario resets

## Scope boundary

This consolidates and proves controls already introduced; it must not defer basic limits until the end or add H.2 hardening.

## Specification

[Architecture](https://github.com/CJYik/digital_twin_solar_farm/blob/main/architecture.md), sections **A.2–A.3, B.1–B.5, C.2–C.3, D.8, E.2–E.5, H.4**; [project context](https://github.com/CJYik/digital_twin_solar_farm/blob/main/project.md).

Section H is authoritative for hackathon v1. Numerical values remain proposed demo defaults; acceptance checks are untested until implementation evidence is recorded. Implement this end-to-end slice with its relevant API, UI, persisted state and verification; source-research patterns in section G do not add deferred requirements.

`ready-for-agent` means the specification is ready. Work starts only when every blocker is complete.

[Acceptance evidence and source attribution](../../evidence/sol26/README.md)
