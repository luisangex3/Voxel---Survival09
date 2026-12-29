from pathlib import Path

path = Path("for-android/app/build.gradle.kts")
source = path.read_text(encoding="utf-8")

# App Bundles cannot be built in the same AGP variant invocation while ABI
# APK splits are enabled. CI builds each output separately using this flag.
bundle_flag = 'val duperBundleBuild = providers.gradleProperty("duper.appBundle").orNull == "true"\n\n'
if bundle_flag not in source:
    marker = "android {\n"
    if source.count(marker) != 1:
        raise SystemExit("Could not locate the Android DSL block for conditional ABI splits.")
    source = source.replace(marker, bundle_flag + marker, 1)

old_block = """    splits {
        abi {
            isEnable = true
            reset()
            include("arm64-v8a", "armeabi-v7a")
            isUniversalApk = false
        }
    }

"""
new_block = """    splits {
        abi {
            isEnable = !duperBundleBuild
            reset()
            include("arm64-v8a", "armeabi-v7a")
            isUniversalApk = false
        }
    }

"""
if new_block not in source:
    if old_block in source:
        source = source.replace(old_block, new_block, 1)
    elif "isUniversalApk = false" not in source:
        marker = "android {\n"
        if source.count(marker) != 1:
            raise SystemExit("Could not locate the Android DSL block for ABI-specific APKs.")
        source = source.replace(marker, marker + new_block, 1)
    else:
        raise SystemExit("Found an unexpected ABI split configuration; refusing to rewrite it.")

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
print("Release packaging configured: separate ARM64/ARMv7 APK splits and single-variant AAB, with R8/resource shrinking.")
