from pathlib import Path


ROOT = Path("for-android")


def replace_once(relative_path: str, old: str, new: str, label: str) -> None:
    path = ROOT / relative_path
    source = path.read_text(encoding="utf-8")
    if new in source:
        return
    if old not in source:
        raise SystemExit(f"Expected source block not found ({label}); refusing to patch.")
    path.write_text(source.replace(old, new, 1), encoding="utf-8")


# ---------------------------------------------------------------------------
# Android image work: reduce per-frame transitions and bitmap decode pressure
# on Android's low-RAM device class. Keep normal devices visually unchanged.
# ---------------------------------------------------------------------------
application = ROOT / "app/src/main/java/chat/stoat/StoatApplication.kt"
source = application.read_text(encoding="utf-8")

activity_import = "import android.app.Application\n"
if "import android.app.ActivityManager\n" not in source:
    if activity_import not in source:
        raise SystemExit("Could not find Application import in StoatApplication.")
    source = source.replace(
        activity_import,
        activity_import + "import android.app.ActivityManager\n",
        1,
    )

image_loader_import = "import coil3.ImageLoader\n"
if "import coil3.bitmapFactoryMaxParallelism\n" not in source:
    if image_loader_import not in source:
        raise SystemExit("Could not find Coil ImageLoader import.")
    source = source.replace(
        image_loader_import,
        image_loader_import + "import coil3.bitmapFactoryMaxParallelism\n",
        1,
    )

method_signature = "    override fun newImageLoader(context: Context): ImageLoader {"
method_start = source.find(method_signature)
if method_start < 0:
    raise SystemExit("Could not find newImageLoader in StoatApplication.")
method_end = source.find("\n    }\n", method_start)
if method_end < 0:
    raise SystemExit("Could not determine newImageLoader method boundary.")

new_method = """    override fun newImageLoader(context: Context): ImageLoader {
        val lowRamDevice = (context.getSystemService(Context.ACTIVITY_SERVICE) as? ActivityManager)
            ?.isLowRamDevice == true

        return ImageLoader.Builder(context)
            // Crossfades and simultaneous bitmap decodes can compete with scrolling.
            .crossfade(!lowRamDevice)
            .bitmapFactoryMaxParallelism(if (lowRamDevice) 2 else 3)
            .memoryCacheMaxSizePercentWhileInBackground(
                if (lowRamDevice) 0.15 else 0.25
            )
            .build()
    }"""

source = (
    source[:method_start]
    + new_method
    + source[method_end + len("\n    }"):]
)
application.write_text(source, encoding="utf-8")


# ---------------------------------------------------------------------------
# Markdown: message AST parsing is CPU work. Move it off the main/UI thread,
# including initial loads, pagination, and incremental history refreshes.
# ---------------------------------------------------------------------------
channel_file = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/channel/ChannelScreenViewModel.kt"
old_messages_to_items = """    private suspend fun messagesToItems(messages: Iterable<Message>): List<ChannelScreenItem> =
        messages.map { message ->
            if (message.system != null) {
                ChannelScreenItem.SystemMessage(message)
            } else {
                ChannelScreenItem.RegularMessage(message, parseAst(message.content))
            }
        }
"""
new_messages_to_items = """    private suspend fun messagesToItems(messages: Iterable<Message>): List<ChannelScreenItem> =
        withContext(Dispatchers.Default) {
            val result = ArrayList<ChannelScreenItem>()
            for (message in messages) {
                result += if (message.system != null) {
                    ChannelScreenItem.SystemMessage(message)
                } else {
                    ChannelScreenItem.RegularMessage(message, parseAst(message.content))
                }
            }
            result
        }
"""
replace_once(
    channel_file,
    old_messages_to_items,
    new_messages_to_items,
    "parse message markdown outside the UI thread",
)


# ---------------------------------------------------------------------------
# Reduce metadata retained by the in-memory message cache. The current
# channel still has its own recent-message list and persistent cache.
# ---------------------------------------------------------------------------
api_file = "core/api/src/commonMain/kotlin/chat/stoat/api/StoatAPI.kt"
replace_once(
    api_file,
    "    private const val MAX_MESSAGE_CACHE_ENTRIES = 600\n"
    "    private const val MESSAGE_CACHE_TRIM_TO = 500\n",
    "    private const val MAX_MESSAGE_CACHE_ENTRIES = 400\n"
    "    private const val MESSAGE_CACHE_TRIM_TO = 320\n",
    "reduce retained in-memory message metadata",
)


# ---------------------------------------------------------------------------
# Startup: local experiment flags are hydrated immediately. Health and geo
# checks are optional; run them after the first screen is ready so their
# requests do not compete with session validation and the initial READY sync.
# ---------------------------------------------------------------------------
entrypoint = "shared/src/commonMain/kotlin/chat/stoat/AppEntrypointViewModel.kt"
replace_once(
    entrypoint,
    "import kotlinx.coroutines.launch\n",
    "import kotlinx.coroutines.delay\n"
    "import kotlinx.coroutines.flow.first\n"
    "import kotlinx.coroutines.launch\n",
    "defer optional startup network work",
)

old_pre_startup = """    private fun doPreStartupTasks() {
        Logger.withTag("AppEntrypoint").d("Performing pre-startup tasks")
        viewModelScope.launch {
            Logger.withTag("AppEntrypoint").d("Hydrating Experiments from KV")
            Experiments.hydrateWithKv()
            Logger.withTag("AppEntrypoint").d("Performing health check")
            doHealthCheck()
            Logger.withTag("AppEntrypoint").d("Performing update geo state")
            updateGeoState()
        }
    }
"""
new_pre_startup = """    private fun doPreStartupTasks() {
        // Local settings are needed for first-screen routing; keep this immediate.
        viewModelScope.launch {
            Experiments.hydrateWithKv()
        }

        // These optional requests can wait until the first screen is visible.
        // Running them later avoids competing with login, WebSocket READY and
        // the initial channel/message fetch on slow mobile connections.
        viewModelScope.launch {
            isReady.first { it }
            delay(1_500)
            if (!isConnected.value) return@launch
            doHealthCheck()
            updateGeoState()
        }
    }
"""
replace_once(
    entrypoint,
    old_pre_startup,
    new_pre_startup,
    "defer nonessential health and geo requests until first screen",
)

old_health_check = """    private fun doHealthCheck() {
        viewModelScope.launch {
            try {
                val health = healthCheck()
                if (health.alert != null) {
                    activeAlert.emit(health)
                    isAlertActive.emit(true)
                }
            } catch (e: Exception) {
                Logger.withTag("AppEntrypoint").e("Failed to perform health check", e)
            }
        }
    }
"""
new_health_check = """    private suspend fun doHealthCheck() {
        try {
            val health = healthCheck()
            if (health.alert != null) {
                activeAlert.emit(health)
                isAlertActive.emit(true)
            }
        } catch (e: Exception) {
            Logger.withTag("AppEntrypoint").e("Failed to perform health check", e)
        }
    }
"""
replace_once(
    entrypoint,
    old_health_check,
    new_health_check,
    "run the deferred health check sequentially",
)


# ---------------------------------------------------------------------------
# Cold login: let the first screen appear before synchronizing unread counts.
# Realtime stays connected; unread counts catch up shortly after UI startup.
# ---------------------------------------------------------------------------
api_file = "core/api/src/commonMain/kotlin/chat/stoat/api/StoatAPI.kt"
old_login = """    suspend fun loginAs(token: String, refreshSelf: Boolean = true) {
        setSessionHeader(token)
        if (refreshSelf || selfId == null) fetchSelf()
        startSocketOps()
        unreads.sync()
    }
"""
new_login = """    suspend fun loginAs(
        token: String,
        refreshSelf: Boolean = true,
        syncUnreads: Boolean = true,
    ) {
        setSessionHeader(token)
        if (refreshSelf || selfId == null) fetchSelf()
        startSocketOps()
        if (syncUnreads) unreads.sync()
    }
"""
replace_once(
    api_file,
    old_login,
    new_login,
    "allow unread synchronization after first screen",
)

entrypoint = "shared/src/commonMain/kotlin/chat/stoat/AppEntrypointViewModel.kt"
replace_once(
    entrypoint,
    "                StoatAPI.loginAs(token, refreshSelf = false)\n",
    "                StoatAPI.loginAs(token, refreshSelf = false, syncUnreads = false)\n",
    "skip blocking unread sync during cold login",
)

polar_block = """                if (Experiments.usePolar.isEnabled) {
                    startWithDestination(Route.Main.Home)
                } else {
                    startWithDestination(Route.Chat)
                }
"""
deferred_unread_block = polar_block + """
                // Keep the first frame responsive; unread badges update right after startup.
                viewModelScope.launch {
                    delay(750)
                    runCatching { StoatAPI.unreads.sync() }
                }
"""
replace_once(
    entrypoint,
    polar_block,
    deferred_unread_block,
    "run unread synchronization after the first screen appears",
)

print("Duper extra low-end performance optimizations applied.")
