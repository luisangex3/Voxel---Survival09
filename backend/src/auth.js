import jwt from 'jsonwebtoken';
import { AppError } from './errors.js';

export function signToken(user) {
  const secret = process.env.JWT_SECRET;
  if (!secret || secret.length < 32) throw new AppError(500, 'JWT_SECRET_INVALID', 'Configura un JWT_SECRET de al menos 32 caracteres.');
  return jwt.sign({ sub: user.id, email: user.email }, secret, { expiresIn: '7d', issuer: 'nextlevel-api', audience: 'nextlevel-app' });
}

export function requireAuth(req, res, next) {
  try {
    const header = req.get('authorization') || '';
    const token = header.startsWith('Bearer ') ? header.slice(7) : '';
    if (!token) throw new AppError(401, 'AUTH_REQUIRED', 'Inicia sesión para continuar.');
    const secret = process.env.JWT_SECRET;
    const payload = jwt.verify(token, secret, { issuer: 'nextlevel-api', audience: 'nextlevel-app' });
    req.user = { id: payload.sub, email: payload.email };
    next();
  } catch (error) {
    next(error instanceof AppError ? error : new AppError(401, 'INVALID_TOKEN', 'La sesión no es válida o ha expirado.'));
  }
}
