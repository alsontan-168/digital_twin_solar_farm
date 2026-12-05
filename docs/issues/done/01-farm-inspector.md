# SOL-01: Inspect the canonical farm in the browser

**Mode:** AFK

**GitHub:** https://github.com/CJYik/digital_twin_solar_farm/issues/1

**Status:** verified implementation; integrated by the coordinator

**Blocking issue numbers:** None

<!-- solar-v1:SOL-01 source-sha256:a2837aa871f9aa4f63f63cdab7b1e9dbea25d98734277e21791eea380dc7d818 -->
## What to build

Open a working React/TypeScript browser app backed by Python/FastAPI and inspect the same canonical farm that the agents will use.

**Build phase:** Foundation

## Acceptance criteria

- [x] Seed the proposed 9.984 MWdc / 8 MWac fixed-tilt farm: 4 blocks, 32 inverters, 320 MPPTs, 640 strings and 16,640 modules; retain physical-to-electrical mapping and one drone/one crew.
- [x] Serve stable asset IDs, parent relationships, measurement units, provenance and snapshot revisions from one application SQLite store. Large artifacts remain separate; do not create another SDK conversation database.
- [x] Provide an interactive 2D map with block → inverter → MPPT → string/module drill-down and a measurement/evidence detail pane. Selection never implies finer fault localization than available observations.
- [x] Establish a typed HTTP client from FastAPI OpenAPI and a persisted, revisioned SSE event path. Refresh/reconnect restores committed state; user-facing status distinguishes synthetic readings from real AI execution.
- [x] Seed the controlled demo workspace/operator identity and define role/task/source scope at service boundaries. Backend-only provider credentials never enter snapshots, browser persistence or event payloads.
- [x] Document local startup and configuration; the browser can load the same backend from Windows and macOS. Display planning/demo status rather than claiming a production deployment.

## Verification

Launch the app, select one module and follow its electrical parents; compare the API, SQLite record and map IDs. Reconnect the event stream and confirm no duplicate state transition.

The browser, HTTP snapshot and read-only SQLite record agreed on module `B02-I03-M04-S01-P01`, row `B02-I03-M04-R01`, and the full electrical path. HTTP/SSE verified restart and replay, and Playwright verified offline reconnect and persona switching. Startup and verification details are in [README](../../../README.md) and [progress.txt](../../../progress.txt). Browser checks ran on macOS, including at a 390 px viewport.

## Blocked by

None — can start immediately.

## Scope boundary

No real agents, time-varying simulator, account authentication or 3D renderer in this slice.

## Specification

[Architecture](https://github.com/CJYik/digital_twin_solar_farm/blob/main/architecture.md), sections **D.1, D.6, E.5, F.1–F.3, F.5**; [project context](https://github.com/CJYik/digital_twin_solar_farm/blob/main/project.md).

Section H is authoritative for hackathon v1. Numerical values remain proposed demo defaults; acceptance checks are untested until implementation evidence is recorded. Implement this end-to-end slice with its relevant API, UI, persisted state and verification; source-research patterns in section G do not add deferred requirements.

`ready-for-agent` means the specification is ready. Work starts only when every blocker is complete.
