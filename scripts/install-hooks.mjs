import { spawnSync } from 'node:child_process';

// Skip outside a git checkout, such as an installed package or source archive.
const inside = spawnSync('git', ['rev-parse', '--is-inside-work-tree'], { encoding: 'utf8' });
if (inside.status === 0 && inside.stdout.trim() === 'true') {
  const result = spawnSync('git', ['config', 'core.hooksPath', '.githooks'], { stdio: 'inherit' });
  process.exitCode = result.status ?? 1;
}
