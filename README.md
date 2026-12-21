# NextLevel — tienda de recargas

Este repositorio reemplaza el contenido anterior de Voxel Survival por la documentación del proyecto NextLevel. La aplicación Android y el backend fuente se entregan en el archivo `NextLevel_Proyecto.zip` adjunto a la conversación; descomprímelo en la raíz para restaurar `android/`, `backend/` y `.github/workflows/`.

## Funciones del proyecto

- Catálogo dinámico de todos los juegos, TOPUP y Gift Cards disponibles para la cuenta revendedora.
- Precio de venta calculado en servidor: coste Next Level × 1,10.
- Validación de Player ID y zona cuando el producto lo requiere.
- Cuenta, perfil, historial separado de pagos y recargas, y referencias.
- Pago previsto: saldo móvil Cubacel.
- El mismo número para recibir saldo y soporte WhatsApp: **+53 51110279**.
- Backend Node.js + PostgreSQL. La API key privada permanece solo en servidor.

## Pagos Cubacel

La app registra transferencias en estado `PENDING_REVIEW`. El administrador debe comprobar el saldo recibido y aprobar la operación antes de crear la orden con el proveedor. La API de revendedor Next Level descuenta Nxc de la cuenta del vendedor al crear la orden; por sí sola no verifica la transferencia de saldo móvil que realiza el cliente.

El número receptor está configurado como `CUBACEL_RECEIVER_NUMBER=5351110279` y el WhatsApp como `WHATSAPP_NUMBER=5351110279`.

Para mostrar la cantidad exacta en CUP/saldo móvil hace falta definir `NXC_TO_CUP_RATE` con la tasa real aplicada por la tienda. No se debe inventar esa conversión. Mientras esté vacía, el backend bloquea la creación de solicitudes pagables.

## Compilación

Requisitos: JDK 17, Android SDK 36 y Gradle Wrapper incluido. Tras descomprimir el ZIP en la raíz del repo:

```bash
cd android
./gradlew --no-daemon :app:assembleDebug
```

El workflow `.github/workflows/android-build.yml` compila y publica el APK Debug como artefacto cuando las fuentes Android estén presentes en la rama `main`.

## Configuración de producción

Configura en el backend:
- `NEXTLEVEL_API_KEY` aprobada y saldo Nxc suficiente.
- `NEXTLEVEL_WEBHOOK_SECRET`.
- `DATABASE_URL`, `JWT_SECRET` y `ADMIN_API_KEY`.
- `NXC_TO_CUP_RATE` real.
- URL HTTPS pública del backend y la URL correspondiente en `API_BASE_URL` del cliente.

Nunca incluyas `nl_live_...` dentro de la APK ni en el repositorio.
