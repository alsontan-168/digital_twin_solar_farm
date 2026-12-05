# Scenario: shading (Field Ops)

Trigger: the drone inspection on a low-string incident completes with result.finding = shading.

## Call order
1. `get_task`: read result.finding, coverage and targets.
2. Do not propose cleaning. `update_incident(hypotheses=[{cause: "shading", confidence}])` and
   `log_step(kind="observation")` the finding with the inspection task_id.
3. `search_history(plant_id="plant-a", query="shading")` for earlier cases and what was done.
4. `handoff(to="pe", type="inspection_request", summary="inspection found shading", payload={targets,
   task_ids: [inspection task_id], note})`: the platform engineer confirms and escalates.
5. If a cleaning task for this incident is already pending_approval, also `handoff(to="mgr",
   type="report", summary="inspection found shading; reject the cleaning", payload={task_ids})`.

## Must not
- Create a cleaning task without soiling evidence.
- Treat the afternoon power return as a fix; the shade moved, it was not removed.
- Claim the billboard was moved or trees trimmed; no tool does that.
