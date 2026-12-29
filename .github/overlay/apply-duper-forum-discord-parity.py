from pathlib import Path

ROOT = Path("for-android")


def read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def write(relative: str, source: str) -> None:
    (ROOT / relative).write_text(source, encoding="utf-8")


def add_import(relative: str, package_line: str, import_line: str) -> None:
    source = read(relative)
    if import_line in source:
        return
    if package_line not in source:
        raise SystemExit(f"Could not find package marker in {relative}.")
    write(relative, source.replace(package_line, package_line + import_line, 1))


def replace_once(relative: str, old: str, new: str, label: str) -> None:
    source = read(relative)
    if new in source:
        return
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"Expected one forum parity patch point ({label}) in {relative}; found {count}.")
    write(relative, source.replace(old, new, 1))


screen = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/channel/ChannelScreen.kt"

add_import(
    screen,
    "package chat.stoat.screens.chat.views.channel\n",
    "import chat.stoat.api.routes.channel.isForumPostFollowed\n"
    "import chat.stoat.api.routes.channel.setForumPostFollowed\n"
    "import chat.stoat.screens.chat.ChatRouterDestination\n",
)

replace_once(
    screen,
    "    val scope = rememberCoroutineScope()\n",
    "    val scope = rememberCoroutineScope()\n"
    "    var isFollowingForumPost by remember(channelId) { mutableStateOf(false) }\n"
    "    var forumFollowLoaded by remember(channelId) { mutableStateOf(false) }\n",
    "follow state for thread header",
)

replace_once(
    screen,
    """    LaunchedEffect(channelId) {
        viewModel.switchChannel(channelId)
    }
""",
    """    LaunchedEffect(channelId) {
        viewModel.switchChannel(channelId)
    }
    LaunchedEffect(channelId, viewModel.channel?.parentId) {
        val current = viewModel.channel
        if (current?.parentId == null) {
            isFollowingForumPost = false
            forumFollowLoaded = false
            return@LaunchedEffect
        }
        forumFollowLoaded = false
        runCatching { isForumPostFollowed(channelId) }
            .onSuccess { isFollowingForumPost = it }
        forumFollowLoaded = true
    }
""",
    "load forum thread follow status",
)

replace_once(
    screen,
    """                VoiceCallBanner()
""",
    """                viewModel.channel?.parentId?.let { parentForumId ->
                    val parentForum = StoatAPI.channelCache[parentForumId]
                    val currentPost = viewModel.channel
                    val selectedForumTags = parentForum?.forumTags.orEmpty()
                        .filter { it.id in currentPost?.forumTagIds.orEmpty() }
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .background(MaterialTheme.colorScheme.surfaceContainerLow)
                            .padding(horizontal = 14.dp, vertical = 5.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        Column(
                            modifier = Modifier
                                .weight(1f)
                                .clip(RoundedCornerShape(8.dp))
                                .clickable {
                                    scope.launch {
                                        ActionChannel.send(
                                            Action.ChatNavigate(ChatRouterDestination.Channel(parentForumId))
                                        )
                                    }
                                }
                                .padding(vertical = 3.dp),
                            verticalArrangement = Arrangement.spacedBy(2.dp),
                        ) {
                            Text(
                                "FORO  /  ${parentForum?.name ?: "Publicaciones"}",
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.primary,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                            if (selectedForumTags.isNotEmpty()) {
                                Text(
                                    selectedForumTags.joinToString("  ·  ") { it.name },
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                )
                            }
                        }
                        TextButton(
                            onClick = {
                                scope.launch {
                                    val next = !isFollowingForumPost
                                    runCatching { setForumPostFollowed(channelId, next) }
                                        .onSuccess { isFollowingForumPost = next }
                                }
                            },
                            enabled = forumFollowLoaded,
                        ) {
                            Text(if (isFollowingForumPost) "Siguiendo" else "Seguir hilo")
                        }
                    }
                }
                VoiceCallBanner()
""",
    "add parent forum breadcrumb and follow action above thread",
)

print("Forum post conversations now show the source forum, assigned tags, and a persistent Follow/Unfollow control.")
