from pathlib import Path

path = Path("for-android/app/build.gradle.kts")
source = path.read_text(encoding="utf-8")
block = """    splits {
        abi {
            isEnable = true
            reset()
            include("arm64-v8a", "armeabi-v7a")
            isUniversalApk = false
        }
    }

"""
if "isUniversalApk = false" not in source:
    marker = "android {\n"
    if source.count(marker) != 1:
        raise SystemExit("Could not locate the Android DSL block for ABI-specific APKs.")
    source = source.replace(marker, marker + block, 1)

# The upstream release build already enables R8 and resource shrinking.
required = [
    "isMinifyEnabled = true",
    "isShrinkResources = true",
]
release_start = source.find("        release {")
release_end = source.find("\n        debug {", release_start)
if release_start < 0 or release_end < 0:
    raise SystemExit("Could not inspect the release build type.")
release_block = source[release_start:release_end]
missing = [line for line in required if line not in release_block]
if missing:
    raise SystemExit("Release shrink settings are missing: " + ", ".join(missing))

path.write_text(source, encoding="utf-8")
print("Release packaging configured: ARM64 + ARMv7 split APKs, R8 and resource shrinking.")
