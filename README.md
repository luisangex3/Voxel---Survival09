# RÁFAGA

**Comparte rápido. Reanuda sin empezar de cero. Instala paquetes Android con seguridad.**

RÁFAGA is an Android-first local file sharing app built with Kotlin and Jetpack Compose. Its first transfer adapter uses Nearby Connections, with a roadmap for a native Wi-Fi Direct fallback for devices without compatible Google Play Services.

## Current implementation

- Dark Home / History / Profile interface.
- Nearby peer discovery and authenticated connection approval.
- Point-to-point and star group connection modes.
- File transfer queues per connected recipient.
- Receiver-acknowledged chunks with SHA-256 validation and durable SQLite offsets.
- Reconnect recovery based on the receiver's actual partial file size.
- Manual pause and resume controls for outgoing transfers in History.
- Adaptive chunk sizes based on device memory class and observed throughput.
- Transfer history with progress, state, speed and image/video thumbnails.
- Received images, video and audio are published to Android MediaStore on Android 10+.
- APK, APKS and XAPK inspection; split-set validation; PackageInstaller confirmation flow.
- Extracted OBB data is preserved in RÁFAGA storage, but moving it into Android/obb is not guaranteed by ordinary Android app permissions.

## What is not finished

- Native Wi-Fi Direct fallback for phones without Google Play Services.
- Physical-device performance benchmarks across different manufacturers.
- Group QR invitations and host moderation controls.
- Recursive folder transfer (the folder picker exists, but the folder transfer engine is not finished).
- Foreground transfer service and notifications for longer background sessions.
- Manual pause/resume is implemented for outgoing file transfers; automatic continuation still requires RÁFAGA to be allowed to run again.


## Build

Open the project in a recent Android Studio version that supports AGP 9.5. The project uses Gradle 9.6 and JDK 17.

    gradle :app:assembleDebug

The debug APK is generated at app/build/outputs/apk/debug/app-debug.apk. GitHub Actions also publishes a rafaga-debug-apk artifact for successful builds.

## Technical notes

- docs/ROADMAP.md
- docs/TRANSFER_ENGINE.md
- docs/ANDROID_PACKAGES.md

## Performance principle

RÁFAGA does not promise a fixed speed across every Android phone. Wi-Fi hardware, antennas, interference, thermal throttling and storage speed matter. The engine adapts its chunk sizes to device capacity and measured throughput; real-device tests are required before publishing speed claims.

## License

No project license has been selected yet. Until one is added, all rights are reserved by the repository owner. Third-party dependencies retain their own licenses.
