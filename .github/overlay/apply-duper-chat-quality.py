from pathlib import Path

ROOT = Path("for-android")


def read(relative_path: str) -> str:
    return (ROOT / relative_path).read_text(encoding="utf-8")


def write(relative_path: str, content: str) -> None:
    (ROOT / relative_path).write_text(content, encoding="utf-8")


def replace_once(relative_path: str, old: str, new: str, label: str) -> None:
    source = read(relative_path)
    if new in source:
        return
    count = source.count(old)
    if count != 1:
        raise SystemExit(
            f"Expected one patch point for {label} in {relative_path}; found {count}."
        )
    write(relative_path, source.replace(old, new, 1))


def add_import(relative_path: str, existing_import: str, new_import: str) -> None:
    source = read(relative_path)
    if new_import in source:
        return
    if source.count(existing_import) != 1:
        raise SystemExit("Could not locate import insertion point: " + existing_import)
    write(relative_path, source.replace(existing_import, existing_import + new_import, 1))


# 1. Resolve user mentions to real names. The old renderer used the ULID as a
# visible fallback whenever the user/member had not yet entered the local cache.
markdown = "shared/src/commonMain/kotlin/chat/stoat/composables/markdown/prose/ChatMarkdown.kt"
add_import(
    markdown,
    "import chat.stoat.api.StoatAPI\n",
    "import chat.stoat.api.routes.user.getOrFetchUser\n",
)
add_import(
    markdown,
    "import kotlinx.coroutines.launch\n",
    "import kotlinx.coroutines.async\n"
    "import kotlinx.coroutines.awaitAll\n"
    "import kotlinx.coroutines.coroutineScope\n"
    "import kotlinx.coroutines.sync.Semaphore\n"
    "import kotlinx.coroutines.sync.withPermit\n",
)
helper_marker = "// Converts single \\n to hard line breaks so chat messages render line by line,"
mention_helper = """private fun collectUserMentionIds(node: ASTNode, content: String): List<String> {
    val ids = mutableListOf<String>()
    node.children.forEach { child ->
        if (child.type == USER_MENTION_ELEMENT_TYPE) {
            val raw = child.getTextInNode(content).toString()
            val userId = raw.removePrefix("<@").removeSuffix(">")
            if (userId.isNotBlank()) ids += userId
        } else {
            ids += collectUserMentionIds(child, content)
        }
    }
    return ids
}

"""
source = read(markdown)
if mention_helper not in source:
    if source.count(helper_marker) != 1:
        raise SystemExit("Could not locate ChatMarkdown mention helper insertion point.")
    write(markdown, source.replace(helper_marker, mention_helper + helper_marker, 1))

emote_state = """    val emoteUlids = remember(state) {
        (state as? State.Success)?.let {
            collectEmoteUlids(it.node, it.content).distinct()
        } ?: emptyList()
    }
"""
mention_state = """    val mentionIds = remember(state) {
        (state as? State.Success)?.let {
            collectUserMentionIds(it.node, it.content).distinct().take(24)
        } ?: emptyList()
    }
    val mentionNames = remember(state, serverId) {
        mutableStateMapOf<String, String>()
    }
    LaunchedEffect(state, mentionIds, serverId) {
        val requestGate = Semaphore(3)
        val resolved = coroutineScope {
            mentionIds.map { userId ->
                async {
                    requestGate.withPermit {
                        runCatching {
                            val memberName = serverId
                                ?.let { StoatAPI.members.getMember(it, userId)?.nickname }
                                ?.takeIf { it.isNotBlank() }
                            val displayName = memberName ?: run {
                                val user = getOrFetchUser(userId)
                                User.resolveDefaultName(user).takeIf { it.isNotBlank() }
                                    ?: "Usuario"
                            }
                            userId to displayName
                        }.getOrNull()
                    }
                }
            }.awaitAll().filterNotNull()
        }
        resolved.forEach { (userId, displayName) ->
            mentionNames[userId] = displayName
        }
    }
    val resolvedMentionNames = mentionNames.toMap()
"""
source = read(markdown)
if mention_state not in source:
    if source.count(emote_state) != 1:
        raise SystemExit("Could not find unique ChatMarkdown mention state insertion point.")
    write(markdown, source.replace(emote_state, emote_state + mention_state, 1))

replace_once(
    markdown,
    """        codeSpanStyle,
        revealedSpoilers,
    ) {""",
    """        codeSpanStyle,
        revealedSpoilers,
        resolvedMentionNames,
    ) {""",
    "include resolved mention names in the Markdown annotator cache key",
)
replace_once(
    markdown,
    """                    val displayName = member?.nickname
                        ?: StoatAPI.userCache[ulid]?.let { User.resolveDefaultName(it) }
                        ?: ulid""",
    """                    val displayName = member?.nickname
                        ?: resolvedMentionNames[ulid]
                        ?: StoatAPI.userCache[ulid]?.let { User.resolveDefaultName(it) }
                        ?: "Usuario" """.rstrip(),
    "render a resolved name instead of leaking the raw mention ID",
)

# 2. DM push notifications: MessagingStyle already includes the sender. Do not
# repeat the same sender as the collapsed notification title.
handler = "app/src/main/java/chat/stoat/c2dm/HandlerService.kt"
replace_once(
    handler,
    ".setContentTitle(authorName)",
    '.setContentTitle(if (dbChannel?.channelType == "DirectMessage") "Mensaje nuevo" else authorName)',
    "avoid duplicate sender name on direct-message notifications",
)

# 3. Game activity foreground notification. The system chronometer counts up
# from the original game-start time without a one-second service polling loop.
service = "app/src/main/java/chat/stoat/platform/GameActivityService.kt"
notification_helpers = """    private fun showGameNotification(packageName: String, gameName: String, startedAt: Long) {
        val largeIcon = runCatching {
            val drawable = packageManager.getApplicationIcon(packageName)
            android.graphics.Bitmap.createBitmap(
                96,
                96,
                android.graphics.Bitmap.Config.ARGB_8888,
            ).also { bitmap ->
                drawable.setBounds(0, 0, 96, 96)
                drawable.draw(android.graphics.Canvas(bitmap))
            }
        }.getOrNull()

        val builder = if (Build.VERSION.SDK_INT >= 26) {
            Notification.Builder(this, CHANNEL_ID)
        } else {
            @Suppress("DEPRECATION")
            Notification.Builder(this)
        }
        val notification = builder
            .setSmallIcon(R.drawable.ic_notification_monochrome)
            .setContentTitle(gameName)
            .setContentText("Jugando ahora")
            .setWhen(startedAt)
            .setShowWhen(true)
            .setUsesChronometer(true)
            .setCategory(Notification.CATEGORY_SERVICE)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .apply {
                if (largeIcon != null) setLargeIcon(largeIcon)
            }
            .build()

        getSystemService(NotificationManager::class.java).notify(NOTIFICATION_ID, notification)
    }

    private fun showIdleNotification() {
        val builder = if (Build.VERSION.SDK_INT >= 26) {
            Notification.Builder(this, CHANNEL_ID)
        } else {
            @Suppress("DEPRECATION")
            Notification.Builder(this)
        }
        val notification = builder
            .setSmallIcon(R.drawable.ic_notification_monochrome)
            .setContentTitle("Duper · actividad de juego")
            .setContentText("No estás jugando ahora")
            .setShowWhen(false)
            .setUsesChronometer(false)
            .setCategory(Notification.CATEGORY_SERVICE)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .build()

        getSystemService(NotificationManager::class.java).notify(NOTIFICATION_ID, notification)
    }

"""
service_source = read(service)
# apply-duper-game-activity.py already owns the foreground notification and
# updates it with the game label, installed app icon and elapsed play time.
# Do not insert a second notification implementation into that service.
if not ("private fun startAsForeground(" in service_source and "Tiempo de juego:" in service_source):
    marker = "    private fun createNotificationChannel() {"
    replace_once(
        service,
        marker,
        notification_helpers + marker,
        "add dynamic game notification helpers",
    )
    replace_once(
        service,
        """                currentPackage = null
                    currentStartedAt = 0L
                    lastPublishedAt = 0L
                    scope.launch { runCatching { clearGameActivity() } }""",
        """                currentPackage = null
                    currentStartedAt = 0L
                    lastPublishedAt = 0L
                    showIdleNotification()
                    scope.launch { runCatching { clearGameActivity() } }""",
        "reset the persistent activity notification after leaving a game",
    )
    replace_once(
        service,
        """            val label = runCatching {
                    packageManager.getApplicationInfo(pkg, 0).let { packageManager.getApplicationLabel(it).toString() }
                }.getOrDefault(pkg)
                lastPublishedAt = now""",
        """            val label = runCatching {
                    packageManager.getApplicationInfo(pkg, 0).let { packageManager.getApplicationLabel(it).toString() }
                }.getOrDefault(pkg)
                showGameNotification(pkg, label, startedAt)
                lastPublishedAt = now""",
        "show game icon, title and native elapsed-time chronometer",
    )
    
else:
    print("Duper game activity notifications already include game name, app icon and play time.")

# 4. The poll composer is intentionally kept in the plus/attachment panel.
# Remove the duplicate entry in the compact dropdown.
channel = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/channel/ChannelScreen.kt"
poll_menu_item = """                                                        DropdownMenuItem(
                                                            leadingIcon = {
                                                                Icon(
                                                                    painter = StoatIcons.Add.painter(),
                                                                    contentDescription = null
                                                                )
                                                            },
                                                            text = { Text("Crear encuesta") },
                                                            onClick = {
                                                                pollComposerShown = true
                                                                viewModel.activePane =
                                                                    ChannelScreenActivePane.None
                                                            }
                                                        )"""
replace_once(
    channel,
    poll_menu_item,
    "",
    "remove the second poll creation entry from the compact dropdown",
)

# 5. Reduce work performed for every visible message during fast scroll.
message = "shared/src/commonMain/kotlin/chat/stoat/composables/chat/Message.kt"
replace_once(
    message,
    "import androidx.compose.animation.animateContentSize\n",
    "",
    "remove the per-message content-size animation import",
)
replace_once(
    message,
    """    Column(
        modifier.then(
            if (DuperPerformanceSettings.isLowEndDevice) Modifier else Modifier.animateContentSize()
        )
    ) {""",
    "    Column(modifier) {",
    "avoid remeasuring and animating every message during a fling",
)
replace_once(
    message,
    "import chat.stoat.internals.DuperPerformanceSettings\n",
    "",
    "remove the now-unused device-performance import from the message renderer",
)

replace_once(
    channel,
    """            val buffer = if (DuperPerformanceSettings.isLowEndDevice) 18 else 12""",
    """            val buffer = if (DuperPerformanceSettings.isLowEndDevice) 24 else 16""",
    "request older pages earlier to cover fast upward flings",
)
highlight_old = """                                        val highlightColor by animateColorAsState(
                                            targetValue = if (isHighlighted) {
                                                MaterialTheme.colorScheme.primary.copy(alpha = 0.2f)
                                            } else {
                                                Color.Transparent
                                            },
                                            animationSpec = tween(durationMillis = 500),
                                            label = "messageJumpHighlight",
                                        )"""
highlight_new = """                                        val highlightColor = if (isHighlighted) {
                                            MaterialTheme.colorScheme.primary.copy(alpha = 0.2f)
                                        } else {
                                            Color.Transparent
                                        }"""
channel_source = read(channel)
if highlight_old in channel_source:
    if channel_source.count(highlight_old) != 1:
        raise SystemExit("Found multiple message highlight animations; refusing an ambiguous edit.")
    write(channel, channel_source.replace(highlight_old, highlight_new, 1))

print(
    "Duper quality fixes applied: resolved mention names, non-duplicated DM alerts, "
    "live game notification with icon/timer, one poll action, and lighter fast-scroll rendering."
)
