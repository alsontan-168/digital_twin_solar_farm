# SOL-23: Import inspection footage as scoped, truthful evidence

**Mode:** AFK

**GitHub:** https://github.com/CJYik/digital_twin_solar_farm/issues/23

**Status:** done

**Blocking issue numbers:** 5, 22

<!-- solar-v1:SOL-23 source-sha256:a2837aa871f9aa4f63f63cdab7b1e9dbea25d98734277e21791eea380dc7d818 -->
## What to build

Upload prerecorded/generated inspection frames or a supported video, map them to assets/capture conditions and let authorized Field Ops analysis use the selected pixels.

**Build phase:** Collaboration and sources

## Acceptance criteria

- [x] Extend the connector setup with bounded media uploads, supported formats/limits and asset/capture/ROI/provenance mapping. Preview selected frames and actionable validation errors before enabling access.
- [x] For supported video, extract a bounded selected-frame set with capture offsets and retained source reference; explicitly reject unsupported formats rather than silently treating text/filenames as images.
- [x] Reuse the capture/radiometry validator and image transport proof: resolve authorized artifact IDs, preserve RGB/IR roles/geometry and null unsupported temperatures.
- [x] Distinguish uploaded snapshot evidence from capture-time simulator templates; imports do not rewrite hidden fixture state, fabricate matching after-images or imply a real drone flew.
- [x] Enforce persona/source/role checks for thumbnails, original artifacts, selected-frame tools and model input. Disable/remove revokes access while retaining permitted historical provenance.
- [x] Show actual uploaded evidence and a real Field Ops observation with caveats in the case/conversation UI.

## Verification

The [SOL-23 evidence](../../evidence/sol23/README.md) covers the frame-set and clip import, exact model input, scoped revocation, invalid metadata and unavailable radiometry. [Operator setup](../../inspection-snapshots.md)

## Blocked by

- #5 — Browse a validated inspection-media catalog
- #22 — Add and validate a telemetry or weather connector

## Scope boundary

No arbitrary filesystem browsing, unlimited video ingestion or new fault-classification model.

## Specification

[Architecture](https://github.com/CJYik/digital_twin_solar_farm/blob/main/architecture.md), sections **D.1, D.7–D.9, 3.4, F.2–F.3**; [project context](https://github.com/CJYik/digital_twin_solar_farm/blob/main/project.md).

Section H is authoritative for hackathon v1. Numerical values remain proposed demo defaults; acceptance checks are untested until implementation evidence is recorded. Implement this end-to-end slice with its relevant API, UI, persisted state and verification; source-research patterns in section G do not add deferred requirements.

`ready-for-agent` means the specification is ready. Work starts only when every blocker is complete.
