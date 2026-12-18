# RÁFAGA offline Wi-Fi transfer engine

## Transport

The current prototype uses Android's native Wi-Fi Direct APIs to discover peers, create a group, join a host and negotiate a local peer-to-peer link. The group owner opens a TCP server socket; other participants connect to the group owner's local address. File bytes travel over this local socket. The transfer does not use a router, mobile data or an Internet service.

Android's INTERNET permission is declared because Android requires it for TCP socket creation. That permission does not mean RÁFAGA sends file data to the Internet.

Wi-Fi Direct availability, firmware behavior, channel selection and throughput vary by manufacturer. Devices must have Wi-Fi enabled and support Wi-Fi Direct. On older Android versions, discovery also depends on location permission and the system Location setting; Android 13+ uses NEARBY_WIFI_DEVICES for nearby Wi-Fi operations.

## Pairing and protocol

1. **Discovery:** phones use Wi-Fi Direct peer discovery. One phone may create a group; other devices discover and join it.
2. **Local socket:** the group owner accepts TCP connections; participants connect to its local Wi-Fi Direct address.
3. **Pairing:** both sides display the same six-digit in-app authentication code and must approve the connection.
4. **Offer:** the sender transmits a stable transfer ID, file name, MIME type and total byte count.
5. **Resume negotiation:** the receiver checks its persisted partial file and replies with the actual partial-file length. The sender does not trust a UI-only percentage.
6. **Chunk:** the sender streams one bounded block, computes SHA-256, and writes the block plus metadata over TCP.
7. **Receiver verification:** the receiver validates ID, offset, length and SHA-256, writes at the expected position and fsyncs the partial file.
8. **Durable acknowledgement:** only after the partial file is synced and transfer history is updated does the receiver ACK the next offset.
9. **Resume:** reconnecting or manually resuming renegotiates the receiver's actual offset. The sender then sends only missing bytes.
10. **Finalize:** once the partial file has the announced length, the receiver publishes it to MediaStore or RÁFAGA's Downloads location and sends a final DONE response.

## Recovery and pause rules

- Sender progress advances only when an ACK from the receiver confirms a durable offset.
- A repeated chunk is compared with already-saved bytes; identical data is acknowledged without appending twice.
- A missing or invalid chunk returns a NACK with the receiver's current offset.
- Manual pause retains the last receiver-acknowledged offset.
- Manual resume reuses the stable transfer ID and renegotiates the partial-file length.
- Partial files and SQLite transfer history survive ordinary app restarts.
- Persistable source URI grants are retained where Android's document provider supports them. If Android revokes a grant or the source is moved/deleted, the user must select it again.
- A dedicated foreground transfer service is not yet included. Android may stop longer transfers after the app leaves foreground or its process is removed; a force-stopped app cannot continue in background.

## Throughput and memory

- The sender uses sequential reads with bounded buffers; it does not load a complete large file into memory.
- TCP_NODELAY is enabled and socket send/receive buffers are configured.
- Chunk size adapts to device memory class and measured transfer rate, with a bounded maximum.
- One chunk per transfer waits for a receiver ACK, preventing unbounded in-flight data and making the durable progress offset clear.
- Group recipients have independent sessions and separate progress records.
- Wi-Fi Direct + local TCP avoids Internet routing; it does not guarantee a fixed MB/s value. Real throughput depends on both phones' Wi-Fi radios, antennas, firmware, distance, interference, storage speeds and thermal behavior.

## Storage browser and Android shares

The in-app browser uses Android Storage Access Framework / DocumentFile to navigate a user-authorized folder tree. It supports search, multi-select and adding selected items to the outgoing queue. A selected folder can be streamed into a ZIP archive inside RÁFAGA's Outbox and sent as one file.

The app registers for ACTION_SEND and ACTION_SEND_MULTIPLE so other Android apps can pass file URIs into RÁFAGA's outgoing selection.

Android 11+ restricts selection of some storage roots and protected locations including Android/data and Android/obb. RÁFAGA can browse only folders the user can grant through the system picker; it does not request unrestricted all-files access.

## Received files and previews

On Android 10+, received images, videos and audio are inserted into the appropriate MediaStore collection so they appear in the user's media library. Other files go to RÁFAGA's Downloads location. History shows file type, transfer state, progress, measured speed and image/video thumbnails.

## Group topology

A Wi-Fi Direct group owner hosts the local TCP listener. Participants join the Wi-Fi Direct group and establish independent authenticated TCP sessions to the owner. Files are sent separately to each connected participant. Group QR invitations and host moderation (approve, remove, block, close) remain future features.

## Security

- The six-digit code must be verified and approved on both phones.
- TCP frames have size limits and are validated before reading.
- Chunk payloads are SHA-256 checked before being written.
- File names are sanitized before being saved.
- Archive extraction for app packages validates paths and enforces entry / expanded-size limits.
- APK sets must have matching package, version and signer before a PackageInstaller session is created.
- Incoming APKs are never installed silently; Android's confirmation UI is shown.
