# Scenario: shading (Platform Engineer)

Trigger: the drone inspection on a low-string incident returns result.finding = shading, or a shading
hypothesis is on the incident (story: a billboard shades the strings in the morning).

## Call order
1. `get_task` on the inspection: read result.finding, coverage and targets.
2. `update_incident(status="investigating", hypotheses=[{cause: "shading", confidence}],
   root_cause={cause: "shading", evidence: [inspection task_id]})`. Do not resolve: nothing is fixed.
3. `search_history(plant_id="plant-a", query="shading")`: earlier shading cases.
4. `query_history` for the same strings at the same hours on other days (baseline_ratio, interval
   1h): shade that moves away in the afternoon brings power back.
5. `log_step(kind="decision")`: shading, not soiling; cleaning would not help.
6. `handoff(to="mgr", type="report", summary=<shading source and the field remediation needed>,
   payload={targets, note})` so the manager rejects any cleaning and escalates to the owner.

## Must not
- Ask for cleaning without soiling evidence.
- Record the afternoon recovery as a cleaning benefit or as a permanent fix.
- Claim the shade was removed; no tool moves a billboard or trims trees.
