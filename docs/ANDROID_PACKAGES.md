# Android package assistant

## Supported package types to investigate

- Single APK files.
- Split APK sets (base APK plus required configuration or feature splits).
- APKS archives.
- XAPK containers when their structure can be safely parsed.
- Related OBB expansion files, when the sender can access them.

## Validation before install

- Package/application ID.
- Version code and version name.
- Minimum and target SDK metadata.
- CPU ABI and density/language split selection.
- Required split dependencies.
- Signing certificate consistency across every APK in the set.
- APK integrity and archive entry limits.

Never combine APKs from different applications, versions, or signing certificates into one install session.

## Installation flow

Use Android PackageManager to inspect packages and PackageInstaller sessions to submit a base APK and its required splits together. The receiving user must approve installation when Android requires confirmation. RÁFAGA must not claim it can silently install arbitrary applications on ordinary devices.

## OBB and Android/data limitations

Android restricts ordinary apps' access to other apps' private data. Modern Android versions also restrict broad file-manager access to Android/data and Android/obb. RÁFAGA should request only supported user-granted access and must explain when an OBB destination cannot be written.

A future optional Shizuku integration may support additional operations when the user explicitly installs and authorizes Shizuku. This is device- and Android-version-dependent; it is not a universal bypass.

## Safety

- Never execute received APK files automatically.
- Show package identity, version, size, and signer information before installation.
- Keep received packages in a quarantine/staging area until validated.
- Do not remove or overwrite an existing app's data.
