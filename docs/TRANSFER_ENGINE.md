# RÁFAGA transfer engine

## Transport and device differences

The first Android transport adapter uses Google Nearby Connections. It discovers nearby devices and negotiates an encrypted offline connection, choosing the available radios through Google Play services. RÁFAGA exposes point-to-point mode for two phones and star mode for a host with several participants.

Nearby Connections is the first adapter, not a universal compatibility guarantee. Android phones without compatible Google Play services still need a native Wi-Fi Direct / local socket fallback. Wi-Fi chipsets, antennas, firmware, channel congestion, storage speed and thermal limits vary; no one fixed MB/s figure can be promised across all devices.

## Transfer protocol implemented in the current prototype

1. **Discovery and pairing:** devices discover one another, request a connection, and display the shared authentication digits for user confirmation.
2. **Offer:** the sender transmits a stable transfer ID, original name, MIME type and total byte count.
3. **Resume negotiation:** the receiver looks for its persisted partial file and replies with its actual file length. This is the resume offset; the sender's UI percentage is not trusted.
4. **Chunk:** the sender reads the next bounded segment from a sequential input stream, writes it to a temporary chunk file, computes SHA-256, and sends chunk metadata plus a Nearby file payload.
5. **Receiver verification:** the receiver checks offset, size and SHA-256, writes the bytes at the correct position in a persistent partial file, and calls fsync.
6. **Durable acknowledgement:** only after the partial file is synced and the new byte count is written to SQLite does the receiver send an ACK.
7. **Resume:** after a disconnect or process restart, both apps retain the transfer ID. On reconnect or a manual History action, the sender asks the receiver for the actual partial-file length and sends only the missing bytes.
8. **Finalize:** the receiver verifies that the partial file length equals the offered size, publishes the file to Android MediaStore (images, videos and audio) or RÁFAGA's Downloads area, and sends a final completion message.

## Recovery and pause rules

- Sender progress advances only when an ACK from the receiver confirms a durable offset.
- A chunk received twice is checked against the bytes already saved; an identical duplicate is acknowledged without appending it again.
- A missing or invalid chunk is retried from the receiver's stored offset.
- Manual pause is currently exposed for outgoing transfers in History. It retains the last acknowledged offset.
- Manual resume reuses the stable transfer ID and renegotiates the offset with the receiver.
- The partial file and SQLite record survive ordinary app restarts.
- The source URI permission is persisted where the document provider supports persistable grants. If Android revokes access or the original file is moved/deleted, the user must select it again.
- Android can stop background work. This prototype does not yet include a dedicated foreground transfer service, so long-running transfers are not guaranteed to continue after the app process is removed. Recovery occurs when RÁFAGA is allowed to run again; a force-stopped app cannot continue in the background.

## Adaptive throughput

- The initial chunk budget uses Android's reported memory class / low-RAM flag.
- After a receiver ACK, the tuner observes delivered bytes per second and adjusts the next chunk size.
- File data is read sequentially with bounded buffers; it is not loaded fully into memory.
- The current prototype keeps one file chunk in flight per recipient so ACKs define durable progress and memory stays bounded.
- Group sends use a separate transfer queue per connected recipient. One recipient's progress does not complete another recipient's transfer.
- No speed figure is considered validated until measured on physical phones across different manufacturers, Wi-Fi generations, storage types and thermal states.

## Storage and previews

On Android 10+, received images, videos and audio are inserted into the appropriate MediaStore collection so they appear in the user's media library. Other files go to RÁFAGA's Downloads area. The History UI displays file type, transfer state, progress, observed speed and image/video thumbnails.

## Group topology

Use a host-and-receiver star topology. The group host advertises the service; participants discover the host and request a connection. Files are sent independently to each connected participant. Removing or blocking participants, invitation via QR/code and host migration remain future group-management work.

## Security

- Nearby's authenticated connection digits must be checked by users before accepting.
- Chunk payloads are SHA-256 checked before being written.
- File names are sanitized before being saved.
- Archive extraction for app packages validates paths and enforces entry / expanded-size limits.
- APK sets must have a matching package name, version and signer before a PackageInstaller session is created.
- Incoming APKs are never installed silently; Android's confirmation UI is shown.
