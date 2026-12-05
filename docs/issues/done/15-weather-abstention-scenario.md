# SOL-15: Explain a weather drop without unnecessary maintenance

**Mode:** AFK

**GitHub:** https://github.com/CJYik/digital_twin_solar_farm/issues/15

**Status:** done

**Blocking issue numbers:** 12

<!-- solar-v1:SOL-15 source-sha256:a2837aa871f9aa4f63f63cdab7b1e9dbea25d98734277e21791eea380dc7d818 -->
## What to build

Investigate a visible farm-wide production drop, establish whether weather explains it and close a supported non-fault case without dispatching unnecessary cleaning.

**Build phase:** Four scenarios

## Acceptance criteria

- [x] Add the weather scenario/playbook and visible operator 'investigate this drop' request. Do not inject a hidden healthy answer into the agent prompt.
- [x] Use independent irradiance references, aligned normalized output, controller limits and contradictory evidence to assess the drop; healthy cloud behavior alone must not trigger per-block agent storms.
- [x] Reuse one weather episode/case, preserve any localized concurrent fault and expose the underlying time-series/evidence in the map/timeline.
- [x] Implement the separate deterministic non-fault closure gate: consistent normalized performance, trusted references, no contradictory fault evidence and required follow-up.
- [x] Platform explains the gate; Manager makes a supported wait/closure decision. Uncertain references or incomplete follow-up remain inconclusive, not a forced weather diagnosis.
- [x] Reuse evaluation and recording to show avoided action costs separately from simulated recovered energy.

## Verification

Run a real visible weather investigation and deterministic ordinary-cloud, cloud-plus-local-fault and untrusted-reference variants. Assert no unnecessary job and no false non-fault closure.

## Blocked by

- #12 — Measure and replay the first real soiling run

## Scope boundary

Weather explanation does not prove every possible equipment fault absent.

## Specification

[Architecture](https://github.com/CJYik/digital_twin_solar_farm/blob/main/architecture.md), sections **2, D.2–D.4, E.1, H.3**; [project context](https://github.com/CJYik/digital_twin_solar_farm/blob/main/project.md).

Section H is authoritative for hackathon v1. Numerical values remain proposed demo defaults; acceptance checks are untested until implementation evidence is recorded. Implement this end-to-end slice with its relevant API, UI, persisted state and verification; source-research patterns in section G do not add deferred requirements.

`ready-for-agent` means the specification is ready. Work starts only when every blocker is complete.

## Evidence

[Acceptance mapping, recorded CLI Proxy receipts and commands](../../evidence/sol15/README.md). The merged application was tested at `5a1fa799ad447e29d7e95e47fac966b20a97933d`. The final proof assertions are in `954cbcc76e000816a9d408a143d5cf8d47e8bcab`. The coordinator owns acceptance review, integration and GitHub closure.

The consolidated implementation after the single acceptance review is `abc16accb55cd7952cca004516cace910d397454`, with final tested fixture assertions at `228901693afe5d50615efa5f1c201ac1202bd65a`. [Review fixes and final verification](../../evidence/sol15/README.md#consolidated-fixes-after-the-single-acceptance-review).
