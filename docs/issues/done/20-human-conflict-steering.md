# SOL-20: Resolve conflicting human instructions and control active work

**Mode:** AFK

**GitHub:** https://github.com/CJYik/digital_twin_solar_farm/issues/20

**Status:** locally verified after consolidated acceptance fixes

**Blocking issue numbers:** 18

<!-- solar-v1:SOL-20 source-sha256:a2837aa871f9aa4f63f63cdab7b1e9dbea25d98734277e21791eea380dc7d818 -->
## What to build

When Alice and Bob give conflicting directions, the case pauses affected new actions and makes the unresolved decision visible until the designated operator explicitly settles it.

**Build phase:** Collaboration and sources

## Acceptance criteria

- [x] Route competing group/DM instructions to the same case, retain both authors/requests and set an instruction-conflict hold. The latest message cannot silently win.
- [x] Provide pending/answered/cancelled operator requests with reasons/options and linked instructions. Only Operator Alice resolves conflicts or raises caps; ordinary authorized simulated work remains autonomous.
- [x] Let either demo persona Stop immediately, bypassing queued work and cancelling descendants. Preserve committed effects and prevent future dispatch/late commits.
- [x] Keep Stop, conflict, budget, repeated-failure and evidence holds independent, each with a clearing condition. A conflict decision does not clear user Stop; explicit authorized Resume must check all holds and remaining budgets.
- [x] Expose steering acknowledgement at a safe model/tool boundary, stale-version errors and honest blocked/partial states. Scenario Pause is distinct from Stop and neither reconnect nor a timer restarts stopped work.
- [x] Use version-checked commands and retain an auditable operator decision/assignment revision across agents.

## Verification

Have Bob request clean and Alice request wait for the same case; test explicit conflict resolution plus Stop/Resume in both orders, steering during a tool request and an old result arriving after Stop.

The initial combined application passed 11 focused and 137 affected backend tests. Eight controlled browser checks passed across the combined run and the scoped inverter Stop retry. The consolidated fixes passed the selected steering and SOL-25 restart regressions across the combined runs and the scoped follow-up. Chromium verified the two-identity conflict, inherited inverter Stop and restart. Generated API, TypeScript, build, lock and lint checks passed. [Verification evidence and exact commands](../../evidence/sol20/README.md)

## Blocked by

- #18 — Use scoped agent DMs with the Alice/Bob demo personas

## Scope boundary

No reminder/expiry/reissue timers and no production identity claim.

## Specification

[Architecture](https://github.com/CJYik/digital_twin_solar_farm/blob/main/architecture.md), sections **B.5, C.5, D.2, E.1–E.2, F.2–F.5**; [project context](https://github.com/CJYik/digital_twin_solar_farm/blob/main/project.md).

Section H is authoritative for hackathon v1. Numerical values remain proposed demo defaults; acceptance checks are untested until implementation evidence is recorded. Implement this end-to-end slice with its relevant API, UI, persisted state and verification; source-research patterns in section G do not add deferred requirements.

`ready-for-agent` means the specification is ready. Work starts only when every blocker is complete.
