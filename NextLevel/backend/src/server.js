import 'dotenv/config';
import express from 'express';
import helmet from 'helmet';
import cors from 'cors';
import bcrypt from 'bcryptjs';
import { rateLimit } from 'express-rate-limit';
import { z } from 'zod';
import crypto from 'node:crypto';
import Decimal from 'decimal.js';
import { pool, query } from './db.js';
import { AppError } from './errors.js';
import { signToken, requireAuth } from './auth.js';
import { getProducts, validatePlayer, createProviderOrder, getProviderOrder } from './nextlevel.js';
import { customerPrice } from './pricing.js';
import { getCustomerPaymentConfig } from './payment-adapter.js';

const app = express();
app.disable('x-powered-by');
app.use(helmet());
app.use(cors({ origin: false }));
app.use('/api', express.json({ limit: '32kb' }));
app.use(rateLimit({ windowMs: 60_000, limit: 120, standardHeaders: 'draft-8', legacyHeaders: false }));

let productCache = { expiresAt: 0, products: [] };
const markup = Number(process.env.SELL_MARKUP_PERCENT ?? 10);

function makeReferralCode() {
  return crypto.randomBytes(5).toString('hex').toUpperCase();
}

function saleAmount(providerPrice) {
  const usd = customerPrice(providerPrice, markup);
  const rate = Number(process.env.NXC_TO_CUP_RATE || 0);
  if (Number.isFinite(rate) && rate > 0) {
    return { amount: new Decimal(String(usd)).mul(String(rate)).toDecimalPlaces(2, Decimal.ROUND_HALF_UP).toNumber(), currency: 'CUP' };
  }
  return { amount: usd, currency: 'USD' };
}

function normalizeProduct(p) {
  const type = String(p.type || 'TOPUP').toUpperCase();
  const game = p.game || {};
  const providerPrice = Number(p.price?.amount ?? 0);
  const sale = saleAmount(providerPrice);
  return {
    productId: p.productId,
    type,
    name: p.name,
    game: { id: game.id || 'other', name: game.name || 'Otros servicios' },
    region: p.region || '',
    faceValue: p.faceValue ?? null,
    providerPrice,
    sellPrice: sale.amount,
    sellPriceUsd: customerPrice(providerPrice, markup),
    currency: sale.currency,
    available: Boolean(p.available),
    capabilities: p.capabilities || {},
  };
}

async function getCachedProducts() {
  if (productCache.expiresAt < Date.now()) {
    const source = await getProducts();
    productCache = {
      expiresAt: Date.now() + 3 * 60 * 1000,
      products: source.map(normalizeProduct),
    };
  }
  return productCache.products;
}

function productNeedsPlayer(product) {
  return product.capabilities?.requiresPlayerId ?? product.type !== 'GIFT_CARD';
}

function productNeedsZone(product) {
  return Boolean(product.capabilities?.requiresZoneId);
}

function safeUser(user) {
  return { id: user.id, email: user.email, referralCode: user.referral_code, createdAt: user.created_at };
}

function customerPaymentStatus(row) {
  const status = String(row.payment_status || '').toUpperCase();
  if (status === 'PENDING_REVIEW') return 'PENDING';
  if (status === 'APPROVED') return 'APPROVED';
  if (status === 'REJECTED') return 'REJECTED';
  return 'PENDING';
}

function customerDeliveryStatus(row) {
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

// Public customer DTO: never return supplier IDs, provider prices or internal review notes.
function safePayment(row, includeCodes = false) {
  return {
    id: row.id,
    productId: row.product_id,
    productName: row.product_name,
    productType: row.product_type,
    gameName: row.game_name,
    playerId: row.player_id,
    zoneId: row.zone_id,
    paymentMethod: row.payment_method,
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

// Internal fields are exposed only by endpoints protected with requireAdmin.
function safeAdminPayment(row) {
  return {
    ...safePayment(row),
    customerEmail: row.customer_email,
    providerPrice: Number(row.provider_price),
    providerStatus: row.provider_status,
    providerOrderId: row.provider_order_id,
    failureMessage: row.failure_message,
    reviewNote: row.review_note,
    clientReference: row.client_reference,
  };
}

function requireAdmin(req, _res, next) {
  const configured = process.env.ADMIN_API_KEY;
  const supplied = req.get('x-admin-key') || '';
  if (!configured || configured.length < 32 || supplied.length !== configured.length) {
    return next(new AppError(403, 'ADMIN_ACCESS_DENIED', 'Acceso administrativo no configurado o no autorizado.'));
  }
  const a = Buffer.from(configured);
  const b = Buffer.from(supplied);
  if (!crypto.timingSafeEqual(a, b)) return next(new AppError(403, 'ADMIN_ACCESS_DENIED', 'Acceso administrativo no autorizado.'));
  next();
}

app.get('/api/health', (_req, res) => res.json({ ok: true, service: 'nextlevel-api', time: new Date().toISOString() }));
app.get('/api/config', (_req, res) => {
  const config = getCustomerPaymentConfig();
  const payment = {
    method: config.method,
    label: config.label,
    receiverNumber: config.receiverNumber,
    automaticVerification: config.automaticVerification,
    supportWhatsApp: config.supportWhatsApp,
  };
  res.json({ brand: 'NextLevel', payment, currency: config.currency });
});

app.post('/api/auth/register', async (req, res, next) => {
  try {
    const input = z.object({
      email: z.string().email().max(254),
      password: z.string().min(8).max(100),
      referralCode: z.string().trim().max(20).optional(),
    }).parse(req.body);
    const email = input.email.trim().toLowerCase();
    const passwordHash = await bcrypt.hash(input.password, 12);
    const client = await pool.connect();
    try {
      await client.query('BEGIN');
      let referrerId = null;
      if (input.referralCode) {
        const ref = await client.query('SELECT id FROM users WHERE referral_code = $1', [input.referralCode.toUpperCase()]);
        referrerId = ref.rows[0]?.id || null;
        if (!referrerId) throw new AppError(400, 'REFERRAL_CODE_INVALID', 'El código de referencia no existe.');
      }
      let user;
      for (let attempt = 0; attempt < 4; attempt++) {
        const result = await client.query(
          `INSERT INTO users (email, password_hash, referral_code, referred_by)
           VALUES ($1, $2, $3, $4)
           ON CONFLICT (referral_code) DO NOTHING
           RETURNING id, email, referral_code, created_at`,
          [email, passwordHash, makeReferralCode(), referrerId]
        );
        if (result.rows[0]) { user = result.rows[0]; break; }
      }
      if (!user) throw new AppError(503, 'REFERRAL_CODE_GENERATION_FAILED', 'No se pudo crear el código de invitación. Inténtalo de nuevo.');
      await client.query('COMMIT');
      res.status(201).json({ token: signToken(user), user: safeUser(user) });
    } catch (err) {
      await client.query('ROLLBACK');
      if (err.code === '23505' && err.constraint === 'users_email_key') {
        throw new AppError(409, 'EMAIL_ALREADY_REGISTERED', 'Ese correo ya tiene una cuenta.');
      }
      throw err;
    } finally { client.release(); }
  } catch (error) { next(error); }
});

app.post('/api/auth/login', async (req, res, next) => {
  try {
    const input = z.object({ email: z.string().email(), password: z.string().min(1).max(100) }).parse(req.body);
    const result = await query('SELECT id, email, password_hash, referral_code, created_at FROM users WHERE email = $1', [input.email.trim().toLowerCase()]);
    const user = result.rows[0];
    if (!user || !(await bcrypt.compare(input.password, user.password_hash))) {
      throw new AppError(401, 'INVALID_CREDENTIALS', 'Correo o contraseña incorrectos.');
    }
    res.json({ token: signToken(user), user: safeUser(user) });
  } catch (error) { next(error); }
});

app.get('/api/auth/me', requireAuth, async (req, res, next) => {
  try {
    const result = await query('SELECT id, email, referral_code, created_at FROM users WHERE id = $1', [req.user.id]);
    if (!result.rows[0]) throw new AppError(404, 'USER_NOT_FOUND', 'No se encontró la cuenta.');
    res.json({ user: safeUser(result.rows[0]) });
  } catch (error) { next(error); }
});

// Complete live catalogue: every active game, top-up and gift card available to this reseller.
app.get('/api/products', async (req, res, next) => {
  try {
    let products = await getCachedProducts();
    const game = String(req.query.game || '').trim().toLowerCase();
    const type = String(req.query.type || '').trim().toUpperCase();
    const search = String(req.query.search || '').trim().toLowerCase();
    if (game) products = products.filter(p => p.game.id.toLowerCase() === game || p.game.name.toLowerCase() === game);
    if (type) products = products.filter(p => p.type === type);
    if (search) products = products.filter(p => `${p.name} ${p.game.name} ${p.region}`.toLowerCase().includes(search));
    const customerProducts = products.map(product => ({
      productId: product.productId,
      type: product.type,
      name: product.name,
      game: product.game,
      region: product.region,
      faceValue: product.faceValue,
      sellPrice: product.sellPrice,
      currency: product.currency,
      available: product.available,
      capabilities: {
        requiresPlayerId: productNeedsPlayer(product),
        requiresZoneId: productNeedsZone(product),
      },
    }));
    res.set('Cache-Control', 'public, max-age=60');
    res.json({ products: customerProducts, fetchedAt: new Date().toISOString() });
  } catch (error) { next(error); }
});

app.post('/api/player/validate', requireAuth, async (req, res, next) => {
  try {
    const input = z.object({
      productId: z.string().min(3).max(120),
      playerId: z.string().trim().min(3).max(40),
      zoneId: z.string().trim().max(40).optional(),
    }).parse(req.body);
    const products = await getCachedProducts();
    const product = products.find(p => p.productId === input.productId && p.available);
    if (!product) throw new AppError(404, 'PRODUCT_NOT_FOUND', 'Actualiza el catálogo y selecciona un producto disponible.');
    if (!productNeedsPlayer(product)) throw new AppError(400, 'PLAYER_ID_NOT_REQUIRED', 'Este producto no necesita ID de jugador.');
    if (productNeedsZone(product) && !input.zoneId) throw new AppError(422, 'ZONE_ID_REQUIRED', 'Este producto necesita zona o servidor.');
    const result = await validatePlayer(input);
    const rawStatus = String(result.verification?.status || '').toUpperCase();
    const status = ['VALID', 'INVALID'].includes(rawStatus) ? rawStatus : 'UNAVAILABLE';
    const message = status === 'VALID'
      ? 'El ID del jugador fue verificado.'
      : status === 'INVALID'
        ? 'No encontramos ese jugador. Revisa el ID y la zona.'
        : 'No pudimos verificarlo ahora. Comprueba los datos o inténtalo más tarde.';
    const nickname = typeof result.player?.nickname === 'string'
      ? result.player.nickname.slice(0, 80)
      : null;
    res.json({
      valid: status === 'VALID',
      verification: { status, message },
      player: nickname ? { nickname } : null,
    });
  } catch (error) { next(error); }
});

// The customer submits a Cubacel-balance transfer reference. This is a request, not
// an automatic payment confirmation; the admin must independently verify it.
app.post('/api/payments', requireAuth, async (req, res, next) => {
  try {
    const input = z.object({
      productId: z.string().min(3).max(120),
      playerId: z.string().trim().min(3).max(40).optional(),
      zoneId: z.string().trim().max(40).optional(),
      transferReference: z.string().trim().min(4).max(160),
      payerPhone: z.string().trim().max(32).optional(),
      acceptUnverified: z.boolean().optional().default(false),
    }).parse(req.body);
    const paymentConfig = getCustomerPaymentConfig();
    if (!paymentConfig.receiverNumber) throw new AppError(503, 'PAYMENT_DESTINATION_NOT_CONFIGURED', 'El número receptor de saldo todavía no está configurado. Contacta con soporte.');
    if (!paymentConfig.conversionRateConfigured) throw new AppError(503, 'PRICE_CONVERSION_NOT_CONFIGURED', 'Todavía falta configurar la conversión del precio Nxc a saldo Cubacel. Contacta con soporte.');

    const products = await getCachedProducts();
    const product = products.find(p => p.productId === input.productId && p.available);
    if (!product) throw new AppError(409, 'PRODUCT_UNAVAILABLE', 'Este producto ya no está disponible. Actualiza el catálogo.');

    const needsPlayer = productNeedsPlayer(product);
    if (needsPlayer && !input.playerId) throw new AppError(422, 'PLAYER_ID_REQUIRED', 'Introduce el ID del jugador.');
    if (!needsPlayer && input.playerId) throw new AppError(400, 'PLAYER_ID_NOT_ALLOWED', 'Este producto no utiliza ID de jugador.');
    if (productNeedsZone(product) && !input.zoneId) throw new AppError(422, 'ZONE_ID_REQUIRED', 'Este producto necesita zona o servidor.');

    if (needsPlayer) {
      const validation = await validatePlayer({ productId: input.productId, playerId: input.playerId, zoneId: input.zoneId });
      const status = validation.verification?.status || 'UNAVAILABLE';
      if (status === 'INVALID') throw new AppError(422, 'PLAYER_ID_INVALID', 'El ID del jugador no existe. Comprueba los datos.');
      if (status === 'UNAVAILABLE' && !input.acceptUnverified) {
        throw new AppError(409, 'PLAYER_VALIDATION_UNAVAILABLE', 'No se pudo comprobar el ID ahora. Confírmalo para continuar bajo tu responsabilidad.');
      }
    }

    const salePrice = saleAmount(product.providerPrice);
    const clientReference = `nl-${crypto.randomUUID()}`;
    const created = await query(
      `INSERT INTO payments
       (user_id, payment_method, transfer_reference, payer_phone, product_id, product_name, product_type,
        game_id, game_name, player_id, zone_id, provider_price, sale_price, currency,
        payment_status, provider_status, client_reference)
       VALUES ($1,'CUBACEL_BALANCE',$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,'PENDING_REVIEW','NOT_CREATED',$14)
       RETURNING *`,
      [req.user.id, input.transferReference, input.payerPhone || null, product.productId, product.name, product.type,
       product.game.id, product.game.name, input.playerId || null, input.zoneId || null, product.providerPrice,
       salePrice.amount, salePrice.currency, clientReference]
    );
    res.status(201).json({
      payment: safePayment(created.rows[0]),
      instructions: {
        method: paymentConfig.label,
        receiverNumber: paymentConfig.receiverNumber,
        supportWhatsApp: paymentConfig.supportWhatsApp,
        automaticVerification: false,
        message: 'Tu solicitud quedó pendiente. El saldo será verificado por soporte antes de enviar la recarga.',
      },
    });
  } catch (error) { next(error); }
});

app.get('/api/payments', requireAuth, async (req, res, next) => {
  try {
    const result = await query('SELECT * FROM payments WHERE user_id=$1 ORDER BY created_at DESC LIMIT 100', [req.user.id]);
    const rows = [];
    for (const current of result.rows) {
      let row = current;
      if (row.provider_order_id && row.provider_status === 'COMPLETED' && row.product_type === 'GIFT_CARD' && !row.gift_card_codes) {
        try {
          const provider = await getProviderOrder(row.provider_order_id);
          const codes = provider.order?.giftCard?.codes || [];
          if (codes.length) {
            await query('UPDATE payments SET gift_card_codes=$1, updated_at=NOW() WHERE id=$2', [JSON.stringify(codes), row.id]);
            row = { ...row, gift_card_codes: codes };
          }
        } catch (error) {
          console.warn('[NextLevel] No se pudieron recuperar los códigos de Gift Card:', error.message);
        }
      }
      rows.push(safePayment(row, true));
    }
    res.json({ payments: rows });
  } catch (error) { next(error); }
});

app.get('/api/payments/:id', requireAuth, async (req, res, next) => {
  try {
    let result = await query('SELECT * FROM payments WHERE id=$1 AND user_id=$2', [req.params.id, req.user.id]);
    let row = result.rows[0];
    if (!row) throw new AppError(404, 'PAYMENT_NOT_FOUND', 'No se encontró ese pago.');
    // Gift card codes are retrieved from the provider and shown only to the owner.
    if (row.provider_order_id && row.provider_status === 'COMPLETED' && row.product_type === 'GIFT_CARD' && !row.gift_card_codes) {
      const provider = await getProviderOrder(row.provider_order_id);
      const codes = provider.order?.giftCard?.codes || [];
      await query('UPDATE payments SET gift_card_codes=$1, updated_at=NOW() WHERE id=$2', [JSON.stringify(codes), row.id]);
      result = await query('SELECT * FROM payments WHERE id=$1 AND user_id=$2', [row.id, req.user.id]);
      row = result.rows[0];
    }
    res.json({ payment: safePayment(row, true) });
  } catch (error) { next(error); }
});

// Secure admin review. Approval calls the supplier only after a human has verified
// the Cubacel transfer. The same clientReference makes repeated approvals idempotent.
app.get('/api/admin/payments', requireAdmin, async (req, res, next) => {
  try {
    const status = String(req.query.status || 'PENDING_REVIEW').toUpperCase();
    const result = await query(
      `SELECT p.*, u.email AS customer_email FROM payments p JOIN users u ON u.id=p.user_id
       WHERE p.payment_status=$1 ORDER BY p.created_at ASC LIMIT 200`, [status]
    );
    res.json({ payments: result.rows.map(safeAdminPayment) });
  } catch (error) { next(error); }
});

app.post('/api/admin/payments/:id/approve', requireAdmin, async (req, res, next) => {
  try {
    const result = await query('SELECT * FROM payments WHERE id=$1', [req.params.id]);
    const payment = result.rows[0];
    if (!payment) throw new AppError(404, 'PAYMENT_NOT_FOUND', 'No se encontró ese pago.');
    if (payment.payment_status === 'REJECTED') throw new AppError(409, 'PAYMENT_ALREADY_REJECTED', 'El pago ya fue rechazado.');
    if (payment.provider_status === 'COMPLETED') return res.json({ payment: safeAdminPayment(payment) });

    await query(
      `UPDATE payments SET payment_status='APPROVED', review_note=$1, updated_at=NOW() WHERE id=$2`,
      [String(req.body?.note || 'Saldo verificado por administración').slice(0, 500), payment.id]
    );
    try {
      const provider = await createProviderOrder({
        productId: payment.product_id,
        playerId: payment.player_id,
        zoneId: payment.zone_id,
        clientReference: payment.client_reference,
      });
      const order = provider.order || {};
      const updated = await query(
        `UPDATE payments SET provider_order_id=$1, provider_status=$2, failure_message=NULL,
         gift_card_codes=$3, updated_at=NOW(), completed_at=CASE WHEN $2='COMPLETED' THEN NOW() ELSE completed_at END
         WHERE id=$4 RETURNING *`,
        [order.id || null, order.status || 'PROCESSING', order.giftCard?.codes ? JSON.stringify(order.giftCard.codes) : null, payment.id]
      );
      res.json({ payment: safeAdminPayment(updated.rows[0]) });
    } catch (providerError) {
      const updated = await query(
        `UPDATE payments SET provider_status='PROVIDER_ERROR', failure_message=$1, updated_at=NOW() WHERE id=$2 RETURNING *`,
        [providerError.message, payment.id]
      );
      res.status(502).json({ payment: safeAdminPayment(updated.rows[0]), error: { code: 'PROVIDER_ERROR', message: 'Pago aprobado; la recarga necesita reintento técnico. Repite la aprobación con la misma referencia.' } });
    }
  } catch (error) { next(error); }
});

app.post('/api/admin/payments/:id/reject', requireAdmin, async (req, res, next) => {
  try {
    const reason = String(req.body?.note || 'No se pudo confirmar el saldo.').slice(0, 500);
    const result = await query(
      `UPDATE payments SET payment_status='REJECTED', review_note=$1, updated_at=NOW()
       WHERE id=$2 AND payment_status='PENDING_REVIEW' RETURNING *`, [reason, req.params.id]
    );
    if (!result.rows[0]) throw new AppError(409, 'PAYMENT_NOT_REVIEWABLE', 'El pago no existe o ya fue revisado.');
    res.json({ payment: safeAdminPayment(result.rows[0]) });
  } catch (error) { next(error); }
});

app.get('/api/orders', requireAuth, async (req, res, next) => {
  try {
    const result = await query(
      `SELECT id, product_name AS "productName", player_id AS "playerId",
       CASE
         WHEN payment_status='REJECTED' THEN 'REJECTED'
         WHEN provider_status='COMPLETED' THEN 'COMPLETED'
         WHEN provider_status='REFUNDED' THEN 'REFUNDED'
         WHEN provider_status IN ('FAILED','PROVIDER_ERROR') THEN 'NEEDS_SUPPORT'
         WHEN provider_status='PROCESSING' THEN 'PROCESSING'
         ELSE 'PENDING'
       END AS status,
       sale_price AS "salePrice", currency,
       CASE WHEN payment_status='PENDING_REVIEW' THEN 'PENDING' ELSE payment_status END AS "paymentStatus",
       created_at AS "createdAt"
       FROM payments WHERE user_id=$1 ORDER BY created_at DESC LIMIT 100`, [req.user.id]
    );
    res.json({ orders: result.rows });
  } catch (error) { next(error); }
});

app.get('/api/referrals/me', requireAuth, async (req, res, next) => {
  try {
    const user = await query('SELECT referral_code FROM users WHERE id=$1', [req.user.id]);
    if (!user.rows[0]) throw new AppError(404, 'USER_NOT_FOUND', 'No se encontró la cuenta.');
    const totals = await query(
      `SELECT COUNT(*)::int AS total,
       COUNT(*) FILTER (WHERE EXISTS (SELECT 1 FROM payments p WHERE p.user_id = u.id AND p.provider_status = 'COMPLETED'))::int AS active
       FROM users u WHERE u.referred_by=$1`, [req.user.id]
    );
    const code = user.rows[0].referral_code;
    const appUrl = (process.env.PUBLIC_APP_URL || 'https://example.com').replace(/\/$/, '');
    res.json({ code, total: totals.rows[0].total, active: totals.rows[0].active, link: `${appUrl}/register?ref=${code}` });
  } catch (error) { next(error); }
});

// Verify the signed Next Level webhook using the raw request body.
app.post('/webhooks/nextlevel', express.raw({ type: 'application/json', limit: '128kb' }), async (req, res, next) => {
  try {
    const secret = process.env.NEXTLEVEL_WEBHOOK_SECRET;
    if (!secret) throw new AppError(503, 'WEBHOOK_SECRET_MISSING', 'Webhook secret no configurado.');
    const signatureHeader = req.get('NL-Signature') || '';
    const time = signatureHeader.match(/(?:^|,)\s*t=(\d+)/)?.[1];
    const signature = signatureHeader.match(/(?:^|,)\s*v1=([a-f0-9]+)/i)?.[1];
    if (!time || !signature) throw new AppError(401, 'WEBHOOK_SIGNATURE_INVALID', 'Firma de webhook inválida.');
    if (Math.abs(Date.now() / 1000 - Number(time)) > 300) throw new AppError(401, 'WEBHOOK_TIMESTAMP_EXPIRED', 'El webhook está fuera de la ventana de tiempo permitida.');
    const raw = req.body.toString('utf8');
    const expected = crypto.createHmac('sha256', secret).update(`${time}.${raw}`).digest('hex');
    const a = Buffer.from(expected, 'hex'); const b = Buffer.from(signature, 'hex');
    if (a.length !== b.length || !crypto.timingSafeEqual(a, b)) throw new AppError(401, 'WEBHOOK_SIGNATURE_INVALID', 'Firma de webhook inválida.');
    const event = JSON.parse(raw);
    const status = ({ 'order.processing': 'PROCESSING', 'order.completed': 'COMPLETED', 'order.refunded': 'REFUNDED' })[event.type];
    const client = await pool.connect();
    try {
      await client.query('BEGIN');
      const inserted = await client.query(
        `INSERT INTO webhook_events (event_id, event_type, payload) VALUES ($1,$2,$3)
         ON CONFLICT (event_id) DO NOTHING RETURNING event_id`, [event.id, event.type, event]
      );
      if (inserted.rowCount && status && event.order?.clientReference) {
        await client.query(
          `UPDATE payments SET provider_status=$1, provider_order_id=COALESCE(provider_order_id,$2),
           updated_at=NOW(), completed_at=CASE WHEN $1='COMPLETED' THEN NOW() ELSE completed_at END
           WHERE client_reference=$3`, [status, event.order.id || null, event.order.clientReference]
        );
      }
      await client.query('COMMIT');
    } catch (error) { await client.query('ROLLBACK'); throw error; }
    finally { client.release(); }
    res.status(200).json({ received: true });
  } catch (error) { next(error); }
});

app.use((err, _req, res, _next) => {
  if (err?.name === 'ZodError') return res.status(400).json({ error: { code: 'VALIDATION_ERROR', message: err.issues?.[0]?.message || 'Datos no válidos.' } });
  const status = err.status || 500;
  const code = err.code || 'INTERNAL_ERROR';
  if (status >= 500) console.error('[NextLevel API]', code, err.message);
  res.status(status).json({ error: { code, message: status >= 500 && code === 'INTERNAL_ERROR' ? 'Error interno del servidor.' : err.message } });
});

const port = Number(process.env.PORT || 3000);
const server = app.listen(port, () => console.log(`NextLevel API escuchando en :${port}`));

async function shutdown() {
  server.close();
  await pool.end();
  process.exit(0);
}
process.on('SIGINT', shutdown);
process.on('SIGTERM', shutdown);
