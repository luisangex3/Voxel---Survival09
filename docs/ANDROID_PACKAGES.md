# RÁFAGA Android package assistant

## Current package handling

The current installer prototype accepts:

- A single APK.
- A user-selected set of split APK files, including one base APK and its required splits.
- APKS archives.
- XAPK archives that contain APK and/or OBB entries.

APKS/XAPK extraction runs in a temporary staging directory. It rejects path traversal, limits the number of archive entries and expanded data size, and copies extracted OBB files into RÁFAGA's own package storage.

## Validation before installation

Before opening an Android install session, RÁFAGA checks:

- Every selected APK is recognized by Android's package parser.
- All APKs have the same package/application ID.
- All APKs have the same version code.
- All APKs have matching signing certificates.
- Exactly one base APK is present.
- Split names are unique.
- Archive extraction paths and expanded sizes remain inside configured safety limits.

RÁFAGA never combines APKs from different applications, versions or signers into one install session.

## Important split-selection limitation

The current prototype validates and submits the selected base/split set, but it does not yet use Bundletool device targeting to automatically select the best ABI, density, language and feature splits from every multi-variant APKS archive. Some archives contain multiple device variants or multiple base APK candidates; those sets may be rejected and need a device-compatible set selected first.

Next installer milestone: add Bundletool/device-spec selection and test real Play-generated APKS samples across different ABIs, screen densities and languages.

## Installation flow

RÁFAGA stages the selected APK components and submits them together through Android PackageInstaller. The user must allow RÁFAGA to request package installs in Android settings and confirm the system installation prompt when Android displays it. RÁFAGA does not silently install apps or bypass Android's confirmation UI.

## OBB and Android/data limitations

OBB files extracted from XAPK/APKS archives are preserved in RÁFAGA's app storage under its package area. This does not mean that they have been installed into another app's Android/obb directory.

Ordinary Android apps have restricted access to other apps' private data. Modern Android versions also restrict broad access to Android/data and Android/obb. RÁFAGA must use supported user-granted access and explain when Android will not allow a destination to be written.

A future optional Shizuku integration may support additional user-authorized operations on supported devices. This is device- and Android-version-dependent, not a universal permission bypass.

## Safety

- Never execute received APK files automatically.
- Validate package identity, version and signer consistency before installation.
- Keep package components in a temporary staging area until validation completes.
- Show Android's system installation confirmation.
- Do not remove or overwrite an existing app's data.
- Clean temporary extraction data after install success or failure.
