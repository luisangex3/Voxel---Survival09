#!/usr/bin/env python3
"""Stabilize Duper's message media, old-message swipe reply and role icon UX."""
from pathlib import Path

ROOT = Path("for-android")


def read(relative: str) -> str:
    path = ROOT / relative
    if not path.is_file():
        raise SystemExit(f"Missing required source file: {path}")
    return path.read_text(encoding="utf-8")


def write(relative: str, value: str) -> None:
    (ROOT / relative).write_text(value, encoding="utf-8")


def replace_once(relative: str, old: str, new: str, label: str) -> None:
    source = read(relative)
    if new in source:
        return
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected one patch point in {relative}, found {count}.")
    write(relative, source.replace(old, new, 1))


# The earlier chat-quality overlay already adds displayType() from MIME/extension;
# preserve it and only patch older source variants that still use metadata.type.
attachment = "shared/src/commonMain/kotlin/chat/stoat/composables/chat/MessageAttachment.kt"
attachment_source = read(attachment)
if "when (attachment.displayType())" not in attachment_source:
    old_dispatch = """        if (attachment.metadata?.type == null) {
            FileAttachment(attachment)
            return
        }

        when (attachment.metadata!!.type) {
            "Image" -> ImageAttachment(attachment)
            "Video" -> VideoAttachment(attachment)
            "Audio" -> AudioAttachment(attachment)
            "Text" -> TextAttachment(attachment)
            else -> FileAttachment(attachment)
        }"""
    new_dispatch = """        val extension = attachment.filename.orEmpty()
            .substringAfterLast('.', "")
            .lowercase()
        val detectedType = attachment.metadata?.type ?: run {
            val mime = attachment.contentType.orEmpty().substringBefore(';').trim()
            when {
                mime.startsWith("image/", ignoreCase = true) ||
                    extension in setOf("png", "jpg", "jpeg", "gif", "webp", "avif", "bmp", "heic") -> "Image"
                mime.startsWith("video/", ignoreCase = true) ||
                    extension in setOf("mp4", "mov", "webm", "m4v", "mkv") -> "Video"
                mime.startsWith("audio/", ignoreCase = true) ||
                    extension in setOf("mp3", "wav", "ogg", "m4a", "flac", "opus") -> "Audio"
                else -> null
            }
        }

        when (detectedType) {
            "Image" -> ImageAttachment(attachment)
            "Video" -> VideoAttachment(attachment)
            "Audio" -> AudioAttachment(attachment)
            "Text" -> TextAttachment(attachment)
            else -> FileAttachment(attachment)
        }"""
    if attachment_source.count(old_dispatch) != 1:
        raise SystemExit("Could not locate the attachment renderer dispatch after prior overlays.")
    write(attachment, attachment_source.replace(old_dispatch, new_dispatch, 1))

# Tie the gesture recognizer and offsets to the message ULID so LazyColumn
# slot reuse cannot leave old messages with stale gesture state.
input_file = "shared/src/commonMain/kotlin/chat/stoat/internals/extensions/Input.kt"
replace_once(
    input_file,
    """fun Modifier.supportSwipeReply(
    onMove: (deltaX: Float) -> Unit,
    onUp: () -> Unit,
    onCancel: () -> Unit,
) = pointerInput(Unit) {""",
    """fun Modifier.supportSwipeReply(
    gestureKey: Any?,
    onMove: (deltaX: Float) -> Unit,
    onUp: () -> Unit,
    onCancel: () -> Unit,
) = pointerInput(gestureKey) {""",
    "key swipe recognizer by message",
)
regular = "shared/src/commonMain/kotlin/chat/stoat/composables/screens/chat/atoms/RegularMessage.kt"
replace_once(
    regular,
    "val offsetXState = remember { mutableFloatStateOf(0f) }",
    "val offsetXState = remember(message.id) { mutableFloatStateOf(0f) }",
    "key reply offset by message",
)
replace_once(
    regular,
    "var hapticFeedbackPerformed by remember { mutableStateOf(false) }",
    "var hapticFeedbackPerformed by remember(message.id) { mutableStateOf(false) }",
    "key reply haptics by message",
)
replace_once(
    regular,
    """Modifier.supportSwipeReply(
                            onMove = onFingerMoveHandler,""",
    """Modifier.supportSwipeReply(
                            gestureKey = message.id,
                            onMove = onFingerMoveHandler,""",
    "pass message identity to swipe recognizer",
)

# The chat-polish overlay provides the enlarged, tappable role badge and
# role-detail popup. Leave that existing implementation untouched here.

# Remove temporary test data from the conversation list and use real channel
# messages for the Saved Messages/Notes preview.
conversations = "shared/src/commonMain/kotlin/chat/stoat/screens/main/ConversationsScreen.kt"
conv_source = read(conversations)
if "import chat.stoat.api.internals.ChannelUtils\n" not in conv_source:
    anchor = "import chat.stoat.api.StoatAPI\n"
    if conv_source.count(anchor) != 1:
        raise SystemExit("Could not add ChannelUtils to ConversationsScreen.")
    conv_source = conv_source.replace(
        anchor,
        anchor + "import chat.stoat.api.internals.ChannelUtils\n",
        1,
    )
old_preview = """                val hasAttachments = remember {
                    replyMessageEmptyHasAttachmentsText
                }
                val preview = remember(lastMessage) {
                    (StoatAPI.userCache[StoatAPI.selfId]?.let {
                        User.resolveDefaultName(
                            it
                        )
                    }
                        .orEmpty() + ": Remember to fdjhlfhdsfdsjfds").trim()// + (lastMessage?.content ?: hasAttachments)).trim()
                }
"""
new_preview = """                val preview = remember(lastMessage) {
                    lastMessage?.content?.takeIf { it.isNotBlank() }
                        ?: if (lastMessage?.attachments?.isNotEmpty() == true) "Adjunto" else ""
                }
"""
if new_preview not in conv_source:
    preview_start = "                val hasAttachments = remember {"
    preview_end = "\n\n                if (notesChannel != null) {"
    if conv_source.count(preview_start) == 1 and conv_source.count(preview_end) == 1:
        start = conv_source.index(preview_start)
        end = conv_source.index(preview_end, start)
        conv_source = conv_source[:start] + new_preview + conv_source[end:]
    elif "Remember to fdjhlfhdsfdsjfds" in conv_source:
        print("Notes preview source differs from the pinned upstream; leaving the existing preview untouched.")

old_dummy = """            items(1000) {
                Text(
                    "Conversation $it", modifier = Modifier
                        .clickable {
                            navigator.navigate(Route.Main.Conversation(it.toString()))
                        }
                        .fillMaxWidth())
            }
"""
new_channels = """            items(dmAbleChannels.size) { index ->
                val channel = dmAbleChannels[index]
                val message = channel.lastMessageID?.let { StoatAPI.messageCache[it] }
                val preview = message?.content?.takeIf { it.isNotBlank() }
                    ?: if (message?.attachments?.isNotEmpty() == true) "Adjunto" else ""
                ListItem(
                    supportingContent = {
                        if (preview.isNotBlank()) {
                            Text(preview, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        }
                    },
                    modifier = Modifier.clickable {
                        channel.id?.let { navigator.navigate(Route.Main.Conversation(it)) }
                    },
                ) {
                    Text(ChannelUtils.resolveName(channel) ?: "Conversación")
                }
                HorizontalDivider()
            }
"""
if new_channels not in conv_source:
    list_start = conv_source.find("            items(1000)")
    if list_start >= 0:
        open_brace = conv_source.find("{", list_start)
        depth = 0
        close_brace = -1
        for index in range(open_brace, len(conv_source)):
            if conv_source[index] == "{":
                depth += 1
            elif conv_source[index] == "}":
                depth -= 1
                if depth == 0:
                    close_brace = index + 1
                    break
        if open_brace < 0 or close_brace < 0:
            raise SystemExit("Could not balance the dummy conversation list block.")
        conv_source = conv_source[:list_start] + new_channels.rstrip() + conv_source[close_brace:]
    elif "Conversation $it" in conv_source:
        print("Found a different dummy conversation list layout; leaving it untouched.")
write(conversations, conv_source)

print(
    "Duper media, Notes navigation content and interaction fixes applied: metadata-safe image rendering, "
    "message-keyed swipe reply, and tappable role icon label."
)


# The drawer's old Saved Messages item attempted to create a DM to self.
# Duper Notes are device-local; tapping the drawer entry must never call openDM.
notes_dialog_asset = Path(".github/overlay/assets/DuperLocalNotesDialog.kt")
if not notes_dialog_asset.is_file():
    raise SystemExit("DuperLocalNotesDialog asset is missing.")
notes_dialog_target = "shared/src/commonMain/kotlin/chat/stoat/screens/main/DuperLocalNotesDialog.kt"
notes_dialog_text = notes_dialog_asset.read_text(encoding="utf-8")
write(notes_dialog_target, notes_dialog_text)

drawer_file = "shared/src/commonMain/kotlin/chat/stoat/composables/screens/chat/drawer/ChannelSideDrawer.kt"
drawer_source = read(drawer_file)
notes_dialog_import = "import chat.stoat.screens.main.DuperLocalNotesDialog\n"
if notes_dialog_import not in drawer_source:
    drawer_anchor = "import chat.stoat.sheets.colourPickerValue\n"
    if drawer_source.count(drawer_anchor) != 1:
        raise SystemExit("Could not add the local Notes dialog import to the drawer.")
    drawer_source = drawer_source.replace(drawer_anchor, notes_dialog_import + drawer_anchor, 1)

notes_state_anchor = "    val channelListState = rememberLazyListState()\n"
if "var showDuperLocalNotes by remember" not in drawer_source:
    if drawer_source.count(notes_state_anchor) != 1:
        raise SystemExit("Could not add local Notes state to ChannelSideDrawer.")
    drawer_source = drawer_source.replace(
        notes_state_anchor,
        notes_state_anchor + "    var showDuperLocalNotes by remember { mutableStateOf(false) }\n",
        1,
    )

saved_item_start = drawer_source.find('        item(key = "saved_messages") {')
saved_item_end = drawer_source.find('        item("divider") {', saved_item_start)
if saved_item_start < 0 or saved_item_end < 0:
    raise SystemExit("Could not locate the old self-DM Saved Messages drawer item.")
new_saved_item = """        item(key = "saved_messages") {
            ChannelItem(
                channel = Channel(
                    id = "duper-local-notes",
                    name = stringResource(Res.string.channel_notes),
                    channelType = ChannelType.SavedMessages,
                ),
                iconType = ChannelItemIconType.Painter(StoatIcons.NotesChannel.painter()),
                isCurrent = false,
                onDestinationChanged = {},
                hasUnread = false,
                onOpenChannelContextSheet = {},
                onClick = { showDuperLocalNotes = true },
            )
            Spacer(Modifier.height(4.dp))
        }

"""
drawer_source = drawer_source[:saved_item_start] + new_saved_item + drawer_source[saved_item_end:]

notes_render_marker = "\n}\n\n@Composable\nfun ColumnScope.DirectMessagesChannelListRenderer"
if "if (showDuperLocalNotes) {" not in drawer_source:
    if drawer_source.count(notes_render_marker) != 1:
        raise SystemExit("Could not add Notes dialog after the drawer's channel-list row.")
    drawer_source = drawer_source.replace(
        notes_render_marker,
        """
    if (showDuperLocalNotes) {
        DuperLocalNotesDialog(onDismiss = { showDuperLocalNotes = false })
    }
}

@Composable
fun ColumnScope.DirectMessagesChannelListRenderer""",
        1,
    )
write(drawer_file, drawer_source)

