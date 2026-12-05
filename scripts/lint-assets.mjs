import { execFileSync, spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

// Include new files before they are staged and skip local build and worktree directories.
const files = execFileSync('git', [
  'ls-files', '-z', '--cached', '--others', '--exclude-standard', '--', '*.css', '*.html', '*.sh',
], { encoding: 'utf8' }).split('\0')
  // Command Centre joins root lint after the gateway moves here (after the 12/5 demo).
  .filter(path => path && existsSync(path) && !path.startsWith('command-centre/') && !path.startsWith('helio/out/'));

function lint(command, args, inputs) {
  if (!inputs.length) return;
  const result = spawnSync(command, [...args, '--', ...inputs], { stdio: 'inherit' });
  if (result.error) throw result.error;
  if (result.status !== 0) process.exit(result.status ?? 1);
}

const biome = fileURLToPath(import.meta.resolve('@biomejs/biome/bin/biome'));
lint(process.execPath, [biome, 'lint', '--only=correctness', '--only=a11y', '--error-on-warnings'],
  files.filter(path => /\.(css|html)$/.test(path)));
lint('uv', ['run', '--locked', 'shellcheck'], files.filter(path => path.endsWith('.sh')));
