// api.chat: send a DM to an agent through the gateway and deliver its reply as a chat.message event.
import { test, beforeEach } from 'node:test';
import assert from 'node:assert/strict';

globalThis.window = { VSF_CONFIG: { chatPollMs: 1, chatTimeoutMs: 200 } };
const { api, ApiError } = await import('../src/shared/api.js');
const { bus } = await import('../src/shared/bus.js');

let calls, replies;
const json = (status, body) => ({ ok: status < 400, status, json: async () => body });
beforeEach(() => {
  calls = []; replies = [];
  globalThis.fetch = async (url, opts = {}) => {
    calls.push({ url, method: opts.method || 'GET', body: opts.body ? JSON.parse(opts.body) : undefined });
    const next = replies.shift();
    if (!next) throw new Error(`unexpected call ${url}`);
    return typeof next === 'function' ? next(url, opts) : next;
  };
});
const turn = (task, reply) => ({ turns: [{ accepted: { message_id: 'm1', task_id: 't1' }, task, reply }] });

test('asks Aisyah and emits her reply', async () => {
  replies = [
    json(200, { context_epoch: 3, turns: [] }),
    json(202, { message_id: 'm1', task_id: 't1', context_epoch: 3 }),
    json(200, turn({ state: 'running' }, null)),
    json(200, turn({ state: 'done' }, { text: 'Six strings on INV-09 are soiled.' })),
  ];
  const got = [];
  const off = bus.on('ev:chat.message', (ev) => got.push(ev));
  await api.chat('mgr', 'What is wrong today?');
  off();
  assert.equal(calls[0].url, '/agent/chat/mgr/messages?limit=1');
  assert.equal(calls[1].method, 'POST');
  assert.equal(calls[1].body.text, 'What is wrong today?');
  assert.equal(calls[1].body.context_epoch, 3);
  assert.match(calls[1].body.client_message_id, /^[0-9a-f]{32}$/);
  assert.equal(calls[2].url, '/agent/chat/mgr/messages?message_ids=m1');
  assert.deepEqual(got.map((e) => [e.type, e.data.agent, e.data.text]), [['chat.message', 'mgr', 'Six strings on INV-09 are soiled.']]);
});

test('a blocked reply fails with the agent runtime reason', async () => {
  replies = [
    json(200, { context_epoch: 1, turns: [] }),
    json(202, { message_id: 'm1', task_id: 't1', context_epoch: 1 }),
    json(200, turn({ state: 'blocked', detail: 'Model provider unavailable.' }, null)),
  ];
  await assert.rejects(api.chat('mgr', 'hi'), (e) => e instanceof ApiError && e.message === 'Model provider unavailable.');
});

test('the agents backend refusing the message surfaces its detail', async () => {
  replies = [json(200, { context_epoch: 1, turns: [] }), json(409, { detail: 'Another reply is still running.' })];
  await assert.rejects(api.chat('mgr', 'hi'), (e) => e.status === 409 && e.message === 'Another reply is still running.');
});

test('no reply in time is an error, not a silent wait', async () => {
  replies = [json(200, { context_epoch: 1, turns: [] }), json(202, { message_id: 'm1', task_id: 't1', context_epoch: 1 })];
  for (let i = 0; i < 1000; i++) replies.push(json(200, turn({ state: 'running' }, null)));
  await assert.rejects(api.chat('mgr', 'hi'), (e) => e.code === 'timeout');
});
