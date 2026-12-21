# Estado de NextLevel

- Producto: aplicación Android de recargas, catálogo completo dinámico de Next Level API.
- UI: Kotlin + Jetpack Compose, azul marino/azul eléctrico/cian, botones con degradado, iconos Material y microanimaciones.
- Número Cubacel receptor y WhatsApp de soporte (el mismo): **+53 51110279**.
- Catálogo: juegos, TOPUP y Gift Cards disponibles para la cuenta revendedora.
- Pricing: 10% de margen sobre el precio del proveedor.
- Historial separado de pagos y entregas/recargas.
- Referidos, perfil, registro e inicio de sesión.
- Backend: Node.js + PostgreSQL, API key del proveedor solo del lado servidor.
- Pago Cubacel: pendiente de revisión manual; no existe verificación automática configurada.

## Pendiente para producción

1. Descomprimir el archivo `NextLevel_Proyecto.zip` adjunto en la raíz del repositorio para incorporar `android/`, `backend/` y el workflow.
2. Configurar API key aprobada, saldo Nxc, webhook secret y backend HTTPS.
3. Definir la tasa real `NXC_TO_CUP_RATE`; sin ella no se debe cobrar ni mostrar un importe inventado de saldo.
4. Configurar `ADMIN_API_KEY` y revisar manualmente las transferencias hasta disponer de una integración autorizada de ETECSA.
5. Compilar en Android Studio o GitHub Actions y probar la APK en un dispositivo físico.

## Pruebas realizadas en este entorno

- `node --check` pasa para los archivos JavaScript del backend.
- La prueba unitaria de precios no pudo ejecutarse porque las dependencias npm no están instaladas y este entorno no tiene acceso a npm.
- `./gradlew :app:assembleDebug` no pudo iniciar: `services.gradle.org` no resuelve desde este entorno y no hay Android SDK/Build Tools instalados.
- **No se ha generado un APK instalable en esta sesión.**
- No se han configurado credenciales reales ni pagos en producción.
