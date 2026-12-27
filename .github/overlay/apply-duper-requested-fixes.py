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


# File servers can omit metadata.type for valid image uploads.
attachment = "shared/src/commonMain/kotlin/chat/stoat/composables/chat/MessageAttachment.kt"
replace_once(
    attachment,
    """        if (attachment.metadata?.type == null) {
            FileAttachment(attachment)
            return
        }

        when (attachment.metadata!!.type) {
            "Image" -> ImageAttachment(attachment)
            "Video" -> VideoAttachment(attachment)
            "Audio" -> AudioAttachment(attachment)
            "Text" -> TextAttachment(attachment)
            else -> FileAttachment(attachment)
        }""",
    """        val extension = attachment.filename.orEmpty()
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
        }""",
    "detect attachments without metadata",
)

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

# Keep the custom role image, and show its actual role name on tap.
message = "shared/src/commonMain/kotlin/chat/stoat/composables/chat/Message.kt"
source = read(message)
for import_line in [
    "import androidx.compose.material3.DropdownMenu\n",
    "import androidx.compose.material3.DropdownMenuItem\n",
]:
    if import_line not in source:
        anchor = "import androidx.compose.material3.CircularProgressIndicator\n"
        if source.count(anchor) != 1:
            raise SystemExit("Could not find Message.kt Material3 import insertion point.")
        source = source.replace(anchor, anchor + import_line, 1)
write(message, source)

old_helper = """@Composable
fun authorRoleIcon(message: MessageSchema): AutumnResource? {
    val serverId = StoatAPI.channelCache[message.channel]?.server ?: return null

    val highestRole = message.author?.let {
        Roles.resolveHighestRole(serverId, it)
    } ?: return null

    return highestRole.icon
}
"""
new_helper = old_helper + """
@Composable
fun authorRoleName(message: MessageSchema): String? {
    val serverId = StoatAPI.channelCache[message.channel]?.server ?: return null
    val highestRole = message.author?.let {
        Roles.resolveHighestRole(serverId, it)
    } ?: return null
    return highestRole.name?.takeIf { it.isNotBlank() }
}
"""
replace_once(message, old_helper, new_helper, "resolve role label for popup")

old_role = """                                val roleIcon = authorRoleIcon(message)
                                if (roleIcon != null) {
                                    Spacer(modifier = Modifier.width(4.dp))

                                    RemoteImage(
                                        url = "$STOAT_FILES/icons/\${roleIcon.id}",
                                        contentScale = ContentScale.Fit,
                                        description = null,
                                        modifier = Modifier
                                            .size(16.dp)
                                    )
                                }
"""
new_role = """                                val roleIcon = authorRoleIcon(message)
                                if (roleIcon != null) {
                                    val roleName = authorRoleName(message)
                                    var roleNameExpanded by remember(message.id, roleIcon.id) {
                                        mutableStateOf(false)
                                    }
                                    Spacer(modifier = Modifier.width(4.dp))
                                    Box {
                                        RemoteImage(
                                            url = "$STOAT_FILES/icons/\${roleIcon.id}",
                                            contentScale = ContentScale.Fit,
                                            description = roleName ?: "Rol",
                                            modifier = Modifier
                                                .size(16.dp)
                                                .clickable { roleNameExpanded = true }
                                        )
                                        DropdownMenu(
                                            expanded = roleNameExpanded,
                                            onDismissRequest = { roleNameExpanded = false },
                                        ) {
                                            DropdownMenuItem(
                                                text = { Text(roleName ?: "Rol") },
                                                onClick = { roleNameExpanded = false },
                                            )
                                        }
                                    }
                                }
"""
replace_once(message, old_role, new_role, "make role icon open its name")



# The conversations page carried a temporary fake preview and 1,000 dummy
# conversation rows. Replace those with actual cached DMs and the saved-notes
# message so the Notes entry never navigates into a fabricated channel ID.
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
    if conv_source.count(old_preview) != 1:
        raise SystemExit("Could not locate the temporary Notes preview in ConversationsScreen.")
    conv_source = conv_source.replace(old_preview, new_preview, 1)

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
    if conv_source.count(old_dummy) != 1:
        raise SystemExit("Could not locate the temporary dummy conversation list.")
    conv_source = conv_source.replace(old_dummy, new_channels, 1)
write(conversations, conv_source)

print(
    "Duper media, Notes navigation content and interaction fixes applied: MIME-based image detection, "
    "message-keyed swipe reply, and tappable role icon label."
)
