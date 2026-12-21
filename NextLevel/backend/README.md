# Backend NextLevel

API privada para la app Android. Requiere Node.js 20+, PostgreSQL y credenciales de revendedor.

## Seguridad

- La clave `NEXTLEVEL_API_KEY` solo se utiliza en el backend.
- Contraseñas con bcrypt y sesiones JWT de 7 días.
- Validación Zod y limitación de solicitudes.
- Precio recalculado en servidor (Nxc/USD × 1,10; conversión a CUP por tasa configurable).
- Catálogo completo con cache de 3 minutos.
- Validación de Player ID delegada al proveedor cuando el producto lo requiere.
- Los pedidos al proveedor no se crean hasta que un administrador aprueba una solicitud de pago.
- La revisión administrativa exige `x-admin-key` con secreto largo.
- Webhook del proveedor validado mediante HMAC-SHA256, ventana temporal y deduplicación de eventos.
- `clientReference` fija por solicitud: repetir la aprobación no crea una segunda compra.

## Pago por saldo

El cliente presenta el folio de transferencia Cubacel solo cuando se haya configurado un destinatario de pago confirmado. El registro queda `paymentStatus=PENDING_REVIEW` y `providerStatus=NOT_CREATED`. La tienda no afirma que el pago esté verificado. Un operador comprueba el saldo recibido y usa el endpoint administrativo de aprobación. Entonces se compra el producto usando el saldo Nxc de la cuenta revendedora.

No existe aquí una integración automática con ETECSA. Para incorporarla se necesita una API/webhook documentado y acceso autorizado del proveedor que pueda confirmar el movimiento, el importe, el destinatario, la referencia y que no se haya usado antes.

`CUBACEL_RECEIVER_NUMBER` y `NXC_TO_CUP_RATE` son obligatorios para registrar solicitudes de pago. No uses el WhatsApp como destino de pago a menos que confirmes explícitamente que también recibe saldo.

## API Next Level usada

- `GET /products` (catálogo completo; filtros `game` y `type`).
- `POST /player/validate` cuando el producto requiere Player ID.
- `POST /orders` tras la aprobación del pago.
- `GET /orders/{id}` para recuperar códigos de Gift Cards.
- Webhooks `order.processing`, `order.completed` y `order.refunded`.

Los productos `GIFT_CARD` no necesitan Player ID. La disponibilidad y los paquetes dependen del catálogo de la cuenta revendedora.

## Variables

Copia `.env.example` a `.env` y configura base de datos, JWT, credenciales Next Level, webhook, número receptor Cubacel, tasa Nxc/USD a CUP y `ADMIN_API_KEY`.

## Pruebas

```bash
npm install
npm test
```


### Número receptor y tarifa de saldo

`CUBACEL_RECEIVER_NUMBER` y `WHATSAPP_NUMBER` están configurados inicialmente con el mismo número `5351110279` (+53 51110279). `CUBACEL_RECEIVER_NUMBER` no tiene valor predeterminado y no utiliza el WhatsApp como destino. Déjalo vacío hasta confirmar el número que realmente recibe saldo Cubacel. Si está vacío, la app no mostrará un número receptor ni permitirá enviar solicitudes de pago.

Configura `NXC_TO_CUP_RATE` con la tasa real acordada antes de aceptar pagos. Si está vacía, el sistema devuelve `PRICE_CONVERSION_NOT_CONFIGURED` en lugar de inventar cuánto saldo debe transferir el cliente.
