"""scripts/vsf-checkpoint.mjs saves and restores the platform and our SQLite as one checkpoint."""

import json
import os
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx

from backend.storage import connect, initialize
from backend.vsf.inbox import Wakeup, enqueue
from tests.vsf_backend import ROOT, TOKENS, VSF_PLATFORM_SHA, start_vsf_backend

SCRIPT = ROOT / "scripts" / "vsf-checkpoint.mjs"


def checkpoint(*args, cwd=ROOT):
    env = {key: value for key, value in os.environ.items() if key not in {"VSF_DATABASE", "SOLAR_DB_PATH"}}
    return subprocess.run(["node", str(SCRIPT), *map(str, args)], cwd=cwd, env=env, capture_output=True, text=True,
                          timeout=120)


def inbox_seqs(db_path):
    with connect(db_path) as db:
        return [row[0] for row in db.execute("SELECT seq FROM vsf_inbox ORDER BY seq")]


def platform_time(folder):
    platform = start_vsf_backend(folder)
    try:
        return httpx.get(f"{platform.url}/health", timeout=10).json()["playback"]["time"], platform
    except BaseException:
        platform.stop()
        raise


class Running(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()

    def log_message(self, format, *args):
        pass


def test_joint_checkpoint_round_trip(tmp_path):
    folder = tmp_path / "vsf"
    platform = start_vsf_backend(folder)
    platform.clock(advance_minutes=30)
    platform.stop()
    db_path = tmp_path / "farm.sqlite3"
    initialize(db_path)
    with connect(db_path) as db:
        enqueue(db, 1, [Wakeup("pe", None, "routine.startup")])
        db.commit()
    app = ThreadingHTTPServer(("127.0.0.1", 0), Running)
    threading.Thread(target=app.serve_forever, daemon=True).start()
    common = ["--dir", tmp_path / "checkpoints", "--platform-database", folder / "platform.sqlite",
              "--agents-database", db_path]
    stopped = ["--app-url", "http://127.0.0.1:9"]
    try:
        refused = checkpoint("save", "rehearsal", *common, "--app-url", f"http://127.0.0.1:{app.server_address[1]}")
    finally:
        app.shutdown()
    assert refused.returncode == 1 and "is running" in refused.stderr
    assert not (tmp_path / "checkpoints" / "rehearsal").exists()

    saved = checkpoint("save", "rehearsal", *common, *stopped)
    assert saved.returncode == 0, saved.stderr
    assert not any(token in saved.stdout + saved.stderr for token in TOKENS.values())
    receipt = json.loads(saved.stdout)
    assert receipt["platform_sha"] == VSF_PLATFORM_SHA
    snapshot = tmp_path / "checkpoints" / "rehearsal"
    assert (snapshot / "platform.sqlite").exists() and (tmp_path / "checkpoints" / "rehearsal.agents.sqlite3").exists()
    runtime = json.loads((snapshot / "runtime.json").read_text())
    assert runtime["state"]["platform_sha"] == VSF_PLATFORM_SHA
    assert json.loads((snapshot / "manifest.json").read_text())["runtime_included"] is True
    assert checkpoint("save", "rehearsal", *common, *stopped).returncode == 1  # never overwrites

    # The rehearsal goes on: both sides move past the checkpoint.
    _, platform = platform_time(folder)
    moved = platform.clock(advance_minutes=60)["data"]["time"]
    platform.stop()
    with connect(db_path) as db:
        enqueue(db, 2, [Wakeup("ops", None, "routine.daily")])
        db.commit()
    assert inbox_seqs(db_path) == [1, 2]

    unconfirmed = checkpoint("restore", "rehearsal", *common, *stopped)
    assert unconfirmed.returncode == 2 and "--yes" in unconfirmed.stderr
    assert inbox_seqs(db_path) == [1, 2]

    restored = checkpoint("restore", "rehearsal", *common, *stopped, "--yes")
    assert restored.returncode == 0, restored.stderr
    assert inbox_seqs(db_path) == [1]
    back, platform = platform_time(folder)
    platform.stop()
    assert back == receipt["sim_now"] < moved


def test_restore_refuses_a_different_platform_sha(tmp_path):
    folder = tmp_path / "vsf"
    start_vsf_backend(folder).stop()
    db_path = tmp_path / "farm.sqlite3"
    initialize(db_path)
    common = ["--dir", tmp_path / "checkpoints", "--platform-database", folder / "platform.sqlite",
              "--agents-database", db_path, "--app-url", "http://127.0.0.1:9"]
    assert checkpoint("save", "old", *common).returncode == 0
    runtime_path = tmp_path / "checkpoints" / "old" / "runtime.json"
    runtime = json.loads(runtime_path.read_text())
    runtime["state"]["platform_sha"] = "0" * 40
    runtime_path.write_text(json.dumps(runtime))
    refused = checkpoint("restore", "old", *common, "--yes")
    assert refused.returncode == 1
    assert f"saved on platform {'0' * 40}" in refused.stderr and VSF_PLATFORM_SHA in refused.stderr


def test_checkpoint_names_cannot_escape_the_folder(tmp_path):
    refused = checkpoint("save", "../outside", "--dir", tmp_path)
    assert refused.returncode == 2 and not Path(tmp_path.parent / "outside").exists()
