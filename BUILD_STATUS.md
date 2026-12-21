# Build status — NextLevel

- Android: Kotlin + Jetpack Compose, catálogo dinámico de juegos/recargas/Gift Cards, búsqueda y filtros.
- Identidad visual: azul marino, azul eléctrico y cian; navegación Tienda / Historial / Referidos / Perfil.
- Número Cubacel receptor y WhatsApp de soporte (el mismo): +53 51110279.
- Backend: Node.js + PostgreSQL, API Key Next Level solo del lado servidor.
- Pricing: 10% sobre el precio del proveedor; se convierte a CUP únicamente cuando se define `NXC_TO_CUP_RATE`.
- Pago: solicitudes por saldo Cubacel, pendientes de revisión manual; la compra Next Level se realiza tras aprobación administrativa.
- Historial: historial del pago y estado separado de la recarga; códigos de Gift Cards disponibles al completarse.

## Pendiente para producción

1. Configurar `API_BASE_URL` con backend HTTPS.
2. Configurar clave API, saldo Nxc, webhook secret y acceso revendedor aprobado.
3. Definir una tasa real `NXC_TO_CUP_RATE` para convertir el precio Nxc/USD a saldo CUP.
4. Configurar `ADMIN_API_KEY` y operar la revisión de transferencias.
5. Sustituir revisión manual por integración ETECSA/partner autorizada si se obtiene un API de verificación.
6. Incorporar el proyecto fuente al repositorio y ejecutar Android Build en GitHub Actions; probar en dispositivo físico.

No se ha generado un APK firmado de producción ni se han configurado claves reales.


## Revisión 2026-12-20

- Número receptor Cubacel y WhatsApp configurados al mismo +53 51110279.
- UI refinada: hero animado, transiciones, tarjetas con escala al pulsar, botones principales degradados, iconos Material profesionales y número receptor copiable.
- Mensaje del comprobante actualizado: código/detalle del SMS de confirmación.
- Pruebas de sintaxis `node --check` completadas para los archivos JS del backend.
- Intento de compilación `./gradlew :app:assembleDebug`: bloqueado porque el entorno no resuelve `services.gradle.org` y no tiene Android SDK/Build Tools. No se generó APK en esta sesión.
- El precio en saldo Cubacel necesita la tasa `NXC_TO_CUP_RATE` real definida por el propietario; no se inventó una conversión.
