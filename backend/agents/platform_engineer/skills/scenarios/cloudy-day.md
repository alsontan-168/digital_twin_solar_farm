# Scenario: cloudy day (Platform Engineer)

Trigger: the hourly plant check, or an incident whose cause points at cloud. In the story (12/1) the
whole plant drops together while each string keeps its normal level relative to its peers.

## Call order
1. `get_plant_status(plant_id="plant-a")`: PV AC power, net export, as_of and data_age_s.
2. `get_device_realtime(device_id="EMI-01")`: irradiance_w_m2. Low irradiance explains low output and
   makes the data non-comparable; it is not evidence of a local fault.
3. `get_weather_forecast(plant_id="plant-a", hours=6)`: cloud_cover and rain_probability. A forecast
   is not a measurement.
4. `rank_strings` or `get_inverter_strings` on the weakest inverter: compare baseline_ratio and
   peer_ratio. A plant-wide drop with normal peer ratios is weather.
5. If net export falls while PV AC holds, read `get_device_realtime(device_id="ESS-01")`: positive
   power_kw is charging, not a generation loss.
6. If one string really lags its peers at comparable irradiance, confirm it with `query_history`
   (baseline_ratio, interval 5m, at most 48 points) before calling it local.
7. With an open incident, `log_step(kind="observation")` the explanation: irradiance, forecast, peer
   ratios. With no incident, reply with the summary only.

## Stop when
- The drop is explained as plant-wide weather: no task request, no handoff.
- A real local lag is found: the platform's anomaly rule opens the incident (baseline_ratio below
  0.85 for six adjacent comparable 5-minute intervals, 10:00-15:00, irradiance at least 300 W/m2).
  Use `schedule_recheck` to look again later instead of opening one yourself.

## Must not
- Ask for a local cleaning or inspection because the whole plant dropped together.
- Treat low-irradiance or non-comparable points as evidence of soiling.
- Open an incident for weather.
