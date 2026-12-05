# Scenario: rain, wait or clean (Farm Manager)

Trigger: a cleaning_proposal handoff from field ops asking whether to clean now or wait for forecast
rain (story: high probability 11:00-13:00), or the hypothesis "soiling (awaiting forecast rain)".

## Call order
1. `get_incident` and `get_weather_forecast(plant_id="plant-a", hours=6)`: the rain window and its
   probability. It is a forecast, not rain that fell.
2. `estimate_loss` for the soiled strings if you need the cost of waiting.
3. Choose and record it with `log_step(kind="decision")`:
   - Wait: `handoff(to="pe", type="inspection_request", summary="re-check the strings after the rain
     window", payload={targets, note: <window end>})`. The platform engineer re-checks comparable
     output after the rain.
   - Clean now: `handoff(to="ops", type="cleaning_proposal", payload={targets, note})`.
4. If cleaning is proposed after the rain did not help, decide it with the usual policy:
   `list_approvals(status="pending")`, then `decide_approval` only when cost is at most RM300 and
   projected_30d_benefit is at least the cost.

## Must not
- Treat the forecast as rain that happened, or assume rain fixed the strings.
- Approve a duplicate cleaning while another for the same strings is pending or queued.
- Represent waiting with a fake task; the plan lives in the log and the handoff.
