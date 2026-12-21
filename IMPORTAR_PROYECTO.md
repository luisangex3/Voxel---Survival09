# Restaurar el proyecto fuente

1. Descarga `NextLevel_Proyecto.zip` desde el mensaje de ChatGPT donde se adjunta el paquete fuente.
2. Descomprímelo en la raíz de este repositorio, manteniendo la carpeta `NextLevel/`.
3. Sube `NextLevel/android`, `NextLevel/backend` y `NextLevel/.github` a GitHub.
4. Configura secretos y variables en el servidor; nunca incluyas la API key del proveedor en el APK.

El entorno de trabajo que generó el ZIP no dispone de Android SDK y no pudo descargar Gradle, por lo que el APK debe compilarse en Android Studio o en un runner de GitHub Actions una vez restauradas las fuentes.
