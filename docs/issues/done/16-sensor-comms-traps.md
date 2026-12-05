# SOL-16: Expose sensor and communication faults without inventing production loss

**Mode:** AFK

**GitHub:** https://github.com/CJYik/digital_twin_solar_farm/issues/16

**Status:** done

**Blocking issue numbers:** 12

<!-- solar-v1:SOL-16 source-sha256:a2837aa871f9aa4f63f63cdab7b1e9dbea25d98734277e21791eea380dc7d818 -->
## What to build

When telemetry is biased or missing, agents use independent evidence and targeted checks to distinguish bad measurements from actual lost generation.

**Build phase:** Four scenarios

## Acceptance criteria

- [x] Add test perturbations for one biased POA reference, unavailable/shared-bias references and missing inverter telemetry with healthy independent grid export. They are robustness checks, not new core scenario promises.
- [x] Make reference reconciliation visible even for small/negative power residuals; allow spatial clouds and transformed GHI/clear-sky limitations. Do not pretend independent references prove shared bias when they cannot.
- [x] Align grid-versus-inverter intervals and collection losses; report incomplete coverage rather than substituting zero or reconstructing imaginary measurements.
- [x] Use the existing sensor_check inspection and implement sensor_recalibrate with its D.1 quote/duration and targeted bias correction. It changes readings, not physically generated/exported energy.
- [x] Require a data-quality/reference contract for recalibration, retain contradictory evidence and report inconclusive when independence/comparability is inadequate.
- [x] Show source quality, stale intervals, actual export and agent uncertainty in the existing case UI and evaluator.

## Verification

Run deterministic independent-bias, common-reference-failure and communication-loss fixtures; include a bounded real diagnostic run on a nominated trap. Assert no invented recovered kWh or needless cleaning.

[Acceptance evidence](../../evidence/sol16/README.md) records the controlled checks, the real CLI Proxy diagnostic, the final tested source, and remaining attribution limits.

## Blocked by

- #12 — Measure and replay the first real soiling run

## Scope boundary

No live weather/SCADA adapter or new production sensor hardware.

## Specification

[Architecture](https://github.com/CJYik/digital_twin_solar_farm/blob/main/architecture.md), sections **D.1, D.3–D.4, 2.4, H.3**; [project context](https://github.com/CJYik/digital_twin_solar_farm/blob/main/project.md).

Section H is authoritative for hackathon v1. Numerical values remain proposed demo defaults; acceptance checks are untested until implementation evidence is recorded. Implement this end-to-end slice with its relevant API, UI, persisted state and verification; source-research patterns in section G do not add deferred requirements.

`ready-for-agent` means the specification is ready. Work starts only when every blocker is complete.
