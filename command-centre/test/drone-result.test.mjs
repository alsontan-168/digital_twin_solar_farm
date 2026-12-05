// The platform's drone result gives hotspots as a count (0) or as a list of hot modules; the dashboard handles both.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
const { hotspotList, hotspotCount } = await import('../src/dash/droneResult.js');

test('a hotspot count from the platform is no list of modules', () => {
  assert.deepEqual(hotspotList({ finding: 'soiling', coverage: 0.79, cracks: false, hotspots: 0 }), []);
  assert.deepEqual(hotspotList({ hotspots: 3 }), []);
  assert.deepEqual(hotspotList({}), []);
  assert.deepEqual(hotspotList(null), []);
});

test('a list of hot modules is kept', () => {
  const l = [{ string_id: 'INV-12.PV03', module_idx: 14 }];
  assert.deepEqual(hotspotList({ hotspots: l }), l);
});

test('the hotspot count reads either shape', () => {
  assert.equal(hotspotCount({ hotspots: 0 }), 0);
  assert.equal(hotspotCount({ hotspots: 2 }), 2);
  assert.equal(hotspotCount({ hotspots: [{}, {}, {}] }), 3);
  assert.equal(hotspotCount({}), 0);
});

test('the dashboard reads hotspots only through hotspotList', () => {
  assert.doesNotMatch(fs.readFileSync(new URL('../src/dash/entry.js', import.meta.url), 'utf8'), /r\.hotspots/);
});
