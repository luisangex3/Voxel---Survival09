from __future__ import annotations

import base64
import hashlib
import io
import zipfile
from pathlib import Path

ROOT = Path.cwd()
ANDROID = ROOT / "for-android"
ASSET_DIR = ROOT / ".github" / "assets"
EXPECTED_SHA256 = "0e694c5d0d11f760bc32291214be3e1d66182c8cb4afdc5baea53405cbe2a5f2"

parts = sorted(ASSET_DIR.glob("duper-branding-*.b64"))
if len(parts) != 6:
    raise SystemExit(f"Expected six Duper branding chunks, found {len(parts)}.")

encoded = "".join(part.read_text(encoding="ascii").strip() for part in parts)
archive_bytes = base64.b64decode(encoded, validate=True)
actual_sha256 = hashlib.sha256(archive_bytes).hexdigest()
if actual_sha256 != EXPECTED_SHA256:
    raise SystemExit(
        f"Duper branding archive checksum mismatch: {actual_sha256}"
    )

if not ANDROID.is_dir():
    raise SystemExit("The Android submodule was not checked out.")

# Remove upstream debug resources first. Android's debug source set has higher
# priority than main/res, which is why changing only main/res did not change
# the icon shown by the debug APK.
remove_paths = [
    "app/src/main/res/drawable/ic_launcher_foreground.xml",
    "app/src/main/res/drawable/splash_icon.xml",
    "app/src/debug/res/drawable/ic_launcher_background.xml",
    "app/src/debug/res/drawable/ic_launcher_foreground.xml",
    "app/src/debug/res/drawable/ic_launcher_monochrome_dev.xml",
    "app/src/debug/res/mipmap-anydpi-v26/ic_launcher.xml",
    "app/src/debug/res/mipmap-anydpi-v26/ic_launcher_round.xml",
]
for relative in remove_paths:
    path = ANDROID / relative
    if path.exists():
        path.unlink()

# Remove every density-specific Stoat launcher bitmap so no device density can
# silently keep showing the old animal icon.
for source_set in ("main", "debug"):
    mipmap_root = ANDROID / "app" / "src" / source_set / "res"
    if not mipmap_root.exists():
        continue
    for path in mipmap_root.glob("mipmap-*/ic_launcher*.webp"):
        if path.name in {"ic_launcher.webp", "ic_launcher_round.webp"}:
            path.unlink()

with zipfile.ZipFile(io.BytesIO(archive_bytes), "r") as archive:
    for member in archive.infolist():
        if member.is_dir():
            continue
        target = (ANDROID / member.filename).resolve()
        if ANDROID.resolve() not in target.parents:
            raise SystemExit(f"Unsafe asset path in branding archive: {member.filename}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(archive.read(member))

# The debug application name is configured with a Gradle resValue, which
# overrides strings.xml. Set the property explicitly instead of copying a
# blank example value into the CI build.
properties = ANDROID / "stoatbuild.properties"
if not properties.exists():
    example = ANDROID / "stoatbuild.properties.example"
    if not example.exists():
        raise SystemExit("stoatbuild.properties.example is missing.")
    properties.write_text(example.read_text(encoding="utf-8"), encoding="utf-8")

lines = properties.read_text(encoding="utf-8").splitlines()
key = "build.debug.app_name"
updated = []
found = False
for line in lines:
    if line.strip().startswith(key + "="):
        updated.append(key + "=Duper")
        found = True
    else:
        updated.append(line)
if not found:
    updated.append(key + "=Duper")
properties.write_text("\n".join(updated) + "\n", encoding="utf-8")

print("Duper logo, adaptive icon, monochrome icon, splash icon and debug app name installed.")
