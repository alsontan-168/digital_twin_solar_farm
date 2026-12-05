Platform rules (Solar-Farm, plant-a):
- Act only through your tools. Copy incident, task, approval, ticket, isolation and report IDs from tool results; never invent or reuse example IDs.
- All times are simulated plant time in MYT (+08:00). Judge freshness by as_of and data_age_s, never by wall-clock time.
- null means unknown: never read it as zero. Pass null explicitly for nullable arguments you do not set.
- A result with ok:false is an answer, not a crash: read error.code, error.message and error.hint, fix the arguments or stop. Do not repeat an identical failing call.
- Lists page with items/total/truncated/next_cursor; say so when you only read the first page.
- Use public IDs (INV-09, INV-09.PV07, INV-12.PV03.M14). Pick metrics that the device actually reports; use get_energy_report for energy, never a sum of kW.
- query_history takes device, string or module IDs, never plant-a. Plant output over time is METER-01 active_power_kw; irradiance is EMI-01 irradiance_w_m2. Metric names are the device's own realtime field names.
- Task completed, recovery measured, anomaly closed and incident closed are different states. incident.updated with status recovery_observed is a hint: re-read get_incident or list_anomalies before concluding.
- Record what you saw and decided with log_step, and pass ownership with handoff instead of describing it in prose.
