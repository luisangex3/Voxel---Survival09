from pathlib import Path
import re

ROOT = Path("for-android")
package = "chat/stoat/composables/chat"

# Keep the expect declaration in its own common source file. The platform
# actual implementations already live in androidMain/iosMain/jvmMain. This
# prevents broad UI overlays from accidentally removing the common contract.
common_root = ROOT / "shared/src/commonMain/kotlin" / package
common_root.mkdir(parents=True, exist_ok=True)
declaration = re.compile(
    r"(?m)^[ \t]*(?:public[ \t]+)?expect[ \t]+fun[ \t]+"
    r"formatLongAsTime\(time:[ \t]*Long\):[ \t]*String[ \t]*\n?"
)
found = 0
for source_file in (ROOT / "shared/src/commonMain/kotlin").rglob("*.kt"):
    source = source_file.read_text(encoding="utf-8")
    source, count = declaration.subn("", source)
    found += count
    if count:
        source_file.write_text(source, encoding="utf-8")

contract = common_root / "DuperMessageTime.kt"
contract.write_text(
    "package chat.stoat.composables.chat\n\n"
    "/** Shared contract for compact message timestamps on each platform. */\n"
    "expect fun formatLongAsTime(time: Long): String\n",
    encoding="utf-8",
)

android_actual = (
    ROOT / "shared/src/androidMain/kotlin" / package / "MessageTime.android.kt"
)
if not android_actual.exists():
    raise SystemExit(f"Missing Android actual implementation: {android_actual}")
actual_source = android_actual.read_text(encoding="utf-8")
actual_pattern = re.compile(
    r"(?m)^[ \t]*(?:public[ \t]+)?actual[ \t]+fun[ \t]+"
    r"formatLongAsTime\(time:[ \t]*Long\):[ \t]*String"
)
if len(actual_pattern.findall(actual_source)) != 1:
    raise SystemExit("Expected exactly one Android actual formatLongAsTime implementation.")

print(
    "Duper compile invariant applied: one common expect declaration "
    f"(relocated from {found} prior declaration(s)) and one Android actual."
)
