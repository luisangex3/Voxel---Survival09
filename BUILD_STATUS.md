# Estado de NextLevel

<summary></summary>

## Android APK

- Resultado: **BUILD SUCCESSFUL** en GitHub Actions.
- Ejecución: [#50704803169](https://github.com/luisangex3/Voxel---Survival09/actions/runs/50704803169).
- Commit compilado: `15faf24c3485470accd724552fb15fd2ab481c82`.
- Artefacto: `NextLevel-debug-apk` (contiene `app-debug.apk`).
- Tamaño del APK: 19,795,439 bytes (aprox. 19 MB).
- SHA-256 del APK: `d1e961c6fdde78b561f6d264f6f19ecac5da879e85cc754d2c357f6d46a4cbc9`.
- La salida se verificó como paquete Android y superó la comprobación de integridad ZIP.

## Configuración incluida

- Kotlin + Jetpack Compose, Android SDK 36 y JDK 17.
- Catálogo dinámico de juegos, recargas y Gift Cards que la API habilite para la cuenta revendedora.
- Margen de venta del 10% sobre el precio del proveedor.
- Registro/inicio de sesión, perfil, historial y referencias.
- Número de recepción Cubacel y soporte WhatsApp: +53 51110279.
- Backend Node.js + PostgreSQL; API Key del proveedor solo en servidor.
- Dependencias Maven resueltas mediante espejo de Maven Central.

## Pendiente antes de producción

1. Configurar una URL HTTPS real en `API_BASE_URL`.
2. Configurar secretos reales del backend y la API Key de Next Level.
3. Definir la tasa real `NXC_TO_CUP_RATE`; no usar una conversión supuesta.
4. Verificar manualmente los pagos Cubacel hasta disponer de una integración autorizada de confirmación.
5. Crear una compilación Release firmada con una clave propia y probarla en dispositivos reales.

La APK disponible es **Debug para pruebas**, no una versión Release lista para publicar en tiendas.
