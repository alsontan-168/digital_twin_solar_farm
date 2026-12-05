"""Guards that keep removed v1 simulator artifacts from coming back."""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.api import create_app


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "farm.sqlite3")) as client:
        yield client


def test_recorded_runs_route_is_gone(client):
    assert client.get("/api/recorded-runs").status_code == 404


def test_no_evaluation_package():
    assert not Path("evaluation").exists()


def test_custom_mcp_connector_kind_refused(tmp_path, monkeypatch):
    endpoint = "http://127.0.0.1:8769/mcp"
    monkeypatch.setenv("SOLAR_DEMO_MCP_URL", endpoint)
    app = create_app(tmp_path / "farm.sqlite3")
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50_000)) as client:
        response = client.post("/api/connectors", json={"name": "Meter", "kind": "mcp", "endpoint": endpoint})
        assert response.status_code == 422, response.text


def test_no_agent_lists_demo_meter_tools():
    for spec in Path("backend/agents").glob("*/agent.json"):
        tools = json.loads(spec.read_text())["tools"]
        assert not {"get_custom_meter_reading", "get_custom_meter_evidence"} & set(tools), spec


def test_no_dead_backend_modules():
    result = subprocess.run(
        [sys.executable, "scripts/dead-modules.py", "--check"], capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stdout


SIMULATOR_IDENTIFIERS = re.compile(r"\bFARM-01\b|\bGRID-01\b|\bWX-01\b|\bB0[1-4]-INV|ReplayFixture|healthy-day")


def test_no_simulator_identifiers():
    found = [
        f"{path}:{number}"
        for root in (Path("backend"), Path("helio/src"))
        for path in sorted(root.rglob("*"))
        if path.is_file() and path.suffix in {".py", ".js", ".json", ".md", ".css"}
        for number, line in enumerate(path.read_text(errors="ignore").splitlines(), 1)
        if SIMULATOR_IDENTIFIERS.search(line)
    ]
    assert not found, found


@pytest.mark.parametrize("path", ["/api/scenarios/x/history", "/api/cases", "/api/field-ops/fixtures", "/api/portfolio"])
def test_legacy_routes_gone(client, path):
    assert client.get(path).status_code == 404
