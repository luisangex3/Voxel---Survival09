# RÁFAGA development roadmap

## Stage 0 — Android foundation
- [x] Kotlin + Jetpack Compose Android app shell.
- [x] Reference-inspired Home / History / Profile UI.
- [x] GitHub Actions debug APK build.
- [x] File and folder pickers.

## Stage 1 — Offline local Wi‑Fi connection
- [x] Android `LocalOnlyHotspot` host flow for creating a network without Internet access.
- [x] Android 10+ join flow using `WifiNetworkSpecifier` with system approval UI.
- [x] Android 8–9 fallback through system Wi‑Fi settings.
- [x] Local TCP socket transport over the hotspot network.
- [x] Six-digit in-app connection confirmation.
- [x] Automatic gateway detection when joining on Android 10+.
- [x] QR invitation with hotspot credentials, a random pairing token and Android system join approval on Android 10+.
- [x] Direct-IP QR invitation when hosting on the Wi-Fi network already connected.
- [x] NSD/mDNS advertising and discovery when devices are on the same Wi-Fi network.
- [ ] Test QR hotspot joining and NSD discovery across multiple manufacturers and Android versions.
- [ ] Test behavior while mobile tethering or incompatible Wi‑Fi modes are active.

## Stage 2 — Reliable, adaptive transfers
- [x] Stable transfer IDs and SQLite transfer history.
- [x] Receiver-acknowledged chunks with SHA-256 verification.
- [x] Persist receiver partial files and confirmed offsets.
- [x] Resume from the receiver's real partial-file length after reconnect.
- [x] Stream source files with bounded buffers.
- [x] Adapt chunk size using device memory class and observed transfer rate.
- [x] Configure local TCP sockets with no-delay and send/receive buffers.
- [x] Add manual Pause / Resume controls for outgoing transfers in History.
- [ ] Add bounded retry/backoff for invalid chunks and control messages.
- [ ] Add whole-file digest verification and corruption recovery tests.
- [x] Bounded multi-chunk send windows with one durable ACK/fsync per batch.
- [ ] Measure throughput, latency, battery use and thermal throttling on physical devices.

## Stage 3 — Professional received-file handling
- [x] Transfer history rows with file type, progress, status and measured speed.
- [x] Image / video thumbnails in the history.
- [x] Save received images, videos and audio into Android MediaStore categories on Android 10+.
- [x] Keep non-media files in a RÁFAGA Downloads location.
- [x] Open and share received files through Android intents.
- [x] Receive ACTION_SEND and ACTION_SEND_MULTIPLE from Android Sharesheet.
- [ ] Add storage-quota checks, duplicate handling and cleanup controls.
- [ ] Add quick-open / share actions for all MIME types and improve previews.

## Stage 4 — In-app storage and groups
- [x] Browse a user-authorized storage folder inside RÁFAGA using Storage Access Framework.
- [x] Multi-select files from the internal browser and add them to an outgoing transfer.
- [x] Create ZIP archives of user-selected folders without leaving RÁFAGA.
- [ ] Add independent recursive folder manifests that preserve structure without first creating a ZIP.
- [ ] Preserve relative paths, nested folders and empty directories in native folder transfers.
- [x] Local hotspot host and participant connection roles.
- [x] Independent local TCP sessions and transfer progress per connected participant.
- [x] QR group invitation for local-only hotspot mode.
- [ ] Host controls: approve, remove, block, close room.
- [ ] Host-loss behavior and recovery policy.

## Stage 5 — Android package assistant
- [x] Inspect individual APK metadata.
- [x] Validate package name, version and signer consistency.
- [x] Accept APK, APKS and XAPK containers and extract APK/OBB entries with size/path limits.
- [x] Install base APK and split APK sets through PackageInstaller.
- [x] Use Android's user-confirmed installation flow.
- [x] Preserve extracted OBB files in RÁFAGA's app storage.
- [ ] Add Bundletool device-targeted split selection by ABI, density, language and features.
- [ ] Add an OBB placement assistant for destinations Android lets the user authorize.
- [ ] Test real split package samples and malformed archives.

## Stage 6 — Release quality
- [ ] Notifications and a foreground transfer service for long-running work.
- [x] Restore acknowledged transfer state after ordinary process restart / reconnect when the source and folder grants remain available.
- [ ] Test process death, reboot, SAF grant revocation and force-stop behavior on real devices.
- [ ] Security review and fuzz tests for incoming frames, file names and archives.
- [ ] Accessibility, translations and low-end device profiling.
- [ ] Release signing, automated release workflow and reproducible builds.

**Verification note:** CI compilation is not a substitute for testing two or more real Android phones. Transfer speeds and reconnect behavior must be benchmarked on devices before setting performance claims.
