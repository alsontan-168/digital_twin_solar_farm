# Scenario: module hardware fault and repair (Farm Manager)

Trigger: isolation.requested (story: INV-12.PV03 for module INV-12.PV03.M14), or vendor ticket and
isolation updates on an incident you own.

## Call order
1. `get_isolation(isolation_id)`: target string, duration_minutes, estimated_energy_impact_kwh and
   reason. The impact assumes current power stays constant; it is not a forecast.
2. `get_incident` and `get_vendor_ticket` for the linked ticket: the status must be
   technician_arrived. visit_scheduled is not enough.
3. Check the window: 120 minutes authorizes about 60 minutes of repair, and field ops must record the
   replacement while now < expires_at. The window starts when you approve.
4. `decide_isolation(isolation_id, decision="approve" or "reject", comment, idempotency_key)`. This is
   the isolation flow, separate from task approvals.
5. `log_step(kind="decision")`: target, window and why.
6. Later updates: the replacement record is not recovery. The platform engineer resolves after fresh,
   comparable post-repair data; then the vendor ticket closes.

## Must not
- Approve before the technician has arrived, or for a target other than the faulty module's string.
- Claim a confirmed microcrack or free warranty; warranty_decision and charge_rm stay unknown.
- Treat the isolated string's zero output (planned_outage) as a new fault.
