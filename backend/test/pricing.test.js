import test from 'node:test';
import assert from 'node:assert/strict';
import { customerPrice } from '../src/pricing.js';

test('aplica el 10% y redondea a dos decimales', () => {
  assert.equal(customerPrice(0.95, 10), 1.05);
  assert.equal(customerPrice(1.00, 10), 1.10);
  assert.equal(customerPrice(10, 10), 11.00);
});

test('permite porcentaje personalizado', () => {
  assert.equal(customerPrice(10, 15), 11.50);
});

test('rechaza entradas inválidas', () => {
  assert.throws(() => customerPrice(-1, 10));
  assert.throws(() => customerPrice('abc', 10));
});
