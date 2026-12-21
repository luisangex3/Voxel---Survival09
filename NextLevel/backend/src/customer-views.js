/**
 * API view models. Keep the customer-facing payload separate from supplier
 * and administrative records so internal pricing and provider identifiers
 * cannot accidentally leak through public endpoints.
 */

export function toCustomerProduct(product) {
  const type = String(product.type || 'TOPUP').toUpperCase();
  return {
    productId: product.productId,
    type,
    name: product.name,
    game: product.game,
    region: product.region || '',
    faceValue: product.faceValue ?? null,
    sellPrice: Number(product.sellPrice),
    currency: product.currency,
    available: Boolean(product.available),
    capabilities: {
      requiresPlayerId: product.capabilities?.requiresPlayerId ?? type !== 'GIFT_CARD',
      requiresZoneId: Boolean(product.capabilities?.requiresZoneId),
    },
  };
}

export function customerPaymentStatus(row) {
  const status = String(row.payment_status || '').toUpperCase();
  if (status === 'PENDING_REVIEW') return 'PENDING';
  if (status === 'APPROVED') return 'APPROVED';
  if (status === 'REJECTED') return 'REJECTED';
  return 'PENDING';
}

export function customerDeliveryStatus(row) {
  if (String(row.payment_status || '').toUpperCase() === 'REJECTED') return 'REJECTED';
  switch (String(row.provider_status || '').toUpperCase()) {
    case 'COMPLETED': return 'COMPLETED';
    case 'REFUNDED': return 'REFUNDED';
    case 'PROCESSING': return 'PROCESSING';
    case 'FAILED':
    case 'PROVIDER_ERROR': return 'NEEDS_SUPPORT';
    default: return 'PENDING';
  }
}

export function toCustomerPayment(row, includeCodes = false) {
  return {
    id: row.id,
    productId: row.product_id,
    productName: row.product_name,
    productType: row.product_type,
    gameName: row.game_name,
    playerId: row.player_id,
    zoneId: row.zone_id,
    transferReference: row.transfer_reference,
    salePrice: Number(row.sale_price),
    currency: row.currency,
    paymentStatus: customerPaymentStatus(row),
    deliveryStatus: customerDeliveryStatus(row),
    giftCardCodes: includeCodes ? (row.gift_card_codes || []) : undefined,
    createdAt: row.created_at,
    updatedAt: row.updated_at,
    completedAt: row.completed_at,
  };
}

/** Internal fields are returned only by admin endpoints protected by requireAdmin. */
export function toAdminPayment(row) {
  return {
    ...toCustomerPayment(row),
    customerEmail: row.customer_email,
    providerPrice: Number(row.provider_price),
    providerStatus: row.provider_status,
    providerOrderId: row.provider_order_id,
    failureMessage: row.failure_message,
    reviewNote: row.review_note,
    clientReference: row.client_reference,
  };
}
