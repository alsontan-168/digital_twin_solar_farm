# SOL-17: Chat with the three agents in Solar Operations

**Mode:** AFK

**GitHub:** https://github.com/CJYik/digital_twin_solar_farm/issues/17

**Status:** verified implementation in the worker checkout

**Blocking issue numbers:** 10

<!-- solar-v1:SOL-17 source-sha256:a2837aa871f9aa4f63f63cdab7b1e9dbea25d98734277e21791eea380dc7d818 -->
## What to build

Use the operations group to ask a role a question, request investigation and see actual named agent findings alongside the farm workflow.

**Build phase:** Collaboration and sources

## Acceptance criteria

- [x] Create one Solar Operations conversation with both demo personas and all three fixed agent IDs. Show membership and a collaboration pane beside the existing map/timeline.
- [x] Route unaddressed messages to Manager, exactly one explicit UI mention to that role and multiple mentions to a Manager-owned discussion task. Validate recipient IDs; ordinary agent prose/mentions do not start other loops.
- [x] Accept messages promptly with stable client_message_id and task IDs, deduplicate retries and deliver real attributed outputs/tool cards through the existing SSE stream.
- [x] Use the same durable task/case service as autonomous investigation. A chat request attaches to an existing matching case; it cannot bypass active case ownership or directly authorize field effects.
- [x] Keep current user requests/unresolved corrections protected outside A.2's rolling 12-message/8,000-token proposed tail, with complete exchanges and explicit scoped history retrieval.
- [x] Persist audience, actor, farm/wall timestamps and revisions. Runtime alone authors agent speakers; reconnect cannot restart completed work.
- [x] Until SOL-19 enables consultations, joint-discussion requests must show that capability as pending/unavailable rather than fabricate specialist replies.

## Verification

Send unaddressed, single-mentioned, duplicate and case-linked messages; inspect real routed runs and speaker attribution. Assert no loop on an agent's passive post or on reconnect.

## Blocked by

- #10 — Finish dirty-panel detection through verified cleaning recovery

## Scope boundary

Peer consultations and individual DMs arrive in their own slices.

## Specification

[Architecture](https://github.com/CJYik/digital_twin_solar_farm/blob/main/architecture.md), sections **C.1–C.2, F.2–F.5, 1.3–3.3**; [project context](https://github.com/CJYik/digital_twin_solar_farm/blob/main/project.md).

Section H is authoritative for hackathon v1. Numerical values remain proposed demo defaults; acceptance checks are untested until implementation evidence is recorded. Implement this end-to-end slice with its relevant API, UI, persisted state and verification; source-research patterns in section G do not add deferred requirements.

`ready-for-agent` means the specification is ready. Work starts only when every blocker is complete.

## Evidence

The browser received separately attributed replies from all three agents through the local CLI Proxy. The approved case/SSE and SDK/MCP checks exercised routing, effect refusals, case ownership, correction retention and replay isolation. The tested implementation is `7b0146f820543b80ed2eea03cd6174d614103f3a`. [SOL-17 verification and receipts](../../evidence/sol17/README.md)

The tested review fixes are in `2756ddcce360ebaeed0a684ba37ead0780b28ef0`. Investigate reports the actual case assignment, and the browser reconciles older loaded replies through SSE and reconnect. [Targeted review fix evidence](../../evidence/sol17/review-ce08a9a.md)
