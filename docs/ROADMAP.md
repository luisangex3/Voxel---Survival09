# RÁFAGA development roadmap

## Stage 0 — Android foundation
- [x] Kotlin + Jetpack Compose Android app shell.
- [x] Reference-inspired Home / History / Profile UI.
- [x] GitHub Actions debug APK build.
- [x] File and folder pickers.

## Stage 1 — Nearby connection prototype
- [x] Nearby Connections dependency and Android permission flow.
- [x] Peer discovery, connection request and shared authentication digits.
- [x] Point-to-point and star group connection modes.
- [x] Transfer selected files to one or more connected peers.
- [ ] Add a native Wi-Fi Direct / local socket fallback for phones without Google Play Services.
- [ ] Test same-room discovery and reconnect behavior across multiple manufacturers.

## Stage 2 — Reliable, adaptive transfers
- [x] Stable transfer IDs and SQLite transfer history.
- [x] Receiver-acknowledged chunks with SHA-256 verification.
- [x] Persist receiver partial files and confirmed offsets.
- [x] Resume from the receiver's real partial-file length after reconnect.
- [x] Stream source files sequentially rather than repeatedly reading from byte zero.
- [x] Adjust chunk size using device memory class and observed transfer rate.
- [x] Add manual Pause / Resume controls for outgoing transfers in History.
- [ ] Add bounded retry/backoff for failed chunks and control messages.
- [ ] Add whole-file digest verification and corruption recovery tests.
- [ ] Measure throughput, latency, battery use and thermal throttling on physical devices.

## Stage 3 — Professional received-file handling
- [x] Transfer history rows with file type, progress, status and measured speed.
- [x] Image / video thumbnails in the history.
- [x] Save received images, videos and audio into Android MediaStore categories on Android 10+.
- [x] Keep non-media files in a RÁFAGA Downloads location.
- [ ] Add quick-open / share actions and richer thumbnail handling.
- [ ] Add storage-quota checks, duplicate handling and cleanup controls.

## Stage 4 — Folder sharing and groups
- [ ] Recursively traverse user-selected folders through Storage Access Framework.
- [ ] Preserve relative paths, nested folders and empty directories.
- [ ] Group folder manifests and per-file resume state.
- [x] Star topology connection roles: host advertises, participants discover.
- [x] Independent per-recipient transfer queues and progress.
- [ ] Group invitation by QR / short code.
- [ ] Host controls: approve, remove, block, close room.
- [ ] Host-loss behavior and recovery policy.

## Stage 5 — Android package assistant
- [x] Inspect individual APK metadata.
- [x] Validate package name, version and signer consistency.
- [x] Accept APK, APKS and XAPK containers and extract APK/OBB entries with size/path limits.
- [x] Install base APK and split APK sets through PackageInstaller.
- [x] Use Android's user-confirmed installation flow.
- [x] Preserve extracted OBB files in RÁFAGA's app storage.
- [ ] Add an OBB placement assistant for locations Android allows the user to grant.
- [ ] Test real split package samples and malformed archives.
- [ ] Explain that Android/data and Android/obb access varies by Android version and user grants.

## Stage 6 — Release quality
- [ ] Notifications and a foreground transfer service for long-running work.
- [ ] Add a foreground transfer service and notifications for long-running background transfers.
- [x] Restore acknowledged transfer state after ordinary process restart / reconnect.
- [ ] Test process death, reboot, SAF grant revocation and force-stop behavior on real devices.
- [ ] Security review and fuzz tests for incoming manifests and archives.
- [ ] Accessibility, translations and low-end device profiling.
- [ ] Release signing, automated release workflow and reproducible builds.

**Verification note:** CI compilation is not a substitute for testing two or more real Android phones. Transfer speeds and resume correctness must be benchmarked on devices before setting performance claims.
