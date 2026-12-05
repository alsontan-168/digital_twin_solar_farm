# Scenario: module hardware fault and repair (Field Ops)

Trigger: an inspection_request handoff for a module (story: INV-12.PV03.M14), task.completed,
vendor_ticket.* events, isolation.decided or isolation.expired.

## Call order
1. `get_incident`: targets and the evidence references in the handoff note.
2. `get_weather_forecast(plant_id="plant-a", hours=6)` and `list_assets(type="drone")`, then
   `create_task(type="drone_inspection", targets=[<string>], asset_id=<drone>, scheduled_for=<now or a
   later flyable time>, incident_id, reason, idempotency_key)`. Never submit a past scheduled_for.
3. After task.completed: `create_vendor_ticket(target=<module>, incident_id, symptom, evidence=
   ["optimizer:<module>@<day>", "task:<task_id>"], idempotency_key)`. Evidence must be real, published
   and related. Keep the ticket_id.
4. On every vendor_ticket event, `get_vendor_ticket`: visit_scheduled is not technician_arrived.
   needs_evidence: open a new ticket with stronger evidence and `log_step` its link to the old one;
   no tool adds evidence to an existing ticket.
5. Only when the status is technician_arrived: `request_isolation(target=<string>, incident_id, reason,
   duration_minutes=120, idempotency_key)`. Isolation covers the whole string; one pending or active
   isolation per string.
6. After the manager approves (isolation.decided): `get_isolation` for status active, started_at and
   expires_at. The repair takes about 60 simulated minutes: `schedule_recheck(after_minutes=60)`.
7. When the hour has passed and now < expires_at: `complete_module_replacement(isolation_id,
   module_id=<module>, evidence=<module hardware evidence>, idempotency_key)`. At or after expires_at
   it is refused; 120 minutes is the authorization window, not a required outage.
8. `log_step(kind="result")` the replacement. The platform engineer verifies recovery.

## Must not
- Request isolation before the ticket reads technician_arrived.
- Record the replacement right after approval, outside the active window, or for another module.
- Claim a thermal diagnosis or free warranty; warranty_decision and charge_rm stay unknown.
- Resolve the incident; a recorded replacement is not verified recovery.
