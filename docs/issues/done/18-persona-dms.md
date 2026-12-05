# SOL-18: Use scoped agent DMs with the Alice/Bob demo personas

**Mode:** AFK

**GitHub:** https://github.com/CJYik/digital_twin_solar_farm/issues/18

**Status:** verified implementation and consolidated acceptance fixes in the worker checkout

**Blocking issue numbers:** 17

<!-- solar-v1:SOL-18 source-sha256:a2837aa871f9aa4f63f63cdab7b1e9dbea25d98734277e21791eea380dc7d818 -->
## What to build

Switch demo personas and talk privately within that persona's agent DMs while maintaining correct transcript, evidence and event scoping.

**Build phase:** Collaboration and sources

## Acceptance criteria

- [x] Create separate persona/role DMs and preserve addressed-agent ownership of the answer. Route longer investigation requests into the shared case workflow while keeping unrelated conversation private.
- [x] Validate the fixed persona IDs in the backend and filter every message, case-linked private artifact, history search and SSE event by its permitted audience/source scope.
- [x] Switching persona closes the old stream and clears cached DM/evidence views before fetching the new snapshot. A forged agent speaker or foreign-persona conversation request is rejected.
- [x] Implement minimal attributed operational-fact promotion with a visible notice, scope/time/revision and operator-reported status. Shared provenance must not expose the original private transcript/attachment.
- [x] Keep speculative, conflicting, explicitly private or ambiguous material scoped; treat action commands as commands rather than factual memory. Corrections supersede shared facts and invalidate dependent checkpoints.
- [x] Label the selector as demo identity: anyone admitted to the demo can choose Alice, so these filters are not secure production authentication/privacy.

## Verification

Use Alice and Bob in two browser sessions to verify DM, API, SSE and artifact filtering, persona-switch cache clearing and crew availability promotion. The controlled browser sessions and real CLI Proxy DM passed. [Verification evidence](../../evidence/sol18/README.md)

## Blocked by

- #17 — Chat with the three agents in Solar Operations

## Scope boundary

No production login/RBAC/session system; actual read-only peer delegation is SOL-19.

## Specification

[Architecture](https://github.com/CJYik/digital_twin_solar_farm/blob/main/architecture.md), sections **A.2, A.5, C.3–C.4, E.5, F.3–F.5**; [project context](https://github.com/CJYik/digital_twin_solar_farm/blob/main/project.md).

Section H is authoritative for hackathon v1. Numerical values remain proposed demo defaults; acceptance checks are untested until implementation evidence is recorded. Implement this end-to-end slice with its relevant API, UI, persisted state and verification; source-research patterns in section G do not add deferred requirements.

`ready-for-agent` means the specification is ready. Work starts only when every blocker is complete.
