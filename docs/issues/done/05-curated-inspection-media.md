# SOL-05: Browse a validated inspection-media catalog

**Mode:** AFK

**GitHub:** https://github.com/CJYik/digital_twin_solar_farm/issues/5

**Status:** verified implementation in the worker checkout

**Blocking issue numbers:** 2

<!-- solar-v1:SOL-05 source-sha256:a2837aa871f9aa4f63f63cdab7b1e9dbea25d98734277e21791eea380dc7d818 -->
## What to build

Browse matched RGB/IR inspection evidence with truthful provenance and capture metadata, ready for actual simulated inspections.

**Build phase:** Foundation

## Acceptance criteria

- [x] Create and review 20 neutral-ID paired capture sets: two scene variants for each of the ten D.1 visual states, with RGB wide/detail and IR wide/detail views, totaling 80 image files.
- [x] Provide consistent before/after geometry, healthy neighboring controls, partial cleaning and glare/unusable evidence. Record generated/prerecorded provenance and any asset/license restrictions.
- [x] Validate the public capture schema, asset/ROI mapping, run/time IDs, four views, finite/null radiometry, ranges and delta-temperature arithmetic. Non-radiometric color images cannot acquire measured temperatures from AI guesses.
- [x] Keep visual-state selection keys and fixture manifests private. Public names/tool outputs must not reveal ground-truth fault labels or expected diagnoses.
- [x] Implement capture-time selection/binding from actual simulated physical state and compatible geometry/conditions. Freeze original evidence; a later cleaning changes later captures only. Return unavailable/inconclusive when no compatible media exists.
- [x] Show matching pixels, capture conditions, quality caveats and simulated radiometry labels in the evidence viewer and the Field Ops integration from SOL-02.

## Verification

Validate all 20 sets and 80 referenced assets; inspect matched before/after layouts and null-temperature cases. Attempt an incompatible capture and a hidden-label read; both must fail safely.

[Catalog verification and visual evidence](../../evidence/sol05/README.md) covers all 20 server-selected sets, immutable capture bytes and metadata, run/epoch isolation, withheld private inputs, and byte-identical frames at the external Responses boundary. Chromium exercised the viewer, saved captures, Field Ops streaming and Stop, and the reset and persona boundaries.

## Blocked by

- #2 — Prove real Field Ops vision through Solar MCP

## Scope boundary

These are representative templates, not unique footage of every farm module or proof of broad vision generalization.

## Specification

[Architecture](https://github.com/CJYik/digital_twin_solar_farm/blob/main/architecture.md), sections **D.1, D.9, 3.2, E.5**; [project context](https://github.com/CJYik/digital_twin_solar_farm/blob/main/project.md).

Section H is authoritative for hackathon v1. Numerical values remain proposed demo defaults; acceptance checks are untested until implementation evidence is recorded. Implement this end-to-end slice with its relevant API, UI, persisted state and verification; source-research patterns in section G do not add deferred requirements.

`ready-for-agent` means the specification is ready. Work starts only when every blocker is complete.
