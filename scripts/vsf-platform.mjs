#!/usr/bin/env node
// Fetch and run the pinned Solar-Farm platform (khkam/Solar-Farm) for local dev and tests.
//   setup                     clone into .vendor/solar-farm at the pinned SHA and build its venv
//   serve [--data-dir DIR] [--scenario NAME] [--port N] [--database FILE] [--credentials FILE]
import { spawnSync, spawn } from 'node:child_process';
import { existsSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const pin = JSON.parse(readFileSync(join(root, 'scripts', 'vsf-platform.json'), 'utf8'));
const vendor = join(root, '.vendor', 'solar-farm');
const backend = join(vendor, pin.backend);
const python = join(backend, '.venv', 'bin', 'python');
const marker = join(vendor, '.vsf-installed');

function run(command, args, options = {}) {
  const result = spawnSync(command, args, { stdio: 'inherit', ...options });
  if (result.status !== 0) {
    console.error(`vsf-platform: ${command} ${args.join(' ')} failed`);
    process.exit(result.status ?? 1);
  }
}

function head() {
  const result = spawnSync('git', ['-C', vendor, 'rev-parse', 'HEAD'], { encoding: 'utf8' });
  return result.status === 0 ? result.stdout.trim() : '';
}

function setup() {
  if (existsSync(marker) && readFileSync(marker, 'utf8').trim() === pin.sha && head() === pin.sha && existsSync(python)) {
    console.log(`vsf-platform: ${pin.sha.slice(0, 7)} already installed`);
    return;
  }
  if (!existsSync(join(vendor, '.git'))) run('git', ['clone', '--quiet', pin.repository, vendor]);
  if (head() !== pin.sha) {
    run('git', ['-C', vendor, 'fetch', '--quiet', 'origin', pin.sha]);
    run('git', ['-C', vendor, 'checkout', '--quiet', '--detach', pin.sha]);
  }
  run('uv', ['venv', '--quiet', '--allow-existing', '--python', '3.12', join(backend, '.venv')]);
  run('uv', ['pip', 'install', '--quiet', '--python', python, '-e', '.[dev]'], { cwd: backend });
  writeFileSync(marker, `${pin.sha}\n`);
  console.log(`vsf-platform: installed ${pin.sha.slice(0, 7)} in ${vendor}`);
}

function serve(argv) {
  if (!existsSync(python)) {
    console.error('vsf-platform: run `npm run vsf:setup` first');
    process.exit(1);
  }
  const flags = { '--data-dir': 'VSF_DATA_DIR', '--scenario': 'VSF_SCENARIO', '--port': 'VSF_PORT',
    '--database': 'VSF_DATABASE', '--credentials': 'VSF_CREDENTIALS_FILE' };
  const env = { ...process.env, VSF_HOST: '127.0.0.1', VSF_PAUSED: '1' };
  for (let index = 0; index < argv.length; index += 2) {
    const name = flags[argv[index]];
    if (!name || argv[index + 1] === undefined) {
      console.error(`vsf-platform: unknown or incomplete flag ${argv[index]}`);
      process.exit(2);
    }
    env[name] = ['VSF_DATA_DIR', 'VSF_DATABASE', 'VSF_CREDENTIALS_FILE'].includes(name) ? resolve(argv[index + 1]) : argv[index + 1];
  }
  const graceful = env.VSF_GRACEFUL_SHUTDOWN_SECONDS;
  // The demo needs a bounded shutdown even while an open farm tab keeps an event stream connected.
  const args = graceful === undefined ? ['-m', 'vsf_platform', 'serve']
    : ['-m', 'uvicorn', 'vsf_platform.app:create_app', '--factory', '--host', env.VSF_HOST, '--port', env.VSF_PORT || '8001',
      '--timeout-graceful-shutdown', graceful];
  const child = spawn(python, args, { cwd: backend, env, stdio: 'inherit' });
  for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, () => child.kill(signal));
  child.on('exit', (code) => process.exit(code ?? 0));
}

const [command, ...rest] = process.argv.slice(2);
if (command === 'setup') setup();
else if (command === 'serve') serve(rest);
else {
  console.error('usage: vsf-platform.mjs setup | serve [--data-dir DIR] [--scenario NAME] [--port N] [--database FILE] [--credentials FILE]');
  process.exit(2);
}
