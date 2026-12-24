from pathlib import Path

def replace_once(path: str, old: str, new: str, label: str) -> None:
    file = Path(path)
    source = file.read_text(encoding="utf-8")
    if new in source:
        return
    if old not in source:
        raise SystemExit(f"Expected source block not found ({label}); refusing to patch.")
    file.write_text(source.replace(old, new, 1), encoding="utf-8")


invite_file = "for-android/app/src/main/java/chat/stoat/activities/InviteActivity.kt"

replace_once(
    invite_file,
    "import android.os.Bundle\n",
    "import android.content.Intent\nimport android.os.Bundle\n",
    "open the main activity after invite acceptance",
)
replace_once(
    invite_file,
    "import chat.stoat.api.StoatAPI\n",
    "import chat.stoat.api.StoatAPI\n"
    "import chat.stoat.api.StoatAPIHost\n"
    "import chat.stoat.c2dm.NotificationDeepLink\n",
    "invite cache and deep-link imports",
)
replace_once(
    invite_file,
    "import chat.stoat.core.model.schemas.Invite\n",
    "import chat.stoat.core.model.schemas.ChannelType\n"
    "import chat.stoat.core.model.schemas.Invite\n",
    "invite channel-type import",
)
replace_once(
    invite_file,
    "import chat.stoat.platform.StoatAppTheme\n",
    "import chat.stoat.internals.StoatWebLink\n"
    "import chat.stoat.persistence.Database\n"
    "import chat.stoat.platform.StoatAppTheme\n",
    "invite navigation and persistence imports",
)
replace_once(
    invite_file,
    "import kotlinx.coroutines.launch\n",
    "import kotlinx.coroutines.CancellationException\n"
    "import kotlinx.coroutines.Dispatchers\n"
    "import kotlinx.coroutines.launch\n"
    "import kotlinx.coroutines.withContext\n",
    "invite coroutine imports",
)

replace_once(
    invite_file,
    """            InviteScreen(
                inviteCode = inviteCode,
                onFinish = { finish() }
            )
""",
    """            InviteScreen(
                inviteCode = inviteCode,
                onFinish = { finish() },
                onOpenTarget = { target ->
                    // The main router consumes this flow as soon as the app is
                    // brought forward, even when MainActivity has to be created.
                    NotificationDeepLink.pendingNavigation.value = target
                    startActivity(
                        Intent(this@InviteActivity, MainActivity::class.java).apply {
                            addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
                        }
                    )
                    finish()
                },
            )
""",
    "route back into Duper after invite acceptance",
)

replace_once(
    invite_file,
    "    private var _joinResult by mutableStateOf<RsResult<InviteJoined, StoatAPIError>?>(null)\n",
    "    private var _joinResult by mutableStateOf<RsResult<InviteJoined, StoatAPIError>?>(null)\n"
    "    private var _isJoining by mutableStateOf(false)\n"
    "    val isJoining: Boolean get() = _isJoining\n",
    "invite joining state",
)

old_join = """    fun joinInvite(inviteCode: String) {
        viewModelScope.launch {
            val result = joinInviteByCode(inviteCode)
            setJoinResult(result)
        }
    }
"""
new_join = """    fun joinInvite(inviteCode: String) {
        if (_isJoining) return
        _isJoining = true
        viewModelScope.launch {
            try {
                val result = joinInviteByCode(inviteCode)
                result.value?.let { cacheJoinedServer(it) }
                setJoinResult(result)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                setJoinResult(
                    RsResult.err(
                        StoatAPIError(e.message ?: "NetworkError")
                    )
                )
            } finally {
                _isJoining = false
            }
        }
    }

    /**
     * The invite endpoint returns the newly joined server and its channels,
     * but the stock flow only closed this Activity. Hydrate both observable
     * caches immediately so the server rail and chat router can see it without
     * waiting for another app launch or a new Ready frame.
     */
    private suspend fun cacheJoinedServer(joined: InviteJoined) {
        val server = joined.server
        val serverId = server?.id
            ?: joined.channels?.firstNotNullOfOrNull { it.server }
            ?: return
        val channels = joined.channels.orEmpty().map { it.copy(server = serverId) }
        val channelIds = channels.mapNotNull { it.id }
            .ifEmpty { server?.channels.orEmpty() }

        if (server != null) {
            StoatAPI.serverCache[serverId] = server.copy(channels = channelIds)
        }
        channels.forEach { channel ->
            channel.id?.let { StoatAPI.channelCache[it] = channel }
        }

        // Persist the same small server/channel records used by the WebSocket
        // Ready handler. This keeps the joined server visible on the next cold
        // start, while the network join itself stays the only required request.
        try {
            withContext(Dispatchers.IO) {
                val database = Database(StoatAPIHost.storage.sqlDriver)
                val owner = server?.owner
                val name = server?.name
                if (owner != null && name != null) {
                    database.serverQueries.upsert(
                        serverId,
                        owner,
                        name,
                        server.description,
                        server.icon?.id,
                        server.banner?.id,
                        server.flags,
                    )
                }

                channels.forEach { channel ->
                    val id = channel.id ?: return@forEach
                    val channelName = channel.name ?: return@forEach
                    val type = channel.channelType ?: ChannelType.TextChannel
                    database.channelQueries.upsert(
                        id,
                        type.value,
                        channel.user,
                        channelName,
                        channel.owner,
                        channel.description,
                        if (type == ChannelType.DirectMessage) {
                            channel.recipients?.firstOrNull { it != StoatAPI.selfId }
                        } else {
                            null
                        },
                        channel.icon?.id,
                        channel.lastMessageID,
                        if (channel.active == true) 1L else 0L,
                        if (channel.nsfw == true) 1L else 0L,
                        serverId,
                    )
                }
            }
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            android.util.Log.w(
                "DuperInvite",
                "Server joined; local cache persistence will be refreshed on next sync.",
                e,
            )
        }
    }
"""
replace_once(invite_file, old_join, new_join, "hydrate joined server and channels immediately")

replace_once(
    invite_file,
    """fun InviteScreen(
    inviteCode: String?,
    onFinish: () -> Unit = {},
    viewModel: InviteViewModel = koinViewModel()
) {""",
    """fun InviteScreen(
    inviteCode: String?,
    onFinish: () -> Unit = {},
    onOpenTarget: (StoatWebLink) -> Unit,
    viewModel: InviteViewModel = koinViewModel()
) {""",
    "invite screen navigation callback",
)

replace_once(
    invite_file,
    """    LaunchedEffect(viewModel.joinResult) {
        if (viewModel.joinResult?.ok == true) {
            onFinish()
        }
    }
""",
    """    LaunchedEffect(viewModel.joinResult) {
        val joined = viewModel.joinResult?.value
        if (joined != null) {
            val previewChannel = viewModel.inviteResult?.value?.channelId
            val targetChannel = previewChannel?.takeIf {
                StoatAPI.channelCache.containsKey(it)
            } ?: joined.channels?.firstOrNull {
                it.channelType == ChannelType.TextChannel
            }?.id ?: joined.channels?.firstNotNullOfOrNull { it.id }

            when {
                targetChannel != null -> onOpenTarget(StoatWebLink.Channel(targetChannel))
                joined.server?.id != null -> onOpenTarget(StoatWebLink.Server(joined.server.id!!))
                else -> onFinish()
            }
        }
    }
""",
    "navigate to the joined server immediately",
)

old_button = """                                Button(
                                    onClick = {
                                        if (StoatAPI.serverCache.containsKey(invite?.serverId)) {
                                            invite?.channelId?.let {
                                                viewModel.navigateToServer(it)
                                            }
                                            onFinish()
                                        } else {
                                            viewModel.joinInvite(inviteCode)
                                        }
                                    },
                                    modifier = Modifier
                                        .testTag("accept_invite")
                                ) {
                                    Text(
                                        text = stringResource(
                                            if (StoatAPI.serverCache.containsKey(invite?.serverId)) Res.string.invite_open_server
                                                else Res.string.invite_join
                                        )
                                    )
                                }
"""
new_button = """                                Button(
                                    enabled = !viewModel.isJoining,
                                    onClick = {
                                        if (StoatAPI.serverCache.containsKey(invite?.serverId)) {
                                            val channelId = invite?.channelId
                                            if (channelId != null && StoatAPI.channelCache.containsKey(channelId)) {
                                                onOpenTarget(StoatWebLink.Channel(channelId))
                                            } else {
                                                invite?.serverId?.let {
                                                    onOpenTarget(StoatWebLink.Server(it))
                                                } ?: onFinish()
                                            }
                                        } else {
                                            viewModel.joinInvite(inviteCode)
                                        }
                                    },
                                    modifier = Modifier
                                        .testTag("accept_invite")
                                ) {
                                    if (viewModel.isJoining) {
                                        CircularProgressIndicator(
                                            modifier = Modifier.size(18.dp),
                                            strokeWidth = 2.dp,
                                        )
                                    } else {
                                        Text(
                                            text = stringResource(
                                                if (StoatAPI.serverCache.containsKey(invite?.serverId)) Res.string.invite_open_server
                                                    else Res.string.invite_join
                                            )
                                        )
                                    }
                                }
"""
replace_once(invite_file, old_button, new_button, "instant invite join state and open action")

print("Duper invite join now hydrates caches, persists the joined server, and opens its chat.")
