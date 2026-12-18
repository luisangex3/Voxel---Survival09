# RÁFAGA development roadmap

## Stage 0 — Android foundation
- [x] Create Kotlin + Jetpack Compose Android project.
- [x] Add initial navigation shell and file/folder pickers.
- [x] Add GitHub Actions debug build workflow.
- [ ] Verify the first APK build on CI and a physical Android device.

## Stage 1 — Connection and throughput prototype
- [ ] Evaluate Android Wi-Fi Direct and Nearby Connections on target devices.
- [ ] Implement peer discovery, pairing, connection lifecycle, and explicit receive approval.
- [ ] Build a streaming transport with bounded buffers.
- [ ] Measure throughput, latency, battery use, and reliability on multiple phone models.
- [ ] Add a repeatable benchmark with large files and many small files.

## Stage 2 — Reliable transfers
- [ ] Transfer metadata handshake and stable transfer IDs.
- [ ] Chunk-based transfer with per-chunk acknowledgement and hash.
- [ ] Persist sender and receiver state.
- [ ] Resume missing chunks after app restart, device reconnect, or temporary link loss.
- [ ] Verify final file hash before marking a transfer complete.
- [ ] Handle low storage, cancellation, duplicate requests, and partial cleanup.

## Stage 3 — Folder sharing
- [ ] Traverse user-selected directory trees through Storage Access Framework.
- [ ] Preserve relative paths and nested folders.
- [ ] Handle empty directories, duplicate names, and partial folder resume.
- [ ] Show folder-level and per-file progress.

## Stage 4 — Group sharing
- [ ] Local group creation and QR/code invitations.
- [ ] Star topology with host and participant roles.
- [ ] Independent per-recipient progress and resume state.
- [ ] Host controls: approve, remove, block, close room.
- [ ] Prevent removed participants from reconnecting to the same session.
- [ ] Define behavior when the group host disconnects.

## Stage 5 — Android package assistant
- [ ] Inspect APK manifest metadata safely.
- [ ] Recognize base APK and split APK sets.
- [ ] Validate package name, version, signing certificate, and split compatibility.
- [ ] Transfer related OBB files when accessible.
- [ ] Install APK sets through PackageInstaller with Android user confirmation.
- [ ] Explain Android/data and Android/obb access restrictions clearly.
- [ ] Optional, user-authorized Shizuku integration for supported advanced file operations.

## Stage 6 — Polish and release
- [ ] Transfer history, notifications, and background execution policy.
- [ ] Security review and fuzz tests for incoming metadata and archives.
- [ ] Accessibility, translations, and low-end phone optimization.
- [ ] Release signing and reproducible release workflow.
