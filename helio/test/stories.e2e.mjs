// Helio's Storylines against a stand-in gateway: /health, /api/v1/incidents, /agent/feed, /admin/clock and the
// demo supervisor's /demo/state and /demo/rewind. Needs a built out/index.html (npm run build).
import {test, before, after} from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {chromium} from 'playwright';

const HELIO = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'out', 'index.html');
const DUST = ['INV-09.PV07', 'INV-09.PV08', 'INV-09.PV09', 'INV-09.PV10', 'INV-09.PV11', 'INV-09.PV12'];
const line = (seq, incident_id, kind, agent, text, to = null) => ({id: `f${seq}`, seq, incident_id, kind, agent, to, text, ref: null,
  time: `2026-12-05T10:${String(20 + seq).padStart(2, '0')}:00+08:00`});

let server, base, browser;
let playback, incidents, feed, clockCalls, demo, rewinds;
function reset() {
  playback = {time: '2026-12-05T10:33:00+08:00', paused: true, speed: 1};
  incidents = [{incident_id: 'INC-0001', status: 'awaiting_field', targets: ['INV-12.PV03.M14'], title: 'Persistent module power deficit'},
    {incident_id: 'INC-0002', status: 'awaiting_field', targets: DUST, title: 'INV-09 strings below baseline'}];
  feed = [
    line(1, 'INC-0002', 'incident_opened', 'pe', 'INV-09 strings below baseline'),
    line(2, 'INC-0002', 'note', 'pe', 'Incident INC-0002 and its evidence.'),
    line(3, 'INC-0002', 'handoff', 'pe', 'Request a targeted field inspection of INV-09.PV07–PV12.', 'ops'),
    line(4, 'INC-0002', 'task_completed', 'ops', 'Drone inspection T-0002 finished: soiling, 79% coverage, no cracks, 0 hotspots.'),
    line(5, 'INC-0001', 'note', 'mgr', 'Wait; keep INC-0001 with Ops.'),
  ];
  clockCalls = []; rewinds = [];
  demo = {status: 'running', error: null, last: null, checkpoints: [{name: 'main-0945', at: '2026-12-05T01:45:00.000Z'}]};
}

before(async () => {
  assert.ok(fs.existsSync(HELIO), 'out/index.html missing: run npm run build');
  reset();
  server = http.createServer((req, res) => {
    const u = new URL(req.url, 'http://x');
    const send = (status, body) => { res.writeHead(status, {'content-type': 'application/json'}); res.end(JSON.stringify(body)); };
    const body = () => new Promise((r) => { let b = ''; req.on('data', (c) => { b += c; }); req.on('end', () => r(b ? JSON.parse(b) : null)); });
    if (u.pathname === '/helio.html') { res.writeHead(200, {'content-type': 'text/html'}); return res.end(fs.readFileSync(HELIO)); }
    // the farm stand-in keeps what Helio sends it, so a test can read the replay it received
    if (u.pathname === '/index.html') { res.writeHead(200, {'content-type': 'text/html'}); return res.end('<!doctype html><title>farm</title><script>window.got=[];addEventListener("message",(e)=>{if(e.data&&e.data.type==="vsf:replay")window.got.push(e.data)})</script>'); }
    if (u.pathname === '/dashboard.html') { res.writeHead(200, {'content-type': 'text/html'}); return res.end('<!doctype html><title>stub</title>'); }
    if (u.pathname === '/health') return send(200, {ok: true, status: 'ready', playback});
    if (u.pathname === '/api/v1/incidents') return send(200, {ok: true, data: {items: incidents, next_cursor: null}});
    if (u.pathname === '/agent/feed') return send(200, {items: [...feed].reverse(), next_before: null});
    if (u.pathname === '/admin/clock' && req.method === 'POST') {
      return body().then((b) => { clockCalls.push(b); Object.assign(playback, b.speed ? {speed: b.speed} : {}, 'paused' in b ? {paused: b.paused} : {}); send(200, {ok: true, data: playback}); });
    }
    if (u.pathname === '/demo/state') return demo ? send(200, demo) : send(502, {ok: false, error: {code: 'demo_unavailable', message: 'The demo supervisor is not running.'}});
    if (u.pathname === '/demo/rewind' && req.method === 'POST') {
      return body().then((b) => {
        rewinds.push(b); demo = {...demo, status: 'rewinding'};
        setTimeout(() => {
          demo = {...demo, status: 'running', last: {checkpoint: b.checkpoint, at: '2026-12-05T02:00:00.000Z'}};
          playback = {time: '2026-12-05T09:45:00+08:00', paused: true, speed: 1};
          incidents = [incidents[0]]; feed = [];
        }, 700);
        send(202, {ok: true, status: 'rewinding', checkpoint: b.checkpoint});
      });
    }
    send(404, {});
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
  browser = await chromium.launch();
});
after(async () => { await browser?.close(); server?.close(); });

async function openStory(id, {replaySpeed} = {}) {
  const page = await browser.newPage({viewport: {width: 1440, height: 900}});
  if (replaySpeed) await page.addInitScript((k) => { window.__replaySpeed = k; }, replaySpeed);
  page.errors = []; page.on('pageerror', (e) => page.errors.push(e.message));
  await page.goto(`${base}/helio.html`);
  await page.locator('#boot').waitFor({state: 'detached', timeout: 15000});
  await page.click('#sbtog');
  await page.click(`#stories button[data-story=${id}]`);
  await page.locator('#story').waitFor({state: 'visible'});
  return page;
}

test('the sidebar lists the storylines and the dust story shows its steps and what the agents said', async () => {
  reset();
  const page = await openStory('dust');
  assert.deepEqual(await page.locator('#stories button .tx').allTextContents(), ['Dust on six strings', 'Cracked panel', 'Past cases']);
  assert.equal(await page.locator('#stories button[data-story=dust]').getAttribute('aria-current'), 'page');
  await page.locator('#story h1').getByText('Dust on six strings').waitFor();
  await page.locator('#stFarm').getByText('5 Dec · 10:33').waitFor();
  const steps = page.locator('#stSteps li');
  await steps.nth(2).locator('[data-reached=true]').waitFor();
  assert.deepEqual(await steps.evaluateAll((els) => els.map((e) => e.querySelector('[data-reached]').dataset.reached)),
    ['true', 'true', 'true', 'false', 'false', 'false']);
  const said = page.locator('#stFeed li');
  await said.first().waitFor();
  const text = await page.locator('#stFeed').innerText();
  assert.match(text, /Request a targeted field inspection/);
  assert.match(text, /Platform Engineer → Field Ops Manager/);
  assert.doesNotMatch(text, /and its evidence/);
  assert.doesNotMatch(text, /keep INC-0001/);
  assert.deepEqual(page.errors, []);
  await page.close();
});

test('Play and Pause drive the farm clock', async () => {
  reset();
  const page = await openStory('dust');
  await page.getByRole('button', {name: 'Run live at 4×'}).click();
  await page.getByRole('button', {name: 'Pause live farm'}).waitFor();
  await page.getByRole('button', {name: 'Pause live farm'}).click();
  await page.getByRole('button', {name: 'Run live at 4×'}).waitFor();
  assert.deepEqual(clockCalls, [{speed: 4, paused: false}, {paused: true}]);
  await page.close();
});

test('Restart from 09:45 asks first, rewinds the whole farm, then shows it at 09:45', async () => {
  reset();
  const page = await openStory('dust');
  await page.getByRole('button', {name: 'Restart from 09:45'}).click();
  await page.locator('#stConfirm').getByText(/discards live progress/).waitFor();
  await page.locator('#stConfirm').getByRole('button', {name: 'Cancel'}).click();
  assert.equal(rewinds.length, 0);
  await page.getByRole('button', {name: 'Restart from 09:45'}).click();
  await page.locator('#stConfirm').getByRole('button', {name: 'Restart the farm'}).click();
  await page.locator('#stStatus').getByText(/Rewinding/).waitFor();
  await page.locator('#stStatus').getByText('Back at 09:45, paused.').waitFor({timeout: 10000});
  await page.locator('#stFarm').getByText('5 Dec · 09:45').waitFor({timeout: 10000});
  assert.deepEqual(rewinds, [{checkpoint: 'main-0945'}]);
  await page.close();
});

test('without the demo supervisor the restart button explains what is missing', async () => {
  reset(); demo = null;
  const page = await openStory('crack');
  const restart = page.getByRole('button', {name: 'Restart from 09:45'});
  await page.locator('#stStatus').getByText(/demo supervisor/).waitFor();
  assert.equal(await restart.isDisabled(), true);
  await page.close();
});

test('the past cases story lists the seven earlier cases', async () => {
  reset();
  const page = await openStory('history');
  await page.locator('#stCases li').first().waitFor();
  assert.equal(await page.locator('#stCases li').count(), 7);
  assert.match(await page.locator('#stCases').innerText(), /Tree shade, trimmed/);
  await page.close();
});

const farmGot = (page) => page.frameLocator('#tfarm').locator('body').evaluate(() => window.got);

test('a story plays over the live 3D farm, not instead of it', async () => {
  reset();
  const page = await openStory('dust');
  assert.equal(await page.locator('#tfarm').isVisible(), true);
  assert.equal(await page.locator('#stScript').isVisible(), true);
  assert.equal(await page.locator('#stTalk').isVisible(), true);
  await page.close();
});

test('Play the story replays the recorded run on the farm, with the agents talking and the steps ticking', async () => {
  reset();
  const page = await openStory('dust', {replaySpeed: 20});
  await page.getByRole('button', {name: /Play the story/}).click();
  await page.locator('#stFeed li').first().waitFor();
  await page.getByRole('button', {name: 'Replay again'}).waitFor({timeout: 15000});
  const got = await farmGot(page);
  assert.equal(got[0].action, 'start');
  const events = got.filter((m) => m.action === 'event').map((m) => m.ev);
  assert.equal(events[0].type, 'incident.created');
  assert.equal(events.at(-1).time.slice(11, 16), '11:15');
  for (let i = 1; i < events.length; i++) assert.ok(events[i].seq > events[i - 1].seq, 'recorded order');
  assert.deepEqual(await page.locator('#stSteps [data-reached]').evaluateAll((els) => els.map((e) => e.dataset.reached)), ['true', 'true', 'true', 'true', 'true', 'true']);
  const talk = await page.locator('#stFeed').innerText();
  assert.match(talk, /Platform Engineer → Field Ops Manager/);
  assert.match(talk, /Approved:/);
  assert.doesNotMatch(talk, /and its evidence/);
  assert.match(await page.locator('#stFarm').innerText(), /11:15/);
  assert.match(await page.locator('#story').innerText(), /Replay of the 5 Dec run/);
  assert.deepEqual(page.errors, []);
  await page.close();
});

test('Back to live stops the replay and gives the farm back its live data', async () => {
  reset();
  const page = await openStory('dust', {replaySpeed: 2});
  await page.getByRole('button', {name: /Play the story/}).click();
  await page.locator('#stFeed li').first().waitFor();
  await page.getByRole('button', {name: 'Back to live'}).click();
  await page.getByRole('button', {name: /Play the story/}).waitFor();
  assert.equal((await farmGot(page)).at(-1).action, 'stop');
  await page.close();
});

test('leaving the story page stops a running replay', async () => {
  reset();
  const page = await openStory('dust', {replaySpeed: 2});
  await page.getByRole('button', {name: /Play the story/}).click();
  await page.locator('#stFeed li').first().waitFor();
  await page.click('#tabs button[data-tab=overview]');
  await page.waitForFunction(() => document.getElementById('tfarm').contentWindow.got.at(-1).action === 'stop');
  await page.close();
});

test('Cracked Panel replays through the technician visit without advancing the live farm', async () => {
  reset();
  const page = await openStory('crack', {replaySpeed: 15});
  await page.getByRole('button', {name: /Play the story/}).click();
  await page.getByRole('button', {name: 'Replay again'}).waitFor({timeout: 10000});
  const events = (await farmGot(page)).filter((m) => m.action === 'event').map((m) => m.ev);
  assert.equal(events[0].incident_id, 'INC-0001');
  assert.equal(events.at(-1).type, 'vendor_ticket.visit');
  assert.equal(events.at(-1).data.status, 'technician_arrived');
  assert.deepEqual(clockCalls, []);
  assert.deepEqual(rewinds, []);
  assert.deepEqual(page.errors, []);
  await page.close();
});

test('Play all stories finishes the two recordings and the seven-case walkthrough within three minutes', async () => {
  reset();
  const page = await openStory('dust', {replaySpeed: 15});
  const all = page.getByRole('button', {name: /Play all stories/});
  const [, minutes, seconds] = /([0-9]+):([0-9]{2})/.exec(await all.innerText());
  assert.ok(Number(minutes) * 60 + Number(seconds) <= 180);
  await all.click();
  await page.getByText('Case 7 of 7', {exact: false}).waitFor({timeout: 15000});
  await page.getByRole('button', {name: 'Replay again'}).waitFor();
  const events = (await farmGot(page)).filter((m) => m.action === 'event').map((m) => m.ev);
  assert.equal(events[0].incident_id, 'INC-0002');
  assert.ok(events.some((e) => e.type === 'incident.updated' && e.data.status === 'resolved'));
  assert.equal(events.at(-1).type, 'vendor_ticket.visit');
  assert.deepEqual(clockCalls, []);
  assert.deepEqual(rewinds, []);
  assert.deepEqual(page.errors, []);
  await page.close();
});
