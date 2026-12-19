# RÁFAGA

**Comparte archivos sin Internet. Conecta teléfonos por una red local. Reanuda transferencias.**

RÁFAGA is an Android file-sharing app built with Kotlin and Jetpack Compose. Its current transport follows the local-hotspot workflow used by apps such as Zapya: one phone creates a local-only Wi‑Fi hotspot, and the other joins it. File bytes move over an authenticated TCP connection inside that network; mobile data and an external router are not required.

## Current implementation

- Redesigned dark Home / History / Profile interface with clearer create-group and join-group actions.
- Two group modes: create a local-only RÁFAGA hotspot with QR, or host over the Wi-Fi network already connected with a direct-IP QR and device search.
- Android LocalOnlyHotspot host flow, which creates a local Wi‑Fi network without Internet access.
- Android 10+ QR invitation flow using WifiNetworkSpecifier and the system's connection approval UI.
- QR invitations carry the local hotspot credentials; the receiver does not type SSID, password or host IP.
- NSD/mDNS discovery for phones already connected to the same Wi-Fi network, plus hosting over an existing Wi-Fi LAN.
- Android 8–9 fallback through system Wi‑Fi settings, followed by a manual connect-back step.
- Local TCP file transport with random QR invitation tokens for one-scan group pairing; six-digit confirmation remains for non-QR discovery.
- TCP no-delay sockets, larger configurable send/receive buffers, adaptive chunk sizes and bounded multi-chunk batches with one durable acknowledgement per batch.
- Receiver-acknowledged chunks with SHA-256 validation, fsynced partial files and SQLite transfer history.
- Reconnect recovery based on the receiver's actual partial-file length.
- Manual pause and resume controls for outgoing transfers in History.
- Independent sessions for connected participants in the same local hotspot.
- Transfer history with progress, status, observed speed and image/video thumbnails.
- Received images, videos and audio published to Android MediaStore on Android 10+.
- APK, APKS and XAPK inspection; split-set validation; PackageInstaller confirmation flow.
- Extracted OBB data preserved in RÁFAGA storage. Moving it into another app's Android/obb directory is not guaranteed with ordinary Android permissions.
- In-app storage browser using Android Storage Access Framework after the user grants access to a folder.
- Multi-file selection from the browser and streamed folder-to-ZIP creation.
- Android Sharesheet receiver for ACTION_SEND and ACTION_SEND_MULTIPLE.

## How the local connection works

1. The sender taps **Crear grupo**. RÁFAGA asks Android to create a LocalOnlyHotspot and displays its SSID, password and local address.
2. The receiver taps **Unirse** and enters the SSID/password shared by the first phone. On Android 10+, Android displays its own approval window; the app then detects the hotspot gateway automatically. On Android 8–9, the receiver joins in Wi‑Fi settings and enters the displayed host IP when returning to RÁFAGA.
3. A QR invitation carries a random group token, so a scanned invitation is paired automatically after Android approves the Wi-Fi join. Connections found by searching an existing Wi-Fi network still use the six-digit confirmation.
4. The sender chooses files and sends them. The receiver validates each block and stores it before acknowledging progress.

The local-only network has no Internet route. It is not the same as enabling the phone's normal mobile-data hotspot, and some devices do not allow a local-only hotspot while tethering or certain Wi‑Fi modes are active.

## Android permissions and compatibility

- Target Android 13+ devices need the runtime `NEARBY_WIFI_DEVICES` permission for the local-only hotspot workflow.
- Android 12L and older require the fine-location permission for the Wi‑Fi APIs used here.
- Android 10+ uses `WifiNetworkSpecifier`; Android 8–9 use a manual Wi‑Fi settings step.
- Android or the device manufacturer may reject a hotspot request when tethering is active, the Wi‑Fi chip is in an incompatible mode, or the feature is restricted. RÁFAGA shows the system error instead of silently falling back to a mobile-data route.
- Wi‑Fi bands, hotspot gateway addresses, vendor firmware and supported security modes differ. The new flow still needs testing on multiple physical phones before it can be called universally compatible.

## Important Android storage permission limits

RÁFAGA does not request unrestricted all-files access. The user grants access to folders through Android's system folder picker. Android 11 and later restricts selecting the root of some storage volumes, Downloads, and protected app directories such as Android/data and Android/obb. The app can browse and send the folders Android lets the user authorize; it cannot promise unrestricted access to every folder.

For normal files, the browser uses DocumentFile / Storage Access Framework grants. These grants are persisted when the document provider supports it. If Android revokes a grant or the file is moved or deleted, the user may need to authorize the folder or select the file again.

## What is not finished

- Physical-device connection and transfer tests across Samsung, Xiaomi, Motorola, Pixel and other manufacturers.
- Test QR invitations, NSD/mDNS discovery and current-Wi-Fi hosting on multiple Android versions and manufacturers.
- Foreground transfer service and notifications for long-running background sessions.
- Full recursive folder transfer as a manifest of individual files. The current browser can pack a folder into a ZIP and transfer that ZIP.
- Host moderation controls (approve, remove, block and close group).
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

RÁFAGA does not promise a fixed speed across every Android phone. Wi‑Fi radio capabilities, antennas, firmware, channel congestion, distance, thermal throttling and storage speed matter. The engine streams data over local TCP, tunes chunk sizes from observed throughput and uses bounded memory. Physical-device testing is required before publishing speed claims.

## Offline networking note

The INTERNET permission is present because Android requires it for TCP sockets. The file transfer socket is bound to the local-only Wi‑Fi network; RÁFAGA does not need mobile data, a router or an Internet service to move files between connected phones.

## License

No project license has been selected yet. Until one is added, all rights are reserved by the repository owner. Third-party dependencies retain their own licenses.


## Join flow on Android 10+

When the receiving phone enters the host SSID and password, Android displays its system confirmation for the local-only Wi‑Fi network. The host IP can be left blank: RÁFAGA reads the gateway from the selected local Network and connects the TCP session automatically. On Android 8 and 9 the user must join through system Wi‑Fi settings and enter the host IP manually. LocalOnlyHotspot availability remains manufacturer-dependent and must be verified on real devices.
