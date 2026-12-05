# SOL-03: Replay a healthy farm with independent measurements

**Mode:** AFK

**GitHub:** https://github.com/CJYik/digital_twin_solar_farm/issues/3

**Status:** verified implementation in the worker checkout

**Blocking issue numbers:** 1

<!-- solar-v1:SOL-03 source-sha256:a2837aa871f9aa4f63f63cdab7b1e9dbea25d98734277e21791eea380dc7d818 -->
## What to build

Start, pause, resume and reset a seeded farm day while the browser plots credible weather, electrical output and grid export.

**Build phase:** Foundation

## Acceptance criteria

- [x] Generate deterministic one-minute samples with units, source, quality, farm/arrival timestamps and separate hidden fixture state. Model irradiance, temperature, transmission, health, delivered DC/AC, efficiency, clipping/curtailment and collection/auxiliary losses; integrate energy by interval.
- [x] Implement independent POA-East/POA-West noise and bias configurations, GHI with documented orientation conversion, module/ambient temperature, wind/rain, alarms/controller limits and an independent grid meter. Missing/stale is distinct from measured zero.
- [x] Implement the proposed synthetic 06:30–18:30 daylight profile, 08:30 starting time, 900 W/m² clear-sky POA peak and healthy calibration history, with explicit solar/civil-time labeling and fixture configuration.
- [x] Expose ready/running/paused/finished states and explicit Start/Pause/Resume/Reset commands. Normal playback is 60 farm seconds per wall second; discarded paused/offline wall time does not advance physics.
- [x] Create a new simulation run/context epoch on Reset and reject stale-version writes. Browser closure does not stop the backend. Persist enough clock state for later paused-restart recovery.
- [x] Keep simulator truth and injection parameters inaccessible through observation APIs; expected-output estimation must later use exposed data and healthy calibration rather than hidden coefficients.

## Verification

Replay a fixed seed twice and compare observations/energy; check night zero, clipping, curtailment, missing samples and independently biased references. Verify lifecycle actions in the UI.

HTTP coverage replays the same seed twice and checks interval values, night zero, clipping, curtailment, restart, stale versions, sensor bias and missing samples. Playwright verifies lifecycle and browser closure against the running backend. See the [browser evidence](../../evidence/sol03/README.md) and model assumptions (removed with the built-in simulator; `docs/healthy-replay.md` at commit e924677).

## Blocked by

- #1 — Inspect the canonical farm in the browser

## Scope boundary

Adaptive skip and inference-barrier integration are completed later; no LLM is needed to run healthy physics.

## Specification

[Architecture](https://github.com/CJYik/digital_twin_solar_farm/blob/main/architecture.md), sections **D.1–D.2, A.5, F.2–F.3**; [project context](https://github.com/CJYik/digital_twin_solar_farm/blob/main/project.md).

Section H is authoritative for hackathon v1. Numerical values remain proposed demo defaults; acceptance checks are untested until implementation evidence is recorded. Implement this end-to-end slice with its relevant API, UI, persisted state and verification; source-research patterns in section G do not add deferred requirements.

`ready-for-agent` means the specification is ready. Work starts only when every blocker is complete.
