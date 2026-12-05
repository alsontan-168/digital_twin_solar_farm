# SOL-25: Resume safely after restart and isolate scenario resets

**Mode:** AFK

**GitHub:** https://github.com/CJYik/digital_twin_solar_farm/issues/25

**Status:** implemented and verified

**Blocking issue numbers:** 11, 21

<!-- solar-v1:SOL-25 source-sha256:a2837aa871f9aa4f63f63cdab7b1e9dbea25d98734277e21791eea380dc7d818 -->
## What to build

Restart the backend or reset a replay without repeating paid simulated work, losing outcomes or contaminating the new investigation with old answers.

**Build phase:** Reliability and completion

## Acceptance criteria

- [x] On restart load the saved farm tick, enter paused, mark interrupted model steps blocked and present retained jobs/results/holds for explicit operator Resume or Reset. Do not replay models automatically.
- [x] Resume derives readiness from persisted outcomes, consumes terminal events once, retains pending work and rechecks assignment versions/holds/budgets. No blind effect retry or renewed case allowance.
- [x] Verify unique action/event-consumption keys and atomic quote/reservation/effect/cost/event commits across timeout/crash boundaries. Same-ID conflicting payloads fail.
- [x] If an effect/result cannot be established, keep it unresolved/blocked. Late results from old process/run/version cannot change current state.
- [x] Reset cancels old work and creates a new run/context epoch in ready state. Isolate transcripts, checkpoints, pending actions and live assumptions; only applicable general facts remain usable, with old cases explicitly historical.
- [x] Preserve wall-day workspace AI spending across resets, release stale inference barriers and discard offline elapsed wall time. Show the recovery/replay state clearly in the browser.

## Verification

Inject process termination before/after a job commit and during model execution; restart and resume explicitly, proving one effect/charge/wake. Reset during a pending child/job and attempt a late old-run commit.

The disposable backend runs proved both crash sides through HTTP, SSE, controlled SDK/MCP, and numerical observations. Chromium verified retained work, independent Stop and persona/source scope after reconnect. The tested source is `0f4be5a6bde07db62d071f8f3fabe08f813959c1`. [Exact commands and evidence](../../evidence/sol25/README.md)

## Blocked by

- #11 — Skip idle farm time without skipping evidence or decisions
- #21 — Inspect each agent's anatomy and retain verified outcome facts

## Scope boundary

No autonomous crash replay, external-effect reconciliation engine, distributed workers or fenced leases.

## Specification

[Architecture](https://github.com/CJYik/digital_twin_solar_farm/blob/main/architecture.md), sections **A.5, B.3–B.5, D.2, E.2–E.5, F.5**; [project context](https://github.com/CJYik/digital_twin_solar_farm/blob/main/project.md).

Section H is authoritative for hackathon v1. Numerical values remain proposed demo defaults; acceptance checks are untested until implementation evidence is recorded. Implement this end-to-end slice with its relevant API, UI, persisted state and verification; source-research patterns in section G do not add deferred requirements.

`ready-for-agent` means the specification is ready. Work starts only when every blocker is complete.
