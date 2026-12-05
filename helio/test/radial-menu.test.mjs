import {test} from 'node:test';
import assert from 'node:assert/strict';
import {sectorAt, point} from '../src/radial-geometry.js';
const at = (degrees, previous = -1) => sectorAt(...point(100, degrees * Math.PI / 180), 6, 41, previous);
test('clockwise sectors, including wraparound, for configurable counts', () => {
  for (const n of [6, 7, 8]) for (let i = 0; i < n; i++) {
    assert.equal(sectorAt(...point(100, 2 * Math.PI * i / n), n, 41), i);
  }
  assert.equal(at(329), 5);
  assert.equal(at(331), 0);
});
test('deadzone clears the previous selection, including at its edge', () => {
  assert.equal(sectorAt(0, 0, 6, 41, 3), -1);
  assert.equal(sectorAt(0, -41, 6, 41, 0), -1);
  assert.equal(sectorAt(0, -42, 6, 41), 0);
});
test('hysteresis in both directions and across the seam', () => {
  assert.equal(at(32, 0), 0);
  assert.equal(at(35, 0), 1);
  assert.equal(at(28, 1), 1);
  assert.equal(at(25, 1), 0);
  assert.equal(at(332, 5), 5);
  assert.equal(at(335, 5), 0);
});
