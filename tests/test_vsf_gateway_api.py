"""The same-origin gateway: allow-listed platform reads, operator-only writes and the SSE relay."""

import json
from dataclasses import dataclass
from http.client import HTTPConnection
from pathlib import Path

import httpx
import pytest

from backend.api import create_app
from backend.vsf.runtime import VsfService
from tests.sse import serve
from tests.vsf_backend import TOKENS, VENDOR, PIN, VsfHandle, start_vsf_backend

TARGETS = [f"INV-09.PV{pv:02d}" for pv in range(7, 13)]
EXAMPLES = VENDOR / PIN["backend"] / "agent-tools" / "response_examples.json"


@dataclass
class Gateway:
    port: int
    platform: VsfHandle
    incident: str
    task: str
    command: str
    approval: str

    def http(self) -> httpx.Client:
        return httpx.Client(base_url=f"http://127.0.0.1:{self.port}", timeout=30, trust_env=False)

    def raw(self, path: str, headers: dict | None = None) -> tuple[int, dict, bytes]:
        """Send the path byte-for-byte; httpx would normalise dot segments away."""
        connection = HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            connection.request("GET", path, headers=headers or {})
            with connection.getresponse() as response:
                return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def platform_get(self, path: str) -> dict:
        return httpx.get(f"{self.platform.url}{path}", headers={"Authorization": f"Bearer {TOKENS['human']}"},
                         timeout=30).json()


async def _no_agents(_self) -> None:
    """The gateway tests drive the platform directly; no agent may run on it."""


@pytest.fixture(scope="module")
def gateway(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("vsf-gateway")
    platform = start_vsf_backend(tmp_path / "vsf")
    try:
        platform.clock(advance_minutes=45)

        def write(role: str, path: str, body: dict) -> dict:
            response = httpx.post(f"{platform.url}{path}", json=body, timeout=30,
                                  headers={"Authorization": f"Bearer {TOKENS[role]}"})
            payload = response.json()
            assert payload["ok"], payload
            return payload["data"]

        incident = httpx.get(f"{platform.url}/api/v1/incidents", timeout=30,
                             headers={"Authorization": f"Bearer {TOKENS['human']}"}).json()["data"]["items"][0]
        task = write("ops", "/api/v1/tasks", {"type": "drone_inspection", "targets": TARGETS,
                                               "incident_id": incident["incident_id"], "reason": "gateway fixture"})
        command = write("pe", "/api/v1/commands", {
            "type": "inverter_power_limit", "targets": ["plant-a"], "reason": "gateway fixture",
            "params": {"limit_kw": 1000, "until": "2026-11-29T13:00:00+08:00"}, "incident_id": incident["incident_id"]})
        with pytest.MonkeyPatch.context() as patch:
            patch.setenv("SOLAR_VSF_URL", platform.url)
            patch.setenv("SOLAR_VSF_CREDENTIALS_FILE", str(platform.credentials_file))
            patch.setattr(VsfService, "run", _no_agents)
            app = create_app(tmp_path / "app.sqlite3")
        with serve(app) as port:
            yield Gateway(port, platform, incident["incident_id"], task["task_id"], command["command_id"],
                          command["approval_id"])
    finally:
        platform.stop()


def allow_listed_reads(gateway: Gateway) -> list[tuple[str, int]]:
    """Every GET the gateway allows, with fixture IDs, and the status the platform answers."""
    window = "start_time=2026-11-29T10:00:00%2B08:00&end_time=2026-11-29T10:30:00%2B08:00"
    return [
        ("plants", 200), ("plants/plant-a", 200), ("plants/plant-a/realtime", 200),
        ("plants/plant-a/devices?type=inverter", 200), ("plants/plant-a/devices/realtime?type=inverter", 200),
        ("plants/plant-a/strings/ranking", 200), (f"plants/plant-a/energy?{window}&interval=1h", 200),
        ("plants/plant-a/weather/forecast", 200), ("plants/plant-a/optimizers/findings", 200),
        ("plants/plant-a/optimizers/ranking?metric=peer_ratio", 200), ("plants/plant-a/history-records", 200),
        ("devices/INV-09", 200), ("devices/INV-09/realtime", 200), ("devices/INV-09/strings", 200),
        ("devices/INV-09/baseline", 200), ("strings/INV-09.PV07", 200), ("strings/INV-09.PV07/optimizers", 200),
        (f"history?ids=INV-09.PV07&metrics=baseline_ratio&{window}&interval=5m", 200),
        ("history/search?plant_id=plant-a&query=soiling", 200), ("alarms?plant_id=plant-a", 200), ("alarms/ALM-9999", 404),
        ("analytics/anomalies?plant_id=plant-a", 200), ("assets", 200), ("incidents", 200), (f"incidents/{gateway.incident}", 200),
        (f"tasks/{gateway.task}", 200), (f"commands/{gateway.command}", 200), ("approvals", 200),
        (f"approvals/{gateway.approval}", 200), ("vendor-tickets/VT-9999", 404), ("isolations/ISO-9999", 404),
        ("reports?plant_id=plant-a", 200), ("health", 200), ("status", 200),
    ]


def read_events(gateway: Gateway, query: str, count: int, headers: dict | None = None) -> tuple[dict, list[dict]]:
    connection = HTTPConnection("127.0.0.1", gateway.port, timeout=10)
    try:
        connection.request("GET", f"/api/vsf/events{query}", headers=headers or {})
        with connection.getresponse() as response:
            assert response.status == 200
            assert response.headers["Content-Type"].startswith("text/event-stream")
            events: list[dict] = []
            frame: list[str] = []
            while len(events) < count:
                line = response.readline().decode().rstrip("\r\n")
                if line:
                    frame.append(line)
                    continue
                data = [part[5:].strip() for part in frame if part.startswith("data:")]
                if data:
                    event = json.loads("\n".join(data))
                    assert f"id: {event['seq']}" in frame
                    events.append(event)
                frame = []
            return dict(response.getheaders()), events
    finally:
        connection.close()


def test_unlisted_path_404(gateway):
    for path in (
        "/api/vsf/admin/anything", "/api/vsf/admin/clock", "/api/vsf/../health", "/api/vsf/%2e%2e/health",
        "/api/vsf/incidents/%2e%2e", "/api/vsf/incidents/..%2F..%2Fhealth", "/api/vsf/plants/plant-a/..%2F..%2Fassets",
        "/api/vsf/approvals/%2E%2E/decision", "/api/vsf/mcp/pe/", "/api/vsf/agents/pe/status",
        "/api/vsf/plants//realtime", "/api/vsf/tasks", "/api/vsf/events/../admin/clock",
    ):
        status, _headers, body = gateway.raw(path)
        assert status == 404, (path, status, body)
        # Refused by the gateway itself, not a 404 from a platform route it reached.
        assert json.loads(body)["error"]["message"] == "This platform path is not available through the gateway.", path


def test_allow_listed_reads_return_the_platform_envelope(gateway):
    with gateway.http() as client:
        for path, expected in allow_listed_reads(gateway):
            # Both personas read; the persona selector is this app's and never reaches the platform.
            response = client.get(f"/api/vsf/{path}{'&' if '?' in path else '?'}demo_persona_id=bob")
            assert response.status_code == expected, (path, response.text)
            body = response.json()
            if path == "status":
                assert body["platform"] == "ready"
                assert body["playback"]["time"].endswith("+08:00")
            elif expected == 200:
                assert body["ok"] is True, path
            else:
                assert body["ok"] is False and body["error"]["code"] == "not_found", path
        # The platform's reply unchanged (incident reads are logged to its timeline, so compare strings).
        upstream = gateway.platform_get("/api/v1/devices/INV-09/strings")
        assert client.get("/api/vsf/devices/INV-09/strings").json() == upstream


def test_token_never_in_response(gateway):
    tokens = list(TOKENS.values())
    seen = []
    with gateway.http() as client:
        # A browser-supplied credential is neither forwarded nor echoed.
        for path, _expected in allow_listed_reads(gateway):
            response = client.get(f"/api/vsf/{path}", headers={"Authorization": f"Bearer {TOKENS['pe']}"})
            seen.append((path, response.text, "\n".join(f"{key}: {value}" for key, value in response.headers.items())))
        refused = client.post(f"/api/vsf/approvals/{gateway.approval}/decision?demo_persona_id=bob",
                              json={"decision": "approve"})
        seen.append(("refused decision", refused.text, str(refused.headers)))
        unlisted = client.get("/api/vsf/admin/anything")
        seen.append(("unlisted", unlisted.text, str(unlisted.headers)))
    headers, events = read_events(gateway, "?since=0", 2)
    seen.append(("events", json.dumps(events), json.dumps(headers)))
    for path, body, header_text in seen:
        for token in tokens:
            assert token not in body, (path, token)
            assert token not in header_text, (path, token)
        assert "authorization" not in header_text.lower(), path


def test_engineer_persona_cannot_decide(gateway):
    before = gateway.platform_get(f"/api/v1/approvals/{gateway.approval}")["data"]
    clock_before = gateway.platform_get("/health")["playback"]["time"]
    with gateway.http() as client:
        for persona in ("bob", "mallory"):
            for path, body in (
                (f"approvals/{gateway.approval}/decision", {"decision": "approve"}),
                ("isolations/ISO-9999/decision", {"decision": "approve"}),
                (f"tasks/{gateway.task}/cancel", None),
                ("admin/clock", {"advance_minutes": 5}),
            ):
                response = client.post(f"/api/vsf/{path}?demo_persona_id={persona}", json=body)
                assert response.status_code == 403, (persona, path, response.text)
    after = gateway.platform_get(f"/api/v1/approvals/{gateway.approval}")["data"]
    assert (after["status"], after["decision"]) == (before["status"], before["decision"])
    assert gateway.platform_get(f"/api/v1/tasks/{gateway.task}")["data"]["status"] != "cancelled"
    assert gateway.platform_get("/health")["playback"]["time"] == clock_before


def test_operator_decides_and_moves_the_clock(gateway):
    with gateway.http() as client:
        invalid = client.post(f"/api/vsf/approvals/{gateway.approval}/decision?demo_persona_id=alice",
                              json={"decision": "maybe"})
        assert invalid.status_code == 422
        rewind = client.post("/api/vsf/admin/clock?demo_persona_id=alice", json={"set_time": "2026-11-29T09:00:00+08:00"})
        assert rewind.status_code == 422

        decided = client.post(f"/api/vsf/approvals/{gateway.approval}/decision?demo_persona_id=alice",
                              json={"decision": "approve", "comment": "Operator approved in the gateway test."})
        assert decided.status_code == 200, decided.text
        assert decided.json()["data"]["status"] == "approved"
        assert decided.json()["data"]["decision"]["by"] == "human"
        command = client.get(f"/api/vsf/commands/{gateway.command}").json()["data"]
        assert command["status"] == "applied"

        before = client.get("/api/vsf/health").json()["playback"]["time"]
        moved = client.post("/api/vsf/admin/clock?demo_persona_id=alice", json={"advance_minutes": 5})
        assert moved.status_code == 200, moved.text
        after = client.get("/api/vsf/health").json()["playback"]["time"]
        assert moved.json()["data"]["time"] == after
        assert after > before

        missing = client.post("/api/vsf/isolations/ISO-9999/decision?demo_persona_id=alice", json={"decision": "reject"})
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "not_found"


def test_events_relay_resumes_since(gateway):
    _headers, first_two = read_events(gateway, "?since=0", 2)
    first, second = first_two
    assert first["seq"] < second["seq"]
    _headers, resumed = read_events(gateway, f"?since={first['seq']}", 1)
    assert resumed[0] == second
    # A browser EventSource reconnects with Last-Event-ID instead of a query.
    _headers, reconnected = read_events(gateway, "", 1, headers={"Last-Event-ID": str(first["seq"])})
    assert reconnected[0] == second


def test_status_reports_disabled_without_platform(tmp_path, monkeypatch):
    monkeypatch.delenv("SOLAR_VSF_CREDENTIALS_FILE", raising=False)
    from fastapi.testclient import TestClient
    with TestClient(create_app(tmp_path / "app.sqlite3")) as client:
        assert client.get("/api/vsf/status").json()["platform"] == "disabled"
        response = client.get("/api/vsf/incidents")
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "upstream_unavailable"


def test_typed_models_match_platform(gateway):
    from backend.vsf import ui_contracts as ui

    with gateway.http() as client:
        live = {
            "plants/plant-a": ui.VsfPlantReply,
            "plants/plant-a/realtime": ui.VsfPlantStatusReply,
            "devices/INV-09": ui.VsfDeviceMetaReply,
            "devices/INV-09.PV07": ui.VsfDeviceMetaReply,
            "plants/plant-a/devices?type=inverter": ui.VsfDevicePageReply,
            "plants/plant-a/devices/realtime?type=inverter": ui.VsfInverterRealtimeListReply,
            "devices/INV-09/strings": ui.VsfStringListReply,
            "incidents": ui.VsfIncidentPageReply,
            "analytics/anomalies?plant_id=plant-a": ui.VsfAnomalyPageReply,
            f"incidents/{gateway.incident}": ui.VsfIncidentDetailReply,
            f"tasks/{gateway.task}": ui.VsfTaskReply,
            f"commands/{gateway.command}": ui.VsfCommandReply,
            "approvals": ui.VsfApprovalPageReply,
            f"approvals/{gateway.approval}": ui.VsfApprovalReply,
            "health": ui.VsfHealth,
            "status": ui.VsfStatus,
        }
        for path, model in live.items():
            model.model_validate(client.get(f"/api/vsf/{path}").json())
        ui.VsfFailure.model_validate(client.get("/api/vsf/isolations/ISO-9999").json())
    examples = json.loads(Path(EXAMPLES).read_text())
    for tool, model in {
        "get_plant_status": ui.VsfPlantStatusReply, "list_devices": ui.VsfDevicePageReply,
        "get_inverter_strings": ui.VsfStringListReply, "get_incident": ui.VsfIncidentDetailReply,
        "list_anomalies": ui.VsfAnomalyPageReply,
        "get_task": ui.VsfTaskReply, "get_command": ui.VsfCommandReply, "list_approvals": ui.VsfApprovalPageReply,
        "decide_approval": ui.VsfApprovalReply, "get_vendor_ticket": ui.VsfVendorTicketReply,
        "get_isolation": ui.VsfIsolationReply, "decide_isolation": ui.VsfIsolationReply,
    }.items():
        model.model_validate(examples[tool]["response"])
