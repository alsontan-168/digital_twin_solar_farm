// A story replay (sent by Helio) plays recorded platform events on the farm. While it runs, the farm takes its
// incidents from the replay and does not re-read live data that would wipe the scene.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createReplay, liveOnly } from '../src/shared/replay.js';

function setup() {
  const store = { incidents: [{ incident_id: 'INC-0001', targets: ['INV-12.PV03.M14'], status: 'awaiting_field' }] };
  const seen = [];
  const bus = { emit: (type, payload) => seen.push([type, payload]) };
  const calls = [];
  const replay = createReplay({ store, bus, onStart: () => calls.push('start'), onStop: () => calls.push('stop') });
  return { store, seen, calls, replay };
}
const ev = (type, data, incident_id = 'INC-0002') => ({ seq: 1, type, time: '2026-12-05T10:25:00+08:00', incident_id, data });

test('events are played only between start and stop', () => {
  const { store, seen, calls, replay } = setup();
  replay.event(ev('handoff', { from: 'pe', to: 'ops' }));
  assert.equal(seen.length, 0);
  replay.start();
  assert.equal(store.replaying, true);
  replay.event(ev('handoff', { from: 'pe', to: 'ops' }));
  assert.deepEqual(seen.filter(([t]) => t.startsWith('ev')).map(([t]) => t), ['ev', 'ev:handoff']);
  replay.stop();
  assert.equal(store.replaying, false);
  assert.deepEqual(calls, ['start', 'stop']);
});

test("the replayed incident becomes the farm's incident list, so its strings are outlined and turn green when resolved", () => {
  const { store, seen, replay } = setup();
  replay.start();
  assert.deepEqual(store.incidents, []);
  replay.event(ev('incident.created', { title: 'INV-09 strings below baseline', status: 'open' }));
  replay.event(ev('anomaly.detected', { targets: ['INV-09.PV07', 'INV-09.PV08'] }));
  assert.deepEqual(store.incidents, [{ incident_id: 'INC-0002', title: 'INV-09 strings below baseline', status: 'open', targets: ['INV-09.PV07', 'INV-09.PV08'] }]);
  replay.event(ev('incident.updated', { status: 'resolved' }));
  assert.equal(store.incidents[0].status, 'resolved');
  assert.ok(seen.some(([t, p]) => t === 'store:incidents' && p === store.incidents));
  replay.stop();
});

test('live refreshes wait while a replay runs', () => {
  const store = { replaying: false };
  let n = 0;
  const refresh = liveOnly(store, () => { n += 1; });
  refresh(); store.replaying = true; refresh(); store.replaying = false; refresh();
  assert.equal(n, 2);
});

test('a cracked-panel replay highlights its module and sends the technician arrival to the farm scene', () => {
  const { store, seen, replay } = setup();
  const target = 'INV-12.PV03.M14';
  replay.start();
  replay.event(ev('incident.created', { targets: [target] }, 'INC-0001'));
  assert.deepEqual(store.incidents[0].targets, [target]);
  replay.event(ev('vendor_ticket.visit', { target, status: 'technician_arrived' }, 'INC-0001'));
  assert.ok(seen.some(([type, event]) => type === 'ev:field.visit' && event.data.target === target));
  replay.stop();
});

test("an approval toast names the decision, whether the platform sends it as text or as the decision record", async () => {
  const { decisionOf } = await import('../src/shared/text.js');
  assert.equal(decisionOf({ decision: 'approved' }), 'approved');
  assert.equal(decisionOf({ decision: { by: 'mgr', decision: 'approve', comment: 'RM300' } }), 'approved');
  assert.equal(decisionOf({ decision: { decision: 'reject' } }), 'rejected');
  assert.equal(decisionOf({}), '');
});

test('live platform events are held while a replay runs, so they cannot move the replayed scene', async () => {
  const { liveHeld } = await import('../src/shared/replay.js');
  const { replay } = setup();
  assert.equal(liveHeld(), false);
  replay.start();
  assert.equal(liveHeld(), true);
  replay.stop();
  assert.equal(liveHeld(), false);
  const fs = await import('node:fs');
  const sse = fs.readFileSync(new URL('../src/shared/sse.js', import.meta.url), 'utf8');
  assert.match(sse, /function handle\(raw, namedType\) \{\r?\n  if \(liveHeld\(\)\) return;/);
});

test('the farm answers a ready check, does not read live incident history during a replay, and settles walks on reset', async () => {
  const fs = await import('node:fs');
  const src = fs.readFileSync(new URL('../src/farm/frag_director.js', import.meta.url), 'utf8');
  assert.match(src, /m\.action === 'hello'\) parent\.postMessage\(\{ type: 'vsf:replay-ready' \}/);
  assert.match(src, /async function loadTraces\(\) \{\r?\n  if \(store\.replaying\) return;/);
  // a walk cut short by a reset resolves, and the handoff that awaited it stops at its next step
  assert.match(src, /if \(a\.arrive\) a\.arrive\.res\(\);/);
  assert.match(src, /if \(gen !== sceneGen\) return;/);
});

test('a replay can point the camera at the problem and back', async () => {
  const fs = await import('node:fs');
  const src = fs.readFileSync(new URL('../src/farm/frag_director.js', import.meta.url), 'utf8');
  assert.match(src, /m\.action === 'focus'/);
  // the cracked panel has no outlined strings: the camera goes to its hotspot
  assert.match(src, /zone\.visible \? zoneAnchor\.clone\(\) : hotspot\.visible \? hotspot\.position\.clone\(\)/);
});
