// The dashboard's "Live 3D plant" is the realistic farm page in dashboard mode; this is the shared contract between them.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
const { chipText, pickToInfo, infoToPick, MAP_SRC } = await import('../src/shared/mapLink.js');

test('the chips read the live device values', () => {
  assert.equal(chipText.emi({ irradiance_w_m2: 639.0 }), 'EMI-01 · 639 W/m²');
  assert.equal(chipText.ess({ soc: 0.98, power_kw: 0 }), 'ESS 98% · 0 kW');
  assert.equal(chipText.grid({ active_power_kw: 1356.1 }), 'GRID 1,356 kW');
  assert.equal(chipText.inverter('INV-09', { ac_power_kw: 115.235 }), 'INV-09 · 115 kW');
  assert.equal(chipText.inverter('INV-09', null), 'INV-09 · — kW');
  assert.equal(chipText.emi(null), 'EMI-01 · — W/m²');
  assert.equal(chipText.ess({}), 'ESS —% · — kW');
});

test('a click on the farm becomes the dashboard selection, and back', () => {
  assert.deepEqual(pickToInfo({ string: 'INV-09.PV07' }), { type: 'string', b: 8, j: 6 });
  assert.deepEqual(pickToInfo({ inverter: 12 }), { type: 'inverter', b: 11 });
  assert.deepEqual(pickToInfo({ emi: true }), { type: 'emi' });
  assert.deepEqual(pickToInfo({ ess: true }), { type: 'ess' });
  assert.deepEqual(pickToInfo({ meter: true }), { type: 'meter' });
  assert.equal(pickToInfo(null), null);
  assert.deepEqual(infoToPick({ type: 'string', b: 8, j: 6 }), { string: 'INV-09.PV07' });
  assert.deepEqual(infoToPick({ type: 'inverter', b: 11 }), { inverter: 12 });
  assert.deepEqual(infoToPick({ type: 'emi' }), { emi: true });
});

test('the dashboard embeds the farm page and no longer has its own 3D model, agents panel or chat', () => {
  assert.equal(MAP_SRC, 'index.html?view=dash');
  assert.equal(fs.existsSync(new URL('../src/dash/dash3d.js', import.meta.url)), false);
  const html = fs.readFileSync(new URL('../public/dashboard.html', import.meta.url), 'utf8');
  assert.doesNotMatch(html, /class="card agents"|Agents group/);
  assert.doesNotMatch(html, /class="card chat"|Message the Farm Manager/);
  const js = fs.readFileSync(new URL('../src/dash/entry.js', import.meta.url), 'utf8');
  assert.doesNotMatch(js, /dash3d|api\.chat\(/);
});
