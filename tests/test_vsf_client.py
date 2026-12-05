"""Settings and the REST client for the Solar-Farm platform."""

import asyncio
import json

import pytest

from backend.vsf.client import VsfClient, VsfError
from backend.vsf.config import VsfConfigError, VsfSettings


def settings_for(vsf_backend):
    return VsfSettings.load({"SOLAR_VSF_URL": vsf_backend.url,
                             "SOLAR_VSF_CREDENTIALS_FILE": str(vsf_backend.credentials_file)})


def call(settings, role, method, *args, **kwargs):
    async def run():
        async with VsfClient(settings, role) as client:
            return await getattr(client, method)(*args, **kwargs)
    return asyncio.run(run())


def test_settings_refuse_missing_role(tmp_path):
    credentials = tmp_path / "credentials.json"
    credentials.write_text(json.dumps({"pe": "a", "ops": "b", "human": "d"}))
    with pytest.raises(VsfConfigError, match="mgr"):
        VsfSettings.load({"SOLAR_VSF_CREDENTIALS_FILE": str(credentials)})


def test_settings_refuse_missing_file_and_shared_tokens(tmp_path):
    with pytest.raises(VsfConfigError):
        VsfSettings.load({})
    with pytest.raises(VsfConfigError):
        VsfSettings.load({"SOLAR_VSF_CREDENTIALS_FILE": str(tmp_path / "absent.json")})
    credentials = tmp_path / "credentials.json"
    credentials.write_text(json.dumps({"pe": "a", "ops": "a", "mgr": "c", "human": "d"}))
    with pytest.raises(VsfConfigError, match="distinct"):
        VsfSettings.load({"SOLAR_VSF_CREDENTIALS_FILE": str(credentials)})


def test_settings_defaults(tmp_path):
    credentials = tmp_path / "credentials.json"
    credentials.write_text(json.dumps({"pe": "a", "ops": "b", "mgr": "c", "human": "d"}))
    settings = VsfSettings.load({"SOLAR_VSF_CREDENTIALS_FILE": str(credentials)})
    assert (settings.url, settings.plant_id, settings.hold_clock) == ("http://127.0.0.1:8001", "plant-a", False)


def test_settings_repr_hides_tokens(vsf_backend):
    settings = settings_for(vsf_backend)
    assert "test-pe" not in repr(settings)
    assert "test-pe" not in str(settings)


def test_get_plant_returns_data(vsf_backend):
    assert call(settings_for(vsf_backend), "pe", "get", "/api/v1/plants/plant-a")["plant_id"] == "plant-a"


def test_health_is_unwrapped(vsf_backend):
    assert call(settings_for(vsf_backend), "pe", "health")["status"] == "ready"


def test_role_forbidden_maps_to_vsf_error(vsf_backend):
    with pytest.raises(VsfError) as raised:
        call(settings_for(vsf_backend), "ops", "post", "/api/v1/approvals/APR-0001/decision", {"decision": "approve"})
    assert (raised.value.status, raised.value.code) == (403, "not_allowed")
    assert raised.value.message


def test_none_query_values_are_omitted(vsf_backend):
    data = call(settings_for(vsf_backend), "pe", "get", "/api/v1/alarms", plant_id="plant-a", status=None)
    assert isinstance(data, (list, dict))
