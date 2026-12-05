// The Solar Operations timeline (src/group.js): pure data, no browser.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {mentionsFor, timeline, workItems} from '../src/group.js';

const turn = (id, at, reply) => ({accepted: {recipient_id: 'farm_manager'}, request: {id, text: 'Status?', mentions: [], farm_time: at},
  task: {state: 'done'}, reply: {actor_id: 'farm_manager', text: reply, farm_time: at}});
const item = (seq, at, kind, agent, text) => ({id: `evt-${seq}`, seq, time: at, incident_id: 'INC-0001', kind, agent, to: null, text, ref: null});

test('with the clock paused, the agents\' platform work comes before chat at the same farm minute', () => {
  // live 2026-12-04: at a paused 09:45 the operator's question sorted above the agents' 09:45 startup work
  const order = timeline([turn('g1', '2026-12-05T01:45:00Z', 'All quiet.')],
    [item(3, '2026-12-05T09:45:00+08:00', 'handoff', 'pe', 'Inspect M14.'), item(2, '2026-12-05T09:45:00+08:00', 'decision', 'pe', 'Inconclusive.')])
    .map((e) => `${e.who}:${e.kind}`);
  assert.deepEqual(order, ['pe:decision', 'pe:handoff', 'you:message', 'mgr:reply']);
});

test('a later farm time still wins over a platform event', () => {
  const order = timeline([turn('g1', '2026-12-05T01:44:00Z', 'Fine.')], [item(2, '2026-12-05T09:45:00+08:00', 'decision', 'pe', 'Later.')])
    .map((e) => `${e.who}:${e.kind}`);
  assert.deepEqual(order, ['you:message', 'mgr:reply', 'pe:decision']);
});

test('Replies maps to the mentions the backend routes on', () => {
  assert.deepEqual(mentionsFor('mgr'), []);
  assert.deepEqual(mentionsFor('pe'), ['platform_engineer']);
  assert.deepEqual(mentionsFor('all'), ['farm_manager', 'platform_engineer', 'field_ops_manager']);
});

test('the panel sorts the farm work into what needs the operator, what is open and what is closed', () => {
  const ev = (seq, kind, agent, text, ref, to = null) => ({...item(seq, `2026-12-05T10:${String(seq).padStart(2, '0')}:00+08:00`, kind, agent, text), ref, to});
  const feed = [
    ev(9, 'approval_requested', 'ops', 'T-0004 needs approval.', 'APR-0003', 'human'),
    ev(8, 'approval_decided', 'mgr', 'Approved T-0003: Within authority.', 'APR-0002'),
    ev(7, 'approval_requested', 'ops', 'T-0003 needs approval.', 'APR-0002', 'mgr'),
    ev(6, 'approval_requested', 'ops', 'T-0005 needs approval.', 'APR-0004', 'mgr'),
    ev(5, 'task_completed', 'ops', 'Drone inspection T-0002 finished: soiling.', 'T-0002'),
    ev(4, 'note', 'pe', 'Looked again.', null),
  ];
  const incidents = [
    {incident_id: 'INC-0002', title: 'INV-09 strings low', status: 'resolved', assignee: 'pe', updated_at: '2026-12-05T10:03:00+08:00'},
    {incident_id: 'INC-0001', title: 'M14 power deficit', status: 'awaiting_field', assignee: 'ops', updated_at: '2026-12-05T10:05:00+08:00'},
  ];
  const w = workItems(feed, incidents);
  const show = (list) => list.map((x) => `${x.who}|${x.id}|${x.title}|${x.sub}`);
  // an approval addressed to anyone but the Farm Manager waits on the operator until it is decided
  assert.deepEqual(show(w.needs), ['ops|T-0004|Needs your approval|Field Ops Manager asked']);
  assert.deepEqual(show(w.open), ['ops|T-0005|Waiting for the Farm Manager to approve|Field Ops Manager asked',
    'ops|INC-0001|M14 power deficit|Awaiting field']);
  assert.deepEqual(show(w.closed), ['mgr|T-0003|Approved T-0003: Within authority.|Approval',
    'ops|T-0002|Drone inspection T-0002 finished: soiling.|Task', 'pe|INC-0002|INV-09 strings low|Resolved']);
  assert.ok(w.closed.every((x) => x.at));
});
