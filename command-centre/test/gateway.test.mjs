// Gateway: platform calls get the operator token; chat calls go to the agents' backend without it.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import { createGateway } from '../gateway.mjs';

const TOKEN = 'operator-secret';
const seen = { platform: [], agents: [], demo: [] };

function fake(name, reply) {
  const server = http.createServer((req, res) => {
    let body = '';
    req.on('data', (c) => { body += c; });
    req.on('end', () => {
      seen[name].push({ method: req.method, url: req.url, auth: req.headers.authorization, type: req.headers['content-type'], body });
      if (req.url.startsWith('/api/connectors/supabase/callback')) { res.writeHead(303, { location: '/helio.html?supabase=connected' }); return res.end(); }
      res.writeHead(200, { 'content-type': 'application/json' });
      res.end(JSON.stringify(reply));
    });
  });
  return new Promise((r) => server.listen(0, '127.0.0.1', () => r(server)));
}
const url = (server) => `http://127.0.0.1:${server.address().port}`;

let platform, agents, demo, gateway, base, deadGateway, deadBase;
before(async () => {
  platform = await fake('platform', { ok: true, data: {} });
  agents = await fake('agents', { turns: [] });
  demo = await fake('demo', { status: 'running', checkpoints: [] });
  gateway = createGateway({ backend: url(platform), agents: url(agents), demo: url(demo), token: TOKEN });
  await new Promise((r) => gateway.listen(0, '127.0.0.1', r));
  base = url(gateway);
  // agents' backend not running: nothing listens on this port
  const spare = http.createServer();
  await new Promise((r) => spare.listen(0, '127.0.0.1', r));
  const port = spare.address().port; await new Promise((r) => spare.close(r));
  deadGateway = createGateway({ backend: url(platform), agents: `http://127.0.0.1:${port}`, token: TOKEN });
  await new Promise((r) => deadGateway.listen(0, '127.0.0.1', r));
  deadBase = url(deadGateway);
});
after(() => { for (const s of [platform, agents, demo, gateway, deadGateway]) s.close(); });
const reset = () => { seen.platform.length = 0; seen.agents.length = 0; seen.demo.length = 0; };

test('platform calls carry the operator token', async () => {
  reset();
  const r = await fetch(`${base}/api/v1/plants/plant-a/realtime`);
  assert.equal(r.status, 200);
  assert.equal(seen.platform[0].auth, `Bearer ${TOKEN}`);
});

test('reading the Farm Manager chat goes to the agents backend as operator Alice, without the platform token', async () => {
  reset();
  const r = await fetch(`${base}/agent/chat/mgr/messages?limit=1`);
  assert.equal(r.status, 200);
  assert.equal(seen.platform.length, 0);
  assert.equal(seen.agents.length, 1);
  const { method, url: path, auth } = seen.agents[0];
  assert.equal(method, 'GET');
  assert.equal(path, '/api/conversations/dm-alice-farm_manager/messages?limit=1&demo_persona_id=alice');
  assert.equal(auth, undefined);
});

test('sending a chat message forwards the JSON body', async () => {
  reset();
  const body = JSON.stringify({ client_message_id: 'abc', context_epoch: 1, text: 'How is INV-09?' });
  const r = await fetch(`${base}/agent/chat/pe/messages`, { method: 'POST', headers: { 'content-type': 'application/json' }, body });
  assert.equal(r.status, 200);
  assert.equal(seen.agents[0].method, 'POST');
  assert.equal(seen.agents[0].url, '/api/conversations/dm-alice-platform_engineer/messages?demo_persona_id=alice');
  assert.equal(seen.agents[0].body, body);
});

test('the page cannot pick another persona', async () => {
  reset();
  await fetch(`${base}/agent/chat/ops/messages?demo_persona_id=bob`);
  assert.equal(seen.agents[0].url, '/api/conversations/dm-alice-field_ops_manager/messages?demo_persona_id=alice');
});

test("reading an agent's profile goes to the agents backend as operator Alice", async () => {
  reset();
  const r = await fetch(`${base}/agent/profile/ops?demo_persona_id=bob`);
  assert.equal(r.status, 200);
  assert.equal(seen.agents[0].method, 'GET');
  assert.equal(seen.agents[0].url, '/api/agents/field_ops_manager/profile?demo_persona_id=alice');
  assert.equal(seen.agents[0].auth, undefined);
});

test("an agent's run history goes to the agents backend, read-only, with only the limit passed on", async () => {
  reset();
  const r = await fetch(`${base}/agent/runs/pe?limit=20&demo_persona_id=bob&role_id=farm_manager`);
  assert.equal(r.status, 200);
  assert.equal(seen.agents[0].method, 'GET');
  assert.equal(seen.agents[0].url, '/api/agents/platform_engineer/runs?limit=20&demo_persona_id=alice');
  assert.equal(seen.agents[0].auth, undefined);
  reset();
  await fetch(`${base}/agent/runs/mgr`);
  assert.equal(seen.agents[0].url, '/api/agents/farm_manager/runs?demo_persona_id=alice');
  reset();
  for (const [p, m] of [['/agent/runs/mgr', 'POST'], ['/agent/runs/boss', 'GET'], ['/agent/runs/mgr?limit=abc', 'GET']]) {
    assert.equal((await fetch(`${base}${p}`, { method: m, body: m === 'POST' ? '{}' : undefined })).status, 404, `${m} ${p}`);
  }
  assert.equal(seen.agents.length, 0);
});

test('the Solar Operations group chat reads and sends as operator Alice, body unchanged', async () => {
  reset();
  await fetch(`${base}/agent/chat/group/messages?message_ids=m1&demo_persona_id=bob`);
  assert.equal(seen.agents[0].url, '/api/conversations/solar-operations/messages?message_ids=m1&demo_persona_id=alice');
  reset();
  const body = JSON.stringify({ client_message_id: 'c1', context_epoch: 1, text: 'Status?', mentions: ['platform_engineer'] });
  await fetch(`${base}/agent/chat/group/messages`, { method: 'POST', headers: { 'content-type': 'application/json' }, body });
  assert.equal(seen.agents[0].method, 'POST');
  assert.equal(seen.agents[0].url, '/api/conversations/solar-operations/messages?demo_persona_id=alice');
  assert.equal(seen.agents[0].body, body);
  assert.equal(seen.agents[0].auth, undefined);
});

test('the agents feed is read-only and passes on only a numeric limit and before', async () => {
  reset();
  await fetch(`${base}/agent/feed?limit=50&before=1234&role_id=x`);
  assert.equal(seen.agents[0].method, 'GET');
  assert.equal(seen.agents[0].url, '/api/agents/feed?limit=50&before=1234&demo_persona_id=alice');
  reset();
  await fetch(`${base}/agent/feed`);
  assert.equal(seen.agents[0].url, '/api/agents/feed?demo_persona_id=alice');
  reset();
  for (const [p, m] of [['/agent/feed', 'POST'], ['/agent/feed?limit=x', 'GET'], ['/agent/feed?before=-1', 'GET'], ['/agent/chat/group/messages', 'DELETE']]) {
    assert.equal((await fetch(`${base}${p}`, { method: m, body: m === 'POST' ? '{}' : undefined })).status, 404, `${m} ${p}`);
  }
  assert.equal(seen.agents.length, 0);
});

test("an agent's settings are read and saved as operator Alice, body and content type unchanged", async () => {
  reset();
  await fetch(`${base}/agent/settings/mgr?demo_persona_id=bob`);
  assert.equal(seen.agents[0].method, 'GET');
  assert.equal(seen.agents[0].url, '/api/agents/farm_manager/settings?demo_persona_id=alice');
  reset();
  const body = JSON.stringify({ revision: 3, soul: '# Farm Manager', memory: '', disabled_tools: ['x'] });
  await fetch(`${base}/agent/settings/pe`, { method: 'PATCH', headers: { 'content-type': 'application/json' }, body });
  assert.equal(seen.agents[0].method, 'PATCH');
  assert.equal(seen.agents[0].url, '/api/agents/platform_engineer/settings?demo_persona_id=alice');
  assert.equal(seen.agents[0].body, body);
  assert.equal(seen.agents[0].type, 'application/json');
  assert.equal(seen.agents[0].auth, undefined);
  reset();
  for (const [p, m] of [['/agent/settings/boss', 'GET'], ['/agent/settings/mgr', 'POST'], ['/agent/settings/mgr', 'DELETE'], ['/agent/settings/mgr/x', 'GET']]) {
    assert.equal((await fetch(`${base}${p}`, { method: m, body: m === 'POST' ? '{}' : undefined })).status, 404, `${m} ${p}`);
  }
  assert.equal(seen.agents.length, 0);
});

test('connectors pass through as operator Alice with their query, body and content type', async () => {
  reset();
  await fetch(`${base}/agent/connectors?kind=drone&demo_persona_id=bob`);
  assert.equal(seen.agents[0].url, '/api/connectors?kind=drone&demo_persona_id=alice');
  reset();
  const form = new FormData(); form.append('media', new Blob([new Uint8Array([1, 2, 3])], { type: 'image/jpeg' }), 'a.jpg');
  await fetch(`${base}/agent/connectors/c-1/test`, { method: 'POST', body: form });
  assert.equal(seen.agents[0].method, 'POST');
  assert.equal(seen.agents[0].url, '/api/connectors/c-1/test?demo_persona_id=alice');
  assert.match(seen.agents[0].type, /^multipart\/form-data; boundary=/);
  assert.match(seen.agents[0].body, /filename="a\.jpg"/);
  for (const [p, m] of [['/agent/connectors/c-1', 'PATCH'], ['/agent/connectors/c-1', 'DELETE'], ['/agent/connectors/c-1/preview/frame_01.jpg', 'GET'], ['/agent/connectors/supabase/sign-in', 'POST']]) {
    reset();
    await fetch(`${base}${p}`, { method: m, headers: { 'content-type': 'application/json' }, body: m === 'GET' || m === 'DELETE' ? undefined : '{}' });
    assert.equal(seen.agents[0].method, m); assert.equal(seen.agents[0].url, `${p.replace('/agent/', '/api/')}?demo_persona_id=alice`);
  }
  reset();
  for (const p of ['/agent/connectors/../agents/x', '/agent/connectors/%2e%2e/x', '/agent/connectors/a%2Fb', '/agent/connectors/a//b', '/agent/connectors/']) {
    assert.equal((await fetch(`${base}${p}`)).status, 404, p);
  }
  assert.equal((await fetch(`${base}/agent/connectors`, { method: 'PUT', body: '{}' })).status, 404);
  assert.equal(seen.agents.length, 0);
});

test('inspection media imports are read-only, as operator Alice, with their query', async () => {
  reset();
  await fetch(`${base}/agent/inspection-media/imports?connector_id=c-1&demo_persona_id=bob`);
  assert.equal(seen.agents[0].url, '/api/inspection-media/imports?connector_id=c-1&demo_persona_id=alice');
  reset();
  assert.equal((await fetch(`${base}/agent/inspection-media/imports`, { method: 'POST', body: '{}' })).status, 404);
  assert.equal(seen.agents.length, 0);
});

test("the Supabase sign-in return goes to the agents backend unchanged and its redirect is not followed", async () => {
  reset();
  const r = await fetch(`${base}/api/connectors/supabase/callback?code=abc&state=s1`, { redirect: 'manual' });
  assert.equal(r.status, 303);
  assert.equal(r.headers.get('location'), '/helio.html?supabase=connected');
  assert.equal(seen.agents.length, 1);
  assert.equal(seen.agents[0].url, '/api/connectors/supabase/callback?code=abc&state=s1');
  assert.equal(seen.platform.length, 0);
  assert.equal((await fetch(`${base}/api/connectors/supabase/callback`, { method: 'POST', body: '{}' })).status, 405);
});

test('another website cannot make changes through the gateway', async () => {
  for (const [p, m] of [['/agent/settings/mgr', 'PATCH'], ['/agent/connectors/c-1', 'DELETE'], ['/agent/chat/mgr/messages', 'POST'], ['/api/v1/approvals/A-1/decision', 'POST']]) {
    reset();
    const r = await fetch(`${base}${p}`, { method: m, headers: { origin: 'https://evil.example', 'content-type': 'text/plain' }, body: m === 'DELETE' ? undefined : '{}' });
    assert.equal(r.status, 403, `${m} ${p}`);
    assert.equal(seen.agents.length + seen.platform.length, 0, `${m} ${p}`);
    const r2 = await fetch(`${base}${p}`, { method: m, headers: { 'sec-fetch-site': 'cross-site' }, body: m === 'DELETE' ? undefined : '{}' });
    assert.equal(r2.status, 403, `sec-fetch-site ${m} ${p}`);
  }
  // the gateway's own pages may
  reset();
  const host = new URL(base).host;
  const ok = await fetch(`${base}/agent/settings/mgr`, { method: 'PATCH', headers: { origin: `http://${host}`, 'sec-fetch-site': 'same-origin', 'content-type': 'application/json' }, body: '{}' });
  assert.equal(ok.status, 200);
  // reads stay open (EventSource and images send no Origin)
  reset();
  assert.equal((await fetch(`${base}/agent/settings/mgr`, { headers: { 'sec-fetch-site': 'cross-site' } })).status, 200);
});

test('a failed upstream call is logged without its query (sign-in codes stay out of logs)', async () => {
  const logged = []; const orig = console.error; console.error = (...a) => logged.push(a.join(' '));
  try { await fetch(`${deadBase}/api/connectors/supabase/callback?code=SECRETCODE&state=s`, { redirect: 'manual' }); }
  finally { console.error = orig; }
  assert.ok(logged.length > 0);
  assert.equal(logged.some((l) => l.includes('SECRETCODE')), false, logged.join('\n'));
});

test('profiles are read-only', async () => {
  reset();
  const r = await fetch(`${base}/agent/profile/mgr`, { method: 'POST', body: '{}' });
  assert.equal(r.status, 404);
  assert.equal(seen.agents.length, 0);
});

test('only the chat routes reach the agents backend', async () => {
  reset();
  for (const p of ['/agent/vsf/admin/clock', '/agent/agents/farm_manager/settings', '/agent/profile/boss', '/agent/chat/boss/messages', '/agent/chat/mgr/messages/../tasks', '/agent/conversations/solar-operations/messages']) {
    const r = await fetch(`${base}${p}`, { method: 'POST', body: '{}' });
    assert.equal(r.status, 404, p);
  }
  assert.equal(seen.agents.length, 0);
});

test('an agents backend that is down answers 502 with the platform error shape', async () => {
  const r = await fetch(`${deadBase}/agent/chat/mgr/messages`);
  assert.equal(r.status, 502);
  const j = await r.json();
  assert.equal(j.ok, false);
  assert.equal(j.error.code, 'agents_unavailable');
});

test('the demo rewind goes to the local demo supervisor, without any token', async () => {
  reset();
  assert.equal((await fetch(`${base}/demo/state`)).status, 200);
  const r = await fetch(`${base}/demo/rewind`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: '{"checkpoint":"main-0945"}' });
  assert.equal(r.status, 200);
  assert.deepEqual(seen.demo.map((c) => [c.method, c.url, c.auth, c.body]),
    [['GET', '/demo/state', undefined, ''], ['POST', '/demo/rewind', undefined, '{"checkpoint":"main-0945"}']]);
  assert.equal(seen.platform.length + seen.agents.length, 0);
});

test('only the two demo routes exist, and another website cannot rewind the farm', async () => {
  reset();
  assert.equal((await fetch(`${base}/demo/other`)).status, 404);
  assert.equal((await fetch(`${base}/demo/state`, { method: 'POST', body: '{}' })).status, 405);
  assert.equal((await fetch(`${base}/demo/rewind`)).status, 405);
  const evil = await fetch(`${base}/demo/rewind`, { method: 'POST', headers: { origin: 'https://evil.example' }, body: '{}' });
  assert.equal(evil.status, 403);
  assert.equal(seen.demo.length, 0);
});
