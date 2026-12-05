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
