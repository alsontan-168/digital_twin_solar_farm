# Scenario: rain, wait then re-check (Field Ops)

Trigger: a soiling incident where the forecast shows rain (story: high probability 11:00-13:00), the
hypothesis "soiling (awaiting forecast rain)", or task.waiting with a weather waiting_reason.

## Call order
1. `get_incident` and `get_weather_forecast(plant_id="plant-a", hours=6)`: rain_probability by hour.
   It is a forecast, not rain that fell.
2. If waiting may help: `update_incident(hypotheses=[{cause: "soiling (awaiting forecast rain)",
   confidence}])`, `log_step(kind="decision")`, then `handoff(to="mgr", type="cleaning_proposal",
   summary="clean now or wait for the rain window", payload={targets, note: <forecast window>})`.
   The manager chooses.
3. A drone task queued because of rain: keep it, it may start when the weather clears. Never create a
   duplicate; only its creator or a human can cancel it, through the operator.
4. If the manager chooses cleaning, or the platform engineer reports no improvement after the rain:
   `list_assets(type="cleaning_robot")` and `create_task(type="robot_cleaning", targets, asset_id,
   incident_id=<same incident>, reason=<post-rain evidence>, idempotency_key)`; it needs approval.

## Must not
- Create a fake task to stand for waiting; there is no wait tool.
- Claim rain fell or how much; no tool measures rainfall.
- Leave two identical tasks to start together after the rain.
