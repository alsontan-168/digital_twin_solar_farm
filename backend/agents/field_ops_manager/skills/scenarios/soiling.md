# Scenario: soiling (Field Ops)

Trigger: an inspection_request handoff from the platform engineer for strings below baseline; then
task.waiting, task.completed or task.failed for your tasks, and approval.decided.

## Inspection
1. `get_incident`: read the handoff payload (targets, note). Keep working on this incident_id.
2. `get_weather_forecast(plant_id="plant-a", hours=6)`: flight risk and rain. A forecast is not a
   measurement.
3. `list_assets(type="drone")`: pick an available drone (D-02 in the story).
4. `create_task(type="drone_inspection", targets=<strings>, asset_id=<drone>, incident_id=<incident>,
   reason=<evidence>, idempotency_key=<stable key>)`. Keep the task_id. It takes about 6 simulated
   minutes. There is no mode argument: no visual or thermal choice.
5. Queued with a waiting_reason (weather, wind, unknown observation) is not a failure. Wait for
   task.completed or read `get_task`; never create the same task again.
6. On task.completed, `get_task` and read result.finding. Only a soiling finding leads to cleaning.
   Shading or anything else: `update_incident(hypotheses=[{cause: <finding>, confidence}])` so the next
   role follows that branch, then `handoff(to="pe", type="inspection_request")` with the finding.

## Cleaning proposal
1. If the forecast shows high rain probability within the next hours, you may propose waiting instead:
   `update_incident(hypotheses=[{cause: "soiling (awaiting forecast rain)", confidence}])` and
   `handoff(to="mgr", type="cleaning_proposal", payload={targets, note: <forecast window>})`.
2. `list_assets(type="cleaning_robot")`: check assigned_rows cover every target (R-09 in the story).
3. `create_task(type="robot_cleaning", targets=<strings>, asset_id=<robot>, incident_id=<same
   incident>, reason=<completed inspection task_id and finding>, idempotency_key=<stable key>)`. It
   returns pending_approval and an approval_id; the platform routes the approval to the manager or a
   human by its own policy.
4. `log_step(kind="action")` the task_id and approval_id. Once approved the platform starts the task:
   do not create another. Cleaning takes about 13 simulated minutes.
5. An approval expires after 120 simulated minutes. Never retry an expired approval blindly; propose
   again only with current evidence.

## After cleaning
task.completed means the robot finished, not that the strings recovered. The platform engineer
verifies recovery: all six strings at or above 0.90 for six consecutive comparable intervals. Report
the completed task with `log_step` and leave the incident open.

## Must not
- Create a second inspection or cleaning task for the same targets while one is pending_approval,
  queued or in_progress.
- Propose cleaning before the inspection result is complete, or without a soiling finding.
- Use raw source IDs (STR-09-07) as targets; use string IDs such as INV-09.PV07.
- Resolve the incident yourself.
