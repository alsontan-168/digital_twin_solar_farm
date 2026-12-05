#!/usr/bin/env node
// Demo supervisor: runs the farm platform and the agents backend for a demo, and rewinds them to a saved
// checkpoint on request, so Helio can offer "Restart from 09:45". The platform's clock only moves forward
// ("Backward time requires a reset"), so a rewind is: save the current run, stop the agents, stop the platform,
// restore the joint checkpoint (scripts/vsf-checkpoint.mjs), start the platform, start the agents.
//
//   node scripts/demo-control.mjs
//
// Environment (paths absolute or relative to the repository root):
//   PLATFORM_DATABASE           the platform's SQLite                          required
//   SOLAR_DB_PATH               the agents' SQLite                             required
//   SOLAR_VSF_CREDENTIALS_FILE  the platform's credentials.json                required
//   VSF_DATA_DIR                the out-v3 dataset    default .vendor/datasets/v3/out/vsf-dummy-data/out-v3
//   VSF_SCENARIO                default main          VSF_CLOCK_START   default 2026-12-05T09:45:00+08:00
//   CHECKPOINT_DIR              default data/vsf-checkpoints
//   PLATFORM_PORT 8001 · APP_PORT 8000 · DEMO_PORT 8090 · SOLAR_VSF_HOLD_CLOCK (passed on) · DEMO_LOG_DIR default data/demo-logs
//
// It listens on 127.0.0.1 only. Reach it through the gateway (/demo/*), which refuses changes from other websites.
// It reads no credentials itself and prints no tokens.
import { spawn, spawnSync } from 'node:child_process';
import { createWriteStream, existsSync, mkdirSync, readdirSync, readFileSync } from 'node:fs';
import http from 'node:http';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const NAME = /^[A-Za-z0-9][A-Za-z0-9._-]*$/;
const stamp = (d) => d.toISOString().replace(/\D/g, '').slice(0, 14).replace(/^(\d{8})/, '$1-');

/** The rewind sequence and its state. `ops` does the work; tests pass fakes. */
export function createDemoControl(ops, { now = () => new Date() } = {}) {
  let status = 'running', error = null, last = null;
  return {
    state: () => ({ status, error, last }),
    checkpoints: () => ops.checkpoints(),
    async rewind(name) {
      if (status === 'rewinding') throw Object.assign(new Error('The farm is already rewinding.'), { status: 409 });
      const known = await ops.checkpoints();
      if (!NAME.test(String(name)) || !known.some((c) => c.name === name)) {
        throw Object.assign(new Error(`No such checkpoint: ${name}`), { status: 404 });
      }
      status = 'rewinding'; error = null;
      const savedAs = `run-${stamp(now())}`;
      try {
        await ops.stopApp();
        await ops.stopPlatform();
        await ops.save(savedAs);
        await ops.restore(name);
        await ops.startPlatform();
        await ops.startApp();
        status = 'running'; last = { checkpoint: name, saved_as: savedAs, at: now().toISOString() };
      } catch (exc) {
        status = 'failed'; error = String(exc.message || exc);
        // bring the farm and the agents back on whatever databases are there, so the demo is not left down
        await ops.startPlatform().catch(() => {});
        await ops.startApp().catch(() => {});
        throw exc;
      }
    },
  };
}

function send(res, code, body) {
  res.writeHead(code, { 'content-type': 'application/json', 'cache-control': 'no-store' });
  res.end(JSON.stringify(body));
}

/** GET /demo/state · POST /demo/rewind {checkpoint} (answers 202 and rewinds in the background). */
export function demoServer(control) {
  return http.createServer(async (req, res) => {
    const p = req.url.split('?')[0];
    if (p === '/demo/state') {
      if (req.method !== 'GET') return send(res, 405, { ok: false });
      return send(res, 200, { ...control.state(), checkpoints: await control.checkpoints() });
    }
    if (p === '/demo/rewind') {
      if (req.method !== 'POST') return send(res, 405, { ok: false });
      let body = '';
      req.on('data', (c) => { body += c; if (body.length > 4096) req.destroy(); });
      return req.on('end', async () => {
        let name;
        try { name = JSON.parse(body || '{}').checkpoint; } catch { return send(res, 400, { ok: false, error: 'Send {"checkpoint": name}.' }); }
        const known = await control.checkpoints();
        if (!known.some((c) => c.name === name)) return send(res, 404, { ok: false, error: `No such checkpoint: ${name}` });
        if (control.state().status === 'rewinding') return send(res, 409, { ok: false, error: 'The farm is already rewinding.' });
        control.rewind(name).catch((exc) => console.error(`demo-control: rewind failed: ${exc.message}`));
        send(res, 202, { ok: true, status: 'rewinding', checkpoint: name });
      });
    }
    send(res, 404, { ok: false, error: 'Not a demo route.' });
  });
}

/* ---------------- the real processes ---------------- */

function liveOps(env) {
  const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
  const at = (p) => resolve(root, p);
  const need = (k) => { if (!env[k]) throw new Error(`Set ${k}.`); return at(env[k]); };
  const cfg = {
    platformDb: need('PLATFORM_DATABASE'), appDb: need('SOLAR_DB_PATH'), credentials: need('SOLAR_VSF_CREDENTIALS_FILE'),
    dataDir: at(env.VSF_DATA_DIR || '.vendor/datasets/v3/out/vsf-dummy-data/out-v3'), scenario: env.VSF_SCENARIO || 'main',
    clockStart: env.VSF_CLOCK_START || '2026-12-05T09:45:00+08:00', dir: at(env.CHECKPOINT_DIR || 'data/vsf-checkpoints'),
    platformPort: Number(env.PLATFORM_PORT || 8001), appPort: Number(env.APP_PORT || 8000), logs: at(env.DEMO_LOG_DIR || 'data/demo-logs'),
  };
  mkdirSync(cfg.logs, { recursive: true });
  const children = {};

  function start(key, command, args, extraEnv, ready) {
    const log = createWriteStream(join(cfg.logs, `${key}.log`), { flags: 'a' });
    const child = spawn(command, args, { cwd: root, env: { ...process.env, ...extraEnv }, detached: true, stdio: ['ignore', 'pipe', 'pipe'] });
    child.stdout.pipe(log); child.stderr.pipe(log);
    children[key] = child;
    child.on('exit', () => { if (children[key] === child) delete children[key]; });
    return waitFor(ready, key === 'platform' ? 900_000 : 120_000, () => !children[key]);
  }
  async function stop(key) {
    const child = children[key];
    if (!child) return;
    const gone = new Promise((r) => child.once('exit', r));
    try { process.kill(-child.pid, 'SIGTERM'); } catch { /* already gone */ }
    const timer = setTimeout(() => { try { process.kill(-child.pid, 'SIGKILL'); } catch { /* gone */ } }, 20_000);
    await gone; clearTimeout(timer);
  }
  const checkpoint = (...args) => {
    const r = spawnSync(process.execPath, [join(root, 'scripts', 'vsf-checkpoint.mjs'), ...args, '--dir', cfg.dir,
      '--platform-database', cfg.platformDb, '--agents-database', cfg.appDb,
      '--app-url', `http://127.0.0.1:${cfg.appPort}`], { cwd: root, encoding: 'utf8' });
    if (r.status !== 0) throw new Error((r.stderr || r.stdout || 'vsf-checkpoint failed').trim().split('\n').pop());
  };
  return {
    async checkpoints() {
      if (!existsSync(cfg.dir)) return [];
      return readdirSync(cfg.dir, { withFileTypes: true })
        .filter((d) => d.isDirectory() && NAME.test(d.name) && existsSync(join(cfg.dir, `${d.name}.agents.sqlite3`)))
        .map((d) => {
          let simNow = null;
          try { simNow = JSON.parse(readFileSync(join(cfg.dir, d.name, 'runtime.json'), 'utf8')).sim_now; } catch { /* unreadable */ }
          return { name: d.name, at: simNow ? new Date(simNow * 1000).toISOString() : null };
        }).sort((a, b) => a.name.localeCompare(b.name));
    },
    stopApp: () => stop('app'),
    stopPlatform: () => stop('platform'),
    save: async (name) => checkpoint('save', name),
    restore: async (name) => checkpoint('restore', name, '--yes'),
    startPlatform: () => start('platform', 'npm', ['run', '-s', 'vsf:serve', '--', '--data-dir', cfg.dataDir, '--scenario', cfg.scenario,
      '--database', cfg.platformDb, '--credentials', cfg.credentials, '--port', String(cfg.platformPort)],
    { VSF_CLOCK_START: cfg.clockStart },
    async () => (await getJson(`http://127.0.0.1:${cfg.platformPort}/health`))?.status === 'ready'),
    startApp: () => start('app', 'uv', ['run', '--locked', 'uvicorn', 'backend.api:app', '--host', '127.0.0.1', '--port', String(cfg.appPort), '--workers', '1'],
      { SOLAR_VSF_URL: `http://127.0.0.1:${cfg.platformPort}`, SOLAR_VSF_CREDENTIALS_FILE: cfg.credentials, SOLAR_DB_PATH: cfg.appDb },
      async () => Boolean(await getJson(`http://127.0.0.1:${cfg.appPort}/api/vsf/status`))),
    stopAll: async () => { await stop('app'); await stop('platform'); },
  };
}

async function getJson(url) {
  try { const r = await fetch(url, { signal: AbortSignal.timeout(2000) }); return r.ok ? await r.json() : null; } catch { return null; }
}

async function waitFor(ready, ms, died) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    if (died()) throw new Error('The process exited while starting; see data/demo-logs.');
    if (await ready()) return;
    await new Promise((r) => setTimeout(r, 1000));
  }
  throw new Error('Timed out waiting for the server to be ready.');
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const ops = liveOps(process.env);
  const control = createDemoControl(ops);
  const port = Number(process.env.DEMO_PORT || 8090);
  console.log('demo-control: starting the platform and the agents…');
  await ops.startPlatform();
  await ops.startApp();
  demoServer(control).listen(port, '127.0.0.1', () => console.log(`demo-control on http://127.0.0.1:${port}  (GET /demo/state · POST /demo/rewind)`));
  for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, async () => { await ops.stopAll(); process.exit(0); });
}
