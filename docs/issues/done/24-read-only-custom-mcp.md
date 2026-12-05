# SOL-24: Connect one working read-only custom MCP source

**Mode:** AFK

**GitHub:** https://github.com/CJYik/digital_twin_solar_farm/issues/24

**Status:** verified implementation and consolidated acceptance fixes in the worker checkout

**Blocking issue numbers:** 22

<!-- solar-v1:SOL-24 source-sha256:a2837aa871f9aa4f63f63cdab7b1e9dbea25d98734277e21791eea380dc7d818 -->
## What to build

Configure, test and enable an actual compatible Streamable HTTP MCP source, then watch only a granted agent use its reviewed read-only capability.

**Build phase:** Collaboration and sources

## Acceptance criteria

- [x] Select a concrete compatible read-only endpoint or separately configured demo source; document its identity and supported schema. A saved URL or catalog card is not integration proof.
- [x] Support endpoint/name and supported no-auth or server-held API/header credentials. Keep credentials in backend secret storage with references only in records, write-only setup fields and HTTPS when hosted.
- [x] Test protocol handshake/capability discovery and bounded reads before explicit enablement/grants. Reviewed schemas/policies must classify allowed read-only operations; do not trust an arbitrary remote label.
- [x] Build role/task tool sets from grants, bind trusted request scope and enforce current authorization at every call. No remote tool receives Solar Simulator mutation authority.
- [x] Show health/last test/capabilities/grants, actionable auth/reachability errors and Reconnect where relevant. Revocation cancels outstanding calls where possible and blocks subsequent calls; re-enable does not resume a stopped task.
- [x] Verify source metadata/tool descriptions remain data rather than soul instructions; credentials never appear in model context, logs, browser persistence, source URLs or events.

## Verification

Complete Add → Test → grant → Enable → real bounded agent read against the chosen endpoint. Test credential redaction, revocation during an active run, unavailable source and an unapproved mutation-shaped capability.

The independent `solar-demo-meter` process and the application negotiated MCP `2025-11-25`. A live Platform Engineer DM used the approved custom read and cited the exact 17.25 kW synthetic `GRID-01` observation. The controlled HTTP/SSE/SDK and Chromium checks verified grants, credential repair, cancellation, scope invalidation and recorded playback. [Verification evidence and commands](../../evidence/sol24/README.md)

The consolidated fixes prove that explicit mutation declarations and malformed timestamps are refused, native cleanup stays inside the transport allowance, and grant loss cancels a pending provider request. An independent exact measurement retains its originating authority when a specialist's derived turn loses access. [Consolidated review fixes and regression proof](../../evidence/sol24/README.md#consolidated-acceptance-review-fixes)

## Blocked by

- #22 — Add and validate a telemetry or weather connector

## Scope boundary

No OAuth UI, connector marketplace, arbitrary browser-launched stdio commands or real external side effects.

## Specification

[Architecture](https://github.com/CJYik/digital_twin_solar_farm/blob/main/architecture.md), sections **D.6–D.9, F.3–F.5**; [project context](https://github.com/CJYik/digital_twin_solar_farm/blob/main/project.md).

Section H is authoritative for hackathon v1. Numerical values remain proposed demo defaults; acceptance checks are untested until implementation evidence is recorded. Implement this end-to-end slice with its relevant API, UI, persisted state and verification; source-research patterns in section G do not add deferred requirements.

`ready-for-agent` means the specification is ready. Work starts only when every blocker is complete.
