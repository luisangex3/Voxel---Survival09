from pathlib import Path
import re

ROOTS = [
    Path("for-android/shared/src/commonMain/kotlin"),
    Path("for-android/core"),
]
PATTERN = re.compile(
    r"message.?notes?|local.?notes?|notes?|notas?|intenta.{0,20}mas tarde|"
    r"try.{0,12}again|note.?storage|note.?repository|note.?viewmodel",
    re.IGNORECASE,
)
print("=== DUPER NOTES DIAGNOSTIC: matching Kotlin/XML sources ===")
hits = 0
for root in ROOTS:
    if not root.exists():
        continue
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix not in {".kt", ".xml"}:
            continue
        if any(part in {"build", "generated"} for part in path.parts):
            continue
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (UnicodeDecodeError, OSError):
            continue
        matched = [(i, line.strip()) for i, line in enumerate(lines, 1) if PATTERN.search(line)]
        if not matched:
            continue
        print(f"--- {path} ({len(matched)} matches) ---")
        for line_no, line in matched[:18]:
            print(f"{line_no}: {line[:260]}")
            hits += 1
            if hits >= 100:
                print("Diagnostic output capped at 100 matches.")
                raise SystemExit(0)
print(f"=== END NOTES DIAGNOSTIC: {hits} matches ===")
