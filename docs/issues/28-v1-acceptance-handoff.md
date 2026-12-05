# SOL-28: Validate and hand off the shared hackathon v1 demo

**Mode:** AFK

**GitHub:** https://github.com/CJYik/digital_twin_solar_farm/issues/28

**Status:** closed — superseded by [the platform integration](../backend-integration/README.md) (2026-12-04); the v1 simulator demo it validates is being replaced. Tag `v1-simulator-final` keeps it recoverable.

**Blocking issue numbers:** 13, 14, 15, 16, 21, 23, 26, 27

<!-- solar-v1:SOL-28 source-sha256:a2837aa871f9aa4f63f63cdab7b1e9dbea25d98734277e21791eea380dc7d818 -->
## What to build

Teammates can open the same persistent demo from Windows or macOS and review all four scenarios, agent collaboration, connected evidence and truthful measured results.

**Build phase:** Reliability and completion

## Acceptance criteria

- [ ] Provide a reproducible shared-demo runbook with one continuously running backend/worker, persistent SQLite/artifacts, one frontend origin and server-held credentials. Test both Windows and macOS browser clients against that same state.
- [x] Execute one authored seed per core scenario plus held-out soiling/no-fault controls and all H.3 perturbations; use the existing evaluator/recording path and report actual scores, denominators, costs and failures.
- [x] Demonstrate actual selected-pixel analysis, direct Platform triage, code-driven maintenance→verification, correlated weather, reference/meter checks, baseline-relative gates and honest no-window outcomes.
- [x] Demonstrate group/DM routing and bounded delegation, operator conflicts/Stop, memory profiles, telemetry/media imports and one working custom read-only MCP connection with current grant checks.
- [x] Complete the duplicate-action, failed-parent, finite-timeout, shared-budget, paused-restart and reset-isolation proofs; link evidence to each H.4 completion check.
- [x] Provide one real soiling recording with visible playback labeling and disabled actions. Confirm recording cannot hide failures or create calls/jobs.
- [x] Keep proposed defaults and simulated actions explicit. List unresolved failures and the H.2 deferred scope; do not mark the milestone complete while a required v1 check remains unmet.

## Verification

Perform the end-to-end browser/API acceptance run, save the versioned report and trace/recording references, and reconcile every v1 requirement against implemented behavior.

## Blocked by

- #13 — Diagnose and repair an observable panel or string fault
- #14 — Diagnose inverter loss and distinguish reset from repair
- #15 — Explain a weather drop without unnecessary maintenance
- #16 — Expose sensor and communication faults without inventing production loss
- #21 — Inspect each agent's anatomy and retain verified outcome facts
- #23 — Import inspection footage as scoped, truthful evidence
- #26 — Prove bounded loops, shared budgets and honest failure states
- #27 — Prioritize open cases and report measured farm outcomes

## Scope boundary

No fixed three-minute presentation script, public production release, Electron packaging, 3D UI or deferred hardening.

## Specification

[Architecture](https://github.com/CJYik/digital_twin_solar_farm/blob/main/architecture.md), sections **H.1–H.4, F.5, I**; [project context](https://github.com/CJYik/digital_twin_solar_farm/blob/main/project.md).

Section H is authoritative for hackathon v1. Numerical values remain proposed demo defaults; acceptance checks are untested until implementation evidence is recorded. Implement this end-to-end slice with its relevant API, UI, persisted state and verification; source-research patterns in section G do not add deferred requirements.

`ready-for-agent` means the specification is ready. Work starts only when every blocker is complete.

## 2026-12-02 acceptance handoff

The accepted application at `f3f6cce20fd924e91c48307b390be0f161ffcac4` passed the focused shared-host, macOS, HTTP/SSE, controlled SDK/MCP and recorded-playback checks. The browser-only assertion fix is `49a22e4232f16222b206023c63e3b58ff510e0c6`. The evaluator retained the original unsuccessful or incomplete captures and verified the recorded outputs byte for byte. [Acceptance matrix](../evidence/sol28/README.md) · [Exact commands and results](../evidence/sol28/commands.md)

**Open requirement** — An actual Windows browser must verify the same committed case and SSE event against the same running server as a macOS browser. The worker-only Mac result cannot satisfy this requirement. The coordinator can start the accepted app from the durable checkout, generate the shared marker, and run the checklist with a teammate on Windows. Keep the issue and milestone open until that cross-platform proof is recorded. Shared-demo runbook (removed with the built-in simulator; `docs/shared-demo.md` at commit e924677)
