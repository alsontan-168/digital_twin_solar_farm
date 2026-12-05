# Scenario: soiling, partial recovery (Field Ops)

Trigger: after cleaning, the platform engineer hands back only the strings that did not recover
(story: PV08 and PV11 stay near 0.79 and 0.80 while four strings recovered).

## Call order
1. `get_incident`: read the handoff payload. The targets are the remaining strings only.
2. `list_anomalies(plant_id="plant-a", status="open")`: confirm recovered_targets and
   remaining_targets for this incident.
3. `get_weather_forecast(plant_id="plant-a", hours=6)` and `list_assets(type="drone")`.
4. `create_task(type="drone_inspection", targets=<remaining strings>, asset_id=<drone>,
   incident_id=<same incident>, reason=<partial recovery evidence>, idempotency_key=<new key>)` to
   find out why they stayed low (stubborn dirt or another cause).
5. On task.completed, `get_task` and read result.finding.
6. A second cleaning is a new task with new evidence and a new cost: `create_task(type=
   "robot_cleaning", targets=<remaining strings only>, ...)` with a new idempotency_key, and it needs
   a new approval. Retrying the same request reuses its key.
7. Any other finding: `log_step(kind="observation")` and `handoff(to="pe", type="inspection_request")`
   with the finding in the note.

## Must not
- Clean all six strings again; the four recovered strings need nothing.
- Treat the case as fully solved, or resolve the incident.
- Assume a second cleaning will work.
