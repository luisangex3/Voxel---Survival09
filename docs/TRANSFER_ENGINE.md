# RÁFAGA local-hotspot transfer engine

## Transport overview

RÁFAGA uses an Android local-only Wi‑Fi hotspot as the shared network. The phone that creates a hotspot room requests `WifiManager.startLocalOnlyHotspot()`. A second hosting mode can instead bind the server to the phone's already-connected Wi-Fi LAN and publish a QR containing its private local IP. Android supplies the SSID, passphrase and security mode through the returned `LocalOnlyHotspotReservation`. The hotspot has no Internet access; its purpose is to let nearby devices communicate locally.

On Android 10 (API 29) and later, the joining phone builds a `WifiNetworkSpecifier` and requests a Wi‑Fi network through `ConnectivityManager.requestNetwork()`. Android presents its system approval UI. When the network becomes available, RÁFAGA reads the default gateway from that network's link properties and opens the TCP socket using that specific `Network.socketFactory`, rather than accidentally sending file data over the phone's cellular default network.

On Android 8–9 (API 26–28), the joining phone opens system Wi‑Fi settings, joins the SSID manually, returns to RÁFAGA and enters the host address displayed by the sender. There is no supported silent connection path on these releases.

The host opens a TCP server on port 45872. Both devices run the same authenticated transfer protocol over the local socket. No Internet service, router, cloud relay or mobile data is needed for the file bytes.

Android permission requirements follow the official Wi‑Fi API guidance: apps targeting API 33+ request `NEARBY_WIFI_DEVICES`; apps targeting earlier SDK levels need `ACCESS_FINE_LOCATION` for the relevant Wi‑Fi APIs. `INTERNET` remains declared because Android requires it for TCP sockets, not because RÁFAGA uploads files to an Internet service.

## Important compatibility limits

- `LocalOnlyHotspot` is available from API 26, but Android or the manufacturer can refuse to start it due to incompatible Wi‑Fi/tethering modes, no available channel, or policy restrictions.
- The hotspot is not guaranteed to coexist with ordinary tethering. Stop an active mobile hotspot if Android reports an incompatible mode.
- Android 10+ requires the user to accept the system's `WifiNetworkSpecifier` connection request.
- Android 8–9 needs a manual settings step and manual host IP input.
- Host IP discovery scans local IPv4 interfaces and prioritizes common local-hotspot gateway addresses. OEM variations still require physical-device verification.
- Security modes vary by device. WPA2 and WPA3 SAE are supported in the join UI; WPA3 transition mode uses WPA2-compatible negotiation.
- A successful CI build does not verify that two particular devices can form the hotspot or transfer at a given speed. Test both host and join roles on real devices.

## Pairing and protocol

1. **Create hotspot:** the host requests a local-only hotspot and exposes its SSID, passphrase, security type, gateway address and TCP port.
2. **Join hotspot:** Android 10+ asks the user to approve joining; older releases use system Wi‑Fi settings.
3. **Local socket:** the host accepts TCP connections; the joining phone connects to the host gateway on port 45872.
4. **Pairing:** a scanned hotspot QR contains a random invitation token; the receiver's scan is consent and a valid token completes pairing without another code prompt. Connections discovered through NSD on an existing Wi-Fi network still display the six-digit code on both devices.
5. **Offer:** the sender transmits a stable transfer ID, file name, MIME type and total byte count.
6. **Resume negotiation:** the receiver checks its persisted partial file and replies with the actual partial-file length. The sender does not trust a UI-only percentage.
7. **Chunk:** the sender streams one bounded block, computes SHA-256, and writes the block plus metadata over TCP.
8. **Receiver verification:** the receiver validates ID, offset, length and SHA-256, writes at the expected position and fsyncs the partial file.
9. **Durable acknowledgement:** after the batch is synced and transfer history is updated, the receiver ACKs the end offset for that batch.
10. **Resume:** reconnecting or manually resuming renegotiates the receiver's actual offset. The sender then sends only missing bytes.
11. **Finalize:** once the partial file has the announced length, the receiver publishes it to MediaStore or RÁFAGA's Downloads location and sends a final DONE response.

## Recovery and pause rules

- Sender progress advances only when an ACK from the receiver confirms a durable batch offset.
- A repeated chunk is compared with already-saved bytes; identical data is acknowledged without appending twice.
- A missing or invalid chunk returns a NACK with the receiver's current offset.
- Manual pause finishes the current bounded batch, then retains the last receiver-acknowledged offset.
- Manual resume reuses the stable transfer ID and renegotiates the partial-file length.
- Partial files and SQLite transfer history survive ordinary app restarts.
- Persistable source URI grants are retained where Android's document provider supports them. If Android revokes a grant or the source is moved/deleted, the user must select it again.
- A dedicated foreground transfer service is not yet included. Android may stop longer transfers after the app leaves foreground or its process is removed; a force-stopped app cannot continue in background.

## Throughput and memory

- The sender uses sequential reads with bounded buffers; it does not load a complete large file into memory.
- TCP_NODELAY is enabled and socket send/receive buffers are configured.
- Chunk size adapts to device memory class and measured transfer rate, with a bounded maximum.
- The sender streams a bounded batch (initially 2–8 MiB, adjusted by memory and measured throughput) before waiting for an ACK. The receiver writes all chunks in that batch, performs one `fsync`, persists the confirmed offset and sends one ACK. This amortizes round trips, storage syncs and database writes without allowing unbounded in-flight memory.
- Group recipients have independent sessions and separate progress records.
- Local TCP avoids Internet routing; it does not guarantee a fixed MB/s value. Real throughput depends on both phones' Wi‑Fi radios, antennas, firmware, distance, interference, storage speeds and thermal behavior.

## Storage browser and Android shares

The in-app browser uses Android Storage Access Framework / DocumentFile to navigate a user-authorized folder tree. It supports search, multi-select and adding selected items to the outgoing queue. A selected folder can be streamed into a ZIP archive inside RÁFAGA's Outbox and sent as one file.

The app registers for ACTION_SEND and ACTION_SEND_MULTIPLE so other Android apps can pass file URIs into RÁFAGA's outgoing selection.

Android 11+ restricts selection of some storage roots and protected locations including Android/data and Android/obb. RÁFAGA can browse only folders the user can grant through the system picker; it does not request unrestricted all-files access.

## Received files and previews

On Android 10+, received images, videos and audio are inserted into the appropriate MediaStore collection so they appear in the user's media library. Other files go to RÁFAGA's Downloads location. History shows file type, transfer state, progress, measured speed and image/video thumbnails.

## Security

- QR hotspot invitations use a random invitation token shared only through the invite; the receiver must still approve Android's Wi-Fi connection request. QR invites for an existing Wi-Fi LAN carry the host's private IP and token, and the receiver must already be connected to that same Wi-Fi.
- Connections discovered on an existing Wi-Fi network require the six-digit code to be verified and approved on both phones.
- TCP frames have size limits and are validated before reading.
- Chunk payloads are SHA-256 checked before being written.
- File names are sanitized before being saved.
- Archive extraction for app packages validates paths and enforces entry / expanded-size limits.
- APK sets must have matching package, version and signer before a PackageInstaller session is created.
- Incoming APKs are never installed silently; Android's confirmation UI is shown.

## Future work

- QR invitations containing local-only hotspot credentials, with Android system approval on Android 10+.
- NSD/mDNS advertising and discovery on phones sharing an existing Wi-Fi network.
- Test discovery, QR join and LAN client-isolation behavior across physical devices.
- Foreground transfer service with ongoing notification and controls.
- Host moderation (approve, remove, block and close room).
- Whole-file digest verification and corruption recovery tests.
- Physical-device compatibility, throughput, battery and thermal benchmarks.


### Gateway detection fallback

The host starts its TCP listener even if the operating system does not expose a recognizable SoftAP interface name or address. On Android 10+ the receiver's WifiNetworkSpecifier callback exposes the joined network; RÁFAGA reads its default route gateway from LinkProperties when the optional host IP is empty. Manual host IP entry is required only by the Android 8–9 Wi‑Fi-settings fallback. The interface scan is diagnostic/display-only and must not be treated as the authority for modern clients.
