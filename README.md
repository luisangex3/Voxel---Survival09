# NextLevel — tienda de recargas

Este repositorio reemplaza el proyecto anterior Voxel Survival. El nuevo producto es **NextLevel**, una app Android para comprar recargas y servicios digitales disponibles en el catálogo del proveedor Next Level API.

## Funciones del proyecto
- Catálogo dinámico: juegos, TOPUP y Gift Cards expuestos por la API.
- Precios calculados en servidor: coste del proveedor + 10%.
- Validación de Player ID cuando el producto la requiere.
- Cuenta, perfil, historial de pagos, historial de entregas y referidos.
- Soporte WhatsApp: +53 51110279.
- Pago previsto: saldo móvil Cubacel.
- Backend Node.js + PostgreSQL; las claves del proveedor no se guardan en la APK.

## Pagos Cubacel
Los pagos se registran como pendientes de revisión manual. La API de revendedor Next Level descuenta Nxc del saldo del vendedor al crear una orden; no verifica por sí misma el saldo Cubacel que envía cada cliente. No activar ventas reales sin un mecanismo autorizado de verificación.

## Configuración pendiente
- `NEXTLEVEL_API_KEY` aprobada.
- `NEXTLEVEL_WEBHOOK_SECRET`.
- `CUBACEL_RECEIVER_NUMBER` (número receptor, separado del WhatsApp de soporte).
- `NXC_TO_CUP_RATE` (conversión real definida para mostrar precios CUP).
- `ADMIN_API_KEY`, base de datos y backend HTTPS.

El proyecto Android + backend completo se adjunta como `NextLevel_Proyecto.zip` en esta conversación. Descomprímelo en la raíz del repositorio para restaurar la estructura de fuentes `NextLevel/android` y `NextLevel/backend`.

## Compilación
Tras colocar la carpeta `NextLevel` en la raíz, compila desde `NextLevel/android` con `./gradlew :app:assembleDebug` usando Java 17 y Android SDK 36.
