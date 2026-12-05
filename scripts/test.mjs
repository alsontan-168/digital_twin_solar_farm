import { spawnSync } from 'node:child_process';

const [suite, ...args] = process.argv.slice(2);

function run(command, args) {
  const result = spawnSync(command, args, { stdio: 'inherit' });
  if (result.error) console.error(result.error.message);
  return result.status ?? 1;
}

function npmRun(script) {
  return run(process.execPath, [process.env.npm_execpath, 'run', script]);
}

let testStatus = 0;
if (suite === 'all' || suite === 'api') {
  const pytestArgs = suite === 'api' ? args : [];
  testStatus = run('uv', ['run', '--locked', 'pytest', '-q', ...pytestArgs]);
}

// The apps that live beside the backend: Helio (the operator UI) and the Command Centre (gateway and dashboards).
if (testStatus === 0 && (suite === 'all' || suite === 'apps')) {
  // the demo supervisor (scripts/demo-control.mjs) that rewinds the farm for Helio's Storylines
  testStatus ||= run(process.execPath, ['--test', 'scripts/demo-control.test.mjs']);
  for (const app of ['helio', 'command-centre']) {
    testStatus ||= run('npm', ['--prefix', app, 'test']);
  }
  testStatus ||= run('npm', ['--prefix', 'helio', 'run', 'build']) || run('npm', ['--prefix', 'helio', 'run', 'test:e2e']);
}

const lintStatus = npmRun('lint');
process.exitCode = testStatus || lintStatus;
