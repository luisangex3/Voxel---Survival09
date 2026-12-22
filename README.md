# Duper para Android

Este repositorio contiene la configuración de compilación de Duper y fija el código Android base como submódulo en una revisión concreta. Los cambios propios de Duper se aplican automáticamente durante la compilación.

## Clonar el proyecto

```bash
git clone --recurse-submodules https://github.com/luisangex3/Voxel---Survival09.git
```

Si ya clonaste el repositorio sin submódulos:

```bash
git submodule update --init --recursive
```

## Compilar la APK

En GitHub abre **Actions → Build Duper Android APK** y revisa la ejecución más reciente. El workflow compila `:app:assembleDebug` y publica el archivo `Duper-debug-APK` como artefacto descargable cuando la compilación termina correctamente.

La autenticación con Google necesita que el proveedor Google esté activado y configurado en Supabase con las credenciales OAuth del proyecto. No guardes el secreto de Google en este repositorio ni dentro de la APK.
