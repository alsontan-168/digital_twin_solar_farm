"""Run the pinned platform for one browser test (tests/browser/server.ts).

Prints one JSON line with the platform's URL and credentials file, then serves until SIGTERM or
SIGINT, when it stops the platform and deletes its folder. The tokens stay in that file: the
browser test server reads them, and the browser only ever talks to /api/vsf/*.

An outage can be staged over stdin: the line "down" stops the platform but keeps its folder, and
"up" restarts it on the same folder and address. Each is acknowledged with a JSON line
{"state": "down" | "up"} once it has taken effect.
"""

import json
import signal
import sys
from pathlib import Path
from queue import Empty, SimpleQueue
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import urlparse

from tests.vsf_backend import start_vsf_backend


def read_commands(commands: SimpleQueue[str]) -> None:
    for line in sys.stdin:
        commands.put(line.strip())


def main() -> None:
    commands: SimpleQueue[str] = SimpleQueue()
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: commands.put("stop"))
    with TemporaryDirectory(prefix="vsf-e2e-") as folder:
        handle = start_vsf_backend(Path(folder))
        port = urlparse(handle.url).port
        try:
            print(json.dumps({"url": handle.url, "credentials_file": str(handle.credentials_file)}), flush=True)
            Thread(target=read_commands, args=(commands,), daemon=True).start()
            while True:
                try:
                    command = commands.get(timeout=0.5)
                except Empty:
                    continue
                if command == "stop":
                    break
                if command == "down":
                    handle.stop()
                elif command == "up":
                    handle = start_vsf_backend(Path(folder), port=port)
                else:
                    continue
                print(json.dumps({"state": command}), flush=True)
        finally:
            handle.stop()
    sys.stdout.flush()


if __name__ == "__main__":
    main()
