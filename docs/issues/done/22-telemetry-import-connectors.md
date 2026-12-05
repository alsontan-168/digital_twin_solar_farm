# SOL-22: Add and validate a telemetry or weather connector

**Mode:** AFK

**GitHub:** https://github.com/CJYik/digital_twin_solar_farm/issues/22

**Status:** verified implementation and consolidated acceptance fixes in the worker checkout

**Blocking issue numbers:** 18

<!-- solar-v1:SOL-22 source-sha256:a2837aa871f9aa4f63f63cdab7b1e9dbea25d98734277e21791eea380dc7d818 -->
## What to build

Use + Add connector to import telemetry/weather snapshots, preview mapping/quality errors and explicitly grant selected agents access.

**Build phase:** Collaboration and sources

## Acceptance criteria

- [x] Build the connector registry and UI with name/type, configuration revision, health, last test, enabled state, capabilities/resource scope, per-role grants and last ingestion. Health, enablement and ingestion are separate states.
- [x] Support CSV/JSON upload with bounded parsing, mapped asset IDs/timestamps/time zones/units, source/provenance and missing/stale quality. Preview errors before committing validated records.
- [x] Save new connections disabled; require a successful bounded test/preview and explicit resource/agent access selection before enabling. Testing performs no physical mutation.
- [x] Expose imported observations through the shared bounded farm/evidence interfaces and UI. Label imports as snapshots and synthetic/public provenance accurately; do not silently overwrite simulator ground truth or make snapshots appear live.
- [x] Compute effective access from persona/service identity, role, task, assignment and source grant. Record revisions and recheck access on every call, including an existing run after revocation.
- [x] Support Test/Edit/Agent access/Disable/Remove and appropriate actionable failures. Disabled/unavailable sources return typed errors, never invented data; removing access preserves historical evidence provenance.
- [x] Represent the built-in Solar Simulator in the same source UI with its explicit role-specific grants and assignment-only simulated actions.

## Verification

Import a valid snapshot and malformed units/timestamps/assets; inspect the preview and downstream agent evidence. Revoke a grant during a run and confirm subsequent calls fail without losing historical records.

The HTTP, controlled SDK/MCP/SSE, Chromium and local CLI Proxy checks passed. The consolidated fixes add proofs for numeric underflow, concurrent previews, equal-grant source replacement, and cached evidence revocation. [Verification evidence](../../evidence/sol22/README.md#single-acceptance-review-fixes)

## Blocked by

- #18 — Use scoped agent DMs with the Alice/Bob demo personas

## Scope boundary

No live vendor SCADA or OAuth integration; real remote custom MCP is SOL-24.

## Specification

[Architecture](https://github.com/CJYik/digital_twin_solar_farm/blob/main/architecture.md), sections **D.7–D.9, A.3, E.5, F.2–F.3**; [project context](https://github.com/CJYik/digital_twin_solar_farm/blob/main/project.md).

Section H is authoritative for hackathon v1. Numerical values remain proposed demo defaults; acceptance checks are untested until implementation evidence is recorded. Implement this end-to-end slice with its relevant API, UI, persisted state and verification; source-research patterns in section G do not add deferred requirements.

`ready-for-agent` means the specification is ready. Work starts only when every blocker is complete.
