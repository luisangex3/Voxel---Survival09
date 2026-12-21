# Firebase para NextLevel

## Estado actual

La versión actual de NextLevel todavía utiliza el registro y las sesiones del backend propio (correo/contraseña + token de la API). Firebase **no está activo todavía**. No se debe mostrar una pantalla que prometa registro Firebase hasta completar y probar la conexión de Android y servidor.

## Proyecto Android

- Nombre del paquete que se debe registrar en Firebase: `com.nextlevel.app`.
- Archivo de configuración que entrega Firebase: `google-services.json`.
- Ubicación dentro del proyecto: `NextLevel/android/app/google-services.json`.
- Método inicial recomendado: Firebase Authentication con correo y contraseña.
- El proyecto Android requiere Android API 24 o superior, por lo que cumple el mínimo de Firebase Authentication.

Pasos en Firebase Console:

1. Crear el proyecto Firebase.
2. Agregar una aplicación Android con el paquete exacto `com.nextlevel.app`.
3. Descargar `google-services.json` y colocarlo en `NextLevel/android/app/`.
4. En Authentication, activar el proveedor Email/Password.
5. No cambiar el identificador de aplicación Android después de registrarlo.

## Seguridad de la API

La autenticación Firebase del cliente no basta por sí sola. Antes de cambiar el APK a Firebase, el backend Node.js debe verificar cada Firebase ID token usando Firebase Admin SDK. El servidor debe obtener el UID del token verificado y vincularlo a la cuenta local; nunca debe confiar en un UID o correo que llegue sin verificar desde el APK.

El servicio de cuenta de Firebase Admin se configura únicamente como secreto del servidor o mediante Application Default Credentials. Nunca se agrega una clave de servicio, clave administrativa, contraseña de base de datos ni token del proveedor al APK, al repositorio público o a recursos Android.

La migración debe conservar el historial de compras: se agrega una columna única `firebase_uid` a las cuentas existentes y se vinculan las cuentas actuales de forma controlada antes de retirar el inicio de sesión antiguo. No se deben crear dos perfiles para un mismo correo sin una política de vinculación.

## Servicios adicionales recomendados

- **Firebase Cloud Messaging:** avisar cuando una solicitud pase a revisión, se apruebe, se procese o se complete.
- **Firebase App Check con Play Integrity:** reducir el abuso de la API desde clientes no autorizados. La API propia debe validar las atestaciones antes de activar la exigencia en producción.
- **Crashlytics:** detectar cierres inesperados y errores de los dispositivos de los clientes.
- **Remote Config:** cambiar banners, avisos de mantenimiento y textos de ayuda sin publicar un APK por cada cambio.
- **Analytics (opcional):** medir pasos del flujo de compra sin registrar contraseñas, tokens, referencias privadas ni datos sensibles.

Los pedidos, precios finales y estados de pago deben seguir calculándose y guardándose en el backend. Firestore puede utilizarse para preferencias no sensibles o perfiles básicos, pero no se debe permitir que el cliente escriba directamente el estado de pago o marque una recarga como completada.

## Orden de implementación

1. Crear el proyecto y aportar el `google-services.json` del paquete correcto.
2. Integrar Firebase Auth en Android y la verificación de tokens Firebase Admin en el backend.
3. Migrar las cuentas existentes sin perder historial ni códigos de referido.
4. Añadir App Check y FCM.
5. Probar el alta, inicio/cierre de sesión, recuperación de contraseña, renovación de sesión, acceso a pedidos y reglas de seguridad.
6. Generar y firmar una versión Release antes de distribuirla a clientes.

El archivo `google-services.json` contiene identificadores de proyecto no secretos, pero una cuenta de servicio de Firebase Admin sí contiene credenciales privadas. No compartas esa cuenta de servicio en el chat ni dentro del APK.
