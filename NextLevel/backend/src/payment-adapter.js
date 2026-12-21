/**
 * First-release Cubacel payment adapter. Payment destination and WhatsApp support
 * are configured independently; a support number is never assumed to receive balance.
 * It records transfer references for a manual review workflow. It does not
 * pretend to verify mobile-balance transfers. Automatic confirmation requires
 * a documented ETECSA or authorized payment-partner API/webhook.
 */
export function getCustomerPaymentConfig() {
  const rawRate = Number(process.env.NXC_TO_CUP_RATE || 0);
  const rate = Number.isFinite(rawRate) && rawRate > 0 ? rawRate : null;
  return {
    method: 'CUBACEL_BALANCE',
    label: 'Saldo móvil Cubacel',
    receiverNumber: (process.env.CUBACEL_RECEIVER_NUMBER || '').replace(/[^0-9+]/g, ''),
    automaticVerification: false,
    supportWhatsApp: (process.env.WHATSAPP_NUMBER || '5351110279').replace(/\D/g, ''),
    currency: rate ? 'CUP' : 'USD',
    conversionRateConfigured: Boolean(rate),
    nxcToCupRate: rate,
  };
}
