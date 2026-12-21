import Decimal from 'decimal.js';

export function customerPrice(providerPrice, markupPercent = 10) {
  if (!Number.isFinite(Number(providerPrice)) || Number(providerPrice) < 0) {
    throw new TypeError('El precio del proveedor debe ser un número no negativo.');
  }
  if (!Number.isFinite(Number(markupPercent)) || Number(markupPercent) < 0) {
    throw new TypeError('El porcentaje de recargo debe ser un número no negativo.');
  }
  return new Decimal(String(providerPrice))
    .mul(new Decimal(100).plus(String(markupPercent)).div(100))
    .toDecimalPlaces(2, Decimal.ROUND_HALF_UP)
    .toNumber();
}
