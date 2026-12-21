import { AppError } from './errors.js';

const API_BASE = (process.env.NEXTLEVEL_API_BASE || 'https://oficialnextlevel.com/api/v1').replace(/\/$/, '');

export async function nextLevelRequest(path, { method = 'GET', body } = {}) {
  const key = process.env.NEXTLEVEL_API_KEY;
  if (!key) throw new AppError(503, 'NEXTLEVEL_API_NOT_CONFIGURED', 'La API de Next Level aún no está configurada en el servidor.');

  const response = await fetch(`${API_BASE}${path}`, {
    method,
    headers: {
      Authorization: `Bearer ${key}`,
      Accept: 'application/json',
      ...(body ? { 'Content-Type': 'application/json' } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(15_000),
  });

  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const code = data?.error?.code || 'NEXTLEVEL_REQUEST_FAILED';
    const message = data?.error?.message || `El proveedor respondió HTTP ${response.status}.`;
    const status = response.status >= 500 ? 502 : response.status;
    throw new AppError(status, code, message);
  }
  return data;
}

/** Returns the live products currently available to this reseller. */
export async function getProducts({ game, type } = {}) {
  const params = new URLSearchParams();
  if (game) params.set('game', game);
  if (type) params.set('type', type);
  const suffix = params.size ? `?${params.toString()}` : '';
  const data = await nextLevelRequest(`/products${suffix}`);
  return Array.isArray(data.products) ? data.products : [];
}

export async function validatePlayer({ productId, playerId, zoneId }) {
  return nextLevelRequest('/player/validate', {
    method: 'POST',
    body: { productId, playerId, ...(zoneId ? { zoneId } : {}) },
  });
}

export async function createProviderOrder({ productId, playerId, zoneId, clientReference }) {
  return nextLevelRequest('/orders', {
    method: 'POST',
    body: {
      productId,
      ...(playerId ? { playerId } : {}),
      ...(zoneId ? { zoneId } : {}),
      clientReference,
    },
  });
}

export async function getProviderOrder(orderId) {
  return nextLevelRequest(`/orders/${encodeURIComponent(orderId)}`);
}
