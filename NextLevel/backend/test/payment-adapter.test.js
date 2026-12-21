import test from 'node:test';
import assert from 'node:assert/strict';
import { getCustomerPaymentConfig } from '../src/payment-adapter.js';

test('never treats the WhatsApp support number as a Cubacel payment receiver', () => {
  const oldReceiver = process.env.CUBACEL_RECEIVER_NUMBER;
  const oldWhatsApp = process.env.WHATSAPP_NUMBER;
  const oldRate = process.env.NXC_TO_CUP_RATE;
  try {
    delete process.env.CUBACEL_RECEIVER_NUMBER;
    process.env.WHATSAPP_NUMBER = '5351110279';
    delete process.env.NXC_TO_CUP_RATE;

    const config = getCustomerPaymentConfig();

    assert.equal(config.receiverNumber, '');
    assert.equal(config.supportWhatsApp, '5351110279');
    assert.equal(config.conversionRateConfigured, false);
  } finally {
    if (oldReceiver === undefined) delete process.env.CUBACEL_RECEIVER_NUMBER;
    else process.env.CUBACEL_RECEIVER_NUMBER = oldReceiver;
    if (oldWhatsApp === undefined) delete process.env.WHATSAPP_NUMBER;
    else process.env.WHATSAPP_NUMBER = oldWhatsApp;
    if (oldRate === undefined) delete process.env.NXC_TO_CUP_RATE;
    else process.env.NXC_TO_CUP_RATE = oldRate;
  }
});

test('uses only the explicitly configured Cubacel payment receiver', () => {
  const oldReceiver = process.env.CUBACEL_RECEIVER_NUMBER;
  const oldWhatsApp = process.env.WHATSAPP_NUMBER;
  try {
    process.env.CUBACEL_RECEIVER_NUMBER = '+53 555 123 456';
    process.env.WHATSAPP_NUMBER = '5351110279';

    const config = getCustomerPaymentConfig();

    assert.equal(config.receiverNumber, '+53555123456');
    assert.equal(config.supportWhatsApp, '5351110279');
  } finally {
    if (oldReceiver === undefined) delete process.env.CUBACEL_RECEIVER_NUMBER;
    else process.env.CUBACEL_RECEIVER_NUMBER = oldReceiver;
    if (oldWhatsApp === undefined) delete process.env.WHATSAPP_NUMBER;
    else process.env.WHATSAPP_NUMBER = oldWhatsApp;
  }
});
