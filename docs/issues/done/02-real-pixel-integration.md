# SOL-02: Prove real Field Ops vision through Solar MCP

**Mode:** AFK

**GitHub:** https://github.com/CJYik/digital_twin_solar_farm/issues/2

**Status:** review fixes and combined replay verified, awaiting coordinator acceptance

**Blocking issue numbers:** 1

<!-- solar-v1:SOL-02 source-sha256:a2837aa871f9aa4f63f63cdab7b1e9dbea25d98734277e21791eea380dc7d818 -->
## What to build

Select two visibly different inspection fixtures and watch a real streamed Field Ops run describe the actual selected images through the intended Solar MCP integration.

**Build phase:** Foundation

## Acceptance criteria

- [x] Pin compatible released Agents SDK and MCP dependencies. Start the internal Streamable HTTP MCP service with its host lifecycle, connect only after readiness and drain/cancel clients on shutdown.
- [x] Introduce the Field Ops role, authored soul and restricted read-only tool surface. Bind trusted workspace/role/task scope server-side; a model-supplied agent ID cannot grant access.
- [x] Use neutral fixture IDs and actual RGB/IR image content, with safe metadata. Persist the selected evidence IDs and display the same pixels and attributed streamed observations in the browser.
- [x] Capture model-input/adapter evidence that pixels and correct media types reach Runner.run_streamed. Demonstrate an observation distinguishable between fixtures that cannot be inferred from filenames or metadata.
- [x] Verify whether an artifact adapter is required. Native MCP image output reached both live model requests with the authorized frame bytes and corresponding tool/evidence IDs and usage.
- [x] Apply bounded prompts, finite request/root timeouts, Stop, usage recording and explicit missing-image failures from the first live call. A text-only answer does not pass the integration gate.

## Verification

Run the two-fixture experiment with real model calls and save versioned, sanitized traces plus UI evidence. Report failures honestly; this proves transport, not diagnostic accuracy.

Both live browser runs delivered the selected JPEG and PNG through the Solar MCP tool output. Field Ops identified different markings, colors and locations in each pair. The [versioned live evidence](../../evidence/sol02/README.md) includes both browser screenshots, request receipts and usage. The [worker progress](../../../progress.txt) records the verification commands and limits.

## Blocked by

- #1 — Inspect the canonical farm in the browser

## Scope boundary

The complete 20-set media pool and autonomous drone jobs belong to later issues.

The Field Ops run is a standalone fixture proof. Simulation Reset creates a new replay run and epoch, while the fixture observation stays with its original Field Ops run.

## Specification

[Architecture](https://github.com/CJYik/digital_twin_solar_farm/blob/main/architecture.md), sections **3.1–3.4, A.2–A.3, B.1–B.3, D.6, D.9, H.1**; [project context](https://github.com/CJYik/digital_twin_solar_farm/blob/main/project.md).

Section H is authoritative for hackathon v1. Numerical values remain proposed demo defaults; acceptance checks are untested until implementation evidence is recorded. Implement this end-to-end slice with its relevant API, UI, persisted state and verification; source-research patterns in section G do not add deferred requirements.

`ready-for-agent` means the specification is ready. Work starts only when every blocker is complete.
