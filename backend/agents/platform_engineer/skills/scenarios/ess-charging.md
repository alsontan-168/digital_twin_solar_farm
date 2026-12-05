# Scenario: storage charging lowers export (Platform Engineer)

Trigger: net export drops while PV output holds (story: ESS-01 starts charging at 10:30; the first
full charging interval ends at 10:35), or an incident hypothesis that names storage charging.

## Call order
1. `get_device_realtime(device_id="ESS-01")`: positive power_kw is charging, negative is discharging;
   read soc.
2. `get_device_realtime(device_id="METER-01")`: positive active_power_kw is export, negative import.
3. `get_plant_status(plant_id="plant-a")`: compare PV AC power with net export.
4. Explain the balance: meter is about PV AC x 0.988 minus site load minus storage charging power.
5. If the timing needs showing, `query_history(ids=["ESS-01"], metrics=["power_kw"], interval="5m")`
   and the same for METER-01 with active_power_kw: ask each device only for its own metric.
6. On an open incident, `log_step(kind="observation")` the explanation. Otherwise reply with it.

## Must not
- Ask for an inspection or cleaning because of normal charging.
- Propose a storage dispatch command; the platform does not support one.
- Compare the meter directly with the sum of inverter output, or sum kW as energy.
