from pathlib import Path

ROOT = Path("for-android")
NEEDLES = (
    "Únete al servidor de Duper",
    "Pasa el rato con otros usuarios de Duper",
    "Join the Duper server",
)

matches = 0
for path in ROOT.rglob("*"):
    if not path.is_file() or path.suffix.lower() not in {".kt", ".xml", ".json"}:
        continue
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (UnicodeDecodeError, OSError):
        continue
    for index, line in enumerate(lines):
        if any(needle.casefold() in line.casefold() for needle in NEEDLES):
            matches += 1
            start = max(0, index - 8)
            end = min(len(lines), index + 12)
            print(f"DUPer_NEWS_CARD_SOURCE {path}:{index + 1}")
            for line_number in range(start, end):
                print(f"{line_number + 1}: {lines[line_number]}")
if matches == 0:
    print("DUPER_NEWS_CARD_SOURCE_NOT_FOUND_BY_LITERAL; inspect home/dashboard welcome components.")
