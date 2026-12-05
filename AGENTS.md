# Solar Farm Agents

[Section J of the architecture](docs/architecture.md#j-platform-integration) defines the current build on the Virtual Solar Farm platform. [Section H](docs/architecture.md#h-hackathon-v1-build-cut-and-deferred-hardening) is the v1 history, and H.2 is deferred. Section G is background research.

## Hard rules

- Keep provider and source credentials in local, git-ignored storage and out of logs.
- Use the model endpoint configured in the git-ignored `.env` for real agent and vision checks. When pixel delivery is required, verify that the model received the image. Record capability failures as blockers.
- Preserve user edits and media. In the coordinator’s original workspace, read only untracked references explicitly named in the task.
- Remove a worktree only after its changes are merged and its worker has settled.

## Issue work

- Workers: read the assigned issue in `docs/issues/` and the architecture sections it cites, then deliver one verifiable vertical slice with the [Ralph TDD workflow](ralph/prompt.md).
- Every code handoff requires passing tests followed by passing lint. The npm test commands run lint automatically. After invoking pytest or an app's tests directly, run `npm run lint` from the repository root.
- `npm run typecheck` checks Python only. The pre-commit hook and CI enforce lint and typecheck. `.basedpyright/baseline.json` lists legacy type errors and may only shrink.
- The operator UI is Helio (`helio/`), served by the gateway in `command-centre/`. For UI work, follow `docs/design.md`.
