// The replay's camera director: which subject each recorded event puts on screen, and how long a shot holds.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { shotFor, createDirector, createShotQueue, SHOT_HOLD } from '../src/shared/director.js';

const ev = (type, data = {}) => ({ type, incident_id: 'INC-0002', data });

test('each kind of moment has its subject', () => {
  assert.deepEqual(shotFor(ev('anomaly.detected', { targets: ['INV-09.PV07'] })), { on: 'issue' });
  assert.deepEqual(shotFor(ev('incident.step', { agent: 'pe', kind: 'decision', text: 'Dust is the lead cause.' })), { on: 'agent', id: 'pe' });
  assert.deepEqual(shotFor(ev('handoff', { from: 'pe', to: 'ops', summary: 'Inspect.' })), { on: 'agent', id: 'pe' }, 'follow the one who walks over');
  assert.deepEqual(shotFor(ev('approval.decided', { decision: { by: 'mgr', decision: 'approve' } })), { on: 'agent', id: 'mgr' });
  assert.deepEqual(shotFor(ev('task.started', { type: 'drone_inspection' })), { on: 'drone' });
  assert.deepEqual(shotFor(ev('task.completed', { type: 'drone_inspection' })), { on: 'drone' }, 'watch it fly home');
  assert.deepEqual(shotFor(ev('task.started', { type: 'robot_cleaning' })), { on: 'robot' });
  assert.deepEqual(shotFor(ev('field.visit', { target: 'INV-12.PV03.M14' })), { on: 'technician' });
  assert.deepEqual(shotFor(ev('incident.updated', { status: 'resolved' })), { on: 'home' });
});

test('look-ups, status lines and other agents\' chatter are not worth a shot', () => {
  assert.equal(shotFor(ev('incident.step', { agent: 'pe', kind: 'observation', text: 'Incident INC-0002 and its evidence.' })), null);
  assert.equal(shotFor(ev('incident.step', { agent: 'ops', kind: 'note', text: 'T-0003: pending_approval.' })), null);
  assert.equal(shotFor(ev('agent.status', { agent: 'ops', status: 'working' })), null);
  assert.equal(shotFor(ev('telemetry.tick')), null);
  assert.equal(shotFor(ev('incident.updated', { status: 'awaiting_field' })), null);
});

test('a shot holds for a while: a lesser moment waits, a bigger one cuts in at once', () => {
  let t = 0;
  const d = createDirector({ now: () => t });
  assert.deepEqual(d.take(ev('anomaly.detected')), { on: 'issue' });
  t = 1;
  assert.equal(d.take(ev('incident.step', { agent: 'pe', kind: 'decision', text: 'Dust.' })), null, 'too soon for a close-up');
  t = SHOT_HOLD + 0.1;
  assert.deepEqual(d.take(ev('handoff', { from: 'pe', to: 'ops' })), { on: 'agent', id: 'pe' });
  t += 0.2;
  assert.deepEqual(d.take(ev('task.started', { type: 'drone_inspection' })), { on: 'drone' }, 'the drone is the star at once');
});

test('while the drone or the robot is out, it stays the star; the end always pulls back', () => {
  let t = 0;
  const d = createDirector({ now: () => t });
  d.take(ev('task.started', { type: 'drone_inspection' }));
  t = 30;
  assert.equal(d.take(ev('incident.step', { agent: 'ops', kind: 'decision', text: 'Weather is fine.' })), null);
  assert.equal(d.take(ev('handoff', { from: 'ops', to: 'mgr' })), null);
  assert.deepEqual(d.take(ev('task.completed', { type: 'drone_inspection' })), { on: 'drone' }, 'it flies home');
  t = 30 + SHOT_HOLD + 0.1;
  assert.deepEqual(d.take(ev('approval.decided', { decision: { by: 'mgr', decision: 'approve' } })), { on: 'agent', id: 'mgr' }, 'back to the people once it has landed');
  t += 0.1;
  assert.deepEqual(d.take(ev('incident.updated', { status: 'resolved' })), { on: 'home' });
});

test('a shot that came too soon waits its turn, unless a bigger moment has taken over', () => {
  let t = 0;
  const d = createDirector({ now: () => t });
  d.take(ev('anomaly.detected'));
  t = 1;
  assert.equal(d.take(ev('handoff', { from: 'pe', to: 'ops' })), null, 'the problem shot is still holding');
  t = 2;
  assert.equal(d.tick(), null);
  t = SHOT_HOLD + 0.1;
  assert.deepEqual(d.tick(), { on: 'agent', id: 'pe' }, 'then the camera goes to the agent handing the job over');
  assert.equal(d.tick(), null, 'only once');

  t = 100; d.reset();
  d.take(ev('anomaly.detected'));
  t = 101; d.take(ev('handoff', { from: 'pe', to: 'ops' }));
  t = 101.5; assert.deepEqual(d.take(ev('task.started', { type: 'drone_inspection' })), { on: 'drone' });
  t = 120; assert.equal(d.tick(), null, 'the drone took over; the late handoff shot is dropped');
});

test('the same subject twice is no new shot', () => {
  let t = 0;
  const d = createDirector({ now: () => t });
  d.take(ev('incident.step', { agent: 'pe', kind: 'decision', text: 'a' }));
  t = 10;
  assert.equal(d.take(ev('incident.step', { agent: 'pe', kind: 'decision', text: 'b' })), null);
  d.reset();
  assert.deepEqual(d.take(ev('incident.step', { agent: 'pe', kind: 'decision', text: 'c' })), { on: 'agent', id: 'pe' });
});

test('the recorded dust story is shot as: problem, the Platform Engineer handing it over, drone, Farm Manager, robot, wide', () => {
  const { events } = JSON.parse(fs.readFileSync(new URL('../../helio/src/replays/dust-2026-12-05.json', import.meta.url)));
  let t = 0;
  const d = createDirector({ now: () => t });
  const shots = [];
  for (const e of events) { t += 3; for (const s of [d.tick(), d.take(e)]) if (s) shots.push(s.on === 'agent' ? s.id : s.on); }
  const order = ['issue', 'pe', 'drone', 'mgr', 'robot', 'home'].map((k) => shots.indexOf(k));
  assert.ok(order.every((i) => i >= 0), `every subject appears: ${shots.join(' → ')}`);
  for (let i = 1; i < order.length; i++) assert.ok(order[i] > order[i - 1], `in story order: ${shots.join(' → ')}`);
  assert.equal(shots.at(-1), 'home');
});

// a stand-in for requestAnimationFrame: frames run only when the test says so
function fakeFrames() {
  const frames = [];
  return {
    raf: (f) => frames.push(f), caf: (id) => { frames[id - 1] = null; },
    run: () => { const due = frames.splice(0); for (const f of due) if (f) f(); },
  };
}

test('a shot waiting for the next frame never overrides a later home, stop or new replay', () => {
  const fr = fakeFrames(), filmed = [];
  const q = createShotQueue({ film: (s) => filmed.push(s.on), raf: fr.raf, caf: fr.caf });
  q.later({ on: 'technician' });
  q.now({ on: 'home' }); // the last event, then the chapter's wide shot, before the next frame
  fr.run();
  assert.deepEqual(filmed, ['home'], 'the wide shot stays');

  filmed.length = 0;
  q.later({ on: 'drone' });
  q.cancel(); // stop, or a new replay starting
  fr.run();
  assert.deepEqual(filmed, [], 'nothing from the old replay is filmed');

  q.later({ on: 'issue' });
  q.later({ on: 'agent', id: 'pe' });
  fr.run();
  assert.deepEqual(filmed, [{ on: 'agent', id: 'pe' }].map((s) => s.on), 'only the newest queued shot is filmed');
});

test('the end waits for the last shot to hold, and nothing can land after it', () => {
  const fr = fakeFrames(), timers = [], filmed = [];
  const q = createShotQueue({
    film: (s) => filmed.push(s.on), raf: fr.raf, caf: fr.caf,
    setTimer: (f, ms) => timers.push({ f, ms }), clearTimer: (id) => { timers[id - 1] = null; },
  });
  q.later({ on: 'technician' });
  q.after(4000, { on: 'home' }); // the technician arrives, and the story ends, in the same frame
  fr.run();
  assert.deepEqual(filmed, ['technician'], 'the technician gets the shot first');
  assert.equal(timers[0].ms, 4000);
  timers[0].f();
  assert.deepEqual(filmed, ['technician', 'home'], 'then the camera pulls back');

  filmed.length = 0;
  q.after(2000, { on: 'home' });
  q.cancel(); // Back to live before the end shot
  assert.equal(timers[1], null, 'the end shot is cleared');
  assert.deepEqual(filmed, [], 'a stopped replay films nothing');
});

test('manual framing survives event cuts and the ending, and resumes on the latest subject', () => {
  const fr = fakeFrames(), filmed = [];
  const q = createShotQueue({ film: (s) => filmed.push(s.on), raf: fr.raf, caf: fr.caf });
  q.now({ on: 'issue' });
  q.later({ on: 'drone' });
  q.pause();
  fr.run();
  q.now({ on: 'home' });
  assert.deepEqual(filmed, ['issue']);
  q.resume();
  assert.deepEqual(filmed, ['issue', 'home']);
  q.pause();
  q.later({ on: 'technician' });
  q.reset();
  fr.run();
  assert.equal(q.following, true);
  q.now({ on: 'robot' });
  assert.deepEqual(filmed, ['issue', 'home', 'robot']);
});

test('remaining() says how long the current shot still holds', () => {
  let t = 0;
  const d = createDirector({ now: () => t });
  assert.equal(d.remaining(), 0, 'nothing filmed yet');
  d.take(ev('field.visit'));
  t = 1;
  assert.equal(d.remaining(), SHOT_HOLD - 1);
  t = 10;
  assert.equal(d.remaining(), 0);
});

test('the farm hands each replayed event to the director and points the camera at its subject', () => {
  const src = fs.readFileSync(new URL('../src/farm/frag_director.js', import.meta.url), 'utf8');
  assert.match(src, /const shot = director\.take\(m\.ev\);/);
  assert.match(src, /director\.tick\(\)/, 'a waiting shot plays when its turn comes');
  assert.match(src, /if \(shot\) shots\.later\(shot\);/, 'event shots wait for the next frame in the queue');
  assert.match(src, /m\.action === 'start'\) \{ director\.reset\(\); shots\.reset\(\);/);
  assert.match(src, /m\.action === 'stop'\) \{ director\.reset\(\); shots\.reset\(\);/);
  assert.match(src, /const wait = director\.remaining\(\); director\.end\(\); shots\.after\(wait \* 1000, \{ on: 'home' \}\);/);
  assert.doesNotMatch(src, /requestAnimationFrame\(\(\) => film/, 'no shot is scheduled outside the queue');
  assert.match(src, /m\.action === 'start'\) \{ director\.reset\(\); shots\.reset\(\); replay\.start\(\); syncCameraControls\(\); shots\.now\(\{ on: 'home' \}\);/, 'a replay starts from the whole farm');
  assert.match(src, /m\.action === 'stop'\) \{ director\.reset\(\); shots\.reset\(\); replay\.stop\(\); syncCameraControls\(\); shots\.now\(\{ on: 'home' \}\);/, 'stopping returns to the whole farm');
  const dist = src.match(/const SHOT_DIST = \{([^}]*)\}/)[1];
  for (const [, k, v] of dist.matchAll(/(\w+): (\d+)/g)) assert.ok(Number(v) >= 48, `${k} is framed with the rows and roads around it (${v})`);
  assert.match(src, /dist: zone\.visible \? 56 : 48/, 'the problem panels with their neighbours');
  assert.match(src, /function film\(shot\)/);
  for (const subject of ['drone', 'robot', 'technician', 'issue', 'home', 'agent']) assert.match(src, new RegExp(`'${subject}'`));
});
