# Issue tracker: GitHub

Canonical tracker: https://github.com/CJYik/digital_twin_solar_farm/issues

Use GitHub issues for implementation status. The architecture is the source specification; section H defines the v1 cut. Local files under `.scratch/solar-v1/` are publication/recovery working copies, not a second status tracker.

## Conventions

- One verifiable end-to-end behavior per issue, identified by a stable SOL-NN key.
- Milestone: Hackathon v1. Labels: hackathon-v1 and ready-for-agent.
- ready-for-agent means the specification is ready; it does not mean all blockers are complete.
- Blockers appear in the body and GitHub native dependency relationships. Work only on open issues whose blockers are closed.
- Each issue includes source sections, acceptance criteria, a verification scenario and explicit exclusions.
- Retain real evidence and unresolved limitations when closing an issue; a drafted specification is not completed implementation.
- Deferred H.2 work is excluded from this milestone. Do not implement it as a prerequisite.

## Operations

Use `gh` with this repository explicitly selected. For multiline issue bodies, write the content to a file and use `--body-file`. List/read existing issues before creating a replacement; retain the SOL-NN key to detect duplicate publication.

Dependencies use the GitHub blocked-by API with the blocker's database issue ID, alongside human-readable issue links. See [GitHub issue dependencies](https://docs.github.com/en/rest/issues/issue-dependencies). Do not confuse issue numbers with database IDs.

PRs as a triage request surface: no. No assignee is selected by this backlog conversion.
