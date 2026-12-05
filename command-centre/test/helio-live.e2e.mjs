// Helio through the gateway: with a live platform the Overview tab is the live 3D farm (index.html);
// with no platform it says the agents are offline (Helio has no scripted story or agents of its own). Needs a built dist/helio.html (npm run helio && npm run build).
import { test, before, after, afterEach } from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { chromium } from 'playwright';
import { launch } from './browser.mjs';
import { createGateway } from '../gateway.mjs';

const DIST = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'dist');
const HELIO = path.join(DIST, 'helio.html');

let platform, gateway, base, openStreams = 0;
before(async () => {
  assert.ok(fs.existsSync(HELIO), 'dist/helio.html missing: run npm run helio && npm run build');
  // a stand-in platform: ready, paused, and an event stream that stays open
  platform = http.createServer((req, res) => {
    if (req.url.startsWith('/health')) {
      res.writeHead(200, { 'content-type': 'application/json' });
      return res.end(JSON.stringify({ ok: true, status: 'ready', playback: { time: '2026-12-05T09:45:00+08:00', paused: true, speed: 1 } }));
    }
    if (req.url.startsWith('/api/v1/events')) {
      openStreams++; req.on('close', () => { openStreams--; });
      res.writeHead(200, { 'content-type': 'text/event-stream' }); return res.write(': heartbeat\n\n');
    }
    res.writeHead(200, { 'content-type': 'application/json' });
    res.end(JSON.stringify({ ok: true, data: { items: [] } }));
  });
  await new Promise((r) => platform.listen(0, '127.0.0.1', r));
  gateway = createGateway({ backend: `http://127.0.0.1:${platform.address().port}`, agents: 'http://127.0.0.1:9', token: 't', dist: DIST });
  await new Promise((r) => gateway.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${gateway.address().port}`;
});
// a page in this suite records its uncaught errors; each test asserts there were none
// each test gets its own browser, closed after it whether it passed or not: with software WebGL a 3D page
// from an earlier test can otherwise hold up a later page's first frames for tens of seconds
const browsers = [];
async function open() {
  const b = await launch(); browsers.push(b);
  const page = await b.newPage({ viewport: { width: 1440, height: 900 } });
  page.errors = []; page.on('pageerror', (e) => page.errors.push(e.message));
  return page;
}
afterEach(async () => { for (const b of browsers.splice(0)) await b.close().catch(() => {}); });
after(async () => { gateway?.closeAllConnections?.(); gateway?.close(); platform?.closeAllConnections?.(); platform?.close(); });

test('live: Overview is the live 3D farm and the scripted story stays out of the way', async () => {
  const page = await open();
  await page.goto(`${base}/helio.html`);
  const farm = page.locator('iframe#tfarm');
  await farm.waitFor({ state: 'visible', timeout: 20000 });
  assert.equal(await farm.getAttribute('src'), 'index.html');
  // no scripted 3D scene, no scripted demo bar, scenarios or simulated clock
  assert.equal(await page.locator('#scene canvas').count(), 0);
  for (const sel of ['#dbar', '#dock', '#scen3', '#topbar']) assert.equal(await page.locator(sel).isVisible(), false, sel);
  // the farm page's own dashboard shortcut is hidden: Helio's Dashboard tab is the dashboard
  await page.waitForFunction(() => {
    const d = document.querySelector('#tfarm').contentDocument, card = d && d.querySelector('#dashCard');
    return card && getComputedStyle(card).display === 'none';
  }, null, { timeout: 30000 });
  assert.deepEqual(page.errors, []);
  await page.close();
});

async function openDashboard(page) {
  // Exercise the menu without waiting for stable animation frames from software WebGL.
  await page.evaluate(() => {
    document.querySelector('.rm-trigger').click();
    const label = document.querySelector('.rm-segment[aria-label="Dashboard"] text');
    const box = label.getBoundingClientRect();
    label.dispatchEvent(new MouseEvent('click', {
      bubbles: true, clientX: box.left + box.width / 2, clientY: box.top + box.height / 2
    }));
  });
}

test('live: switching to Dashboard and back reopens the dashboard so it refreshes again', async () => {
  const page = await open();
  await page.goto(`${base}/helio.html`);
  await page.locator('iframe#tfarm').waitFor({ state: 'visible', timeout: 60000 });
  await page.waitForFunction(() => !document.querySelector('#boot'), null, { timeout: 90000 });
  await openDashboard(page);
  const dash = page.locator('iframe#tdash');
  await dash.waitFor({ state: 'visible', timeout: 60000 });
  assert.equal(await page.locator('iframe#tfarm').isVisible(), false);
  await dash.contentFrame().locator('#closeDash').waitFor({state:'attached', timeout:60000});
  const frame = await (await dash.elementHandle()).contentFrame();
  // the page itself, not the 3D farm it embeds (that loads slowly with software WebGL)
  await frame.waitForLoadState('domcontentloaded');
  await frame.waitForFunction(() => !!document.querySelector('#closeDash'), null, { timeout: 60000 });
  await frame.evaluate(() => { window.__got = []; addEventListener('message', (e) => window.__got.push(e.data && e.data.type)); });
  // the dashboard's "3D farm" button returns to Helio's Overview
  await frame.evaluate(() => document.querySelector('#closeDash').click());
  await page.locator('iframe#tfarm').waitFor({ state: 'visible', timeout: 90000 });
  await openDashboard(page);
  await dash.waitFor({ state: 'visible', timeout: 90000 });
  await page.waitForFunction(() => document.querySelector('#tdash').contentWindow.__got.includes('vsf:dashboard-open'), null, { timeout: 90000 });
  assert.deepEqual(page.errors, []);
  await page.close();
});

test('offline: without the platform Helio says the agents are offline and plays no scripted story', async () => {
  const page = await open();
  await page.goto(pathToFileURL(HELIO).href);
  await page.locator('#offline').waitFor({ state: 'visible', timeout: 30000 });
  assert.match(await page.locator('#offline').textContent(), /agents are offline/i);
  assert.equal(await page.locator('iframe').count(), 0);
  for (const sel of ['#scene', '#dbar', '#scen3', '#ask']) assert.equal(await page.locator(sel).count(), 0, sel);
  assert.deepEqual(page.errors, []);
  await page.close();
});

test('Helio carries no agents of its own', () => {
  const src = fs.readFileSync(new URL('../../helio/src/helio.js', import.meta.url), 'utf8');
  for (const word of ['CASES', 'answer(', 'scenario', 'telemetry', 'duty']) assert.equal(src.includes(word), false, word);
  for (const f of ['main.js', 'simulation.js', 'telemetry.json', 'teamdash.html']) {
    assert.equal(fs.existsSync(new URL(`../../helio/src/${f}`, import.meta.url)), false, f);
  }
});

// Chrome allows 6 connections per host: Helio showing the dashboard (with the farm inside it) and the Overview farm
// must hold one event stream between them, not one each
async function streamsWithDashboardOpen(page) {
  await page.goto(`${base}/helio.html`);
  await page.waitForFunction(() => !document.querySelector('#boot'), null, { timeout: 90000 });
  await openDashboard(page);
  await page.waitForFunction(() => { const d = document.querySelector('#tdash'); return d && d.contentDocument && d.contentDocument.querySelector('#mapFrame'); }, null, { timeout: 90000 });
  await page.waitForTimeout(5000);
  return openStreams;
}
test('live: Helio, its dashboard and the farm inside it share one event stream', async () => {
  const page = await open();
  assert.equal(await streamsWithDashboardOpen(page), 1);
  assert.deepEqual(page.errors, []);
});
test('live: without shared workers each page falls back to its own stream', async () => {
  const page = await open();
  await page.addInitScript(() => { delete window.SharedWorker; });
  assert.equal(await streamsWithDashboardOpen(page), 3);
});
