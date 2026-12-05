// One platform event stream per browser origin, shared by every page and iframe (Chrome allows 6 connections per host).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
const { createHub } = await import('../src/shared/eventHub.js');

class FakeSource {
  static made = [];
  constructor(url) { this.url = url; this.l = {}; this.closed = false; FakeSource.made.push(this); }
  addEventListener(t, f) { (this.l[t] ||= []).push(f); }
  close() { this.closed = true; }
  fire(t, data, id) { for (const f of this.l[t] || []) f({ data: JSON.stringify(data), lastEventId: id ? String(id) : '' }); }
}
const port = () => ({ got: [], postMessage(m) { this.got.push(m); } });
const setup = () => {
  FakeSource.made = []; const timers = [];
  const hub = createHub({ open: (u) => new FakeSource(u), setTimeout: (f, ms) => timers.push({ f, ms }) });
  return { hub, timers };
};
const URL0 = '/api/v1/events?plant_id=plant-a';

test('pages share one stream, and each gets every event', () => {
  const { hub } = setup();
  const a = port(), b = port();
  hub.add(a); hub.receive(a, { kind: 'hello', url: URL0 });
  hub.add(b); hub.receive(b, { kind: 'hello', url: URL0 });
  assert.equal(FakeSource.made.length, 1);
  const s = FakeSource.made[0];
  assert.equal(s.url, URL0);
  s.onopen();
  s.fire('task.started', { seq: 7, type: 'task.started', data: { task_id: 'T-1' } }, 7);
  for (const p of [a, b]) {
    assert.deepEqual(p.got.filter((m) => m.kind === 'state').pop(), { kind: 'state', connected: true });
    const ev = p.got.find((m) => m.kind === 'ev');
    assert.equal(ev.name, 'task.started'); assert.equal(JSON.parse(ev.data).data.task_id, 'T-1'); assert.equal(ev.id, '7');
  }
});

test('a page that joins later is told the stream is already up', () => {
  const { hub } = setup();
  const a = port(); hub.add(a); hub.receive(a, { kind: 'hello', url: URL0 }); FakeSource.made[0].onopen();
  const b = port(); hub.add(b); hub.receive(b, { kind: 'hello', url: URL0 });
  assert.deepEqual(b.got[0], { kind: 'state', connected: true });
  assert.equal(FakeSource.made.length, 1);
});

test('after an error the stream reconnects once, from the last event seen, with backoff', () => {
  const { hub, timers } = setup();
  const a = port(); hub.add(a); hub.receive(a, { kind: 'hello', url: URL0 });
  const s = FakeSource.made[0]; s.onopen();
  s.onmessage({ data: JSON.stringify({ seq: 41, type: 'agent.status' }), lastEventId: '41' });
  s.onerror();
  assert.equal(s.closed, true);
  assert.deepEqual(a.got.at(-1), { kind: 'state', connected: false });
  assert.equal(timers.length, 1); assert.equal(timers[0].ms, 1000);
  timers[0].f();
  assert.equal(FakeSource.made.length, 2);
  assert.equal(FakeSource.made[1].url, `${URL0}&since=41`);
  FakeSource.made[1].onerror(); assert.equal(timers[1].ms, 2000);
});

test('every page and frame uses the shared stream', () => {
  const sse = fs.readFileSync(new URL('../src/shared/sse.js', import.meta.url), 'utf8');
  assert.match(sse, /new SharedWorker\(/);
  const build = fs.readFileSync(new URL('../build.mjs', import.meta.url), 'utf8');
  assert.match(build, /events-worker\.js/);
});
