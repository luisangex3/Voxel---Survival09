# RÁFAGA

**Comparte rápido. Sin Internet. Reanuda transferencias. Instala paquetes Android.**

RÁFAGA is an Android-first local file-sharing app built with Kotlin and Jetpack Compose. Its current prototype uses native Android Wi-Fi Direct to form a private peer-to-peer Wi-Fi group and a local TCP socket to move file data. Internet service is not used for discovery or file transfer.

## Current implementation

- Dark Home / History / Profile interface.
- Native Wi-Fi Direct peer discovery, group creation and joining.
- Local TCP file transport with authenticated six-digit pairing.
- TCP no-delay sockets, configurable send/receive buffers and adaptive chunk sizes.
- Receiver-acknowledged chunks with SHA-256 validation, fsynced partial files and SQLite history.
- Reconnect recovery based on the receiver's actual partial-file length.
- Manual pause and resume controls for outgoing transfers in History.
- Separate transfer sessions for connected group participants.
- Transfer history with progress, status, observed speed and image/video thumbnails.
- Received images, videos and audio published to Android MediaStore on Android 10+.
- APK, APKS and XAPK inspection; split-set validation; PackageInstaller confirmation flow.
- Extracted OBB data preserved in RÁFAGA storage. Moving it into another app's Android/obb directory is not guaranteed with ordinary Android permissions.
- In-app storage browser using the Android Storage Access Framework after the user grants access to a folder.
- Multi-file selection from the browser and streamed folder-to-ZIP creation.
- Android Sharesheet receiver for ACTION_SEND and ACTION_SEND_MULTIPLE so files from other apps can be sent through RÁFAGA.

## Important Android storage permission limits

RÁFAGA does not request unrestricted all-files access. The user grants access to one or more folders through Android's system folder picker. Android 11 and later restricts selecting the root of some storage volumes, Downloads, and protected app directories such as Android/data and Android/obb. The app can browse and send the folders Android lets the user authorize; it cannot promise unrestricted access to every folder.

For normal files, the browser uses DocumentFile / Storage Access Framework grants. These grants are persisted when the document provider supports it. If Android revokes a grant or the file is moved or deleted, the user may need to authorize the folder or select the file again.

## What is not finished

- Physical-device benchmarks across different manufacturers, Wi-Fi generations, distances and storage types.
- Automatic Wi-Fi Direct recovery across device reboot, app force-stop or OEM background restrictions.
- Foreground transfer service and notifications for long-running background sessions.
- Full recursive folder transfer as a manifest of individual files. The current browser can pack a folder into a ZIP and transfer that ZIP.
- Group QR invitations and host moderation controls (approve, remove, block and close group).
- Automated split APK variant selection by ABI, density and language using Bundletool.
- OBB placement assistance where Android explicitly allows the user to grant a destination.

## Build

Open the project in a recent Android Studio version that supports AGP 9.5. The project uses Gradle 9.6 and JDK 17.

    gradle :app:assembleDebug

The debug APK is generated at app/build/outputs/apk/debug/app-debug.apk. GitHub Actions publishes a rafaga-debug-apk artifact for successful builds.

## Technical notes

- docs/ROADMAP.md
- docs/TRANSFER_ENGINE.md
- docs/ANDROID_PACKAGES.md

## Performance principle

RÁFAGA does not promise a fixed speed across every Android phone. Wi-Fi Direct hardware, antennas, firmware, channel congestion, distance, thermal throttling and storage speed matter. The engine streams data over local TCP, tunes chunk sizes from observed throughput and uses bounded memory. Physical-device testing is required before publishing speed claims.

## Offline networking note

The INTERNET permission is present because Android requires it for TCP sockets. The file transfer socket is bound to the local Wi-Fi Direct group; RÁFAGA does not need mobile data, a router or an Internet service to move files between connected phones.

## License

No project license has been selected yet. Until one is added, all rights are reserved by the repository owner. Third-party dependencies retain their own licenses.
