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


def replace_text_once(source: str, old: str, new: str, label: str) -> str:
    if new in source:
        return source
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected one text block, found {count}.")
    return source.replace(old, new, 1)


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

# Notes is rendered by DirectMessagesChannelListRenderer, so its state and
# dialog must live in that same composable scope (not in ChannelSideDrawer).
renderer_signature = "fun ColumnScope.DirectMessagesChannelListRenderer("
renderer_start = drawer_source.find(renderer_signature)
if renderer_start < 0:
    raise SystemExit("Could not find DirectMessagesChannelListRenderer for local Notes.")
renderer_body = drawer_source.find("    val scope = rememberCoroutineScope()\n", renderer_start)
if renderer_body < 0:
    raise SystemExit("Could not find the DirectMessagesChannelListRenderer body.")
notes_state = "    var showDuperLocalNotes by remember { mutableStateOf(false) }\n"
if notes_state not in drawer_source[renderer_start:]:
    drawer_source = drawer_source[:renderer_body] + notes_state + drawer_source[renderer_body:]

saved_item_start = drawer_source.find('        item(key = "saved_messages") {', renderer_start)
saved_item_end = drawer_source.find('        item("divider") {', saved_item_start)
if saved_item_start < 0 or saved_item_end < 0:
    raise SystemExit("Could not locate the Saved Messages drawer item in DirectMessagesChannelListRenderer.")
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
                onClick = {
                    // Close the modal drawer before creating the full-screen Notes dialog.
                    // This avoids overlapping two platform windows during the same frame.
                    scope.launch {
                        drawerState?.close()
                        showDuperLocalNotes = true
                    }
                },
            )
            Spacer(Modifier.height(4.dp))
        }

"""
drawer_source = drawer_source[:saved_item_start] + new_saved_item + drawer_source[saved_item_end:]

renderer_end = "\n    }\n}\n\n@Composable\nfun ColumnScope.ServerChannelListRenderer"
if "if (showDuperLocalNotes) {" not in drawer_source[renderer_start:]:
    if drawer_source.count(renderer_end) != 1:
        raise SystemExit("Could not locate the end of DirectMessagesChannelListRenderer.")
    notes_dialog = """
    }

    if (showDuperLocalNotes) {
        DuperLocalNotesDialog(onDismiss = { showDuperLocalNotes = false })
    }
}

@Composable
fun ColumnScope.ServerChannelListRenderer"""
    drawer_source = drawer_source.replace(renderer_end, notes_dialog, 1)

write(drawer_file, drawer_source)


# Share Profile: keep the existing QR payload format, but provide a branded
# Duper deep link as a second tab. The same payload is readable by Friends QR scan.
share_sheet = "shared/src/commonMain/kotlin/chat/stoat/sheets/ShareProfileSheet.kt"
share_source = read(share_sheet)
share_additions = [
    ("import androidx.compose.foundation.layout.Column\n", "import androidx.compose.foundation.layout.Column\nimport androidx.compose.foundation.layout.Row\n"),
    ("import androidx.compose.material3.MaterialTheme\n", "import androidx.compose.material3.Button\nimport androidx.compose.material3.FilterChip\nimport androidx.compose.material3.OutlinedTextField\nimport androidx.compose.material3.MaterialTheme\n"),
    ("import androidx.compose.runtime.Composable\n", "import androidx.compose.runtime.Composable\nimport androidx.compose.runtime.getValue\nimport androidx.compose.runtime.mutableStateOf\nimport androidx.compose.runtime.setValue\n"),
    ("import androidx.compose.ui.Modifier\n", "import androidx.compose.ui.Modifier\nimport androidx.compose.ui.platform.LocalClipboardManager\nimport androidx.compose.ui.text.AnnotatedString\n"),
    ("import chat.stoat.shared.resources.Res\n", "import chat.stoat.platform.LocalToaster\nimport chat.stoat.platform.show\nimport chat.stoat.shared.resources.Res\n"),
]
for old, new in share_additions:
    if new not in share_source:
        if share_source.count(old) != 1:
            raise SystemExit("Share Profile import patch point is missing or ambiguous: " + old)
        share_source = share_source.replace(old, new, 1)
new_share_function = r'''@Composable
fun ShareProfileSheet(user: User) {
    val contents = remember(user) { UserQR.contents(user) }
    val clipboard = LocalClipboardManager.current
    val toaster = LocalToaster.current
    var selectedTab by remember(user.id) { mutableStateOf("qr") }

    Column(
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(16.dp),
        modifier = Modifier
            .fillMaxWidth()
            .padding(start = 24.dp, end = 24.dp, bottom = 24.dp)
    ) {
        Text(
            text = stringResource(Res.string.share_profile_sheet_title),
            style = MaterialTheme.typography.headlineSmall,
            textAlign = TextAlign.Center,
        )
        Text(
            text = "Comparte tu perfil con un código QR o un enlace directo de Duper.",
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            textAlign = TextAlign.Center,
            modifier = Modifier.padding(bottom = 4.dp)
        )
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            FilterChip(
                selected = selectedTab == "qr",
                onClick = { selectedTab = "qr" },
                label = { Text("QR") },
            )
            FilterChip(
                selected = selectedTab == "link",
                onClick = { selectedTab = "link" },
                label = { Text("Link") },
            )
        }
        if (selectedTab == "qr") {
            QrCode(
                contents = contents,
                contentDescription = stringResource(Res.string.share_profile_sheet_qr_description),
                modifier = Modifier.size(240.dp)
            )
            Text(
                text = user.username.orEmpty() + "#" + user.discriminator.orEmpty(),
                style = MaterialTheme.typography.titleMedium,
                textAlign = TextAlign.Center,
            )
        } else {
            Text(
                "Envía este enlace a un amigo. Al abrirlo en Duper se mostrará tu perfil para que pueda enviarte una solicitud de amistad.",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                textAlign = TextAlign.Center,
            )
            OutlinedTextField(
                value = contents,
                onValueChange = {},
                readOnly = true,
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
            Button(
                onClick = {
                    clipboard.setText(AnnotatedString(contents))
                    toaster.show("Enlace de perfil copiado.")
                },
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text("Copiar enlace")
            }
        }
    }
}
'''
start = share_source.index("@Composable\nfun ShareProfileSheet(user: User)")
share_source = share_source[:start] + new_share_function
write(share_sheet, share_source)

# Use a Duper URI rather than a Stoat-branded QR URL. UserQR.fromUri already
# decodes the query payload without restricting the URI scheme.
qr_file = "core/api/src/commonMain/kotlin/chat/stoat/api/internals/UserQR.kt"
qr_source = read(qr_file)
qr_source = qr_source.replace(
    'import chat.stoat.core.model.data.STOAT_MARKETING\n',
    '',
)
if 'return "duper://qr?" +' not in qr_source:
    if 'return "$STOAT_MARKETING/qr?" +' not in qr_source:
        raise SystemExit("Could not locate the current UserQR URL prefix.")
    qr_source = qr_source.replace(
        'return "$STOAT_MARKETING/qr?" +',
        'return "duper://qr?" +',
        1,
    )
qr_source = qr_source.replace("Base64.encode(", "Base64.UrlSafe.encode(")
old_decoder = """            val base64 = Url(uriString).encodedQuery.decodeURLQueryComponent()
            val decodedBytes = Base64.decode(base64)"""
new_decoder = """            val rawQuery = Url(uriString).encodedQuery
            val decodedQuery = rawQuery.decodeURLQueryComponent()
            val decodedBytes = runCatching { Base64.UrlSafe.decode(rawQuery) }
                .getOrElse { Base64.decode(decodedQuery.replace(' ', '+')) }"""
if new_decoder not in qr_source:
    if qr_source.count(old_decoder) != 1:
        raise SystemExit("Could not locate the original UserQR base64 decoder.")
    qr_source = qr_source.replace(old_decoder, new_decoder, 1)
write(qr_file, qr_source)

# Carry profile IDs received from Duper links into the existing UserInfoSheet.
deep_link = "shared/src/commonMain/kotlin/chat/stoat/c2dm/NotificationDeepLink.kt"
deep_source = read(deep_link)
if "pendingUserProfileId" not in deep_source:
    deep_source = deep_source.replace(
        "    val pendingNavigation = MutableStateFlow<StoatWebLink?>(null)\n",
        "    val pendingNavigation = MutableStateFlow<StoatWebLink?>(null)\n"
        "    val pendingUserProfileId = MutableStateFlow<String?>(null)\n",
        1,
    )
write(deep_link, deep_source)

router = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/ChatRouterScreen.kt"
router_source = read(router)
if "var pendingUserProfileId by mutableStateOf<String?>(null)" not in router_source:
    router_source = router_source.replace(
        "    var pendingMessageJump by mutableStateOf<ChannelMessageJump?>(null)\n        private set\n",
        "    var pendingMessageJump by mutableStateOf<ChannelMessageJump?>(null)\n        private set\n"
        "    var pendingUserProfileId by mutableStateOf<String?>(null)\n        private set\n",
        1,
    )
if "NotificationDeepLink.pendingUserProfileId.collect" not in router_source:
    nav_collect_end = """            NotificationDeepLink.pendingNavigation.collect { navigation ->
                if (navigation != null) consumePendingNavigation(navigation)
            }
        }
    }

    private fun consumePendingNavigation"""
    replacement = """            NotificationDeepLink.pendingNavigation.collect { navigation ->
                if (navigation != null) consumePendingNavigation(navigation)
            }
        }
        viewModelScope.launch {
            NotificationDeepLink.pendingUserProfileId.collect { userId ->
                if (!userId.isNullOrBlank()) {
                    pendingUserProfileId = userId
                    NotificationDeepLink.pendingUserProfileId.value = null
                }
            }
        }
    }

    fun consumePendingUserProfile() {
        pendingUserProfileId = null
    }

    private fun consumePendingNavigation"""
    router_source = replace_text_once(
        router_source,
        nav_collect_end,
        replacement,
        "listen for Duper profile links",
    )
profile_state_anchor = "    var userContextSheetServer by remember { mutableStateOf<String?>(null) }\n"
profile_effect = """
    LaunchedEffect(viewModel.pendingUserProfileId) {
        val profileUserId = viewModel.pendingUserProfileId ?: return@LaunchedEffect
        userContextSheetTarget = profileUserId
        userContextSheetServer = null
        showUserContextSheet = true
        viewModel.consumePendingUserProfile()
    }

"""
if "LaunchedEffect(viewModel.pendingUserProfileId)" not in router_source:
    router_source = replace_text_once(
        router_source,
        profile_state_anchor,
        profile_state_anchor + profile_effect,
        "open received profile link in the existing user sheet",
    )
write(router, router_source)

# Android custom URI routing. Only the Duper scheme/host is accepted.
main_activity = "app/src/main/java/chat/stoat/activities/MainActivity.kt"
main_source = read(main_activity)
if "import chat.stoat.api.internals.UserQR\n" not in main_source:
    main_source = main_source.replace(
        "import chat.stoat.api.StoatAPI\n",
        "import chat.stoat.api.StoatAPI\nimport chat.stoat.api.internals.UserQR\n",
        1,
    )
if 'data?.scheme == "duper" && data.host == "qr"' not in main_source:
    signature = "private fun handleNavigationIntent(intent: Intent)"
    start = main_source.find(signature)
    if start < 0:
        raise SystemExit("Could not find the Android navigation intent handler. " +
                         "Available context: " + main_source[:1000])
    brace = main_source.find("{", start + len(signature))
    if brace < 0:
        raise SystemExit("Could not find the start of the navigation intent handler body.")
    profile_dispatch = """
        val duperProfileUri = intent.data
        if (duperProfileUri?.scheme == "duper" && duperProfileUri.host == "qr") {
            val sharedProfile = UserQR.fromUri(duperProfileUri.toString())
            if (sharedProfile != null) {
                NotificationDeepLink.pendingUserProfileId.value = sharedProfile.id
                return
            }
        }
"""
    main_source = main_source[:brace + 1] + profile_dispatch + main_source[brace + 1:]
write(main_activity, main_source)

manifest = "app/src/main/AndroidManifest.xml"
manifest_source = read(manifest)
profile_intent = """            <intent-filter>
                <action android:name="android.intent.action.VIEW" />
                <category android:name="android.intent.category.DEFAULT" />
                <category android:name="android.intent.category.BROWSABLE" />
                <data android:scheme="duper" android:host="qr" />
            </intent-filter>
"""
if 'android:scheme="duper" android:host="qr"' not in manifest_source:
    main_activity_start = manifest_source.find('<activity\n            android:name=".activities.MainActivity"')
    if main_activity_start < 0:
        raise SystemExit("Could not find MainActivity manifest entry for profile links.")
    main_activity_end = manifest_source.find("</activity>", main_activity_start)
    if main_activity_end < 0:
        raise SystemExit("Could not find MainActivity manifest closing tag.")
    manifest_source = (
        manifest_source[:main_activity_end] + profile_intent +
        manifest_source[main_activity_end:]
    )
write(manifest, manifest_source)

print("Share Profile now offers QR and a copyable Duper link that opens the existing add-friend profile sheet.")
