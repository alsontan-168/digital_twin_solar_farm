"""Start the pinned Solar-Farm platform (see scripts/vsf-platform.mjs) for integration tests."""

import json
import os
import signal
import socket
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import pytest

from tests.vsf_fixture_bundle import CLOCK_START, write_fixture_bundle

ROOT = Path(__file__).resolve().parents[1]
PIN = json.loads((ROOT / "scripts" / "vsf-platform.json").read_text())
VSF_PLATFORM_SHA = PIN["sha"]
VENDOR = ROOT / ".vendor" / "solar-farm"
PYTHON = VENDOR / PIN["backend"] / ".venv" / "bin" / "python"
TOKENS = {role: f"test-{role}" for role in ("pe", "ops", "mgr", "human")}
READY_SECONDS = 60


@dataclass
class VsfHandle:
    url: str
    credentials_file: Path
    process: subprocess.Popen = field(repr=False)
    log: Path

    def clock(self, **body) -> dict:
        response = httpx.post(f"{self.url}/admin/clock", json=body, timeout=30,
                              headers={"Authorization": f"Bearer {TOKENS['human']}"})
        response.raise_for_status()
        return response.json()

    def stop(self) -> None:
        if self.process.poll() is None:
            self.process.send_signal(signal.SIGTERM)
            try:
                self.process.wait(10)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(5)


def _require_platform():
    if PYTHON.exists():
        return
    message = "The pinned platform is not installed: run `npm run vsf:setup`."
    if os.environ.get("CI") == "true":
        pytest.fail(message)
    pytest.skip(message)


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def start_vsf_backend(tmp_path: Path, port: int | None = None) -> VsfHandle:
    """A platform owned by one test; call stop() when done. Starting again on the same folder restarts it,
    at the same address when `port` repeats the first start's port."""
    _require_platform()
    bundle = tmp_path / "bundle"
    if not bundle.exists():  # rewriting the bundle would read as a changed dataset on restart
        write_fixture_bundle(bundle)
    credentials = tmp_path / "credentials.json"
    credentials.write_text(json.dumps(TOKENS))
    credentials.chmod(0o600)
    port = port or _free_port()
    env = {key: value for key, value in os.environ.items() if not key.startswith("VSF_")}
    env.update(VSF_DATA_DIR=str(bundle), VSF_DATABASE=str(tmp_path / "platform.sqlite"),
               VSF_CREDENTIALS_FILE=str(credentials), VSF_CLOCK_START=CLOCK_START, VSF_PAUSED="1",
               VSF_HOST="127.0.0.1", VSF_PORT=str(port))
    log = tmp_path / "platform.log"
    with log.open("wb") as output:
        # cwd is the test folder so the platform's load_dotenv() finds no stray .env.
        process = subprocess.Popen([str(PYTHON), "-m", "vsf_platform", "serve"], cwd=tmp_path, env=env,
                                   stdout=output, stderr=subprocess.STDOUT)
    handle = VsfHandle(url=f"http://127.0.0.1:{port}", credentials_file=credentials, process=process, log=log)
    deadline = time.monotonic() + READY_SECONDS
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"The platform exited ({process.returncode}):\n{log.read_text()[-2000:]}")
        try:
            if httpx.get(f"{handle.url}/health", timeout=2).json().get("status") == "ready":
                return handle
        except httpx.HTTPError:
            pass
        time.sleep(.2)
    handle.stop()
    raise RuntimeError(f"The platform was not ready within {READY_SECONDS} s:\n{log.read_text()[-2000:]}")


@pytest.fixture(scope="session")
def vsf_backend(tmp_path_factory):
    handle = start_vsf_backend(tmp_path_factory.mktemp("vsf"))
    yield handle
    handle.stop()
