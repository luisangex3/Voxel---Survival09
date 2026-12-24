from pathlib import Path
import re

ROOT = Path("for-android")


def replace_once(relative_path: str, old: str, new: str, label: str) -> None:
    path = ROOT / relative_path
    source = path.read_text(encoding="utf-8")
    if new in source:
        return
    if old not in source:
        raise SystemExit(
            f"Expected source block not found ({label}); refusing a partial patch."
        )
    path.write_text(source.replace(old, new, 1), encoding="utf-8")


# Repair the earlier Coil insertion. The method is an Android extension on
# ImageLoader.Builder and must be imported and applied to the outer builder,
# not to the nested MemoryCache.Builder.
application = ROOT / "app/src/main/java/chat/stoat/StoatApplication.kt"
source = application.read_text(encoding="utf-8")

source = re.sub(
    r"(?m)^[ \t]*\.memoryCacheMaxSizePercentWhileInBackground\(0\.25\)[ \t]*\r?\n",
    "",
    source,
)

image_loader_import = "import coil3.ImageLoader\n"
extension_import = "import coil3.memoryCacheMaxSizePercentWhileInBackground\n"
if extension_import not in source:
    if image_loader_import not in source:
        raise SystemExit("Could not locate Coil ImageLoader import.")
    source = source.replace(
        image_loader_import,
        image_loader_import + extension_import,
        1,
    )

method_signature = "    override fun newImageLoader(context: Context): ImageLoader {"
annotated_signature = (
    "    @OptIn(coil3.annotation.ExperimentalCoilApi::class)\n"
    + method_signature
)
if annotated_signature not in source:
    if method_signature not in source:
        raise SystemExit("Could not locate StoatApplication.newImageLoader.")
    source = source.replace(method_signature, annotated_signature, 1)

method_start = source.find(method_signature)
method_end = source.find("\n    }\n", method_start)
if method_start < 0 or method_end < 0:
    raise SystemExit("Could not determine the newImageLoader method boundary.")

outer_build = source.rfind(".build()", method_start, method_end)
if outer_build < 0:
    raise SystemExit("Could not locate the outer Coil ImageLoader build call.")

line_start = source.rfind("\n", method_start, outer_build) + 1
indent = source[line_start:outer_build]
if indent.strip():
    raise SystemExit("Unexpected Coil build formatting; refusing a risky insertion.")

source = (
    source[:line_start]
    + indent + ".memoryCacheMaxSizePercentWhileInBackground(0.25)\n"
    + source[line_start:]
)
application.write_text(source, encoding="utf-8")


# Joining an invite returns the server and its accessible channels. Put those
# objects into the shared observable caches immediately so the server rail
# updates without waiting for a new READY frame or an app restart.
invites = "core/api/src/commonMain/kotlin/chat/stoat/api/routes/invites/Invites.kt"
replace_once(
    invites,
    "import chat.stoat.api.StoatAPIError\n",
    "import chat.stoat.api.StoatAPI\n"
    "import chat.stoat.api.StoatAPIError\n",
    "invite cache import",
)
replace_once(
    invites,
    """    val invite = StoatJson.decodeFromString(InviteJoined.serializer(), response)
    return RsResult.ok(invite)
""",
    """    val invite = StoatJson.decodeFromString(InviteJoined.serializer(), response)

    val joinedChannels = invite.channels.orEmpty()
    joinedChannels.forEach { channel ->
        channel.id?.let { channelId ->
            StoatAPI.channelCache[channelId] = channel
        }
    }

    val joinedServer = invite.server
    val serverId = joinedServer?.id
    if (joinedServer != null && serverId != null) {
        val mergedServer = StoatAPI.serverCache[serverId]
            ?.mergeWithPartial(joinedServer)
            ?: joinedServer
        val channelIds = (
            mergedServer.channels.orEmpty() + joinedChannels.mapNotNull { it.id }
        ).distinct()
        StoatAPI.serverCache[serverId] = mergedServer.copy(channels = channelIds)
    }

    return RsResult.ok(invite)
""",
    "populate server and channel caches after accepting invite",
)


# Make invite acceptance visible and route back into the main app. The old
# InviteActivity only closed itself after a successful POST, leaving the main
# activity with stale server/channel caches and no navigation event.
activity = "app/src/main/java/chat/stoat/activities/InviteActivity.kt"
replace_once(
    activity,
    "import android.os.Bundle\n",
    "import android.content.Intent\n"
    "import android.os.Bundle\n",
    "invite main activity intent import",
)
replace_once(
    activity,
    """            InviteScreen(
                inviteCode = inviteCode,
                onFinish = { finish() }
            )
""",
    """            InviteScreen(
                inviteCode = inviteCode,
                onFinish = { finish() },
                onOpenServer = { channelId, serverId ->
                    val mainIntent = Intent(this@InviteActivity, MainActivity::class.java).apply {
                        flags = Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP
                        channelId?.let { putExtra("channelId", it) }
                        serverId?.let { putExtra("serverId", it) }
                    }
                    startActivity(mainIntent)
                    finish()
                }
            )
""",
    "route accepted invite into MainActivity",
)
replace_once(
    activity,
    "import kotlinx.coroutines.launch\n",
    "import kotlinx.coroutines.CancellationException\n"
    "import kotlinx.coroutines.launch\n",
    "invite cancellation import",
)
replace_once(
    activity,
    """    private var _joinResult by mutableStateOf<RsResult<InviteJoined, StoatAPIError>?>(null)
    val joinResult: RsResult<InviteJoined, StoatAPIError>?
        get() = _joinResult

    fun setJoinResult(joinResult: RsResult<InviteJoined, StoatAPIError>?) {
        _joinResult = joinResult
    }
""",
    """    private var _joinResult by mutableStateOf<RsResult<InviteJoined, StoatAPIError>?>(null)
    val joinResult: RsResult<InviteJoined, StoatAPIError>?
        get() = _joinResult

    private var _isJoining by mutableStateOf(false)
    val isJoining: Boolean
        get() = _isJoining

    private var _joinFailure by mutableStateOf<String?>(null)
    val joinFailure: String?
        get() = _joinFailure

    fun setJoinResult(joinResult: RsResult<InviteJoined, StoatAPIError>?) {
        _joinResult = joinResult
    }
""",
    "invite joining UI state",
)
replace_once(
    activity,
    """    fun joinInvite(inviteCode: String) {
        viewModelScope.launch {
            val result = joinInviteByCode(inviteCode)
            setJoinResult(result)
        }
    }
""",
    """    fun joinInvite(inviteCode: String) {
        if (_isJoining) return
        viewModelScope.launch {
            _isJoining = true
            _joinFailure = null
            try {
                setJoinResult(joinInviteByCode(inviteCode))
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                _joinFailure = e.message ?: "No se pudo unir al servidor. Comprueba tu conexión e inténtalo de nuevo."
            } finally {
                _isJoining = false
            }
        }
    }
""",
    "prevent duplicate invite joins and handle network errors",
)
replace_once(
    activity,
    """fun InviteScreen(
    inviteCode: String?,
    onFinish: () -> Unit = {},
    viewModel: InviteViewModel = koinViewModel()
) {""",
    """fun InviteScreen(
    inviteCode: String?,
    onFinish: () -> Unit = {},
    onOpenServer: (String?, String?) -> Unit = { _, _ -> onFinish() },
    viewModel: InviteViewModel = koinViewModel()
) {""",
    "invite screen navigation callback",
)
replace_once(
    activity,
    """    LaunchedEffect(viewModel.joinResult) {
        if (viewModel.joinResult?.ok == true) {
            onFinish()
        }
    }
""",
    """    LaunchedEffect(viewModel.joinResult) {
        val joinResult = viewModel.joinResult
        if (joinResult?.ok == true) {
            val joined = joinResult.value ?: return@LaunchedEffect
            val invitedChannelId = viewModel.inviteResult?.value?.channelId
                ?.takeIf { StoatAPI.channelCache.containsKey(it) }
            val channelId = invitedChannelId
                ?: joined.channels?.firstOrNull()?.id
                ?: joined.server?.channels?.firstOrNull()
            val serverId = joined.server?.id
                ?: viewModel.inviteResult?.value?.serverId
            onOpenServer(channelId, serverId)
        }
    }
""",
    "navigate immediately when join request succeeds",
)
replace_once(
    activity,
    """                            Spacer(modifier = Modifier.height(16.dp))

                            Row {
""",
    """                            Spacer(modifier = Modifier.height(16.dp))

                            viewModel.joinFailure?.let { message ->
                                Text(
                                    text = message,
                                    color = MaterialTheme.colorScheme.error,
                                    textAlign = TextAlign.Center,
                                    modifier = Modifier.fillMaxWidth()
                                )
                                Spacer(modifier = Modifier.height(8.dp))
                            }

                            Row {
""",
    "display invite network errors",
)
replace_once(
    activity,
    """                                Button(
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
""",
    """                                Button(
                                    enabled = !viewModel.isJoining,
                                    onClick = {
                                        val serverId = invite?.serverId
                                        if (serverId != null && StoatAPI.serverCache.containsKey(serverId)) {
                                            val channelId = invite?.channelId
                                                ?.takeIf { StoatAPI.channelCache.containsKey(it) }
                                                ?: StoatAPI.serverCache[serverId]?.channels
                                                    ?.firstOrNull { StoatAPI.channelCache.containsKey(it) }
                                            onOpenServer(channelId, serverId)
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
                                            strokeWidth = 2.dp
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
""",
    "fast invite feedback and immediate open-server navigation",
)


# If navigation arrives from InviteActivity, support a serverId extra as a
# fallback when an invite contains no directly accessible channel id.
main_activity = "app/src/main/java/chat/stoat/activities/MainActivity.kt"
replace_once(
    main_activity,
    """        val channelId = intent.getStringExtra("channelId") ?: return
        val messageId = intent.getStringExtra("messageId")
""",
    """        val channelId = intent.getStringExtra("channelId")
        if (channelId == null) {
            intent.getStringExtra("serverId")?.let { serverId ->
                NotificationDeepLink.pendingNavigation.value = StoatWebLink.Server(serverId)
            }
            return
        }
        val messageId = intent.getStringExtra("messageId")
""",
    "support server-only invite navigation",
)

print("Duper invite navigation, immediate server cache updates, Coil memory tuning, and join feedback applied.")
