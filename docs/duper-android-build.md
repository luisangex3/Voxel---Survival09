# Duper Android build

The Android debug workflow builds the pinned Android client and applies the Duper overlay.

## Validation

1. Assemble the debug APK.
2. Verify the APK archive and package metadata.
3. Install and cold-launch the APK in the Android emulator.
4. Name the distributable `Duper.apk` and upload it as the `Duper-APK` workflow artifact.

The emulator smoke test is executed as one Bash command because the emulator runner invokes individual script lines separately. The APK artifact is uploaded whenever the APK was successfully assembled, even when the emulator smoke test reports a failure; the workflow still remains failed so runtime issues are not hidden.

The artifact is retained by GitHub Actions for 30 days.
