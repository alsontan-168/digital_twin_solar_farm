// The demo supervisor restores the farm and agents from a checkpoint, one rewind at a time.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createDemoControl, demoServer } from './demo-control.mjs';

function fakes({ failOn } = {}) {
  const calls = [];
  const step = (name) => async (...args) => {
    calls.push(args.length ? `${name} ${args.join(' ')}` : name);
    if (failOn === name) throw new Error(`${name} broke`);
  };
  return {
    calls,
    ops: {
      checkpoints: async () => [{ name: 'main-0945', at: '2026-12-05T09:45:00+08:00' }],
      stopApp: step('stopApp'), stopPlatform: step('stopPlatform'), save: step('save'), restore: step('restore'),
      startPlatform: step('startPlatform'), startApp: step('startApp'),
    },
  };
}
const NOW = () => new Date('2026-12-05T10:00:07Z');

test('a rewind restores the checkpoint without archiving the current run', async () => {
  const { calls, ops } = fakes({ failOn: 'save' });
  const control = createDemoControl(ops, { now: NOW });
  await control.rewind('main-0945');
  assert.deepEqual(calls, ['stopApp', 'stopPlatform', 'restore main-0945', 'startPlatform', 'startApp']);
  assert.equal(control.state().status, 'running');
  assert.deepEqual(control.state().last, {checkpoint: 'main-0945', at: NOW().toISOString()});
});

test('only a listed checkpoint can be restored', async () => {
  const { calls, ops } = fakes();
  const control = createDemoControl(ops, { now: NOW });
  await assert.rejects(control.rewind('../etc'), /No such checkpoint/);
  await assert.rejects(control.rewind('main-1200'), /No such checkpoint/);
  assert.deepEqual(calls, []);
});

test('a second rewind while one is running is refused', async () => {
  const { ops } = fakes();
  let release;
  ops.restore = () => new Promise((r) => { release = r; });
  const control = createDemoControl(ops, { now: NOW });
  const first = control.rewind('main-0945');
  await new Promise((r) => setImmediate(r));
  assert.equal(control.state().status, 'rewinding');
  await assert.rejects(control.rewind('main-0945'), /already rewinding/);
  release(); await first;
  assert.equal(control.state().status, 'running');
});

test('two simultaneous rewind requests only restore once', async () => {
  const { calls, ops } = fakes();
  const control = createDemoControl(ops);
  const results = await Promise.allSettled([control.rewind('main-0945'), control.rewind('main-0945')]);
  assert.equal(results[0].status, 'fulfilled');
  assert.equal(results[1].reason.status, 409);
  assert.equal(calls.filter((call) => call === 'restore main-0945').length, 1);
});

test('a failed step is reported and the servers are started again', async () => {
  const { calls, ops } = fakes({ failOn: 'restore' });
  const control = createDemoControl(ops, { now: NOW });
  await assert.rejects(control.rewind('main-0945'), /restore broke/);
  assert.equal(control.state().status, 'failed');
  assert.match(control.state().error, /restore broke/);
  // whatever failed, the farm and the agents are brought back up on what is there
  assert.deepEqual(calls.slice(-2), ['startPlatform', 'startApp']);
});

async function serve(control) {
  const server = demoServer(control).listen(0, '127.0.0.1');
  await new Promise((r) => server.once('listening', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  return { server, base };
}

test('the HTTP side lists checkpoints and starts a rewind', async () => {
  const { calls, ops } = fakes();
  const { server, base } = await serve(createDemoControl(ops, { now: NOW }));
  try {
    const state = await (await fetch(`${base}/demo/state`)).json();
    assert.equal(state.status, 'running');
    assert.deepEqual(state.checkpoints.map((c) => c.name), ['main-0945']);
    const r = await fetch(`${base}/demo/rewind`, { method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ checkpoint: 'main-0945' }) });
    assert.equal(r.status, 202);
    for (let i = 0; i < 50 && calls.length < 5; i += 1) await new Promise((res) => setTimeout(res, 10));
    assert.deepEqual(calls, ['stopApp', 'stopPlatform', 'restore main-0945', 'startPlatform', 'startApp']);
    const bad = await fetch(`${base}/demo/rewind`, { method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ checkpoint: 'nope' }) });
    assert.equal(bad.status, 404);
    assert.equal((await fetch(`${base}/demo/rewind`)).status, 405);
  } finally { server.close(); }
});

