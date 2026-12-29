from pathlib import Path

ROOT = Path("for-android")


def replace_once(relative_path: str, old: str, new: str) -> None:
    path = ROOT / relative_path
    source = path.read_text(encoding="utf-8")
    if new in source:
        return
    count = source.count(old)
    if count != 1:
        raise SystemExit(
            f"Expected one patch point in {relative_path}, found {count}; "
            "refusing a partial patch."
        )
    path.write_text(source.replace(old, new, 1), encoding="utf-8")



def replace_all(relative_path: str, old: str, new: str, expected_count: int) -> None:
    path = ROOT / relative_path
    source = path.read_text(encoding="utf-8")
    if new in source and old not in source:
        return
    count = source.count(old)
    if count != expected_count:
        raise SystemExit(
            f"Expected {expected_count} patch points in {relative_path}, found {count}; "
            "refusing a partial patch."
        )
    path.write_text(source.replace(old, new), encoding="utf-8")

def replace_block(relative_path: str, start_marker: str, end_marker: str, replacement: str) -> None:
    path = ROOT / relative_path
    source = path.read_text(encoding="utf-8")
    if replacement.strip() and replacement.strip() in source:
        return
    start = source.find(start_marker)
    if start < 0 or source.find(start_marker, start + len(start_marker)) >= 0:
        raise SystemExit(f"Could not uniquely locate block start in {relative_path}.")
    end = source.find(end_marker, start + len(start_marker))
    if end < 0:
        raise SystemExit(f"Could not locate block end in {relative_path}.")
    path.write_text(source[:start] + replacement + source[end:], encoding="utf-8")


# 1) The plus menu keeps file upload, polls and embeds. Remove the separate
# slash button; slash-command actions are opened by typing "/" in the field.
field = "shared/src/commonMain/kotlin/chat/stoat/composables/chat/MessageField.kt"
replace_block(
    field,
    "                    AnimatedVisibility(visible = serverId != null && !editMode && !disabled) {",
    "                    val colourScheme = MaterialTheme.colorScheme",
    "",
)
replace_once(
    field,
    "    LaunchedEffect(editMode) {\n",
    """    LaunchedEffect(textFieldState.text) {
        val cursor = textFieldState.selection.max
        val lastWord = textFieldState.lastWord()
        if (
            lastWord == "/" &&
            serverId != null &&
            !editMode &&
            !disabled &&
            !moderationDialogOpen
        ) {
            moderationDialogOpen = true
            val start = textFieldState.text.substring(0, cursor).lastWordStartsAt()
            textFieldState.edit {
                replace(if (start < 0) 0 else start + 1, cursor, "")
            }
        }
    }

    LaunchedEffect(editMode) {
""",
)

# 2) Replace manual hex input with a compact, tap-to-select embed palette.
replace_once(
    field,
    """                    OutlinedTextField(
                        value = embedColour,
                        onValueChange = { embedColour = it.take(7) },
                        label = { Text("Color hexadecimal") },
                        modifier = Modifier.fillMaxWidth(),
                        singleLine = true,
                    )
""",
    """                    Text("Color del embed", style = MaterialTheme.typography.labelMedium)
                    Row(
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        listOf(
                            "#8B5CF6" to Color(0xFF8B5CF6),
                            "#5865F2" to Color(0xFF5865F2),
                            "#3B82F6" to Color(0xFF3B82F6),
                            "#14B8A6" to Color(0xFF14B8A6),
                            "#22C55E" to Color(0xFF22C55E),
                            "#EAB308" to Color(0xFFEAB308),
                            "#F97316" to Color(0xFFF97316),
                            "#EF4444" to Color(0xFFEF4444),
                            "#EC4899" to Color(0xFFEC4899),
                            "#64748B" to Color(0xFF64748B),
                        ).forEach { (hex, swatch) ->
                            Box(
                                modifier = Modifier
                                    .size(30.dp)
                                    .clip(CircleShape)
                                    .background(swatch)
                                    .clickable { embedColour = hex },
                                contentAlignment = Alignment.Center,
                            ) {
                                if (embedColour.equals(hex, ignoreCase = true)) {
                                    Text("✓", color = Color.White)
                                }
                            }
                        }
                    }
""",
)

# 3) Fetch a server's complete member list once in the background so @ can
# search offline users as well as the small subset already present in chat.
members = "core/api/src/commonMain/kotlin/chat/stoat/api/internals/Members.kt"
replace_once(
    members,
    "    private val memberCache = mutableStateMapOf<String, SnapshotStateMap<String, Member>>()\n",
    "    private val memberCache = mutableStateMapOf<String, SnapshotStateMap<String, Member>>()\n"
    "    private val completeMemberServers = mutableSetOf<String>()\n",
)
replace_once(
    members,
    "    fun removeServer(serverId: String) {\n        memberCache.remove(serverId)\n    }\n",
    "    fun getMembers(serverId: String): List<Member> =\n"
    "        memberCache[serverId]?.values?.toList().orEmpty()\n\n"
    "    fun hasCompleteMemberList(serverId: String): Boolean =\n"
    "        serverId in completeMemberServers\n\n"
    "    fun markMemberListComplete(serverId: String) {\n"
    "        completeMemberServers.add(serverId)\n"
    "    }\n\n"
    "    fun removeServer(serverId: String) {\n"
    "        memberCache.remove(serverId)\n"
    "        completeMemberServers.remove(serverId)\n"
    "    }\n",
)
replace_once(
    members,
    "    fun clear() {\n        memberCache.clear()\n    }\n",
    "    fun clear() {\n        memberCache.clear()\n        completeMemberServers.clear()\n    }\n",
)

server_api = "core/api/src/commonMain/kotlin/chat/stoat/api/routes/server/Server.kt"
replace_once(
    server_api,
    "    membersResponse.users.forEach { user ->\n        user.id?.let { StoatAPI.userCache.getOrPut(it) { user } }\n    }\n\n    return membersResponse\n",
    "    membersResponse.users.forEach { user ->\n        user.id?.let { StoatAPI.userCache.getOrPut(it) { user } }\n    }\n    if (includeOffline) {\n        StoatAPI.members.markMemberListComplete(serverId)\n    }\n\n    return membersResponse\n",
)

channel_vm = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/channel/ChannelScreenViewModel.kt"
replace_once(
    channel_vm,
    "import chat.stoat.api.routes.server.fetchMember\n",
    "import chat.stoat.api.routes.server.fetchMember\n"
    "import chat.stoat.api.routes.server.fetchMembers\n",
)
replace_once(
    channel_vm,
    "        this.channelServerId = StoatAPI.channelCache[id]?.server\n",
    "        this.channelServerId = StoatAPI.channelCache[id]?.server\n"
    "        val memberServerId = this.channelServerId\n"
    "        if (memberServerId != null && !StoatAPI.members.hasCompleteMemberList(memberServerId)) {\n"
    "            viewModelScope.launch {\n"
    "                try {\n"
    "                    fetchMembers(memberServerId, includeOffline = true)\n"
    "                } catch (e: CancellationException) {\n"
    "                    throw e\n"
    "                } catch (e: Exception) {\n"
    "                    Logger.withTag(\"ChannelScreenViewModel\").w(e) {\n"
    "                        \"Could not preload the full member list for $memberServerId\"\n"
    "                    }\n"
    "                }\n"
    "            }\n"
    "        }\n",
)

autocomplete = "shared/src/commonMain/kotlin/chat/stoat/internals/Autocomplete.kt"
replace_block(
    autocomplete,
    "                if (serverId == null) return emptyList()\n",
    "                (allUsers.map {\n",
    """                if (serverId == null) return emptyList()
                if (query.length > 64) return emptyList()

                val roles =
                    if (query.length >= 2 && selfPermissions has PermissionBit.MentionRoles) {
                        StoatAPI.serverCache[serverId]?.roles ?: emptyMap()
                    } else {
                        emptyMap()
                    }

                val allUsers = StoatAPI.members.getMembers(serverId)
                    .mapNotNull { serverMember ->
                        val userId = serverMember.id?.user ?: return@mapNotNull null
                        val user = StoatAPI.userCache[userId] ?: return@mapNotNull null
                        val searchableNames = listOf(
                            serverMember.nickname.orEmpty(),
                            user.displayName.orEmpty(),
                            user.username.orEmpty(),
                        )
                        if (
                            query.isNotBlank() &&
                            searchableNames.none { it.contains(query, ignoreCase = true) }
                        ) {
                            return@mapNotNull null
                        }
                        serverMember to user
                    }
                    .distinctBy { it.first.id?.user }
                    .sortedWith(
                        compareBy<Pair<chat.stoat.core.model.schemas.Member, chat.stoat.core.model.schemas.User>>(
                            { (member, user) ->
                                if (
                                    query.isBlank() ||
                                    member.nickname?.startsWith(query, ignoreCase = true) == true ||
                                    user.displayName?.startsWith(query, ignoreCase = true) == true ||
                                    user.username?.startsWith(query, ignoreCase = true) == true
                                ) 0 else 1
                            },
                            { it.second.username.orEmpty().lowercase() },
                        )
                    )
                    .take(40)

                val rolesByName =
                    roles.filter { it.value.name?.contains(query, ignoreCase = true) == true }
                        .map { it.value to it.key }

""",
)

# 4) If the phone loses validated Internet, don't keep displaying cached users as
# online while the local realtime connection is unavailable.
avatar = "shared/src/commonMain/kotlin/chat/stoat/composables/generic/UserAvatar.kt"
replace_once(
    avatar,
    "import chat.stoat.api.settings.LoadedSettings\n",
    "import chat.stoat.api.settings.LoadedSettings\n"
    "import chat.stoat.api.realtime.DisconnectionState\n"
    "import chat.stoat.api.realtime.RealtimeSocket\n",
)
replace_once(
    avatar,
    "    if (!online) return Presence.Offline\n",
    "    if (!online || RealtimeSocket.disconnectionState != DisconnectionState.Connected) {\n"
    "        return Presence.Offline\n"
    "    }\n",
)

monitor = "core/api/src/androidMain/kotlin/chat/stoat/api/realtime/RealtimeConnectionMonitor.kt"
replace_once(
    monitor,
    """                if (validatedNetwork == network) {
                    validatedNetwork = null
                    reconnectWhenValidated = hasSeenValidatedNetwork
                }
""",
    """                if (validatedNetwork == network) {
                    validatedNetwork = null
                    reconnectWhenValidated = hasSeenValidatedNetwork
                    RealtimeSocket.updateDisconnectionState(DisconnectionState.Disconnected)
                }
""",
)
replace_once(
    monitor,
    """            if (validatedNetwork == network) {
                validatedNetwork = null
                reconnectWhenValidated = hasSeenValidatedNetwork
            }
""",
    """            if (validatedNetwork == network) {
                validatedNetwork = null
                reconnectWhenValidated = hasSeenValidatedNetwork
                RealtimeSocket.updateDisconnectionState(DisconnectionState.Disconnected)
            }
""",
)

# 5) Community banners and icons use much smaller CDN derivatives, so they
# download faster on mobile data and lower-end phones.
discover = "shared/src/commonMain/kotlin/chat/stoat/screens/services/DiscoverScreen.kt"
replace_all(
    discover,
    "width=960&height=360&quality=78&resize=cover",
    "width=640&height=240&quality=58&resize=cover",
    expected_count=2,
)
replace_once(
    discover,
    "width=144&height=144&quality=76&resize=cover",
    "width=96&height=96&quality=62&resize=cover",
)

# 6) Render images by MIME type even when Autumn omitted metadata.type.
# Also tolerate absent dimensions and hide misleading '0 B' sizes.
attachment = "shared/src/commonMain/kotlin/chat/stoat/composables/chat/MessageAttachment.kt"
replace_once(
    attachment,
    "private fun AutumnResource.fileIcon() = attachmentIcon(filename, contentType, metadata?.type)\n",
    """private fun AutumnResource.fileIcon() = attachmentIcon(filename, contentType, displayType())

private fun AutumnResource.displayType(): String? =
    metadata?.type ?: when {
        contentType?.startsWith("image/", ignoreCase = true) == true -> "Image"
        contentType?.startsWith("video/", ignoreCase = true) == true -> "Video"
        contentType?.startsWith("audio/", ignoreCase = true) == true -> "Audio"
        contentType?.startsWith("text/", ignoreCase = true) == true -> "Text"
        filename?.substringAfterLast('.', "")?.lowercase() in
            setOf("png", "jpg", "jpeg", "gif", "webp", "avif", "bmp") -> "Image"
        filename?.substringAfterLast('.', "")?.lowercase() in
            setOf("mp4", "webm", "mov", "m4v") -> "Video"
        else -> null
    }
""",
)
replace_once(
    attachment,
    """                Text(
                    text = shortFileSize(attachment.size ?: 0),
                    maxLines = 1,
                    color = LocalContentColor.current.copy(alpha = 0.7f),
                    fontWeight = FontWeight.Normal
                )
""",
    """                attachment.size?.takeIf { it > 0L }?.let { size ->
                    Text(
                        text = shortFileSize(size),
                        maxLines = 1,
                        color = LocalContentColor.current.copy(alpha = 0.7f),
                        fontWeight = FontWeight.Normal
                    )
                }
""",
)
replace_block(
    attachment,
    "@Composable\nfun ImageAttachment(attachment: AutumnResource) {",
    "@Composable\nfun VideoPlayButton()",
    """@Composable
fun ImageAttachment(attachment: AutumnResource) {
    val url = STOAT_FILES + "/attachments/" + (attachment.id ?: "") + "/" +
        (attachment.filename ?: "")
    var spoilerShown by remember { mutableStateOf(false) }
    val isSpoiler = attachment.filename?.startsWith("SPOILER_") == true
    val safeWidth = attachment.metadata?.width?.takeIf { it > 0L }?.toInt()
    val safeHeight = attachment.metadata?.height?.takeIf { it > 0L }?.toInt()
    val imageAspectRatio = if (safeWidth != null && safeHeight != null) {
        safeWidth.toFloat() / safeHeight.toFloat()
    } else {
        1f
    }

    BoxWithConstraints {
        val imageWidth = safeWidth?.toFloat()?.dp?.let { minOf(it, maxWidth) } ?: maxWidth
        RemoteImage(
            url = url,
            contentScale = ContentScale.Fit,
            modifier = Modifier
                .width(imageWidth)
                .aspectRatio(imageAspectRatio),
            description = attachment.filename ?: "Image",
            blurred = isSpoiler && !spoilerShown
        )
        if (isSpoiler && !spoilerShown) {
            Box(
                modifier = Modifier
                    .width(imageWidth)
                    .aspectRatio(imageAspectRatio)
                    .clickable { spoilerShown = true },
                contentAlignment = Alignment.Center
            ) {
                Box(
                    modifier = Modifier
                        .clip(MaterialTheme.shapes.medium)
                        .background(MaterialTheme.colorScheme.surfaceContainerHigh)
                        .padding(8.dp)
                ) {
                    Text(stringResource(Res.string.attachment_spoiler))
                }
            }
        }
    }
}

""",
)
replace_once(
    attachment,
    """        if (attachment.metadata?.type == null) {
            FileAttachment(attachment)
            return
        }

        when (attachment.metadata!!.type) {
""",
    """        when (attachment.displayType()) {
""",
)

# 7) Make the initial chat switch use already-loaded in-memory messages before
# it falls back to disk/network. The existing disk cache remains the next tier.
replace_once(
    channel_vm,
    "            val cached = loadPersistentMessages(id)\n",
    """            val persisted = loadPersistentMessages(id)
            val cached = if (persisted.isNotEmpty()) {
                persisted
            } else {
                StoatAPI.messageCache.values
                    .filter { it.channel == id && it.id != null }
                    .sortedByDescending { it.id }
                    .take(PERSISTENT_MESSAGE_CACHE_SIZE)
            }
""",
)

# 8) If the server has never configured system messages, automatically point
# join/leave/kick/ban notices to its first text channel. Existing choices are
# preserved and partial configurations are never overwritten.
settings = "shared/src/commonMain/kotlin/chat/stoat/screens/settings/server/ServerSettingsOverview.kt"
replace_once(
    settings,
    "import chat.stoat.core.model.schemas.Channel\n",
    "import chat.stoat.core.model.schemas.Channel\n"
    "import chat.stoat.core.model.schemas.ChannelType\n",
)
replace_once(
    settings,
    """        loadedServerId = serverId
        StoatAPI.serverCache[serverId]?.let(::populateFromServer)
        loaded = true
""",
    """        loadedServerId = serverId
        val server = StoatAPI.serverCache[serverId]
        server?.let(::populateFromServer)
        loaded = true

        val systemMessages = server?.systemMessages
        val hasAnySystemRoute = systemMessages?.userJoined != null ||
            systemMessages?.userLeft != null ||
            systemMessages?.userKicked != null ||
            systemMessages?.userBanned != null
        val defaultChannelId = server?.channels.orEmpty()
            .asSequence()
            .mapNotNull(StoatAPI.channelCache::get)
            .firstOrNull { it.channelType == ChannelType.TextChannel }
            ?.id

        if (!hasAnySystemRoute && defaultChannelId != null) {
            viewModelScope.launch {
                saving = true
                updateError = null
                runCatching {
                    patchServer(
                        serverId = serverId,
                        systemMessages = mapOf(
                            "user_joined" to defaultChannelId,
                            "user_left" to defaultChannelId,
                            "user_kicked" to defaultChannelId,
                            "user_banned" to defaultChannelId,
                        ),
                    )
                }.onSuccess { updatedServer ->
                    populateFromServer(updatedServer)
                    saveSucceeded++
                }.onFailure { error ->
                    updateError = error.message
                        ?: "No se pudieron activar los avisos de miembros."
                }
                saving = false
            }
        }
""",
)

print("Duper chat experience fixes applied.")
