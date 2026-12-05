"""The pinned Solar-Farm platform starts for integration tests."""

import httpx

from tests.vsf_backend import start_vsf_backend


def test_platform_starts_paused_at_fixture_time(tmp_path):
    # Its own platform: the shared session instance's clock moves as other tests run.
    platform = start_vsf_backend(tmp_path)
    try:
        health = httpx.get(f"{platform.url}/health", timeout=5).json()
    finally:
        platform.stop()
    assert health["ok"] is True
    assert health["playback"]["paused"] is True
    assert health["playback"]["time"].startswith("2026-11-29T09:45")
