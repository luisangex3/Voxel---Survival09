#!/usr/bin/env python3
"""Preserve line breaks in Duper embed descriptions on all client builds."""
from pathlib import Path

ROOT = Path("for-android")


def patch(relative: str, old: str, new: str, label: str) -> None:
    path = ROOT / relative
    if not path.is_file():
        raise SystemExit(f"Missing required source: {path}")
    source = path.read_text(encoding="utf-8")
    if new in source:
        return
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected one match, found {count}.")
    path.write_text(source.replace(old, new, 1), encoding="utf-8")


embed = "shared/src/commonMain/kotlin/chat/stoat/composables/chat/Embed.kt"

helper = r'''private fun normalizeEmbedLineBreaks(content: String): String =
    content
        // Some clients submit CRLF while others send LF; also accept escaped
        // line endings from older/custom embed composers.
        .replace("\\r\\n", "\n")
        .replace("\\n", "\n")
        .replace("\r\n", "\n")
        .replace('\r', '\n')

'''

patch(
    embed,
    "@Composable\nfun RegularEmbed(\n",
    helper + "@Composable\nfun RegularEmbed(\n",
    "insert embed line-break normalizer",
)
patch(
    embed,
    "                content = embed.description!!,\n",
    "                content = normalizeEmbedLineBreaks(embed.description!!),\n",
    "normalize embed description before Markdown rendering",
)

print("Embed descriptions now preserve LF, CRLF, CR and escaped line breaks.")
