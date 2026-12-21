# Configuración de Firebase para NextLevel

Esta guía prepara la integración. Firebase **todavía no está conectado** a la app: el registro actual sigue usando la API de NextLevel y PostgreSQL. No se debe activar una compilación para clientes finales hasta completar la configuración y probarla.

## 1. Crear el proyecto y registrar Android

1. Crea un proyecto en Firebase Console.
2. Añade una aplicación Android con este identificador exacto: `com.nextlevel.app`.
3. Descarga el archivo `google-services.json`.
4. Colócalo en `NextLevel/android/app/google-services.json`.

No renombres el archivo. El identificador debe coincidir exactamente con el `applicationId` de Gradle.

## 2. Activar inicio de sesión

En Firebase Console abre Authentication → Sign-in method y habilita Email/Password. En la integración de la app añadiremos:
- Crear cuenta e iniciar sesión.
- Restablecer contraseña por correo.
- Cerrar sesión y restaurar sesión.
- Manejo de errores de registro y correo ya utilizado.

## 3. Mantener seguros los pedidos y pagos

Firebase Authentication será la identidad del cliente. El backend deberá verificar los Firebase ID tokens con Firebase Admin SDK antes de consultar o modificar información privada.

- Las credenciales de Firebase Admin y cualquier clave de servicio se guardan solamente como secretos del servidor.
- Nunca se incluye un archivo de cuenta de servicio ni una clave privada dentro del APK.
- Firestore puede almacenar el perfil básico, preferencias y tokens de notificación del usuario.
- El precio final, las transferencias, la aprobación de pagos y el estado real de entrega siguen siendo responsabilidad del backend.
- El cliente no puede escribir o aprobar pedidos, asignarse roles administrativos ni alterar precios.

Antes de activar Firestore se publicarán reglas de seguridad que permitan a cada usuario acceder solo a su propio perfil. Las colecciones de pagos y órdenes no se podrán modificar directamente desde el dispositivo.

## 4. Notificaciones y estabilidad

Después de conectar Authentication:
- Firebase Cloud Messaging (FCM): avisos cuando cambie el estado del pedido.
- Crashlytics: diagnóstico de cierres y errores de la aplicación.
- App Check: protección adicional contra clientes no autorizados, primero en modo de monitorización y luego con enforcement después de probar la distribución.

## 5. Migración de las cuentas actuales

La versión actual guarda contraseñas con hash en el backend y usa sesiones JWT propias. No se reemplazará el sistema de golpe. Prepararemos una migración controlada para que las cuentas existentes puedan volver a autenticarse o restablecer su contraseña sin perder su historial de compras y referencias.

## 6. Compilación

Cuando el archivo `google-services.json` esté disponible:
1. Se añadirán el plugin Google Services y los SDK de Firebase con Firebase BoM.
2. Se conectarán Authentication, Firestore, FCM y Crashlytics en etapas separadas.
3. Se añadirán las credenciales de servidor como secretos del entorno del backend.
4. Se ejecutarán pruebas de registro, login, recuperación, permisos, notificaciones y pedidos antes de generar un APK para clientes.

No compartas claves de cuenta de servicio ni secretos del backend. El archivo `google-services.json` contiene identificadores de configuración de la app; no sustituye a las credenciales privadas de Firebase Admin.
