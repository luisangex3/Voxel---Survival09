#!/usr/bin/env python3
"""Final Duper fixes for profile links, embed line breaks and game app icons."""
from pathlib import Path

ROOT = Path("for-android")


def read(relative: str) -> str:
    path = ROOT / relative
    if not path.is_file():
        raise SystemExit(f"Missing required source: {path}")
    return path.read_text(encoding="utf-8")


def write(relative: str, source: str) -> None:
    (ROOT / relative).write_text(source, encoding="utf-8")


def replace_once(relative: str, old: str, new: str, label: str) -> None:
    source = read(relative)
    if new in source:
        return
    count = source.count(old)
    if count != 1:
        raise SystemExit(
            f"Expected one patch point for {label} in {relative}; found {count}."
        )
    write(relative, source.replace(old, new, 1))


def add_import(relative: str, anchor: str, import_line: str, label: str) -> None:
    source = read(relative)
    if import_line in source:
        return
    if source.count(anchor) != 1:
        raise SystemExit(f"Could not find import anchor for {label} in {relative}.")
    write(relative, source.replace(anchor, anchor + import_line, 1))


# 1. Turn a pasted Duper profile URI into a compact, tappable in-chat link.
# The URI payload stays URL-safe base64; tapping it opens the sender's profile
# through the existing profile sheet, where the recipient can add them.
markdown = "shared/src/commonMain/kotlin/chat/stoat/composables/markdown/prose/ChatMarkdown.kt"
add_import(
    markdown,
    "import chat.stoat.api.StoatAPI\n",
    "import chat.stoat.api.internals.UserQR\n",
    "Duper profile-link QR decoder",
)

link_helper = r'''private val duperProfileUriPattern =
    Regex("""(?<![\w<(\[])duper://qr\?[A-Za-z0-9_-]+={0,2}""")

private fun linkifyDuperProfileUris(content: String): String {
    var inFence = false
    return content.split('\n').joinToString("\n") { line ->
        val trimmed = line.trimStart()
        val opensOrClosesFence =
            trimmed.startsWith(96.toChar().toString().repeat(3)) || trimmed.startsWith("~~~")
        if (opensOrClosesFence) {
            inFence = !inFence
            line
        } else if (inFence) {
            line
        } else {
            duperProfileUriPattern.replace(line) { match ->
                "[Abrir perfil en Duper](${match.value})"
            }
        }
    }
}

'''
helper_marker = "@Composable\nfun ChatMarkdown(\n    content: String,"
source = read(markdown)
if link_helper not in source:
    if source.count(helper_marker) != 1:
        raise SystemExit("Could not find ChatMarkdown content overload for profile-link support.")
    source = source.replace(helper_marker, link_helper + helper_marker, 1)
    write(markdown, source)

replace_once(
    markdown,
    "    val processed = remember(content) { easyLineBreaks(content) }\n",
    "    val processed = remember(content) { easyLineBreaks(linkifyDuperProfileUris(content)) }\n",
    "make Duper profile URIs clickable in messages",
)

uri_marker = '''                when {
                    uri.startsWith("stoat-user://") -> {'''
uri_replacement = '''                when {
                    uri.startsWith("duper://qr?") -> {
                        val sharedProfile = UserQR.fromUri(uri)
                        if (sharedProfile != null) {
                            scope.launch { actions.openUser(sharedProfile.id, serverId) }
                        } else {
                            toaster.show(linkTypeNoIntentText)
                        }
                    }

                    uri.startsWith("stoat-user://") -> {'''
replace_once(
    markdown,
    uri_marker,
    uri_replacement,
    "open Duper profile links from the in-chat Markdown handler",
)

# 2. The backend and Embed.kt already normalize LF/CRLF and escaped \\n.
# Render each embed description line as a separate Markdown paragraph as a
# final fallback so the mobile Markdown renderer cannot collapse soft breaks.
embed = "shared/src/commonMain/kotlin/chat/stoat/composables/chat/Embed.kt"
replace_once(
    embed,
    "                content = normalizeEmbedLineBreaks(embed.description!!),\n",
    "                content = normalizeEmbedLineBreaks(embed.description!!).replace(\"\\n\", \"\\n\\n\"),\n",
    "force visible line breaks in embed descriptions",
)

# 3. Reuse the same Android package icon renderer in profile activity cards.
profile = "shared/src/commonMain/kotlin/chat/stoat/sheets/GameActivityProfileSection.kt"
add_import(
    profile,
    "import androidx.compose.foundation.layout.heightIn\n",
    "import androidx.compose.foundation.layout.size\n",
    "profile game icon size",
)
add_import(
    profile,
    "import chat.stoat.api.StoatAPI\n",
    "import chat.stoat.screens.chat.views.GameAppIcon\n",
    "profile game icon component",
)
replace_once(
    profile,
    '                Text(current.gameName, style = MaterialTheme.typography.titleMedium)\n',
    '''                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    GameAppIcon(
                        packageName = current.packageName,
                        gameName = current.gameName,
                        modifier = Modifier.size(38.dp),
                    )
                    Text(
                        current.gameName,
                        style = MaterialTheme.typography.titleMedium,
                        modifier = Modifier.weight(1f),
                    )
                }
''',
    "show the actual game icon in user profiles",
)

# The friend stories row is generated before GameAppIcon.kt and patched by
# apply-duper-game-icons.py. Fail early if that required icon patch regresses.
stories = read(
    "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/FriendGameStoriesRow.kt"
)
if "GameAppIcon(" not in stories:
    raise SystemExit("Friend game stories are missing the GameAppIcon component.")

print(
    "Duper final polish applied: tappable profile links, preserved embed line breaks, "
    "and game icons in friend stories and profile activity."
)
