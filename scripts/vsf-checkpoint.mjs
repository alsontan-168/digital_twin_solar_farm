#!/usr/bin/env node
// Save or restore the platform and this app together, so the agents' inbox, SSE cursor and runs match the
// platform's events, tasks and clock (platform DUMMY-V2.md "完整检查点").
//
//   save <name>            snapshot the stopped platform and our SQLite into <dir>/<name>/ and <dir>/<name>.agents.sqlite3
//   restore <name> --yes   put both back; refuses unless the installed platform SHA matches the checkpoint
//
// Flags: --dir DIR (default data/vsf-checkpoints)  --platform-database FILE (default $VSF_DATABASE or the
// platform's var/platform.sqlite)  --agents-database FILE (default $SOLAR_DB_PATH or the app's default)
// --app-url URL (default http://127.0.0.1:8000)  --at ISO (save: required replay time; default the stopped platform's clock)
//
// Stop our app server and the platform first. This script reads no credentials and prints no tokens.
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { basename, dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const pin = JSON.parse(readFileSync(join(root, 'scripts', 'vsf-platform.json'), 'utf8'));
const vendor = join(root, '.vendor', 'solar-farm');
const backend = join(vendor, pin.backend);
const python = join(backend, '.venv', 'bin', 'python');
const RUNTIME_ID = 'solar-agents';
const USAGE = 'usage: vsf-checkpoint.mjs save <name> | restore <name> --yes  [--dir DIR] [--platform-database FILE] '
  + '[--agents-database FILE] [--app-url URL] [--at ISO]';

// SQLite work runs in the platform's venv python (stdlib sqlite3): the backup API copies a consistent database,
// WAL included, and replaces the destination in place.
const SQLITE = `
import json, sqlite3, sys
from pathlib import Path
def readonly(path):
    return sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True)
if sys.argv[1] == 'meta':
    with readonly(sys.argv[2]) as db:
        meta = {key: json.loads(value) for key, value in db.execute('SELECT key, value FROM meta')}
    print(json.dumps({'source_identity': meta.get('source_identity'), 'sim_now': meta.get('sim_now')}))
else:
    source, target = readonly(sys.argv[2]), sqlite3.connect(sys.argv[3])
    source.backup(target)
    target.close(); source.close()
`;

function fail(message, code = 1) {
  console.error(`vsf-checkpoint: ${message}`);
  process.exit(code);
}

function parse(argv) {
  const [command, name, ...rest] = argv;
  if (!['save', 'restore'].includes(command) || !name) fail(USAGE, 2);
  if (!/^[A-Za-z0-9][A-Za-z0-9._-]*$/.test(name)) fail('the checkpoint name may use letters, digits, ".", "_" and "-" only', 2);
  const options = { command, name, yes: false };
  const flags = { '--dir': 'dir', '--platform-database': 'platformDatabase', '--agents-database': 'agentsDatabase',
    '--app-url': 'appUrl', '--at': 'at' };
  for (let index = 0; index < rest.length; index += 1) {
    if (rest[index] === '--yes') { options.yes = true; continue; }
    const key = flags[rest[index]];
    if (!key || rest[index + 1] === undefined) fail(`unknown or incomplete flag ${rest[index]}\n${USAGE}`, 2);
    options[key] = rest[index + 1];
    index += 1;
  }
  const dir = resolve(options.dir ?? join(root, 'data', 'vsf-checkpoints'));
  return {
    ...options,
    dir,
    snapshot: join(dir, name),
    agentsCopy: join(dir, `${name}.agents.sqlite3`),
    platformDatabase: options.platformDatabase ? resolve(options.platformDatabase)
      : process.env.VSF_DATABASE ? resolve(backend, process.env.VSF_DATABASE) : join(backend, 'var', 'platform.sqlite'),
    agentsDatabase: resolve(options.agentsDatabase ?? process.env.SOLAR_DB_PATH ?? join(root, 'data', 'workspaces', 'solar-demo', 'farm.sqlite3')),
    appUrl: (options.appUrl ?? 'http://127.0.0.1:8000').replace(/\/$/, ''),
  };
}

function run(command, args, options = {}) {
  const result = spawnSync(command, args, { encoding: 'utf8', ...options });
  if (result.error) fail(`${basename(command)} could not start: ${result.error.message}`);
  return result;
}

function sqlite(...args) {
  const result = run(python, ['-c', SQLITE, ...args]);
  if (result.status !== 0) fail(`SQLite ${args[0]} failed:\n${result.stderr.trim()}`);
  return result.stdout;
}

function sha256(path) {
  return createHash('sha256').update(readFileSync(path)).digest('hex');
}

function gitHead(folder) {
  const result = run('git', ['-C', folder, 'rev-parse', 'HEAD']);
  return result.status === 0 ? result.stdout.trim() : null;
}

function platform(args, platformDatabase) {
  // Our env passes through except VSF_DATABASE, which is pinned to the database this script names.
  const env = { ...process.env, VSF_DATABASE: platformDatabase };
  const result = run(python, ['-m', 'vsf_platform', ...args], { cwd: backend, env });
  if (result.status !== 0) return { error: `the platform refused: ${result.stderr.trim().split('\n').pop()}` };
  return { manifest: JSON.parse(result.stdout) };
}

function iso(seconds) {
  // The platform keeps its replay clock as epoch seconds and reads times as MYT ISO strings.
  return `${new Date((seconds + 8 * 3600) * 1000).toISOString().slice(0, 19)}+08:00`;
}

async function requireAppStopped(appUrl) {
  try {
    await fetch(`${appUrl}/api/vsf/status`, { signal: AbortSignal.timeout(2000) });
  } catch {
    return;
  }
  fail(`the app at ${appUrl} is running. Stop it (and the platform) first, so neither database changes underneath.`);
}

function requireInstalled() {
  if (!existsSync(python)) fail('the platform is not installed: run `npm run vsf:setup`');
}

async function save(options) {
  requireInstalled();
  for (const path of [options.snapshot, options.agentsCopy]) if (existsSync(path)) fail(`${path} already exists`);
  if (!existsSync(options.platformDatabase)) fail(`no platform database at ${options.platformDatabase}`);
  if (!existsSync(options.agentsDatabase)) fail(`no app database at ${options.agentsDatabase}`);
  await requireAppStopped(options.appUrl);
  const meta = JSON.parse(sqlite('meta', options.platformDatabase));
  if (!meta.source_identity || typeof meta.sim_now !== 'number') fail('the platform database has no source identity or replay clock yet');
  const platformSha = gitHead(vendor);
  if (!platformSha) fail(`cannot read the installed platform SHA in ${vendor}`);
  mkdirSync(options.dir, { recursive: true });
  sqlite('copy', options.agentsDatabase, options.agentsCopy);
  // The platform's external-runtime companion: it checks source identity and clock, refuses credential keys,
  // and stores it in the snapshot with a digest.
  const scratch = mkdtempSync(join(tmpdir(), 'vsf-checkpoint-'));
  const companion = join(scratch, 'runtime.json');
  writeFileSync(companion, JSON.stringify({
    runtime_id: RUNTIME_ID, source_identity: meta.source_identity, sim_now: meta.sim_now,
    state: { platform_sha: platformSha, app_sha: gitHead(root), agents_database: basename(options.agentsCopy),
      agents_sha256: sha256(options.agentsCopy) },
  }, null, 2));
  const saved = platform(['checkpoint', '--checkpoint-dir', options.snapshot, '--runtime', companion, '--require-runtime',
    '--at', options.at ?? iso(meta.sim_now)], options.platformDatabase);
  rmSync(scratch, { recursive: true, force: true });
  if (saved.error) {
    rmSync(options.agentsCopy, { force: true });
    fail(saved.error);
  }
  console.log(JSON.stringify({ checkpoint: options.snapshot, agents_database: options.agentsCopy, platform_sha: platformSha,
    sim_now: iso(saved.manifest.sim_now) }, null, 2));
}

async function restore(options) {
  if (!options.yes) fail('stop the app and the platform, then use restore --yes. Both databases are replaced.', 2);
  requireInstalled();
  const runtimePath = join(options.snapshot, 'runtime.json');
  if (!existsSync(runtimePath) || !existsSync(options.agentsCopy)) fail(`${options.name} is not a joint checkpoint in ${options.dir}`);
  const { runtime_id: runtimeId, state } = JSON.parse(readFileSync(runtimePath, 'utf8'));
  if (runtimeId !== RUNTIME_ID || !state?.platform_sha) fail(`${options.name} was not saved by this script`);
  const installed = gitHead(vendor);
  if (state.platform_sha !== installed) {
    fail(`the checkpoint was saved on platform ${state.platform_sha} but ${installed ?? 'no platform'} is installed; `
      + 'check out the matching pin before restoring');
  }
  if (sha256(options.agentsCopy) !== state.agents_sha256) fail(`${options.agentsCopy} does not match the checkpoint digest`);
  await requireAppStopped(options.appUrl);
  const restored = platform(['restore', '--checkpoint-dir', options.snapshot, '--require-runtime', '--yes'], options.platformDatabase);
  if (restored.error) fail(`${restored.error}\nThe app database was left as it was.`);
  // The platform went first because it validates more (identity, clock, digests); ours is a plain copy.
  mkdirSync(dirname(options.agentsDatabase), { recursive: true });
  const copy = run(python, ['-c', SQLITE, 'copy', options.agentsCopy, options.agentsDatabase]);
  if (copy.status !== 0) {
    fail(`the platform was restored but the app database was not; re-run restore after fixing:\n${copy.stderr.trim()}`);
  }
  console.log(JSON.stringify({ restored: options.snapshot, agents_database: options.agentsDatabase, platform_sha: installed }, null, 2));
}

const options = parse(process.argv.slice(2));
await (options.command === 'save' ? save(options) : restore(options));
