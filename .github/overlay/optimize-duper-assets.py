#!/usr/bin/env python3
"""Reduce the bundled login backdrop without changing its resource identifier.

Compose Multiplatform supports WebP drawables on Android and desktop. Keeping the
basename "login_bg" preserves the generated Res.drawable.login_bg accessor.
"""
from pathlib import Path
from tempfile import NamedTemporaryFile
from PIL import Image
import os

resource_dir = Path(
    "for-android/shared/src/commonMain/composeResources/drawable"
)
source = resource_dir / "login_bg.png"
target = resource_dir / "login_bg.webp"

if not source.is_file():
    if target.is_file():
        with Image.open(target) as existing:
            existing.verify()
        print("Optimized login backdrop already present.")
        raise SystemExit(0)
    raise SystemExit(f"Could not find login backdrop at {source}")

with Image.open(source) as original:
    image = original.convert("RGBA")
    original_size = image.size
    if image.width > 2560:
        new_height = round(image.height * 2560 / image.width)
        image = image.resize((2560, new_height), Image.Resampling.LANCZOS)

    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".webp.tmp")
    try:
        image.save(
            temporary,
            format="WEBP",
            quality=90,
            method=6,
            exact=False,
        )
        with Image.open(temporary) as check:
            check.load()
            if check.format != "WEBP" or check.size != image.size:
                raise SystemExit("Optimized login backdrop failed validation.")
    except Exception:
        temporary.unlink(missing_ok=True)
        raise

optimized_size = temporary.stat().st_size
original_size_bytes = source.stat().st_size
if optimized_size <= 0 or optimized_size >= original_size_bytes:
    temporary.unlink(missing_ok=True)
    raise SystemExit(
        f"WebP optimization was not smaller ({optimized_size} >= {original_size_bytes})."
    )

os.replace(temporary, target)
source.unlink()
print(
    "Optimized login backdrop: "
    f"{original_size[0]}x{original_size[1]} PNG {original_size_bytes:,} bytes -> "
    f"{image.width}x{image.height} WebP {optimized_size:,} bytes "
    f"({100 - optimized_size * 100 / original_size_bytes:.1f}% smaller)."
)
