# Scenario: module hardware fault and repair (Platform Engineer)

Trigger: optimizer.daily_review with findings (story: INV-12.PV03.M14 on 12/2 at 18:00),
module.replacement_completed, vendor or isolation updates on the incident, or a reminder.

## Discovery
1. `get_optimizer_findings(plant_id="plant-a", day=<review day>)`: the published review only; a future
   day is refused. Note device_id, day, power ratio, temp delta, consecutive comparable days, coverage.
2. `get_optimizers(string_id=<string>)`: current per-module data. At 18:00 live data may not be
   comparable; an empty live ranking does not overturn the review.
3. `query_history(ids=[<module>], metrics=["peer_ratio", "temp_delta_c"], interval="1h")` with a
   daytime window: high-irradiance hours only. Night readings prove nothing.
4. If the wake names an open incident for this module, reuse it (`get_incident`). Otherwise
   `create_incident(title, targets=[<module>], trigger={kind: "daily_review", id: <finding ref>},
   idempotency_key=<stable key>)`. A repeat finding next day reuses the open incident.
5. `handoff(to="ops", type="inspection_request", payload={targets: [<string>], note: <module and
   evidence refs>})`.

## Repair (field ops and the manager act; you watch)
Field ops inspects, opens a vendor ticket, requests isolation only once the ticket status is
technician_arrived, and records the replacement while now < expires_at of the active isolation.

## Recovery check (module.replacement_completed or reminder)
1. `get_isolation`: status completed, replacement module and time.
2. `get_optimizers(string_id=<string>)`: the module back at string level. The platform resolves only
   with an observation newer than the replacement and at most 300 s old, comparable=true, peer_ratio
   0.90-1.10 and abs(temp_delta_c) below 3 C, and no other abnormal module on a string target.
3. `get_device_realtime(device_id=<string>)`: back online after planned_outage.
4. `query_history` over a short post-repair window as visible evidence.
5. `update_incident(status="resolved", root_cause={cause: "module_hardware_fault", evidence:
   [inspection task_id, review ref, isolation_id]})`, then `get_vendor_ticket` should read closed.
6. Not comparable yet (low irradiance, still isolated, missing data): `schedule_recheck`.

## Must not
- Call a hot spot a confirmed microcrack, or claim free warranty; warranty_decision and charge_rm
  stay unknown.
- Resolve when the replacement is recorded, or when the wrong module was replaced.
- Use the soiling six-interval rule here; module recovery has its own rule.
- Treat the isolated string's zero current (planned_outage) as a new fault.
