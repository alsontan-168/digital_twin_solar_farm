// Storylines: which live incident is which story, which steps of the script the farm has reached,
// and the agents' own words for that story without the repeated look-up lines.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {STORIES, incidentFor, stepsReached, storyFeed} from '../src/story.js';

const dust = {incident_id: 'INC-0002', status: 'awaiting_field', targets: ['INV-09.PV07', 'INV-09.PV08', 'INV-09.PV09', 'INV-09.PV10', 'INV-09.PV11', 'INV-09.PV12']};
const crack = {incident_id: 'INC-0001', status: 'awaiting_field', targets: ['INV-12.PV03.M14']};
const line = (seq, incident_id, kind, agent, text) => ({seq, incident_id, kind, agent, text, time: `2026-12-05T10:${String(seq).padStart(2, '0')}:00+08:00`});

test('stories are found by the panels they are about, whatever the incident number', () => {
  assert.equal(incidentFor(STORIES.dust, [crack, dust]).incident_id, 'INC-0002');
  assert.equal(incidentFor(STORIES.crack, [crack, dust]).incident_id, 'INC-0001');
  assert.equal(incidentFor(STORIES.dust, [crack]), null);
  assert.equal(incidentFor(STORIES.dust, [{...dust, incident_id: 'INC-0007'}]).incident_id, 'INC-0007');
});

test('before the alarm only the first step of the dust story is reached', () => {
  assert.deepEqual(stepsReached(STORIES.dust, null, []), [true, false, false, false, false, false]);
});

test('the dust story moves step by step with what the agents and the platform record', () => {
  const feed = [
    line(1, 'INC-0002', 'incident_opened', 'pe', 'INV-09 strings below baseline'),
    line(2, 'INC-0002', 'task_completed', 'ops', 'Drone inspection T-0002 finished: soiling, 79% coverage, no cracks, 0 hotspots.'),
    line(3, 'INC-0002', 'approval_decided', 'mgr', 'Approved T-0003: …'),
  ];
  assert.deepEqual(stepsReached(STORIES.dust, dust, feed), [true, true, true, true, false, false]);
  feed.push(line(4, 'INC-0002', 'task_completed', 'ops', 'Robot cleaning T-0003 finished: cleaned.'));
  assert.deepEqual(stepsReached(STORIES.dust, {...dust, status: 'resolved'}, feed), [true, true, true, true, true, true]);
});

test('the cracked-panel story reaches its vendor ticket and visit', () => {
  const feed = [
    line(1, 'INC-0001', 'incident_opened', 'pe', 'Persistent module power deficit'),
    line(2, 'INC-0001', 'task_completed', 'ops', 'Drone inspection T-0001 finished: hotspot, cracks, 1 hotspot.'),
    line(3, 'INC-0001', 'ticket_opened', 'ops', 'INV-12.PV03.M14 showed …'),
    line(4, 'INC-0001', 'note', 'ops', 'VT-0001: visit_scheduled.'),
  ];
  assert.deepEqual(stepsReached(STORIES.crack, crack, feed), [true, true, true, true, false]);
});

test("a story's conversation keeps the agents' words and drops the repeated look-ups", () => {
  const feed = [
    line(1, 'INC-0002', 'note', 'pe', 'Incident INC-0002 and its evidence.'),
    line(2, 'INC-0002', 'note', 'pe', 'Task T-0002 status and observed result.'),
    line(3, 'INC-0002', 'handoff', 'pe', 'Request a targeted field inspection of INV-09.PV07–PV12.'),
    line(4, 'INC-0001', 'note', 'mgr', 'Wait; keep INC-0001 with Ops.'),
    line(5, 'INC-0002', 'note', 'pe', 'Updated INC-0002: awaiting_field.'),
  ];
  assert.deepEqual(storyFeed(feed, 'INC-0002').map((i) => i.seq), [3, 5]);
  assert.deepEqual(storyFeed(feed, null), []);
});

// ---------- the recorded replay ----------
import {replayPlan, replayChat, replayState} from '../src/story.js';
import fs from 'node:fs';

const ev = (seq, time, type, data = {}) => ({seq, time: `2026-12-05T${time}+08:00`, type, incident_id: 'INC-0002', data});

test('a replay keeps the recorded order and squeezes the quiet minutes between moments', () => {
  const events = [
    ev(1, '10:25:00', 'incident.created'), ev(2, '10:25:06', 'incident.step', {agent: 'pe', kind: 'decision', text: 'a'}),
    ev(3, '10:25:06', 'incident.step', {agent: 'pe', kind: 'decision', text: 'b'}), ev(4, '11:15:00', 'incident.updated', {status: 'resolved'}),
  ];
  const plan = replayPlan(events);
  assert.deepEqual(plan.map((p) => p.ev.seq), [1, 2, 3, 4]);
  for (let i = 1; i < plan.length; i++) assert.ok(plan[i].at >= plan[i - 1].at);
  assert.ok(plan[3].at - plan[2].at <= 8000, '50 quiet minutes take at most 8 s');
  assert.ok(plan[2].at - plan[1].at >= 600, 'each message stays up long enough to read');
});

test('the drone and the robot get time to fly and clean before their tasks complete', () => {
  const events = [
    ev(1, '10:25:06', 'task.started', {type: 'drone_inspection'}), ev(2, '10:26:00', 'task.completed', {type: 'drone_inspection'}),
    ev(3, '10:31:07', 'task.started', {type: 'robot_cleaning'}), ev(4, '10:32:00', 'task.completed', {type: 'robot_cleaning'}),
  ];
  const plan = replayPlan(events);
  assert.ok(plan[1].at - plan[0].at >= 6000);
  assert.ok(plan[3].at - plan[2].at >= 10000);
});

test("the recorded dust story plays in about a minute and a half and ends with the case resolved", () => {
  const {events} = JSON.parse(fs.readFileSync(new URL('../src/replays/dust-2026-12-05.json', import.meta.url)));
  const plan = replayPlan(events);
  const seconds = plan[plan.length - 1].at / 1000;
  assert.ok(seconds >= 55 && seconds <= 95, `${seconds} s`);
  assert.equal(events[0].type, 'incident.created');
  assert.ok(events.some((e) => e.type === 'incident.updated' && e.data.status === 'resolved'));
  assert.ok(events.every((e) => e.incident_id === 'INC-0002'));
  assert.ok(events.some((e) => e.type === 'task.started' && e.data.type === 'drone_inspection'));
  assert.ok(events.some((e) => e.type === 'approval.decided'));
});

test("the replay's conversation is the agents' steps and handoffs, without the look-ups", () => {
  const events = [
    ev(1, '10:25:06', 'incident.step', {agent: 'pe', kind: 'observation', text: 'Incident INC-0002 and its evidence.'}),
    ev(2, '10:25:06', 'incident.step', {agent: 'pe', kind: 'decision', text: 'Send a drone.'}),
    ev(3, '10:25:06', 'handoff', {from: 'pe', to: 'ops', summary: 'Inspect PV07–PV12.'}),
    ev(4, '10:25:06', 'agent.status', {agent: 'ops', status: 'working'}),
    ev(5, '10:31:07', 'approval.decided', {decision: {by: 'mgr', decision: 'approve', comment: 'RM300 within authority.'}}),
  ];
  assert.deepEqual(replayChat(events).map((c) => [c.seq, c.agent, c.to, c.text]), [
    [2, 'pe', null, 'Send a drone.'], [3, 'pe', 'ops', 'Inspect PV07–PV12.'], [5, 'mgr', null, 'Approved: RM300 within authority.'],
  ]);
});

test('the steps of the dust story tick as the replay reaches them', async () => {
  const {replayState} = await import('../src/story.js');
  const {events} = JSON.parse(fs.readFileSync(new URL('../src/replays/dust-2026-12-05.json', import.meta.url)));
  const upTo = (type, pred = () => true) => events.slice(0, events.findIndex((e) => e.type === type && pred(e)) + 1);
  const at = (part) => { const s = replayState(part); return stepsReached(STORIES.dust, s.incident, s.feed); };
  assert.deepEqual(at(events.slice(0, 2)), [true, true, false, false, false, false]);
  assert.deepEqual(at(upTo('task.completed', (e) => e.data.type === 'drone_inspection')), [true, true, true, false, false, false]);
  assert.deepEqual(at(upTo('approval.decided')), [true, true, true, true, false, false]);
  assert.deepEqual(at(upTo('task.completed', (e) => e.data.type === 'robot_cleaning')), [true, true, true, true, true, false]);
  assert.deepEqual(at(events), [true, true, true, true, true, true]);
});

test('the replay conversation leaves out status lines that repeat what the steps and handoffs already say', () => {
  const lines = ['Updated INC-0002: awaiting_field.', 'Handed INC-0002 to ops.', 'T-0003: pending_approval.', 'APR-0001: approved.', 'VT-0001: visit_scheduled.'];
  const events = lines.map((text, i) => ev(i + 1, '10:31:07', 'incident.step', {agent: 'ops', kind: 'note', text}));
  events.push(ev(9, '10:31:07', 'incident.step', {agent: 'ops', kind: 'decision', text: 'T-0003: cleaning starts once APR-0001 is approved, because the drone found soiling.'}));
  assert.deepEqual(replayChat(events).map((c) => c.seq), [9]);
});

// ---------- chapters: how the replay is told to an audience ----------
import {chapterAt} from '../src/story.js';

for (const [id, file] of [['dust', 'dust-2026-12-05.json'], ['crack', 'cracked-panel-2026-12-05.json']]) {
  test(`the ${id} story is told in six chapters, each opened by something that really happened in the recording`, () => {
    const {events} = JSON.parse(fs.readFileSync(new URL(`../src/replays/${file}`, import.meta.url)));
    const story = STORIES[id];
    assert.equal(story.chapters.length, 6);
    assert.equal(chapterAt(story, []), -1, 'nothing before the first event');
    const opened = story.chapters.map((c) => events.findIndex((e) => c.opens(e)));
    assert.ok(opened.every((i) => i >= 0), `every chapter is opened by a recorded event: ${opened}`);
    for (let i = 1; i < opened.length; i++) assert.ok(opened[i] > opened[i - 1], 'chapters open in story order');
    assert.equal(chapterAt(story, events.slice(0, opened[2] + 1)), 2);
    assert.equal(chapterAt(story, events), 5);
    for (const c of story.chapters) {
      assert.ok(c.title.length <= 48, c.title);
      assert.ok(c.lines.length >= 1 && c.lines.length <= 3 && c.lines.every((l) => l.length <= 60), c.title);
      assert.ok(['pe', 'ops', 'mgr'].includes(c.who));
    }
    assert.ok(story.ending && story.finale.length >= 2, 'it ends on what it achieved');
  });
}

test('the whole demo, both recordings and the rain story, fits in three minutes', () => {
  const total = ['dust-2026-12-05.json', 'cracked-panel-2026-12-05.json','rain-2026-12-05.json']
    .map((f) => replayPlan(JSON.parse(fs.readFileSync(new URL(`../src/replays/${f}`, import.meta.url))).events, f.startsWith('rain') ? STORIES.rain.pace : undefined).at(-1).at)
    .reduce((a, b) => a + b, 0) + 2 * 3000;
  assert.ok(total / 1000 <= 180, `${total / 1000} s including the pauses between stories`);
});

test("the technician's arrival is said in plain words too", () => {
  const [said] = replayChat([ev(9, '14:00:00', 'vendor_ticket.visit', {status: 'technician_arrived'})]);
  assert.equal(said.agent, 'vendor');
  assert.ok(said.plain.title && said.plain.points.length >= 1);
});

test('a rejected cleaning does not open the approval chapter or tick the approval step', () => {
  const story = STORIES.dust;
  const rejected = ev(5, '10:31:07', 'approval.decided', {decision: {by: 'mgr', decision: 'reject', comment: 'Not worth it.'}});
  assert.equal(story.chapters.some((c) => c.opens(rejected)), false);
  const created = ev(1, '10:25:00', 'incident.created', {status: 'open'});
  const s = replayState([created, rejected]);
  assert.equal(stepsReached(story, s.incident, s.feed)[3], false);
  const liveFeed = [{incident_id: 'INC-0002', kind: 'approval_decided', text: 'Rejected T-0003: not worth it.'}];
  assert.equal(stepsReached(story, {incident_id: 'INC-0002', status: 'awaiting_approval'}, liveFeed)[3], false);
});

test('the replay conversation carries the plain version of each message next to the original', () => {
  const events = [ev(2, '10:25:06', 'incident.step', {agent: 'pe', kind: 'decision', text: 'PV07–PV12 at 80%.', plain: {title: 'Six strings are losing power', points: ['20% less than their neighbours']}})];
  const [said] = replayChat(events);
  assert.equal(said.text, 'PV07–PV12 at 80%.');
  assert.deepEqual(said.plain, {title: 'Six strings are losing power', points: ['20% less than their neighbours']});
});
