# SOL-27: Prioritize open cases and report measured farm outcomes

**Mode:** AFK

**GitHub:** https://github.com/CJYik/digital_twin_solar_farm/issues/27

**Status:** verified implementation in the worker checkout

**Blocking issue numbers:** 10, 17

<!-- solar-v1:SOL-27 source-sha256:a2837aa871f9aa4f63f63cdab7b1e9dbea25d98734277e21791eea380dc7d818 -->
## What to build

Farm Manager explains which open work matters most, manages scarce crew/drone time and reports actual simulated outcomes to the operator.

**Build phase:** Collaboration and sources

## Acceptance criteria

- [x] Add bounded open-case/history and remaining-resource views, with comparable action-specific economics, uncertainty, incurred costs and operator-set budget limits.
- [x] Reconsider decisions every 24 farm hours or after material evidence changes; coalesce duplicate triggers. Rank feasible options by estimated net benefit while retaining physical recovery and measured export as separate facts.
- [x] Allow audited reprioritization of unstarted reservations within authority; recalculate affected schedules/economics without double-booking or silently cancelling committed work.
- [x] Create daily reports for elapsed simulated farm days and explicit on-demand reports with attributed evidence, unresolved cases, lost/recovered energy estimates, actual work costs and limitations.
- [x] Reporting alone cannot authorize unrelated maintenance or new investigations. A due report ends its bounded run and does not keep polling.
- [x] Expose priority/next-trigger/resource changes and reports in the farm queue/group with the correct audience and farm-time/wall-time labels.

## Verification

Run two competing case objectives against one crew/drone and a constrained budget; show a justified priority and audited reschedule. Generate a report from the ledger and verify no extra field actions were created.

## Blocked by

- #10 — Finish dirty-panel detection through verified cleaning recovery
- #17 — Chat with the three agents in Solar Operations

## Scope boundary

No externally sent emails/messages, real revenue claim or new long-range forecasting service.

## Specification

[Architecture](https://github.com/CJYik/digital_twin_solar_farm/blob/main/architecture.md), sections **1.1, 1.3–1.6, D.5, E.1, F.2–F.3**; [project context](https://github.com/CJYik/digital_twin_solar_farm/blob/main/project.md).

Section H is authoritative for hackathon v1. Numerical values remain proposed demo defaults; acceptance checks are untested until implementation evidence is recorded. Implement this end-to-end slice with its relevant API, UI, persisted state and verification; source-research patterns in section G do not add deferred requirements.

`ready-for-agent` means the specification is ready. Work starts only when every blocker is complete.

## Verification evidence

[Worker acceptance, scoped browser and live CLI Proxy reports](../../evidence/sol27/README.md)
