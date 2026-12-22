# Duper para Android

Aplicación Android nativa escrita en Kotlin. Incluye registro e inicio de sesión con Supabase, acceso con Google mediante PKCE y chat con los canales general, juegos y memes.

## Requisitos y compilación

- Android Gradle Plugin 8.7.3
- Gradle 8.9
- JDK 17
- Android SDK 35
- Android 8.0 (API 26) o superior

La compilación automática está configurada en GitHub Actions. Cada push a main ejecuta :app:assembleDebug y publica el archivo app-debug.apk como artefacto descargable en la ejecución del workflow. También se puede iniciar manualmente desde Actions, seleccionando Build Android APK y Run workflow.

## Configuración de Supabase

La aplicación usa el proyecto y la clave publishable definidos en app/src/main/java/com/duper/app/Config.kt. Una clave publishable está pensada para uso cliente; nunca sustituyas esa clave por service_role.

El backend debe tener habilitado Supabase Auth y exponer las tablas/relaciones que consulta el cliente:

- duper_messages, con al menos las columnas id, channel y content.
- La relación duper_users(username) usada para mostrar el nombre del autor.
- Políticas RLS que permitan a los usuarios autenticados leer y enviar mensajes según las reglas deseadas.

Para Google, habilita el proveedor en Supabase Auth y agrega duper://login a las URLs de redirección permitidas. La configuración OAuth de Google también debe apuntar al callback de Supabase que indique el panel de tu proyecto.

La estructura real de la base de datos y las políticas RLS son configuración del backend y no están incluidas en este repositorio; por eso deben comprobarse en Supabase antes de dar por validado el inicio de sesión y el chat en producción.

## Paquete Android

- Application ID: com.duper.app
- Versión: 1.0.0 (versionCode 1)
- Min SDK: 26
- Target SDK: 34

## Notas de la revisión

Se eliminó la integración opcional de Firebase Messaging porque el ZIP no incluía google-services.json ni una configuración funcional de notificaciones. El cliente mantiene Supabase Auth/REST y el flujo de retorno OAuth duper://login. Los mensajes de error HTTP se convierten en avisos genéricos para no mostrar respuestas internas del backend al usuario.


El workflow instala únicamente `platform-tools` y Android SDK 35; no depende del paquete obsoleto `tools`.
