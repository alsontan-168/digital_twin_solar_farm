# SOL-08: Complete an authorized simulated inspection

**Mode:** AFK

**GitHub:** https://github.com/CJYik/digital_twin_solar_farm/issues/8

**Status:** verified implementation in the worker checkout

**Blocking issue numbers:** 3, 5, 6

<!-- solar-v1:SOL-08 source-sha256:a2837aa871f9aa4f63f63cdab7b1e9dbea25d98734277e21791eea380dc7d818 -->
## What to build

An authorized field task books a drone or crew inspection, produces scoped evidence and advances through Field Ops interpretation to Platform synthesis.

**Build phase:** Core recovery loop

## Acceptance criteria

- [x] Implement all seven finite inspection/test types with D.1 target units, simulated prices/durations, resource needs, downtime, observations and blind spots. Reject invented action names or unsupported quantities.
- [x] Accept only a versioned assignment with target, permitted action, quantity/cost ceiling, expiry and completion objective. For this slice use an explicit controlled demo/test assignment; SOL-09 replaces that entry with Manager decisions.
- [x] Atomically validate scope/holds, persist action intent, reserve the quoted cost and one shared drone/crew slot. Enforce action-ID and logical-action uniqueness; identical retries return the same job, changed payloads fail.
- [x] Return a job ID immediately. Tick-based completion commits evidence, costs, outcome and wake event together; same-run status checks yield and two unchanged polls end the run.
- [x] Bind inspection media at capture time; tests return observed measurements and quality rather than hidden causes. Show job/calendar/evidence cards and actual farm-time attendance/completion.
- [x] Completion wakes Field Ops to analyze pixels/tests and then Platform to synthesize. Failed/blocked jobs escalate; unvalidated or cancelled predecessors cannot unlock ordinary dependents.

## Verification

Run one drone capture and a string-current test through browser → task → MCP → simulator → actual Field Ops/Platform outputs. Use deterministic contract checks for all seven types, duplicate requests, overbooking and out-of-scope attempts.

The live browser run completed both jobs through the private MCP service, simulator, Field Ops and Platform. The controlled public tests exercised all seven types, duplicate and mutated requests, resource contention, scope and failed dependencies. [Receipts, screenshots and reproduction commands](../../evidence/sol08/README.md)

## Blocked by

- #3 — Replay a healthy farm with independent measurements
- #5 — Browse a validated inspection-media catalog
- #6 — Run Platform diagnosis from a detected case

## Scope boundary

No simulated cleaning/repair effects yet; no live drone or technician dispatch.

## Specification

[Architecture](https://github.com/CJYik/digital_twin_solar_farm/blob/main/architecture.md), sections **3.3–3.6, B.4–B.5, D.1, D.5–D.6, E.2–E.3**; [project context](https://github.com/CJYik/digital_twin_solar_farm/blob/main/project.md).

Section H is authoritative for hackathon v1. Numerical values remain proposed demo defaults; acceptance checks are untested until implementation evidence is recorded. Implement this end-to-end slice with its relevant API, UI, persisted state and verification; source-research patterns in section G do not add deferred requirements.

`ready-for-agent` means the specification is ready. Work starts only when every blocker is complete.
