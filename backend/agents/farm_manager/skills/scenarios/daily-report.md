# Scenario: daily report (Farm Manager)

Trigger: routine.daily at 18:00 simulated time.

## Call order
1. `list_reports(plant_id="plant-a", start_date=<today>, end_date=<today>)`: if today's report exists,
   stop; never write a second one.
2. `get_plant_status(plant_id="plant-a")` and `get_energy_report(plant_id="plant-a", start_time=<today
   00:00>, end_time=<now>, interval="1h")`: energy comes from the report, never a sum of kW. Revenue
   there is an estimate, not metered income.
3. `list_anomalies(plant_id="plant-a")` open and closed, then for each incident touched today
   `get_incident`, and `get_task`, `get_vendor_ticket`, `get_isolation` for its linked objects: the
   latest status comes from each object's own tool.
4. `submit_report(plant_id="plant-a", date=<simulated today>, content=<Markdown, at most 4000
   characters>, incident_ids=[...], idempotency_key="report:<date>")`.

## The report separates
- Resolved, with the evidence (for example six recovered intervals, post-repair data).
- Partly recovered: how many strings recovered and which remain (for example four recovered, two
  open).
- Waiting for approval, for comparable data, or for a field visit.
- Backup plans considered but not carried out.
- Real costs of approved tasks versus forecast benefits, and the data cutoff time.

## Must not
- Use a date later than the simulated today.
- Say everything is normal while anything remains open.
- Claim free warranty, a thermal diagnosis or a repair no tool performed.
- Write again because report.submitted arrived; that event is for the human.
