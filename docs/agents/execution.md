# Autonomous v1 execution

The user authorized an orchestrator to complete the GitHub v1 backlog, dispatch unblocked work in parallel, use Ralph iterations and TDD, and use GPT-6.2 Sol / high / fast for workers. Workers report any of these settings that were unavailable. Each issue is an AFK implementation task unless an actual human-only requirement is discovered. A missing prerequisite is a blocker, not permission to weaken acceptance criteria.

## Test boundaries

The published issues already specify these public seams and their verification scenarios. The user authorized their implementation with TDD; use those existing contracts without reopening routine test-boundary approval:

| Seam | Observable behavior |
| --- | --- |
| Browser workflows | Map/drill-down, evidence, collaboration, controls, connectors, accessibility and reconnect behavior |
| HTTP and SSE | Typed commands, queries, identity/scope, revisions, idempotency, persisted events and replay |
| Agent and MCP tool interfaces | Authorized reads/actions, actual image input, bounded execution, delegation and truthful results |
| Public simulator/numerical services | Seeded physics, clock, quotes/effects, detection, economic comparison and preregistered recovery verdicts |

For each slice, identify the applicable public seam in the issue file, write one failing behavioral test, run it red, implement the smallest working change and run it green. Continue vertically. Test through interfaces; use known independent expected results, not assertions that repeat the implementation. Mock only external providers, time/randomness or other system boundaries. Required real-provider/vision integration checks still need actual runs.

Run the targeted tests, affected typechecks/builds and relevant integration checks. Follow the test run with the lint check in [AGENTS.md](../../AGENTS.md) and include both results in the worker handoff. Retain failures and partial results. Cleanup/refactoring follows a green slice and must preserve behavior.

## Ralph and orchestration

The coordinator maintains a durable Orca Run and the GitHub dependency frontier. It dispatches a fresh worker context per issue and reads the worker's evidence before integration. GitHub is canonical; the tracked `docs/issues/` files are the per-iteration Ralph input, and completed mirrors move into `docs/issues/done/`.

`ralph/once.sh` and `ralph/afk.sh` are standalone equivalents adapted from the installed Ralph skill. Do not run a competing standalone issue-selection loop while this coordinator has active workers. Orca supervision supplies the fresh worker iteration and wakes the coordinator on completion; no polling daemon consumes its mailbox.

Only dispatch an issue whose GitHub blockers are closed and whose required code is integrated. Use isolated nested worktrees for concurrent implementation, at most three implementation workers initially. Read-only preflight/review work can run alongside them within the available concurrency. Separate working copies do not replace integration review.

Workers may install project dependencies and run tests, implement their assigned scope and make local commits. They report red/green commands, acceptance coverage, any live integration evidence, touched files and commit SHA. They do not independently close GitHub issues, change the architecture's scope, or start another backlog issue.

Use one focused review pass per issue, with one reviewer for future issues. Consolidate its findings into one fix task. The implementation worker proves fixes with targeted regressions and required affected checks; the coordinator checks that evidence and proceeds to integration without another reviewer round. SOL-10 has already used its review pass. Repeat a failed check after fixing its cause, but do not repeat passed suites without a code change or specific evidence gap.

After acceptance, the coordinator integrates completed commits, pushes the result and closes the corresponding GitHub issue with evidence. Resolve integration conflicts and run checks affected by the merge. Then recompute the unblocked frontier and dispatch the next independent issues. Preserve already-running work when new user messages steer the task.

## Completion and blockers

An issue is complete only when all its acceptance criteria are satisfied. Distinguish deterministic tests, mocked provider tests and real model/vision evidence. A local API proxy may satisfy real calls if the required interface and image transport are actually demonstrated; its availability is not itself proof.

Record external blockers and keep pursuing independent ready work. Do not mark the run complete or emit the Ralph completion promise until every v1 issue is integrated, verified and closed. User cancellation/paused work and real credential or platform restrictions remain explicit.
