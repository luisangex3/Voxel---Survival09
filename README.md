# NextLevel — tienda Android de recargas y productos digitales

Aplicación Android nativa (Kotlin + Jetpack Compose) y backend Node.js para vender los productos que la cuenta revendedora tenga disponibles en la API oficial de Next Level.

## Qué incluye

- Diseño Android oscuro azul/cian con identidad NextLevel y navegación inferior.
- Catálogo dinámico completo desde `GET /products`: todos los juegos, recargas (`TOPUP`) y Gift Cards (`GIFT_CARD`) disponibles para la cuenta revendedora. No está limitado a Free Fire.
- Búsqueda de juegos y productos, filtros por tipo y filtros por juego.
- Validación de Player ID y zona cuando el producto lo exige. Las Gift Cards no piden Player ID.
- Registro, inicio de sesión, perfil, referidos y enlaces para compartir.
- Historial separado de pagos y entregas/recargas.
- Soporte por WhatsApp configurado a **+53 51110279**.
- Precio calculado en el servidor: precio proveedor Nxc × 1,10. Cuando se configure `NXC_TO_CUP_RATE`, la app muestra el precio convertido a CUP.
- Backend con PostgreSQL, autenticación JWT, webhooks firmados, referencias idempotentes y rutas de revisión administrativa.
- Gift Cards: los códigos se recuperan desde la API del proveedor y se muestran al propietario de la compra cuando la orden queda completada.

## Estado del pago por saldo

La app está preparada para mostrar **Saldo móvil Cubacel** como único método de pago. El flujo actual crea una solicitud `PENDING_REVIEW` y registra el folio de transferencia. Una persona administradora debe verificar el saldo independientemente y aprobar la solicitud; solamente entonces el backend envía la orden al proveedor usando el saldo Nxc de la cuenta revendedora.

Esto es deliberado: la API de revendedor de Next Level descuenta Nxc de la cuenta del vendedor al crear `POST /orders`; no confirma automáticamente una transferencia Cubacel que un cliente haga al teléfono de la tienda. No se debe marcar una transferencia como pagada por una captura o por el texto que escriba el cliente. Para automatizar esa parte hace falta una API/webhook documentado de ETECSA o de un socio de pagos autorizado.

**Faltan dos datos de operación para habilitar el cobro:**

1. El número Cubacel receptor y WhatsApp de soporte es el mismo: **+53 51110279** (`CUBACEL_RECEIVER_NUMBER` y `WHATSAPP_NUMBER`).
2. Tasa real de conversión de Nxc/USD a CUP (`NXC_TO_CUP_RATE`). No se inventa una tasa; debe ser la que realmente aplicarás a tus clientes.

La app ya usa +53 51110279 tanto para recibir saldo como para soporte. Hasta que `NXC_TO_CUP_RATE` esté configurada, el backend rechaza registrar solicitudes pagables para evitar que el cliente envíe una cantidad incorrecta.

## Arquitectura

```text
NextLevel Android APK
    | HTTPS + JWT
    v
Tu backend Node.js + PostgreSQL
    | API key privada en servidor
    v
Next Level API (catálogo, validación, compras y Gift Cards)
```

La clave `nl_live_...` nunca se incluye en la APK ni en el repositorio. La API de Next Level cobra las órdenes con el saldo Nxc de la cuenta revendedora; mantén saldo suficiente para los pedidos.

## Estructura

```text
NextLevel/
├── android/                 Proyecto Android Studio
├── backend/                 API privada Node.js
│   ├── sql/schema.sql       Esquema PostgreSQL
│   ├── src/server.js        API de la tienda y webhooks
│   ├── src/nextlevel.js     Cliente de Next Level API
│   └── src/payment-adapter.js Configuración del pago por saldo
└── .github/workflows/       Compilación Android en GitHub Actions
```

## Requisitos

- Android Studio reciente, Android SDK 36 y JDK 17.
- Node.js 20+ y PostgreSQL 15+.
- Acceso API aprobado en el Panel de Revendedor de Next Level y saldo Nxc.
- HTTPS para publicar el backend y recibir webhooks.

## Configurar el backend

```bash
cd backend
cp .env.example .env
npm install
```

Configura `.env`:

```dotenv
PORT=3000
NODE_ENV=production
DATABASE_URL=postgres://usuario:clave@localhost:5432/nextlevel
JWT_SECRET=SECRETO_ALEATORIO_LARGO_DE_32_CARACTERES_O_MAS
NEXTLEVEL_API_KEY=nl_live_TU_CLAVE_REAL
NEXTLEVEL_API_BASE=https://oficialnextlevel.com/api/v1
NEXTLEVEL_WEBHOOK_SECRET=SECRETO_WEBHOOK_DEL_PANEL
SELL_MARKUP_PERCENT=10
PUBLIC_APP_URL=https://tu-dominio.com
CUBACEL_RECEIVER_NUMBER=5351110279
WHATSAPP_NUMBER=5351110279
NXC_TO_CUP_RATE=TU_TASA_REAL
ADMIN_API_KEY=OTRO_SECRETO_ALEATORIO_LARGO_DE_32_CARACTERES_O_MAS
CUSTOMER_DISPLAY_CURRENCY=CUP
```

Crea la base de datos y aplica el esquema:

```bash
createdb nextlevel
psql "$DATABASE_URL" -f sql/schema.sql
npm start
```

Configura en el Panel de Revendedor la URL HTTPS del webhook:

`https://tu-dominio.com/webhooks/nextlevel`

## Revisión de pagos

La app registra el folio de saldo y deja la solicitud pendiente. El administrador revisa el movimiento desde el proveedor de telecomunicaciones y luego puede aprobarlo:

```bash
# Listar solicitudes pendientes
curl -H "x-admin-key: $ADMIN_API_KEY" \
  "https://tu-dominio.com/api/admin/payments?status=PENDING_REVIEW"

# Aprobar una transferencia ya verificada
curl -X POST -H "x-admin-key: $ADMIN_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"note":"Saldo verificado"}' \
  "https://tu-dominio.com/api/admin/payments/ID_DE_PAGO/approve"

# Rechazar una transferencia no confirmada
curl -X POST -H "x-admin-key: $ADMIN_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"note":"No aparece la transferencia"}' \
  "https://tu-dominio.com/api/admin/payments/ID_DE_PAGO/reject"
```

El endpoint de aprobación usa el mismo `clientReference` en los reintentos para no crear dos recargas si se pierde una respuesta. No apruebes un pago sin haber comprobado el saldo recibido.

## Configurar Android

Abre `android/` con Android Studio. En `android/app/build.gradle.kts`, reemplaza `API_BASE_URL` por la URL HTTPS pública de tu backend. El número de recepción de saldo y WhatsApp ya está configurado como `5351110279`.

Para compilar desde Android Studio: **Build → Build Bundle(s) / APK(s) → Build APK(s)**.

La compilación automática del repositorio publica el APK Debug como artefacto de GitHub Actions cuando se ejecuta el workflow Android Build.

## Endpoints principales

- `GET /api/products` — catálogo completo con filtros opcionales `game`, `type` y `search`.
- `GET /api/config` — método de pago, número receptor, WhatsApp y moneda.
- `POST /api/auth/register`, `POST /api/auth/login`, `GET /api/auth/me`.
- `POST /api/player/validate` — validación de ID para productos que la requieran.
- `POST /api/payments`, `GET /api/payments`, `GET /api/payments/:id` — solicitudes e historial del cliente.
- `GET /api/admin/payments`, `POST /api/admin/payments/:id/approve`, `POST /api/admin/payments/:id/reject` — revisión protegida por `ADMIN_API_KEY`.
- `GET /api/referrals/me` — código y estadísticas de invitaciones.
- `POST /webhooks/nextlevel` — eventos de entrega firmados.

## Referencias de diseño

Se tomaron como referencias de experiencia de compra el catálogo por tarjetas y el flujo directo de Codashop, la presentación de paquetes/promociones de Midasbuy y la navegación de tienda por categorías de LootBar. NextLevel conserva identidad, textos y componentes propios.


## Configuración de pagos por saldo Cubacel

El mismo número se usa para recibir el saldo y para soporte por WhatsApp: **+53 51110279**. El número queda configurado como valor inicial en Android y como fallback del adaptador de pagos del backend.

El backend registra transferencias con estado `PENDING_REVIEW`; no marca un pago como recibido solo porque el cliente envíe un folio o pulse un botón. La API de Next Level cobra el coste Nxc desde la cuenta del revendedor únicamente después de que una persona autorizada apruebe el pago.

Para mostrar el precio final que se debe enviar como saldo Cubacel, el administrador debe configurar `NXC_TO_CUP_RATE` usando la tasa real acordada para la tienda. Sin esa tasa el catálogo puede mostrar el precio base convertido a USD, pero el backend bloqueará las solicitudes de pago para evitar cobrar una cantidad inventada.

## Diseño Android

- Paleta azul noche, azul eléctrico y cian.
- Tarjetas con bordes suaves, iconografía Material Symbols/Material Icons y estados de disponibilidad.
- Cabecera de tienda con brillo animado sutil.
- Transiciones suaves entre producto, tienda y pestañas.
- Tarjetas de productos con microanimación de presión.
- Botones principales degradados con respuesta animada.
- Número receptor copiable y acceso a WhatsApp.
