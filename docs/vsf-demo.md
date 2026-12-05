# Platform demo runbook

This runbook runs the three agents against the [Solar-Farm platform](https://github.com/khkam/Solar-Farm) on the
out-v3 `main` scenario. It covers a rehearsal and a joint checkpoint, so a demo can restart from a known moment.
It replaces the v1 shared-demo runbook, which drove the built-in simulator and was removed with it
(`docs/shared-demo.md` at commit e924677). The
[integration design](backend-integration/README.md) explains how the app and the platform connect.

The platform and this app each keep a SQLite database. The platform holds events, incidents, tasks, approvals and the
clock. The app holds the agents' inbox, SSE cursor, runs and spend. A checkpoint must capture both at the same moment.
If only one is restored, the agents replay or miss events.

## 1. Install the platform and its data

```sh
npm run vsf:setup                      # the pinned SHA in .vendor/solar-farm (no-op when current)
cd .vendor/solar-farm
# Download vsf-out-v3.zip and SHA256SUMS.txt from the dataset-v3 release, then:
shasum -a 256 -c SHA256SUMS.txt --ignore-missing
unzip vsf-out-v3.zip -d .              # gives vsf-dummy-data/out-v3/vsf_data.db and vsf_truth.db
cd virtual-solar-farm/backend
.venv/bin/python -m vsf_platform init  # writes var/credentials.json, one token per role
cd ../../../..
```

`var/credentials.json` stays in the git-ignored vendor tree. Never paste a token into chat, the browser or a log.
The app reads the file. It gives each agent only its own role's token and keeps the `human` token on the server.

## 2. Start the platform on `main`

```sh
VSF_CLOCK_START=2026-12-05T09:45:00+08:00 npm run vsf:serve -- \
  --data-dir .vendor/solar-farm/vsf-dummy-data/out-v3 --scenario main \
  --database .vendor/solar-farm/virtual-solar-farm/backend/var/team-main.sqlite \
  --credentials .vendor/solar-farm/virtual-solar-farm/backend/var/credentials.json --port 8001
curl -fsS http://127.0.0.1:8001/health | jq '{status, playback}'
```

The platform starts paused. The first start on a new database publishes every observation up to the clock. This can
take several minutes. Wait for `"status": "ready"`. Use a separate `--database` for `partial`. Do not switch a
running database between scenarios.

## 3. Start the app

Model calls go to the model endpoint configured in the ignored `.env`, OpenAI's API or a local CLI Proxy (see the [README](../README.md)).

```sh
export SOLAR_VSF_URL=http://127.0.0.1:8001
export SOLAR_VSF_CREDENTIALS_FILE="$PWD/.vendor/solar-farm/virtual-solar-farm/backend/var/credentials.json"
export SOLAR_VSF_HOLD_CLOCK=1
export SOLAR_DB_PATH="$PWD/data/vsf-demo/farm.sqlite3"
npm run build
uv run --locked uvicorn backend.api:app --host 127.0.0.1 --port 8000 --workers 1
curl -fsS http://127.0.0.1:8000/api/vsf/status | jq
```

`/api/vsf/status` reports the platform state, the playback position and whether a model is configured.

`SOLAR_VSF_HOLD_CLOCK=1` pauses the platform clock while any agent run is active and resumes it when the last run
ends. At a high replay speed, an approval can otherwise expire while a model is thinking. The hold yields to the
operator in two cases:

- If you paused the clock before a run, it stays paused after the run.
- If you change the clock during a run (resume it, step it or change its speed), the app leaves it as you set it.

If the app stops in the middle of a run, the clock can stay paused. Resume it yourself.

## 4. Rehearse

You are the operator and you drive the clock. Use the clock panel in this app, or the Helio Command Centre's
clock buttons (its gateway on http://127.0.0.1:8080 adds the `human` token server-side). `speed` is a multiplier:
4 means four simulated seconds per real second. Helio's 3D farm is at http://127.0.0.1:8080/helio.html and its
dashboard at http://127.0.0.1:8080/dashboard.html.

From a shell, post to the platform with the `human` token. The token is read from the file and never echoed.

```sh
clock() { curl -fsS -X POST http://127.0.0.1:8001/admin/clock -H 'Content-Type: application/json' \
  -H "Authorization: Bearer $(jq -r .human "$SOLAR_VSF_CREDENTIALS_FILE")" -d "$1" | jq .data; }
clock '{"speed": 4, "paused": false}'   # run at 4x
clock '{"paused": true}'                # stop at a decision point
clock '{"advance_minutes": 30}'         # step while paused
```

Follow the call flow in the platform's `docs/剧本 MCP 调用流程.md`: start at 09:45, then the 10:25 trigger, the
inspection, the cleaning approval, the cleaning and the six-point verification. Pause at each decision. Never step
past a pending approval or handoff.

## 5. Save and restore a joint checkpoint

Pause the clock at the moment you want to keep, and let any active agent run finish. Then stop the app (Ctrl-C)
and the platform (Ctrl-C). If you stop the app in the middle of a run, the next start re-runs that wakeup with the
same idempotency keys. Use the same environment as the app, so the script finds both databases.

```sh
node scripts/vsf-checkpoint.mjs save main-0945 \
  --platform-database .vendor/solar-farm/virtual-solar-farm/backend/var/team-main.sqlite
```

The checkpoint goes in `data/vsf-checkpoints/` (git-ignored, or choose with `--dir`):

- `main-0945/` holds the platform's own checkpoint: `platform.sqlite`, `manifest.json`, and a `runtime.json`
  companion. The companion records the platform SHA, our commit, and the digest of our copy.
- `main-0945.agents.sqlite3` is a consistent copy of `SOLAR_DB_PATH`.

The platform checks that the snapshot's replay time is the time you expect. The script passes the stopped
platform's own clock unless you give `--at 2026-12-05T09:45:00+08:00`. Saving refuses an existing name.

To return to the checkpoint, stop the app and the platform again, then run:

```sh
node scripts/vsf-checkpoint.mjs restore main-0945 --yes \
  --platform-database .vendor/solar-farm/virtual-solar-farm/backend/var/team-main.sqlite
```

`--yes` is the operator's confirmation, as in the platform's own `restore --yes`. Both databases are replaced.

Restore refuses in these cases, and changes nothing:

- The installed platform SHA differs from the one in the checkpoint. Check out the matching pin first.
- Our copy fails its digest.
- The app still answers at `--app-url` (default `http://127.0.0.1:8000`).
- The platform finds a different dataset, an active service, or a damaged snapshot.

The platform is restored first because it validates more. If copying our database then fails, the script says so.
Re-run the restore after fixing the cause.

Start the platform and the app again with the same commands. The agents resume from the restored inbox and SSE
cursor. The clock is where the checkpoint left it, and paused.

The script reads no credentials and prints no tokens.
