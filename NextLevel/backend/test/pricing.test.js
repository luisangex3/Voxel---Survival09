import test from 'node:test';
import assert from 'node:assert/strict';
import { customerPrice } from '../src/pricing.js';

test('calcula el precio de venta y redondea a dos decimales', () => {
  assert.equal(customerPrice(0.95, 12), 1.06);
  assert.equal(customerPrice(1.00, 12), 1.12);
  assert.equal(customerPrice(10, 12), 11.20);
});

test('permite porcentaje configurable', () => {
  assert.equal(customerPrice(10, 15), 11.50);
});

test('rechaza entradas inválidas o sin porcentaje configurado', () => {
  assert.throws(() => customerPrice(-1, 12));
  assert.throws(() => customerPrice('abc', 12));
  assert.throws(() => customerPrice(10));
});
