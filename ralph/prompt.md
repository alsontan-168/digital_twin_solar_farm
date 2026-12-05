# SOLAR EXECUTION CONTRACT

Read AGENTS.md and docs/agents/execution.md. GitHub dependencies and coordinator assignment govern selection. Work only on the explicitly assigned issue when dispatched; retain incomplete work as open. The coordinator owns integration and GitHub closure.

# ISSUES

Local issue files from `docs/issues/` are provided at the start of context. Parse them to understand the open issues.

Work on AFK issues only. Do not work on HITL issues.

You have also been passed recent commits. Review them to understand what work has already been completed.

If all AFK tasks are complete, output exactly:

```xml
<promise>NO MORE TASKS</promise>
```

# TASK SELECTION

Pick the explicitly assigned issue, or the highest-priority issue whose blockers are complete when running standalone. Never treat blocked open issues as completed. Prioritize tasks in this order:

1. Critical bugfixes
2. Development infrastructure
3. Tracer bullets for new features
4. Polish and quick wins
5. Refactors

Development infrastructure includes tests, types, fixtures, dev scripts, and other work that makes later feature work safer.

Tracer bullets are tiny end-to-end slices that pass through all relevant layers of the system. Build a tiny working slice first, then expand it.

# EXPLORATION

Before editing:

1. Read the selected issue file.
2. Inspect the smallest relevant part of the codebase.
3. Identify acceptance criteria and the feedback commands.
4. Avoid unrelated cleanup.

# IMPLEMENTATION

Use TDD to complete the task:

1. Red: write or update a failing test for the selected slice.
2. Green: implement the smallest code change that passes the test.
3. Verify the complete vertical behavior; perform justified cleanup only after tests are green.

# FEEDBACK LOOPS

Before committing, run the feedback loops:

- `npm test` (runs the API and browser suites, then lint)
- `npm run typecheck`

For targeted tests, use the test and lint commands in [AGENTS.md](../AGENTS.md).

If the repo uses different commands, infer them from package scripts, docs, or CI config. If a feedback loop fails, use the error output to fix the code and run it again.

# PROGRESS

After completing, record the outcome in the issue file: the failing test, passing commands, acceptance coverage, key decisions and remaining limits or blockers.

Then update `progress.txt`, the short handoff for the next iteration. Replace the lines your work made stale instead of appending a log, and link to the issue file for detail. `npm run lint` fails if it grows past 60 lines or 8 KB. Commit it with the changed code.

# COMMIT

Make a git commit after the task is complete. The commit message must include:

1. Key decisions made
2. Files changed
3. Blockers or notes for next iteration

Do not include unrelated working tree changes.

# THE ISSUE

If the task is complete, move the issue file to that issue folder's `done/` subdirectory.

If the task is not complete, add a note to the issue file with current status, blockers, commands run, and the next concrete step.
