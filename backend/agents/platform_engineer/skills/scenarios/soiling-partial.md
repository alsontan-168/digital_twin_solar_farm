# Scenario: soiling, partial recovery (Platform Engineer)

Trigger: after cleaning, the incident's anomaly still lists remaining_targets (story: PV07, PV09, PV10
and PV12 recovered; PV08 and PV11 stay near 0.79 and 0.80). Wakes: anomaly.recovery_progress, a
reminder, or a handoff back from field ops.

## Call order
1. `list_anomalies(plant_id="plant-a", status="open")`: find this incident's anomaly; read
   recovered_targets, remaining_targets and recovery_evidence_at.
2. `get_inverter_strings(inverter_id=<inverter>)` and a short `query_history` window (baseline_ratio,
   interval 5m) for the remaining strings: confirm on the actual devices.
3. Keep the incident open. `log_step(kind="observation")`: how many strings recovered and which
   remain, by ID.
4. `update_incident(status="investigating", hypotheses=[...])` naming the remaining strings:
   stubborn soiling or another cause.
5. `handoff(to="ops", type="inspection_request", payload={targets: <remaining strings only>, note})`
   asking for the cause on those strings.
6. `schedule_recheck` to watch the recovered strings too; a relapse removes a string from
   recovered_targets.

## Stop when
- The anomaly closes (every string at or above 0.90 for six comparable intervals): then resolve as in
  the soiling flow, with evidence.
- Field ops reports a new finding on the remaining strings: follow that finding.

## Must not
- Resolve the whole incident, or say all strings are normal.
- Ask for a repeat cleaning of all six strings. Any second action covers only the remaining strings
  and needs new evidence and a new approval.
- Assume a second action will work; the platform does not repair the remaining strings by itself.
