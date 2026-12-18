# RÁFAGA

**Transferencias rápidas. Carpetas completas. Instalación de paquetes Android.**

RÁFAGA is an Android-first, local-network file sharing app. The goal is to make sending large files, complete folders, and Android app packages reliable and simple—even when devices disconnect and reconnect.

## Product priorities

1. **Speed first:** use direct local connections and stream data without loading entire files into memory.
2. **Reliable resume:** persist transfer sessions and confirmed chunks so interrupted transfers can continue later.
3. **Complete folder sharing:** preserve nested folder structures and file names.
4. **Android package assistant:** inspect APKs and split APK sets; package related OBB files when the sender can access them; guide the receiver through Android's supported installer flow.
5. **Group sharing:** create local sessions, invite several devices, manage participants, and remove unwanted members.
6. **Security:** explicit receive approval, authenticated sessions, encrypted connections, and integrity verification.

## Current status

**Stage 0 — Android foundation.** This repository currently contains the initial Android application shell and build pipeline. Device discovery, networking, resumable transfer, group sessions, and package installation are planned milestones—not implemented features yet.

## Technology

- Kotlin
- Jetpack Compose + Material 3
- Android Gradle Plugin 9.5
- Kotlin 2.5
- Compose BOM 2026.12.00
- Minimum Android version: API 26 (Android 8.0)
- GitHub Actions builds a debug APK.

## Open the project

Open this repository in a recent Android Studio version that supports AGP 9.5. The project uses Gradle 9.6 and JDK 17.

To build from a terminal with Gradle 9.6 installed:

```bash
gradle :app:assembleDebug
```

The APK is generated at `app/build/outputs/apk/debug/app-debug.apk`.

## Roadmap

- [docs/ROADMAP.md](docs/ROADMAP.md) — staged implementation plan.
- [docs/TRANSFER_ENGINE.md](docs/TRANSFER_ENGINE.md) — speed, chunking, resume, and group transfer design.
- [docs/ANDROID_PACKAGES.md](docs/ANDROID_PACKAGES.md) — APK splits, OBB limitations, and supported install flow.

## Project principles

- Do not promise a speed that has not been measured on real devices.
- Never mark a file complete before integrity verification succeeds.
- Never silently install applications or bypass Android security confirmations.
- Persist transfer state so app restarts and temporary disconnections do not reset progress.
- Keep the transfer engine separate from UI code so it can be tested independently.

## License

No project license has been selected yet. Until one is added, all rights are reserved by the repository owner. Third-party dependencies retain their own licenses.
