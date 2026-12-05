# SOL-14: Diagnose inverter loss and distinguish reset from repair

**Mode:** AFK

**GitHub:** https://github.com/CJYik/digital_twin_solar_farm/issues/14

**Status:** done

**Blocking issue numbers:** 12

<!-- solar-v1:SOL-14 source-sha256:a2837aa871f9aa4f63f63cdab7b1e9dbea25d98734277e21791eea380dc7d818 -->
## What to build

Replay an inverter trip/derating case and show agents select service based on alarms, operating conditions and recurrence rather than treating every reset as a repair.

**Build phase:** Four scenarios

## Acceptance criteria

- [x] Add the inverter issue fixture/playbook with output, delivered DC/AC, temperature, state/alarm and operating-limit evidence under the existing case workflow.
- [x] Implement inverter_reset, inverter_cooling_service and inverter_component_repair with D.1 scoped quotes/durations and condition-specific effects. Reset retains an underlying fault that can recur.
- [x] Use authorized visual/thermal/ground tests where useful and acknowledge capture/load limitations. Healthy state alone is not proof of full production.
- [x] Apply action-specific economics, resource reservations and preregistered affected-inverter verification; retain downtime and unsuccessful action costs.
- [x] Link recurrence to history without renewing budgets. Expose the difference between service completion, return to service and independently verified outcome.

## Verification

Run one real inverter seed plus deterministic recurring-trip, wrong-service and controller-curtailment checks. A temporary reset or misleading normal status must not satisfy a contradictory recovery contract.

## Blocked by

- #12 — Measure and replay the first real soiling run

## Scope boundary

No general vendor control or unsupported alarm-code knowledge is required.

## Specification

[Architecture](https://github.com/CJYik/digital_twin_solar_farm/blob/main/architecture.md), sections **2, 3, D.1, D.3–D.5, H.3**; [project context](https://github.com/CJYik/digital_twin_solar_farm/blob/main/project.md).

Section H is authoritative for hackathon v1. Numerical values remain proposed demo defaults; acceptance checks are untested until implementation evidence is recorded. Implement this end-to-end slice with its relevant API, UI, persisted state and verification; source-research patterns in section G do not add deferred requirements.

`ready-for-agent` means the specification is ready. Work starts only when every blocker is complete.

## Evidence

[Red and green checks, sealed CLI Proxy run, and acceptance mapping](../../evidence/sol14/README.md). The tested implementation is `5581daac76f8e096039a94f75f692032941d6e1a`. The coordinator owns integration and GitHub closure.

The single acceptance review follow-up passed at `705bdc168c28d87dcd581f23268ca988ec043561` with accepted SOL-21 and SOL-24 integrated. [Consolidated fixes and combined proof](../../evidence/sol14/README.md#consolidated-fixes-from-the-single-acceptance-review).
