import assert from 'node:assert/strict';
import test from 'node:test';
import { applyDiscount } from './discount.mjs';

test('rejects a negative discount', () => {
  assert.throws(() => applyDiscount(100, -10), RangeError);
});
