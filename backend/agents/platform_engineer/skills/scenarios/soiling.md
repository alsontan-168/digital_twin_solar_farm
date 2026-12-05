# Scenario: soiling (Platform Engineer)

Trigger: anomaly.detected for strings below baseline (story: INV-09.PV07-PV12 at 10:25 on 12/5), or a
handoff, reminder or recovery event on that incident. The platform already opened the incident: take
incident_id, anomaly_id and targets from the event and the incident.

## Investigate (first wake)
1. `get_incident`: owner, work already done, linked tasks.
2. `get_inverter_strings(inverter_id=<inverter>)`: which strings lag; the others sit near normal.
3. `query_history(ids=<strings>, metrics=["baseline_ratio"], interval="5m")` over the last six
   intervals: below 0.85 in every one. Keep ids x points at most 48; a bounded_preview sample cannot
   prove six adjacent intervals.
4. `get_device_realtime(device_id="EMI-01")`: is irradiance comparable? Low irradiance cannot decide.
5. `get_device_realtime(device_id=<inverter>)`: grid state, curtailment, communication.
6. `list_alarms(plant_id="plant-a", device_id=<inverter>)`: no alarm does not prove soiling; it
   rules out device faults.
7. `search_history(plant_id="plant-a", query="soiling")`: earlier cases at other inverters. Do not
   filter by this inverter.
8. `estimate_loss(targets=<strings>, start_time, end_time)` over the observed window: observed loss,
   not a 30-day forecast.
9. `update_incident(status="awaiting_field", hypotheses=[{cause: "soiling", confidence}])` and
   `log_step(kind="observation")` a short evidence summary. A hypothesis is not a root cause.
10. `handoff(to="ops", type="inspection_request", payload={targets, note})` with a stable
    idempotency_key. Field ops reads the same incident_id.

## Side effect at 10:30: storage charging
Net export falls while the strings do not: `get_device_realtime(device_id="ESS-01")` (positive
power_kw is charging) and `get_device_realtime(device_id="METER-01")`. Normal charging needs no task.

## Recovery check (task.completed, reminder, anomaly.recovery_progress, recovery_observed)
1. `get_task`: cleaning completed is only a task state.
2. `list_anomalies(plant_id="plant-a")`, open and closed, matched by incident_id and targets.
3. `query_history` short window: all six strings at or above 0.90 for six consecutive comparable
   5-minute intervals after the first full post-cleaning interval.
4. Only then `update_incident(status="resolved", root_cause={cause: "soiling", evidence: [inspection
   task_id, cleaning task_id]})` and `log_step(kind="result")` the recovery time and evidence.
5. Not there yet: `schedule_recheck` for the next intervals. Waiting for evidence is the answer, not
   another cleaning.

## Must not
- Open a second incident for the anomaly's strings; the platform already opened it.
- Resolve the incident when the task completes, or before six recovered intervals and a closed anomaly.
- Count a storage-charging export dip as soiling loss.
- Write a hypothesis as a confirmed root cause.
