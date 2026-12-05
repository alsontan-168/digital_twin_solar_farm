# Solar Farm Agents

Three AI agents run a utility-scale solar farm on the Virtual Solar Farm platform: Farm Manager coordinates decisions and approvals, Platform Engineer diagnoses and verifies, and Field Ops Manager runs field tasks.

The farm is the [Solar-Farm platform](https://github.com/khkam/Solar-Farm), a separate service pinned by SHA in `scripts/vsf-platform.json`. It owns the farm data, detection, incidents, tasks, approvals and the simulated clock. This repo owns the agents, the operator UI, chat and DMs, and the read-only evidence connectors. Model calls are real and go to the model endpoint you configure: OpenAI's API or a local CLI Proxy.

| Folder | What it is | Runs on |
| --- | --- | --- |
| `backend/` | The agents: a Python/FastAPI app using the OpenAI Agents SDK (chat, DMs, the agent feed, settings, connectors) | :8000 |
| `helio/` | Helio, the operator UI, including the Agents tab. Plain JavaScript bundled by esbuild into one `out/index.html` | served by the gateway |
| `command-centre/` | The same-origin gateway (keeps every token on the server) and the Command Centre dashboards | :8080 |

## Project documents

- [Platform integration (architecture section J)](docs/architecture.md#j-platform-integration)
- [Integration design](docs/backend-integration/README.md) and [plan](docs/backend-integration/plan.md)
- [Platform demo runbook](docs/vsf-demo.md)
- [Project context and solar-farm research](docs/project.md)
- [Three-agent architecture and v1 history](docs/architecture.md)
- [v1 implementation order](docs/implementation-plan.md)
- [Implementation issues](https://github.com/CJYik/digital_twin_solar_farm/issues)
- [Issue tracker conventions](docs/agents/issue-tracker.md)

## Set up with the platform

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), Node.js 22.12 or later, and git. Run these commands from the repository root in a macOS or Linux shell. uv uses Python 3.12 from `.python-version` and installs it if needed.

```sh
uv sync --locked
npm ci
npm ci --prefix helio && npm ci --prefix command-centre
npm run vsf:setup    # clone the pinned platform SHA into .vendor/solar-farm and build its venv (no-op when current)
```

`.vendor/solar-farm` is git-ignored. Never change the platform there; bump the pin in `scripts/vsf-platform.json` instead.

### Platform data and credentials

The demo uses the platform's out-v3 dataset. Download and unpack it, then create the platform's role tokens, as described in [section 1 of the demo runbook](docs/vsf-demo.md#1-install-the-platform-and-its-data). `python -m vsf_platform init` writes `var/credentials.json` with one token each for `pe`, `ops`, `mgr` and `human`.

The credentials file stays in the git-ignored vendor tree or another ignored location. Never commit it, and never paste a token into chat, the browser or a log. The app reads it from `SOLAR_VSF_CREDENTIALS_FILE`. Each agent gets only its own role's token, and the `human` token stays on the server.

### Start the platform

```sh
VSF_CLOCK_START=2026-12-05T09:45:00+08:00 npm run vsf:serve -- \
  --data-dir .vendor/solar-farm/vsf-dummy-data/out-v3 --scenario main \
  --database .vendor/solar-farm/virtual-solar-farm/backend/var/team-main.sqlite \
  --credentials .vendor/solar-farm/virtual-solar-farm/backend/var/credentials.json --port 8001
curl -fsS http://127.0.0.1:8001/health
```

The platform starts paused. The first start on a new database can take several minutes; wait until `/health` reports `"status": "ready"`. Use a separate `--database` for each scenario. [Section 2 of the demo runbook](docs/vsf-demo.md#2-start-the-platform-on-main) has the details.

### Model endpoint

Agent runs and chat need a model endpoint: OpenAI's API with your own API key (`OPENAI_BASE_URL=https://api.openai.com/v1`), or a local CLI Proxy (`http://127.0.0.1:<port>/v1`). Copy `.env.example` to `.env` (git-ignored) and fill in your own `OPENAI_BASE_URL` and `OPENAI_API_KEY`, optionally `OPENAI_MODEL` and `OPENAI_SERVICE_TIER`, plus the platform settings. Any other address is refused. The gateway has its own `command-centre/.env.example`. Without them the app starts, but agents do not run and `/api/vsf/status` reports the model as `missing`.

### Start the app

```sh
export SOLAR_VSF_URL=http://127.0.0.1:8001
export SOLAR_VSF_CREDENTIALS_FILE="$PWD/.vendor/solar-farm/virtual-solar-farm/backend/var/credentials.json"
export SOLAR_VSF_HOLD_CLOCK=1    # optional: pause the platform clock while an agent run is active
uv run --locked uvicorn backend.api:app --host 127.0.0.1 --port 8000 --workers 1
curl -fsS http://127.0.0.1:8000/api/vsf/status
```

| Variable | Meaning | Default |
| --- | --- | --- |
| `SOLAR_VSF_CREDENTIALS_FILE` | Path to the platform's `credentials.json` (`{role: token}`) | required; without it the platform runtime does not start and `/api/vsf/status` reports `disabled` |
| `SOLAR_VSF_URL` | Platform base URL | `http://127.0.0.1:8001` |
| `SOLAR_VSF_PLANT_ID` | Plant to follow | `plant-a` |
| `SOLAR_VSF_HOLD_CLOCK` | `1` pauses the platform clock while any agent run is active and resumes it when the last one ends. It leaves the clock alone if you paused or changed it yourself. | `0` |
| `SOLAR_DB_PATH` | The app's SQLite database (workspace, chat, agent inbox, SSE cursor, runs, spend) | `data/workspaces/solar-demo/farm.sqlite3` |

Run one worker: the agent runtimes and the clock hold live in the app process.

### Start the gateway and open Helio

```sh
cd command-centre
npm run helio && npm run build      # build Helio into the Command Centre
VSF_CREDENTIALS="$PWD/../.vendor/solar-farm/virtual-solar-farm/backend/var/credentials.json" npm run gateway
```

Open [Helio](http://127.0.0.1:8080/helio.html). The gateway serves the UI and forwards `/api/v1/*` to the platform and `/agent/*` to the agents backend on :8000; the [API docs](http://127.0.0.1:8000/docs) stay on the backend. The browser never holds a platform token, and the gateway refuses cross-site writes. As Operator Alice you can decide approvals that need the operator, and pause, resume, speed up or step the clock. The persona switch is a demo convenience, not authentication: anyone who can open the UI can act as the operator.

If the platform goes down, the UI shows "Platform unavailable — agents paused". No agent run starts, and the agents resume from their stored event cursor when it is back.

To rehearse a scenario and save a joint checkpoint of the platform and the app, follow the [platform demo runbook](docs/vsf-demo.md).

### Agent settings and connectors

In Helio's Agents tab, open an agent and its **Settings** to edit its instructions (Soul, `SOUL.md`), shared memory notes (Memory, `MEMORY.md`), tool permissions (Tools) and its sources (Connectors). The gateway acts as Operator Alice. Settings persist per agent in the workspace database and apply to new runs. See [agent settings and connector behavior](docs/design.md#agent-settings-and-connectors).

Connectors add read-only evidence for chat: remote MCP servers, a [Supabase source](docs/supabase-connector.md) and [imported inspection snapshots](docs/inspection-snapshots.md). Helio adds and approves MCP servers today; Supabase sign-in and inspection-media upload come next (the old React UI that had them was removed and is in git history before this change).

## Development and verification

For Helio work, edit `helio/src`, run `npm run build` in `helio/`, then `npm run helio && npm run build` in `command-centre/`. The running gateway serves the new build from disk without a restart.

```sh
npx --prefix helio playwright install chromium --only-shell
npm test
npm run typecheck
```

`npm test` runs the Python tests, then Helio's unit and browser tests (against a stand-in gateway) and the Command Centre's tests, then lint. `npm run test:apps` runs only the two apps' suites.

Platform tests start their own paused platform on a free loopback port from a small fixture bundle (`tests/vsf_backend.py`) and drive its clock. They need `npm run vsf:setup` first. They skip locally when `.vendor/solar-farm` is missing and fail in CI.
