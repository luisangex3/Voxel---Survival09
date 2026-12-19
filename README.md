# Voxel Survival09 — Aethermoor Android RPG

Este repositorio contiene el código fuente completo de **Aethermoor 0.0.1**, importado como base editable para Android.

- Motor: LibGDX
- Lógica y cliente Android: Kotlin
- Android mínimo: 11 (API 30)
- Compilación: JDK 17 + Gradle 8.10.2 + Android SDK 35
- Módulos: `android/app`, `android/game` y `android/core`

## Abrir en Android Studio

Abre la carpeta `android/` como proyecto Gradle.

## Compilar

```bash
cd android
./gradlew :core:test
./gradlew :app:assembleDebug
```

APK: `android/app/build/outputs/apk/debug/app-debug.apk`.

## APK desde GitHub

El workflow Android CI de este repositorio compila el APK y lo publica como artefacto descargable desde **Actions**.

## Procedencia y licencias

Código fuente importado desde [pro gliodario/aethermoor](https://github.com/progliodario/aethermoor), commit `4b85dc4abfde4587976d5697cb1d90e91dcb849c`.

El código se distribuye bajo GPL-3.0-or-later. La licencia CC BY-SA 4.0 del contenido figura en el repositorio original como propuesta pendiente de confirmación. Revisa `LICENSE-CONTENT.md` y `THIRD_PARTY_NOTICES.md` antes de redistribuir.
