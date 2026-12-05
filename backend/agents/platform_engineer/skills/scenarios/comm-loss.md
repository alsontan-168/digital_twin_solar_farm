# Scenario: communication loss (Platform Engineer)

Trigger: a communication alarm (story: INV-03 "Device Communication Interrupted"), or an inverter whose
fields are null while the meter and other devices still report.

## Call order
1. `list_alarms(plant_id="plant-a", device_id=<inverter>)`: alarm, raised time, cause.
2. `get_device_realtime(device_id=<inverter>)`: which fields are null, as_of, data_age_s.
3. `query_history(ids=[<inverter>], metrics=["ac_power_kw"], interval="5m")`: mark where the null
   window starts and ends. A null value is unknown, never 0.
4. `get_device_realtime(device_id="METER-01")`, `get_plant_status(plant_id="plant-a")` and the other
   inverters: does plant export support a real outage, or only missing data?
5. `update_incident(status="investigating", hypotheses=[{cause: "communication loss", confidence}])`
   and `log_step(kind="observation")`: communication or acquisition fault, generation unknown.
6. `schedule_recheck` until data returns. Then re-read realtime, data_age_s and comparable history,
   and update the incident with what the restored data shows.

## Must not
- Fill null as 0, or estimate a loss from the null window.
- Ask for inspection or cleaning for soiling because of missing data.
- Claim a logger restart or any repair; no such tool exists. The data returned because the gap ended.
