"""Telemetry and weather snapshot connectors left with the built-in simulator: new ones are refused, old ones hidden."""

import json

from fastapi.testclient import TestClient

from backend.api import create_app
from backend.storage import connect

LEGACY_CONFIG = {
    "name": "Training meter", "kind": "telemetry", "format": "csv", "provenance": "synthetic",
    "source_reference": "Operator training fixture",
    "mapping": {"asset": "meter", "measured_at": "time", "value": "reading", "unit": "units", "metric": "power_ac",
                "timezone": "Asia/Kuala_Lumpur", "asset_ids": {"export": "INV-09"}},
}


def test_a_new_telemetry_connector_is_refused(tmp_path):
    with TestClient(create_app(tmp_path / "farm.sqlite")) as client:
        assert client.post("/api/connectors", json=LEGACY_CONFIG).status_code == 422
        assert client.get("/api/connectors").json() == []


def test_an_older_workspace_keeps_its_snapshot_connector_row_but_never_serves_it(tmp_path):
    path = tmp_path / "farm.sqlite"
    with TestClient(create_app(path)):
        pass
    with connect(path) as db, db:
        db.execute("INSERT INTO snapshot_connectors (id, workspace_id, revision, configuration_revision, config, enabled,"
                   " resources, grants) VALUES ('snapshot-legacy', 'solar-demo', 3, 1, ?, 1, '[\"PLANT\"]', '[]')",
                   (json.dumps(LEGACY_CONFIG),))
    with TestClient(create_app(path)) as client:
        assert client.get("/api/connectors").json() == []
        base = "/api/connectors/snapshot-legacy"
        for response in (client.patch(base, json={"revision": 3, "enabled": False}),
                         client.delete(base, params={"revision": 3}),
                         client.post(base + "/test", params={"config_revision": 1}, content=b"a,b\n")):
            assert response.status_code == 404
            assert response.json()["detail"]["code"] == "source_unavailable"
    with connect(path) as db:
        assert db.execute("SELECT removed FROM snapshot_connectors WHERE id = 'snapshot-legacy'").fetchone()[0] == 0
