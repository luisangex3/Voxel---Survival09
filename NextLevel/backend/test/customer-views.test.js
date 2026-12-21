import test from 'node:test';
import assert from 'node:assert/strict';
import {
  toCustomerProduct,
  toCustomerPayment,
  toAdminPayment,
} from '../src/customer-views.js';

test('customer product response omits supplier prices and raw capabilities', () => {
  const dto = toCustomerProduct({
    productId: 'sku-123',
    type: 'TOPUP',
    name: '100 Diamonds',
    game: { id: 'game-a', name: 'Game A' },
    region: 'GLOBAL',
    faceValue: { amount: 100 },
    providerPrice: 1.25,
    sellPriceUsd: 1.5,
    sellPrice: 1.5,
    currency: 'USD',
    available: true,
    capabilities: { requiresPlayerId: true, requiresZoneId: false, supplierInternalFlag: 'secret' },
  });

  assert.equal(dto.sellPrice, 1.5);
  assert.deepEqual(dto.capabilities, { requiresPlayerId: true, requiresZoneId: false });
  assert.equal(Object.hasOwn(dto, 'providerPrice'), false);
  assert.equal(Object.hasOwn(dto, 'sellPriceUsd'), false);
});

test('customer payment response exposes friendly statuses but no provider details', () => {
  const dto = toCustomerPayment({
    id: 'payment-1',
    product_id: 'sku-123',
    product_name: '100 Diamonds',
    product_type: 'TOPUP',
    game_name: 'Game A',
    player_id: '123456',
    zone_id: null,
    payment_method: 'CUBACEL_BALANCE',
    transfer_reference: 'ABC12345',
    payer_phone: '5550000000',
    sale_price: '1.50',
    currency: 'USD',
    payment_status: 'PENDING_REVIEW',
    provider_status: 'NOT_CREATED',
    provider_order_id: 'supplier-order-secret',
    provider_price: '1.25',
    review_note: 'internal admin note',
    failure_message: 'raw upstream failure',
    gift_card_codes: [],
    created_at: '2026-01-01T00:00:00.000Z',
    updated_at: '2026-01-01T00:00:00.000Z',
    completed_at: null,
  });

  assert.equal(dto.paymentStatus, 'PENDING');
  assert.equal(dto.deliveryStatus, 'PENDING');
  for (const field of ['providerStatus', 'providerOrderId', 'providerPrice', 'reviewNote', 'failureMessage', 'payerPhone', 'paymentMethod']) {
    assert.equal(Object.hasOwn(dto, field), false, `Unexpected customer field: ${field}`);
  }
});

test('customer delivery status is normalized for completed and failed orders', () => {
  const completed = toCustomerPayment({ payment_status: 'APPROVED', provider_status: 'COMPLETED', sale_price: 2 });
  const failed = toCustomerPayment({ payment_status: 'APPROVED', provider_status: 'PROVIDER_ERROR', sale_price: 2 });
  const rejected = toCustomerPayment({ payment_status: 'REJECTED', provider_status: 'NOT_CREATED', sale_price: 2 });

  assert.equal(completed.deliveryStatus, 'COMPLETED');
  assert.equal(failed.deliveryStatus, 'NEEDS_SUPPORT');
  assert.equal(rejected.deliveryStatus, 'REJECTED');
});

test('admin payment view can retain details for protected admin routes', () => {
  const dto = toAdminPayment({
    id: 'payment-2',
    sale_price: '2.00',
    payment_status: 'APPROVED',
    provider_status: 'PROCESSING',
    provider_order_id: 'supplier-order-456',
    provider_price: '1.60',
    review_note: 'verified manually',
    failure_message: null,
    client_reference: 'nl-internal-123',
    customer_email: 'customer@example.com',
  });

  assert.equal(dto.providerOrderId, 'supplier-order-456');
  assert.equal(dto.providerPrice, 1.6);
  assert.equal(dto.clientReference, 'nl-internal-123');
});
