from pathlib import Path
import re
import shutil

ROOT = Path("for-android")

def replace_once(relative: str, old: str, new: str, label: str) -> None:
    path = ROOT / relative
    source = path.read_text(encoding="utf-8")
    if new in source:
        return
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"Expected one forum patch point for {label} in {relative}; found {count}.")
    path.write_text(source.replace(old, new, 1), encoding="utf-8")

def copy_asset(name: str, destination: str) -> None:
    source = Path(".github/overlay/assets") / name
    target = ROOT / destination
    if not source.is_file():
        raise SystemExit(f"Forum source asset is missing: {source}")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)

# 1. The forum is a real channel type. Each post is stored as a child text
# channel, so existing message/reaction/attachment/realtime functionality is reused.
model = "core/model/src/commonMain/kotlin/chat/stoat/core/model/schemas/Channel.kt"
replace_once(
    model,
    "@Serializable\ndata class Channel(\n",
    """@Serializable
data class ForumTag(
    val id: String,
    val name: String,
    val moderated: Boolean = false,
    @SerialName("emoji_id") val emojiId: String? = null,
    @SerialName("emoji_name") val emojiName: String? = null,
)

@Serializable
data class Channel(
""",
    "forum tag model",
)
replace_once(
    model,
    "    val voice: VoiceInformation? = null,\n    val slowmode: Long? = null,\n    val type: String? = null // this is _only_ used for websocket events!\n",
    """    val voice: VoiceInformation? = null,
    val slowmode: Long? = null,
    @SerialName("parent_id") val parentId: String? = null,
    @SerialName("forum_tags") val forumTags: List<ForumTag>? = null,
    @SerialName("forum_tag_ids") val forumTagIds: List<String>? = null,
    @SerialName("forum_guidelines") val forumGuidelines: String? = null,
    @SerialName("forum_require_tag") val forumRequireTag: Boolean? = null,
    @SerialName("forum_layout") val forumLayout: String? = null,
    @SerialName("forum_sort_order") val forumSortOrder: String? = null,
    @SerialName("forum_auto_archive_minutes") val forumAutoArchiveMinutes: Int? = null,
    @SerialName("default_reaction_emoji") val defaultReactionEmoji: String? = null,
    @SerialName("forum_pinned") val forumPinned: Boolean? = null,
    @SerialName("forum_pinned_at") val forumPinnedAt: String? = null,
    val archived: Boolean? = null,
    val locked: Boolean? = null,
    @SerialName("archived_at") val archivedAt: String? = null,
    @SerialName("starter_message_id") val starterMessageId: String? = null,
    @SerialName("message_count") val messageCount: Long? = null,
    @SerialName("last_activity_at") val lastActivityAt: String? = null,
    val type: String? = null // this is _only_ used for websocket events!
""",
    "forum channel fields",
)
replace_once(
    model,
    "            slowmode = partial.slowmode ?: slowmode,\n            type = partial.type ?: type\n",
    """            slowmode = partial.slowmode ?: slowmode,
            parentId = partial.parentId ?: parentId,
            forumTags = partial.forumTags ?: forumTags,
            forumTagIds = partial.forumTagIds ?: forumTagIds,
            forumGuidelines = partial.forumGuidelines ?: forumGuidelines,
            forumRequireTag = partial.forumRequireTag ?: forumRequireTag,
            forumLayout = partial.forumLayout ?: forumLayout,
            forumSortOrder = partial.forumSortOrder ?: forumSortOrder,
            forumAutoArchiveMinutes = partial.forumAutoArchiveMinutes ?: forumAutoArchiveMinutes,
            defaultReactionEmoji = partial.defaultReactionEmoji ?: defaultReactionEmoji,
            forumPinned = partial.forumPinned ?: forumPinned,
            forumPinnedAt = partial.forumPinnedAt ?: forumPinnedAt,
            archived = partial.archived ?: archived,
            locked = partial.locked ?: locked,
            archivedAt = partial.archivedAt ?: archivedAt,
            starterMessageId = partial.starterMessageId ?: starterMessageId,
            messageCount = partial.messageCount ?: messageCount,
            lastActivityAt = partial.lastActivityAt ?: lastActivityAt,
            type = partial.type ?: type
""",
    "merge forum channel fields",
)
replace_once(
    model,
    '    VoiceChannel("VoiceChannel");',
    '    VoiceChannel("VoiceChannel"),\n    ForumChannel("ForumChannel");',
    "forum channel enum member",
)
replace_once(
    model,
    '                "VoiceChannel" -> VoiceChannel\n                else -> throw IllegalArgumentException',
    '                "VoiceChannel" -> VoiceChannel\n                "ForumChannel" -> ForumChannel\n                else -> throw IllegalArgumentException',
    "deserialize forum channel type",
)

# 2. Create-channel API accepts the third channel type.
server_api = "core/api/src/commonMain/kotlin/chat/stoat/api/routes/server/Server.kt"
replace_once(
    server_api,
    "    require(channelType == ChannelType.TextChannel || channelType == ChannelType.VoiceChannel)\n    val body = CreateServerChannelBody(\n        name = name,\n        type = if (channelType == ChannelType.VoiceChannel) \"Voice\" else \"Text\",\n    )",
    """    require(channelType == ChannelType.TextChannel ||
        channelType == ChannelType.VoiceChannel ||
        channelType == ChannelType.ForumChannel)
    val body = CreateServerChannelBody(
        name = name,
        type = when (channelType) {
            ChannelType.VoiceChannel -> "Voice"
            ChannelType.ForumChannel -> "Forum"
            else -> "Text"
        },
    )""",
    "create forum channel request",
)

# 3. Forum settings and thread moderation fields are sent through the normal
# authenticated channel PATCH endpoint.
channel_api = "core/api/src/commonMain/kotlin/chat/stoat/api/routes/channel/Channel.kt"
replace_once(
    channel_api,
    "import chat.stoat.core.model.schemas.Channel\n",
    "import chat.stoat.core.model.schemas.Channel\nimport chat.stoat.core.model.schemas.ForumTag\n",
    "ForumTag channel API import",
)
replace_once(
    channel_api,
    """    nsfw: Boolean? = null,
    pure: Boolean = false
) {
""",
    """    nsfw: Boolean? = null,
    forumTags: List<ForumTag>? = null,
    forumTagIds: List<String>? = null,
    forumGuidelines: String? = null,
    forumRequireTag: Boolean? = null,
    forumLayout: String? = null,
    forumSortOrder: String? = null,
    forumAutoArchiveMinutes: Int? = null,
    defaultReactionEmoji: String? = null,
    slowmode: Long? = null,
    forumPinned: Boolean? = null,
    archived: Boolean? = null,
    locked: Boolean? = null,
    pure: Boolean = false
) {
""",
    "extend patchChannel forum arguments",
)
replace_once(
    channel_api,
    """    if (nsfw != null) {
        body["nsfw"] = StoatJson.encodeToJsonElement(Boolean.serializer(), nsfw)
    }

    val response = StoatHttp.patch("/channels/$channelId".api()) {
""",
    """    if (nsfw != null) {
        body["nsfw"] = StoatJson.encodeToJsonElement(Boolean.serializer(), nsfw)
    }
    if (forumTags != null) {
        body["forum_tags"] = StoatJson.encodeToJsonElement(
            ListSerializer(ForumTag.serializer()),
            forumTags,
        )
    }
    if (forumTagIds != null) {
        body["forum_tag_ids"] = StoatJson.encodeToJsonElement(
            ListSerializer(String.serializer()),
            forumTagIds,
        )
    }
    forumGuidelines?.let {
        body["forum_guidelines"] = StoatJson.encodeToJsonElement(String.serializer(), it)
    }
    forumRequireTag?.let {
        body["forum_require_tag"] = StoatJson.encodeToJsonElement(Boolean.serializer(), it)
    }
    forumLayout?.let {
        body["forum_layout"] = StoatJson.encodeToJsonElement(String.serializer(), it)
    }
    forumSortOrder?.let {
        body["forum_sort_order"] = StoatJson.encodeToJsonElement(String.serializer(), it)
    }
    forumAutoArchiveMinutes?.let {
        body["forum_auto_archive_minutes"] = StoatJson.encodeToJsonElement(Int.serializer(), it)
    }
    defaultReactionEmoji?.let {
        body["default_reaction_emoji"] = StoatJson.encodeToJsonElement(String.serializer(), it)
    }
    slowmode?.let {
        body["slowmode"] = StoatJson.encodeToJsonElement(Long.serializer(), it)
    }
    forumPinned?.let {
        body["forum_pinned"] = StoatJson.encodeToJsonElement(Boolean.serializer(), it)
    }
    archived?.let {
        body["archived"] = StoatJson.encodeToJsonElement(Boolean.serializer(), it)
    }
    locked?.let {
        body["locked"] = StoatJson.encodeToJsonElement(Boolean.serializer(), it)
    }

    val response = StoatHttp.patch("/channels/$channelId".api()) {
""",
    "serialize forum channel settings",
)

# 4. Reuse the parent forum's permission overwrites when a user opens a post.
# This overlay runs after Administrator; apply independent idempotent edits so
# this remains stable if earlier overlays change surrounding formatting.
roles = "core/api/src/commonMain/kotlin/chat/stoat/api/internals/Roles.kt"
role_path = ROOT / roles
role_source = role_path.read_text(encoding="utf-8")
if "ChannelType.ForumChannel -> {" not in role_source:
    role_source, role_match_count = re.subn(
        r"ChannelType\.TextChannel\s*,\s*ChannelType\.VoiceChannel\s*->\s*\{",
        "ChannelType.TextChannel, ChannelType.VoiceChannel, ChannelType.ForumChannel -> {",
        role_source,
        count=1,
    )
    if role_match_count != 1:
        candidates = [line.strip() for line in role_source.splitlines() if "ChannelType." in line]
        raise SystemExit(
            "Could not add ForumChannel to Roles.permissionFor; matching channel-type cases: "
            + repr(candidates)
        )
    role_path.write_text(role_source, encoding="utf-8")
replace_once(
    roles,
    "                val server = StoatAPI.serverCache[channel.server]\n",
    "                val permissionChannel = channel.parentId?.let { StoatAPI.channelCache[it] } ?: channel\n"
    "                val server = StoatAPI.serverCache[permissionChannel.server]\n",
    "resolve parent forum channel for permission calculation",
)
replace_once(
    roles,
    "serverPermissions.apply(channel.defaultPermissions)",
    "serverPermissions.apply(permissionChannel.defaultPermissions)",
    "inherit forum default permission overrides",
)
replace_once(
    roles,
    "channelPermissions.apply(channel.rolePermissions?.get(roleId))",
    "channelPermissions.apply(permissionChannel.rolePermissions?.get(roleId))",
    "inherit forum role permission overrides",
)

# Mentions and member suggestions work inside forum channels and their post conversations.
autocomplete = "shared/src/commonMain/kotlin/chat/stoat/internals/Autocomplete.kt"
replace_once(
    autocomplete,
    "            ChannelType.TextChannel, ChannelType.VoiceChannel -> {\n",
    "            ChannelType.TextChannel, ChannelType.VoiceChannel, ChannelType.ForumChannel -> {\n",
    "forum mention autocomplete",
)

# Forums participate in the same member-list and invite actions as text channels.
channel_info = "shared/src/commonMain/kotlin/chat/stoat/sheets/ChannelInfoSheet.kt"
replace_once(
    channel_info,
    "        ChannelType.TextChannel, ChannelType.VoiceChannel, ChannelType.Group -> {\n",
    "        ChannelType.TextChannel, ChannelType.VoiceChannel, ChannelType.ForumChannel, ChannelType.Group -> {\n",
    "forum channel member list action",
)
replace_once(
    channel_info,
    "            ChannelType.TextChannel, ChannelType.VoiceChannel -> {\n",
    "            ChannelType.TextChannel, ChannelType.VoiceChannel, ChannelType.ForumChannel -> {\n",
    "forum channel invite action",
)

# 5. Forum channels have a text composer placeholder when the composer is reused.
message_field = "shared/src/commonMain/kotlin/chat/stoat/composables/chat/MessageField.kt"
replace_once(
    message_field,
    "        ChannelType.VoiceChannel -> Res.string.message_field_placeholder_voice\n"
    "        ChannelType.SavedMessages -> Res.string.message_field_placeholder_notes\n",
    "        ChannelType.VoiceChannel -> Res.string.message_field_placeholder_voice\n"
    "        ChannelType.ForumChannel -> Res.string.message_field_placeholder_text\n"
    "        ChannelType.SavedMessages -> Res.string.message_field_placeholder_notes\n",
    "forum channel composer placeholder",
)

# 6. Render a recognizable forum icon in the server channel list.
icon = "shared/src/commonMain/kotlin/chat/stoat/composables/screens/chat/ChannelIcon.kt"
replace_once(
    icon,
    """        ChannelType.TextChannel -> {
            Icon(
                painter = StoatIcons.TextChannel.painter(),
                contentDescription = stringResource(Res.string.channel_text),
                modifier = modifier
            )
        }

""",
    """        ChannelType.TextChannel -> {
            Icon(
                painter = StoatIcons.TextChannel.painter(),
                contentDescription = stringResource(Res.string.channel_text),
                modifier = modifier
            )
        }

        ChannelType.ForumChannel -> {
            Icon(
                painter = StoatIcons.ChannelCategory.painter(),
                contentDescription = "Foro",
                modifier = modifier
            )
        }

""",
    "forum channel icon",
)
replace_once(
    icon,
    "            ChannelType.TextChannel,\n            ChannelType.VoiceChannel,",
    "            ChannelType.TextChannel,\n            ChannelType.ForumChannel,\n            ChannelType.VoiceChannel,",
    "forum icon preview type",
)

# 6. Add Forum to the channel creation sheet and dialog.
settings = "shared/src/commonMain/kotlin/chat/stoat/screens/settings/server/ServerSettingsChannels.kt"
replace_once(
    settings,
    """private enum class ChannelDialogType {
    Text,
    Voice
}""",
    """private enum class ChannelDialogType {
    Text,
    Voice,
    Forum
}""",
    "forum channel dialog choice",
)
replace_once(
    settings,
    """                    channelType = if (channelType == ChannelDialogType.Voice) {
                        ChannelType.VoiceChannel
                    } else {
                        ChannelType.TextChannel
                    },""",
    """                    channelType = when (channelType) {
                        ChannelDialogType.Text -> ChannelType.TextChannel
                        ChannelDialogType.Voice -> ChannelType.VoiceChannel
                        ChannelDialogType.Forum -> ChannelType.ForumChannel
                    },""",
    "select forum channel type when creating",
)
replace_once(
    settings,
    """    val isText = type == ChannelDialogType.Text
""",
    "",
    "remove text-only dialog flag",
)
replace_once(
    settings,
    """                    text = stringResource(
                        if (isText) {
                            Res.string.server_settings_channels_new_text_channel
                        } else {
                            Res.string.server_settings_channels_new_voice_channel
                        }
                    ),""",
    """                    text = when (type) {
                        ChannelDialogType.Text -> stringResource(Res.string.server_settings_channels_new_text_channel)
                        ChannelDialogType.Voice -> stringResource(Res.string.server_settings_channels_new_voice_channel)
                        ChannelDialogType.Forum -> "Crear canal de foro"
                    },""",
    "show correct forum dialog title",
)
replace_once(
    settings,
    """        FloatingActionButtonMenuItem(
            modifier = Modifier.semantics { isTraversalGroup = true },
            onClick = {
                onExpandedChange(false)
                onCreateCategory()
            },
""",
    """        FloatingActionButtonMenuItem(
            modifier = Modifier.semantics { isTraversalGroup = true },
            onClick = {
                onExpandedChange(false)
                onCreateChannel(ChannelDialogType.Forum)
            },
            icon = { Icon(StoatIcons.ChannelCategory.painter(), contentDescription = null) },
            text = { Text("Canal de foro") },
        )
        FloatingActionButtonMenuItem(
            modifier = Modifier.semantics { isTraversalGroup = true },
            onClick = {
                onExpandedChange(false)
                onCreateCategory()
            },
""",
    "add forum option to channel creation menu",
)

# 7. Route forum channels to the new dedicated posts screen; post channels remain
# normal chat channels and automatically use the existing message UI.
screen = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/channel/ChannelScreen.kt"
replace_once(
    screen,
    "import chat.stoat.screens.chat.LocalIsConnected\n",
    "import chat.stoat.screens.chat.LocalIsConnected\nimport chat.stoat.screens.services.ForumChannelScreen\n",
    "import forum channel screen",
)
replace_once(
    screen,
    """    val filePickerChipCameraFailedText = stringResource(Res.string.file_picker_chip_camera_failed)
""",
    """    if (StoatAPI.channelCache[channelId]?.channelType == ChannelType.ForumChannel) {
        ForumChannelScreen(
            channelId = channelId,
            onToggleDrawer = onToggleDrawer,
            useDrawer = useDrawer,
            useBackButton = useBackButton,
        )
        return
    }

    val filePickerChipCameraFailedText = stringResource(Res.string.file_picker_chip_camera_failed)
""",
    "show forum UI instead of chat composer",
)

# 8. Install the forum API and UI source files built and maintained as overlay assets.
api_target = "core/api/src/commonMain/kotlin/chat/stoat/api/routes/channel/Forum.kt"
ui_target = "shared/src/commonMain/kotlin/chat/stoat/screens/services/ForumChannelScreen.kt"
copy_asset("Forum.kt", api_target)
copy_asset("ForumChannelScreen.kt", ui_target)

# The Forum screen uses the same message permission bit and chat destination package
# as the pinned Android version.
ui = ROOT / ui_target
ui_source = ui.read_text(encoding="utf-8")
ui_source = ui_source.replace(
    "import chat.stoat.navigation.ChatRouterDestination",
    "import chat.stoat.screens.chat.ChatRouterDestination",
)
ui_source = ui_source.replace("PermissionBit.SendMessages", "PermissionBit.SendMessage")
ui.write_text(ui_source, encoding="utf-8")

print("Duper forum channels, post conversations, tag controls, list/gallery views, search, sorting, and archive moderation applied.")
