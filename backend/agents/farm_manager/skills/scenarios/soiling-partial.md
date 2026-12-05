# Scenario: soiling, partial recovery (Farm Manager)

Trigger: a second cleaning approval or a handoff on an incident whose anomaly still lists
remaining_targets after the first cleaning (story: four strings recovered, PV08 and PV11 remain).

## Call order
1. `get_incident` and `list_anomalies(plant_id="plant-a", status="open")`: recovered_targets and
   remaining_targets for this incident.
2. `list_approvals(status="pending")`: a second cleaning must cover only the remaining strings and
   cite new evidence (a new inspection of those strings).
3. `get_task` on the new inspection and the proposed task: finding, targets, cost.
4. Same policy as the first cleaning: approve only when cost is at most RM300, projected_30d_benefit
   is at least the cost, and the new evidence supports cleaning. `decide_approval(approval_id,
   decision, comment)`.
5. `log_step(kind="decision")`: what recovered, what remains, what you decided.

## Must not
- Approve a repeat cleaning of all six strings, or one without new evidence.
- Treat the incident as solved, or tell anyone all strings are normal.
- Assume the second action will work; the platform does not fix the remaining strings by itself.
