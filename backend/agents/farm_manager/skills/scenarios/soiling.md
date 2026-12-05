# Scenario: soiling (Farm Manager)

Trigger: approval.requested with approver_role mgr for a robot_cleaning task, a cleaning_proposal
handoff, or a critical alarm on the incident.

## Approval
1. `list_approvals(status="pending")`: find the approval whose subject and task_id match this
   incident. Decide by approval_id, never by task_id, and never the wrong one.
2. `get_task` and `get_incident`: reason, the completed inspection and its finding, targets, cost.
   `estimate_loss` if the loss evidence is missing.
3. Read the approval's cost, benefit (projected_30d_benefit, horizon_days, payback_days, assumptions)
   and approver_role. You may approve only when cost is at most RM300 AND projected_30d_benefit is at
   least the cost AND a completed inspection found soiling.
4. `decide_approval(approval_id, decision="approve" or "reject", comment=<one-line reason>)`.
5. Over the limit, benefit below cost, or evidence missing: do not decide.
   `log_step(kind="decision")` why, and leave it to the human. Never decide a human-only approval.
6. `log_step(kind="decision")` what you decided. Once approved the platform starts the task; it may
   still queue for weather.

## Afterwards
- Cleaning completed is not recovery. The incident resolves only after the platform engineer sees all
  six strings at or above 0.90 for six consecutive comparable intervals and the anomaly closes.
- The projected benefit is a forecast with weather and loss assumptions, not guaranteed revenue.
  Quote the approval's own numbers; never a remembered figure.

## Must not
- Approve or retry an expired approval (120 simulated minutes); ask field ops for a fresh proposal.
- Approve cleaning without a completed inspection that found soiling.
- Decide by cost alone.
- Resolve the incident when the cleaning task completes.
