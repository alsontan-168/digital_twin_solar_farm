# Scenario: rain, wait then re-check (Platform Engineer)

Trigger: a soiling incident where the team chose to wait for forecast rain (hypothesis recorded as
"soiling (awaiting forecast rain)"), a handoff asking you to re-check after the rain window, or the
reminder you set.

## Call order
1. `get_incident` and `get_weather_forecast(plant_id="plant-a", hours=6)`: when the rain window ends.
2. Before the window has passed: `schedule_recheck(incident_id, after_minutes=<to window end plus
   30>, reason="post-rain re-check")`, `log_step` the plan, and stop.
3. After the window: `get_device_realtime(device_id="EMI-01")`. Irradiance too low for comparable
   data: `schedule_recheck` again.
4. `get_inverter_strings(inverter_id=<inverter>)` and a short `query_history` window (baseline_ratio,
   interval 5m) for the soiled strings.
5. Improved: recovery follows the soiling rule (six consecutive comparable intervals at or above 0.90
   and the anomaly closed), then resolve with evidence.
6. Still low (in the story light rain does not remove the soiling): `log_step(kind="observation")`
   that rain did not help, and `handoff(to="ops", type="cleaning_proposal", payload={targets, note})`
   on the same incident so cleaning is proposed again with this evidence.

## Must not
- State how much rain fell; no tool measures rainfall. Judge only by comparable output after rain.
- Treat the forecast as rain that happened, or assume rain fixed the strings.
- Open a new incident; the original one carries the case.
