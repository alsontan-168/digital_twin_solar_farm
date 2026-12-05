# SOL-13: Diagnose and repair an observable panel or string fault

**Mode:** AFK

**GitHub:** https://github.com/CJYik/digital_twin_solar_farm/issues/13

**Status:** verified after consolidated acceptance fixes

**Blocking issue numbers:** 12

<!-- solar-v1:SOL-13 source-sha256:a2837aa871f9aa4f63f63cdab7b1e9dbea25d98734277e21791eea380dc7d818 -->
## What to build

Replay a panel/string problem where agents localize the loss using electrical and field evidence, select a matching repair and verify only the supported scope.

**Build phase:** Four scenarios

## Acceptance criteria

- [x] Add the panel/string fixture and static playbook through existing APIs, map, case, task, evidence and evaluator contracts; keep fault labels private.
- [x] Use MPPT aggregate data plus authorized string-current/I–V/insulation tests to distinguish plausible causes. Do not identify a unique module from insufficient aggregate or visual data.
- [x] Implement connector_repair and module_replace with exact typed target, D.1 quote/duration, relevant downtime and only their matching physical effect. Unrelated repair or cleaning consumes time/cost without fixing the fault.
- [x] Require the same Manager authorization, Field Ops action limits and preregistered affected-scope contract. A small string fault cannot be diluted into the farm average or verified using uninformative clipped AC.
- [x] Expose the actual evidence, action choice, tested circuit, verification and uncertainty in the existing UI; reuse the evaluation/recording path.

## Verification

Run one real authored fault seed and deterministic wrong-cleaning/wrong-repair, ambiguous-image and small-scope checks. Verify a matching repair and abstain when localization is insufficient.

The live CLI Proxy run resolved the exact affected MPPT after a matching S01 connector repair. The controlled suite covered component ambiguity, clipping, wrong work, exact-once accounting and interrupted assignments. [SOL-13 evidence and regression commands](../../evidence/sol13/README.md)

The consolidated fixes passed on the application combining accepted SOL-19 and SOL-22. [Single-review fixes and combined verification](../../evidence/sol13/README.md#consolidated-fixes-from-the-single-acceptance-review)

## Blocked by

- #12 — Measure and replay the first real soiling run

## Scope boundary

No additional agent, real electrical switching or panel-level telemetry that the farm does not have.

## Specification

[Architecture](https://github.com/CJYik/digital_twin_solar_farm/blob/main/architecture.md), sections **2, 3, D.1, D.3–D.4, H.3**; [project context](https://github.com/CJYik/digital_twin_solar_farm/blob/main/project.md).

Section H is authoritative for hackathon v1. Numerical values remain proposed demo defaults; acceptance checks are untested until implementation evidence is recorded. Implement this end-to-end slice with its relevant API, UI, persisted state and verification; source-research patterns in section G do not add deferred requirements.

`ready-for-agent` means the specification is ready. Work starts only when every blocker is complete.
