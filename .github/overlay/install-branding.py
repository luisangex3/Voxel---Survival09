from __future__ import annotations

import base64
import hashlib
from pathlib import Path

ROOT = Path.cwd()
ANDROID = ROOT / "for-android"
ASSET = ROOT / ".github" / "assets" / "duper-logo.webp.b64"
EXPECTED_SHA256 = "3d16a198b468fdb712527bdcd2a7cf85697787b316a5c4c8ce11a567c76a558b"

if not ANDROID.is_dir():
    raise SystemExit("The Android submodule was not checked out.")
if not ASSET.is_file():
    raise SystemExit("The official Duper logo asset is missing.")

encoded = "".join(ASSET.read_text(encoding="ascii").split())
logo_bytes = base64.b64decode(encoded, validate=True)
actual_sha256 = hashlib.sha256(logo_bytes).hexdigest()
if actual_sha256 != EXPECTED_SHA256:
    raise SystemExit(f"Duper logo checksum mismatch: {actual_sha256}")

# Remove upstream release and debug launcher art. Debug resources override
# main/res, and density-specific bitmaps can override adaptive icons.
remove_paths = [
    "app/src/main/res/drawable/ic_launcher_foreground.xml",
    "app/src/main/res/drawable/splash_icon.xml",
    "app/src/main/res/mipmap-anydpi/ic_launcher.xml",
    "app/src/main/res/mipmap-anydpi/ic_launcher_round.xml",
    "app/src/main/res/mipmap-anydpi-v26/ic_launcher.xml",
    "app/src/main/res/mipmap-anydpi-v26/ic_launcher_round.xml",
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

for source_set in ("main", "debug"):
    mipmap_root = ANDROID / "app" / "src" / source_set / "res"
    if not mipmap_root.exists():
        continue
    for path in mipmap_root.glob("mipmap-*/*"):
        if path.name in {
            "ic_launcher.png", "ic_launcher.webp",
            "ic_launcher_round.png", "ic_launcher_round.webp",
        }:
            path.unlink()

def write(relative: str, content: str) -> None:
    path = ANDROID / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")

# Install the exact uploaded Duper mark as the adaptive-icon foreground and
# legacy bitmap source. It is intentionally kept in its own mipmap resource.
logo = ANDROID / "app/src/main/res/mipmap-xxxhdpi/ic_launcher_graphic.webp"
logo.parent.mkdir(parents=True, exist_ok=True)
logo.write_bytes(logo_bytes)

legacy = """<?xml version="1.0" encoding="utf-8"?>
<bitmap xmlns:android="http://schemas.android.com/apk/res/android"
    android:src="@mipmap/ic_launcher_graphic"
    android:gravity="center" />
"""
adaptive = """<?xml version="1.0" encoding="utf-8"?>
<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">
    <background android:drawable="@color/ic_launcher_background" />
    <foreground android:drawable="@mipmap/ic_launcher_graphic" />
</adaptive-icon>
"""
write("app/src/main/res/mipmap-anydpi/ic_launcher.xml", legacy)
write("app/src/main/res/mipmap-anydpi/ic_launcher_round.xml", legacy)
write("app/src/main/res/mipmap-anydpi-v26/ic_launcher.xml", adaptive)
write("app/src/main/res/mipmap-anydpi-v26/ic_launcher_round.xml", adaptive)
write(
    "app/src/main/res/values/ic_launcher_background.xml",
    """<?xml version="1.0" encoding="utf-8"?>
<resources>
    <color name="ic_launcher_background">#101216</color>
</resources>
""",
)
write("app/src/main/res/drawable/splash_icon.xml", legacy)

# The Android splash theme keeps a reference to the upstream launcher foreground.
# Redirect it to the Duper splash drawable before the old upstream asset is removed.
theme_path = ANDROID / "app/src/main/res/values/themes.xml"
theme_source = theme_path.read_text(encoding="utf-8")
old_splash = '<item name="windowSplashScreenAnimatedIcon">@drawable/ic_launcher_foreground</item>'
new_splash = '<item name="windowSplashScreenAnimatedIcon">@drawable/splash_icon</item>'
if new_splash not in theme_source:
    if theme_source.count(old_splash) != 1:
        raise SystemExit("Could not safely replace the old splash launcher icon reference.")
    theme_path.write_text(theme_source.replace(old_splash, new_splash, 1), encoding="utf-8")

# Android debug builds use a Gradle resValue for the app label, overriding
# strings.xml. Always set it to Duper rather than copying the blank example.
properties = ANDROID / "stoatbuild.properties"
if not properties.exists():
    example = ANDROID / "stoatbuild.properties.example"
    if not example.exists():
        raise SystemExit("stoatbuild.properties.example is missing.")
    properties.write_text(example.read_text(encoding="utf-8"), encoding="utf-8")
lines = properties.read_text(encoding="utf-8").splitlines()
key = "build.debug.app_name"
updated_lines = []
found = False
for line in lines:
    if line.strip().startswith(key + "="):
        updated_lines.append(key + "=Duper")
        found = True
    else:
        updated_lines.append(line)
if not found:
    updated_lines.append(key + "=Duper")
properties.write_text("\n".join(updated_lines) + "\n", encoding="utf-8")

# The main Android resource is used by release builds. Updating only the
# debug Gradle resValue leaves the distributable release APK labelled Stoat.
strings = ANDROID / "app/src/main/res/values/strings.xml"
strings_source = strings.read_text(encoding="utf-8")
old_label = '<string name="app_name" translatable="false">Stoat</string>'
new_label = '<string name="app_name" translatable="false">Duper</string>'
if new_label not in strings_source:
    if strings_source.count(old_label) != 1:
        raise SystemExit("Could not safely update the main Android app label.")
    strings.write_text(strings_source.replace(old_label, new_label, 1), encoding="utf-8")

print("Official Duper logo, launcher/splash icons, and debug/release app labels installed.")
