# Transfer engine design

## Non-negotiable requirements

- Stream data; never read an entire large file into heap memory.
- Keep bounded buffers and apply backpressure.
- A completed file must pass an integrity check.
- A reconnect must resume from durable acknowledged progress.
- Each receiver in a group has independent progress.
- A receiver must explicitly approve incoming files or folders.

## Transfer protocol (initial design)

1. **Discovery:** find peers using the selected local connectivity transport.
2. **Pairing:** exchange a short-lived session token and device identity.
3. **Manifest:** sender transmits a versioned manifest containing transfer ID, item IDs, relative paths, sizes, modification times where available, and file fingerprints.
4. **Acceptance:** receiver approves the manifest and destination.
5. **Chunks:** send bounded chunks with an item ID, chunk index, byte offset, payload length, and cryptographic digest.
6. **Acknowledgement:** receiver durably records a chunk only after it has been written and verified.
7. **Resume:** after reconnect, peers exchange missing chunk ranges and send only missing data.
8. **Finalize:** verify the whole file, atomically move the temporary file into the destination where supported, then mark it complete.

## Resume correctness

A progress percentage alone is not enough. The source of truth is a durable chunk map for each item and receiver. The receiver acknowledges only data that is safely stored. The sender retains its source URI and session metadata until the recipient confirms completion or the user explicitly cancels.

If either app process stops, the next launch restores the transfer journal and offers or attempts reconnection. Android may stop background work, so resumption is guaranteed after the app is allowed to run again—not while the operating system has forcibly stopped it.

## Group topology

Start with a host-and-receiver star topology. Each receiver has its own transfer ID state and chunk acknowledgements. Do not mark a group transfer complete because one participant finished.

Host failure pauses all receivers. After the host reconnects, the room resumes if the session and source files are still available. Host migration is a later feature and must not be claimed until implemented.

## Speed engineering

- Benchmark Wi-Fi Direct and Nearby Connections on real target phones before choosing the default transport.
- Use large sequential writes, bounded buffers, and configurable chunk sizes.
- Avoid needless compression for already-compressed media and APK data.
- Measure throughput in MiB/s and report real observed speed, not a promised maximum.
- Test different Wi-Fi bands, distance, thermal throttling, battery saver, and storage write speed.

## Security

Use authenticated sessions and encrypted transport. Validate all manifest paths to prevent path traversal. Reject unexpected file types only according to transparent user settings. Apply quotas and free-space checks before accepting large transfers.
