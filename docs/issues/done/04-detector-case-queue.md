# SOL-04: Turn production concerns into correlated cases

**Mode:** AFK

**GitHub:** https://github.com/CJYik/digital_twin_solar_farm/issues/4

**Status:** verified implementation in the worker checkout

**Blocking issue numbers:** 3

<!-- solar-v1:SOL-04 source-sha256:a2837aa871f9aa4f63f63cdab7b1e9dbea25d98734277e21791eea380dc7d818 -->
## What to build

Inject an observable production concern and see one appropriately scoped case, its evidence and a queued Platform diagnostic task on the map and case timeline.

**Build phase:** Foundation

## Acceptance criteria

- [x] Implement deterministic quality, loss, alarm, unexpected-zero, stale/missing and meter-coverage rules with versioned proposed D.3 thresholds; respect POA eligibility, relevant capacity, clipping and controller limits.
- [x] Detect persistent reference disagreement independently of production residual so a low-biased sensor cannot hide its own investigation. Check orientation/spatial clouds; return inconclusive when no trusted reference exists.
- [x] Correlate alerts by run, electrical footprint and onset; append repeated observations to an existing case. Link recurrence after closure to prior history without renewing budgets.
- [x] Collapse farm-wide raw weather drops into one weather episode. Normal explained weather creates no model task; the weather demo uses a visible operator investigation request. Preserve localized contradictory fault evidence.
- [x] Persist the eight case stages and six task states, causal IDs, typed hypotheses, holds and separate five visit/outcome milestones. A case starts in triage with Platform as the queued recipient; Manager is not an initial relay.
- [x] Show the case queue, affected scope, evidence/quality and pending task in the browser. No detector or UI can mark recovery/closure without the later code gate.

## Verification

Replay a localized loss, an ordinary cloud episode across four blocks, one low-biased reference and stale telemetry. Assert correlation counts, target scope, case/task uniqueness and no hidden labels in the payload.

HTTP and SSE tests verify localized inverter and block loss, idempotent Platform triage, ordinary and contradictory cloud drops, low and untrusted reference readings, stale/missing telemetry, and replay isolation. Chromium exercises keyboard selection, case evidence, the operator’s weather request and SSE reconnect. See the [verification record](../../../progress.txt) and [browser captures](../../evidence/sol04/README.md).

## Blocked by

- #3 — Replay a healthy farm with independent measurements

## Scope boundary

This slice queues analysis; real Platform execution is SOL-06.

## Specification

[Architecture](https://github.com/CJYik/digital_twin_solar_farm/blob/main/architecture.md), sections **D.3, E.1–E.2, E.5, F.2**; [project context](https://github.com/CJYik/digital_twin_solar_farm/blob/main/project.md).

Section H is authoritative for hackathon v1. Numerical values remain proposed demo defaults; acceptance checks are untested until implementation evidence is recorded. Implement this end-to-end slice with its relevant API, UI, persisted state and verification; source-research patterns in section G do not add deferred requirements.

`ready-for-agent` means the specification is ready. Work starts only when every blocker is complete.
