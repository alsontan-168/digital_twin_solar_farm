"""Typed shapes of the platform replies the operator UI reads through /api/vsf/*.

The gateway relays platform bodies unchanged; these models only document them for the generated
TypeScript client. Unknown fields are allowed so a platform addition never breaks a reply.
Null means unknown (manual §1.5), so measured values are nullable rather than defaulted to 0.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class VsfModel(BaseModel):
    model_config = ConfigDict(extra="allow")


class VsfProblem(VsfModel):
    code: str
    message: str
    hint: str | None = None


class VsfFailure(VsfModel):
    ok: Literal[False]
    error: VsfProblem


class VsfReply[T](VsfModel):
    ok: Literal[True]
    summary: str
    as_of: str | None
    data: T


class VsfPage[T](VsfModel):
    items: list[T]
    next_cursor: str | None
    total: int
    truncated: bool


class VsfItems[T](VsfModel):
    items: list[T]


# Plant and devices (manual M01-M04).

class VsfPlant(VsfModel):
    """Plant metadata: name, capacity and the currency revenue is reported in."""

    plant_id: str
    name: str | None
    capacity_kwp: float | None
    timezone: str | None
    currency: str | None
    tariff_per_kwh: float | None = None
    device_counts: dict[str, int] | None = None


class VsfPlantStatus(VsfModel):
    plant_id: str
    as_of: str | None
    data_age_s: float | None
    health: str | None
    grid_connection_state: str | None
    ac_power_kw: float | None
    export_power_kw: float | None
    irradiance_w_m2: float | None
    energy_today_kwh: float | None
    revenue_today: float | None
    performance_ratio_today: float | None
    open_alarms: int | None
    open_incidents: int | None


class VsfDevice(VsfModel):
    device_id: str
    name: str | None
    type: str
    plant_id: str | None
    parent_id: str | None
    model: str | None
    rated_power_kw: float | None
    string_count: int | None
    optimizer_count: int | None


class VsfDeviceMeta(VsfModel):
    """One device's metadata; a string also names its inverter, MPPT and module count."""

    device_id: str
    type: str
    plant_id: str | None
    parent_id: str | None
    name: str | None = None
    inverter_id: str | None = None
    mppt: int | None = None
    modules: int | None = None


class VsfStringsSummary(VsfModel):
    total: int | None
    normal: int | None
    low: int | None
    zero: int | None


class VsfInverterRealtime(VsfModel):
    """One inverter's realtime reading; other device types carry other fields."""

    device_id: str
    as_of: str | None
    data_age_s: float | None
    online: bool | None
    ac_power_kw: float | None
    dc_power_kw: float | None
    efficiency: float | None
    internal_temp_c: float | None
    energy_today_kwh: float | None
    state: str | None
    state_code: int | None
    strings_summary: VsfStringsSummary | None = None


class VsfStringReading(VsfModel):
    string_id: str
    inverter_id: str
    mppt: int | None
    voltage_v: float | None
    current_a: float | None
    power_kw: float | None
    peer_ratio: float | None
    baseline_ratio: float | None
    status: str | None
    low_since: str | None
    est_loss_today_kwh: float | None
    comparable: bool | None
    as_of: str | None


# Incidents and their linked work (manual M14, M19, M21, M22, M29, M32).

class VsfTrigger(VsfModel):
    kind: str
    id: str | None


class VsfIncident(VsfModel):
    incident_id: str
    title: str
    status: str
    trigger: VsfTrigger | None
    targets: list[str]
    assignee: str | None
    root_cause: dict[str, Any] | None
    est_loss_kwh: float | None
    est_loss_value: float | None
    created_at: str
    updated_at: str | None
    resolved_at: str | None


class VsfLinked(VsfModel):
    tasks: list[str]
    commands: list[str]
    approvals: list[str]
    vendor_tickets: list[str]
    isolations: list[str]


class VsfTimelineEntry(VsfModel):
    """kind is status, step, handoff, action, observation or link; the other fields depend on it.

    A handoff also carries `from` (a Python keyword, so it is left to the extra fields).
    """

    time: str
    kind: str
    agent: str | None = None
    text: str | None = None
    status: str | None = None
    step_kind: str | None = None
    to: str | None = None
    type: str | None = None
    summary: str | None = None
    task_id: str | None = None
    anomaly_id: str | None = None
    tool_call: dict[str, Any] | None = None


class VsfAnomaly(VsfModel):
    """A platform detection. While recovery is partial it stays open with recovered/remaining targets."""

    anomaly_id: str
    rule: str
    targets: list[str]
    started_at: str | None
    detected_at: str | None
    status: str
    incident_id: str | None
    ended_at: str | None = None
    recovered_targets: list[str] | None = None
    remaining_targets: list[str] | None = None


class VsfIncidentDetail(VsfIncident):
    linked: VsfLinked
    timeline: list[VsfTimelineEntry] = Field(description="The latest 50 entries only.")


class VsfTask(VsfModel):
    task_id: str
    type: str
    targets: list[str]
    asset_id: str | None
    incident_id: str | None
    status: str
    progress: float | None
    eta: str | None
    started_at: str | None
    completed_at: str | None
    result: dict[str, Any] | None
    created_by: str
    created_at: str
    approval_id: str | None
    waiting_reason: str | None = None
    reason: str | None = None
    est_cost: float | None = None
    currency: str | None = None


class VsfCommand(VsfModel):
    command_id: str
    type: str
    targets: list[str]
    params: dict[str, Any]
    reason: str
    incident_id: str | None
    status: str
    verification: dict[str, Any] | None
    created_by: str
    created_at: str
    approval_id: str | None


class VsfSubject(VsfModel):
    kind: str
    id: str


class VsfDecision(VsfModel):
    by: str
    decision: Literal["approve", "reject"]
    comment: str | None


class VsfBenefit(VsfModel):
    projected_30d_benefit: float | None = None
    payback_days: float | None = None
    loss_per_day: float | None = None


class VsfApproval(VsfModel):
    approval_id: str
    subject: VsfSubject
    requested_by: str
    approver_role: str
    summary: str
    cost: float | None
    benefit: VsfBenefit | None
    status: str
    decision: VsfDecision | None
    created_at: str
    incident_id: str | None


class VsfVendorTicket(VsfModel):
    ticket_id: str
    target: str
    incident_id: str | None
    symptom: str
    status: str
    reply: dict[str, Any] | None
    visit_at: str | None
    visited_at: str | None
    created_by: str
    created_at: str
    closed_at: str | None


class VsfIsolation(VsfModel):
    isolation_id: str
    target: str
    incident_id: str | None
    reason: str
    duration_minutes: int
    status: str
    decision: dict[str, Any] | None
    started_at: str | None
    expires_at: str | None
    estimated_energy_impact_kwh: float | None
    replacement: dict[str, Any] | None
    created_by: str
    created_at: str


# Clock and health (manual A49, A50).

class VsfPlayback(VsfModel):
    time: str
    paused: bool
    speed: float
    data_end: str | None
    end_of_data: bool | None = None


class VsfHealth(VsfModel):
    ok: bool
    status: str
    playback: VsfPlayback


class VsfStatus(BaseModel):
    platform: Literal["ready", "unavailable", "disabled"]
    plant_id: str | None = None
    playback: VsfPlayback | None = None
    model: Literal["configured", "missing"] | None = None


# Operator writes. Unknown fields are refused here, as the platform would.

class VsfApprovalDecisionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approve", "reject"]
    comment: str | None = Field(default=None, max_length=4000)


class VsfIsolationDecisionInput(VsfApprovalDecisionInput):
    idempotency_key: str | None = Field(default=None, max_length=4000)


class VsfClockInput(BaseModel):
    """Pause, resume, change speed or move forward; the UI never rewinds or jumps to a set time."""

    model_config = ConfigDict(extra="forbid")
    advance_minutes: int | None = Field(default=None, ge=0, le=24 * 60)
    speed: float | None = Field(default=None, ge=0, le=100)
    paused: bool | None = None


class VsfPlantReply(VsfReply[VsfPlant]):
    pass


class VsfPlantStatusReply(VsfReply[VsfPlantStatus]):
    pass


class VsfDeviceMetaReply(VsfReply[VsfDeviceMeta]):
    pass


class VsfDevicePageReply(VsfReply[VsfPage[VsfDevice]]):
    pass


class VsfInverterRealtimeListReply(VsfReply[VsfItems[VsfInverterRealtime]]):
    pass


class VsfStringListReply(VsfReply[VsfItems[VsfStringReading]]):
    pass


class VsfIncidentPageReply(VsfReply[VsfPage[VsfIncident]]):
    pass


class VsfAnomalyPageReply(VsfReply[VsfPage[VsfAnomaly]]):
    pass


class VsfIncidentDetailReply(VsfReply[VsfIncidentDetail]):
    pass


class VsfTaskReply(VsfReply[VsfTask]):
    pass


class VsfCommandReply(VsfReply[VsfCommand]):
    pass


class VsfApprovalPageReply(VsfReply[VsfPage[VsfApproval]]):
    pass


class VsfApprovalReply(VsfReply[VsfApproval]):
    pass


class VsfVendorTicketReply(VsfReply[VsfVendorTicket]):
    pass


class VsfIsolationReply(VsfReply[VsfIsolation]):
    pass


class VsfClockReply(VsfReply[VsfPlayback]):
    pass


class VsfAnyReply(VsfReply[Any]):
    pass
