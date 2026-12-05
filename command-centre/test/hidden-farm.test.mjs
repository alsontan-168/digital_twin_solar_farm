// A hidden farm page (Helio's other tab, or a closed card) must not keep rendering 3D: it starves the visible page.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
test('the farm skips rendering while its frame has no size', () => {
  const src = fs.readFileSync(new URL('../src/farm/frag_frame.js', import.meta.url), 'utf8');
  assert.match(src, /if \(!document\.hidden && !window\.__vsfPaused && window\.innerWidth > 0\)/);
});
