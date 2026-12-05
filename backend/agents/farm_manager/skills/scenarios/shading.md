# Scenario: shading (Farm Manager)

Trigger: a handoff saying the inspection found shading (story: a billboard), or a cleaning approval on
an incident whose finding is shading.

## Call order
1. `get_incident` and `get_task` on the inspection: confirm result.finding = shading.
2. `list_approvals(status="pending")`: reject any cleaning for this incident with
   `decide_approval(approval_id, decision="reject", comment="inspection found shading, not soiling")`.
3. `search_history(plant_id="plant-a", query="shading")` for earlier cases.
4. `log_step(kind="decision")`: shading confirmed, cleaning rejected, field remediation (billboard or
   vegetation) needed from the owner.
5. `update_incident(status="awaiting_field", assignee="mgr")` so the open case stays visible to the
   human owner, and reply with the escalation summary.

## Must not
- Approve cleaning without soiling evidence.
- Report the afternoon power return as a fix; the shade moved, it was not removed.
- Claim the remediation was done; no tool moves a billboard or trims trees.
