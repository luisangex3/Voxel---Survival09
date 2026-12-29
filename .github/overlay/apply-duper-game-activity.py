from pathlib import Path

ROOT = Path("for-android")


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def write(path: str, content: str) -> None:
    target = ROOT / path
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        current = target.read_text(encoding="utf-8")
        if current == content:
            return
        raise SystemExit("Refusing to overwrite unexpected existing file: " + path)
    target.write_text(content, encoding="utf-8")


def replace_once(path: str, old: str, new: str, label: str) -> None:
    source = read(path)
    if new in source:
        return
    count = source.count(old)
    if count != 1:
        raise SystemExit("Expected one patch point for " + label + " in " + path + "; found " + str(count))
    write_existing(path, source.replace(old, new, 1))


def write_existing(path: str, content: str) -> None:
    (ROOT / path).write_text(content, encoding="utf-8")


def remove_once(path: str, old: str, label: str) -> None:
    source = read(path)
    if old not in source:
        return
    if source.count(old) != 1:
        raise SystemExit("Expected one removal point for " + label + " in " + path)
    write_existing(path, source.replace(old, "", 1))


# 1. Draw the first frame immediately. The entry screen can continue loading
# while the user sees a lightweight splash/disconnected state.
activity = "app/src/main/java/chat/stoat/activities/MainActivity.kt"
remove_once(activity, "import android.view.View\n", "unused blocking content View import")
remove_once(activity, "import android.view.ViewTreeObserver\n", "blocking pre-draw listener import")
old_predraw = """        val content: View = findViewById(android.R.id.content)
        content.viewTreeObserver.addOnPreDrawListener(
            object : ViewTreeObserver.OnPreDrawListener {
                override fun onPreDraw(): Boolean {
                    // Check whether the initial data is ready.
                    return if (viewModel.isReady.value) {
                        // The content is ready. Start drawing.
                        content.viewTreeObserver.removeOnPreDrawListener(this)
                        true
                    } else {
                        // The content isn't ready. Suspend.
                        false
                    }
                }
            }
        )
"""
remove_once(activity, old_predraw, "network-dependent first-frame blocker")
replace_once(
    activity,
    "import chat.stoat.internals.toStoatWebLinkOrNull\n",
    "import chat.stoat.internals.toStoatWebLinkOrNull\nimport chat.stoat.platform.AndroidGameActivityController\n",
    "game activity controller import",
)
replace_once(
    activity,
    "        super.onResume()\n",
    "        super.onResume()\n        AndroidGameActivityController.syncService(this)\n",
    "resume game activity service after usage-access settings",
)

# Unread counts are deferred by the existing performance overlay and the
# cached-first entrypoint schedules a post-render refresh.
# 3. Remove the redundant health probe and duplicate session validation.
# Restore cached identity and the chat shell when offline, then reconnect in
# the background once Android reports an available network.
vm = "shared/src/commonMain/kotlin/chat/stoat/AppEntrypointViewModel.kt"
remove_once(vm, "import chat.stoat.api.StoatHttp\n", "unused health probe HTTP import")
remove_once(vm, "import chat.stoat.api.api\n", "unused health probe URL import")
remove_once(vm, "import io.ktor.client.request.get\n", "unused health probe GET import")
vm_source = read(vm)
for import_line in (
    "import kotlinx.coroutines.CancellationException",
    "import kotlinx.coroutines.Job",
    "import kotlinx.coroutines.delay",
    "import kotlinx.coroutines.isActive",
    "import kotlinx.coroutines.currentCoroutineContext",
):
    if import_line + "\n" not in vm_source:
        package_marker = "package chat.stoat\n"
        if package_marker not in vm_source:
            raise SystemExit("Could not find package declaration in AppEntrypointViewModel.")
        vm_source = vm_source.replace(package_marker, package_marker + import_line + "\n", 1)

write_existing(vm, vm_source)

replace_once(
    vm,
    "import chat.stoat.core.model.schemas.HealthNotice\n",
    "import chat.stoat.core.model.schemas.HealthNotice\nimport chat.stoat.core.model.schemas.User\nimport chat.stoat.platform.GameActivityController\n",
    "cached offline user import",
)
remove_once(
    vm,
    """    private suspend fun canReachStoat(): Boolean {
        try {
            val res = StoatHttp.get("/".api())
            return res.status.value == 200
        } catch (e: Exception) {
            return false
        }
    }

""",
    "extra root health request before login",
)
replace_once(
    vm,
    "    var isConnected = MutableStateFlow(false)\n",
    "    var isConnected = MutableStateFlow(true)\n",
    "avoid an initial false offline-screen flash",
)
replace_once(
    vm,
    """class AppEntrypointViewModel(
    private val kvStorage: KVStorage,
    private val networkStatus: NetworkStatus,
) : ViewModel() {
    val nextDestination = MutableStateFlow<Route?>(null)
    var isConnected = MutableStateFlow(true)
    val isReady = MutableStateFlow(false)
""",
    """class AppEntrypointViewModel(
    private val kvStorage: KVStorage,
    private val networkStatus: NetworkStatus,
    private val gameActivityController: GameActivityController,
) : ViewModel() {
    val nextDestination = MutableStateFlow<Route?>(null)
    var isConnected = MutableStateFlow(true)
    val isReady = MutableStateFlow(false)
    private var sessionRecoveryJob: Job? = null
""",
    "cached-first start and game tracking dependency",
)
start = "    fun checkLoggedInState() {"
end = "\n    fun logOut() {"
source = read(vm)
start_index = source.find(start)
end_index = source.find(end, start_index + len(start))
if start_index < 0 or end_index < 0:
    raise SystemExit("Could not locate AppEntrypointViewModel.checkLoggedInState.")
new_method = """    private fun syncUnreadCountsAfterStartup() {
        viewModelScope.launch {
            delay(750)
            try {
                StoatAPI.unreads.sync()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                Logger.withTag("AppEntrypoint").w("Unread counts will catch up on the next sync")
            }
        }
    }

    fun checkLoggedInState() {
        sessionRecoveryJob?.cancel()
        viewModelScope.launch {
            Logger.withTag("AppEntrypoint").d("Restoring cached session before network synchronization")
            val token = kvStorage.get("sessionToken")
            val id = kvStorage.get("sessionId") ?: ""
            val cachedSelfId = kvStorage.get("selfId")

            // First paint uses the last local session and cached conversations.
            // Authentication, realtime and unread synchronization happen after it.
            if (!token.isNullOrBlank() && !cachedSelfId.isNullOrBlank()) {
                StoatAPI.setSessionHeader(token)
                StoatAPI.setSessionId(id)
                StoatAPI.selfId = cachedSelfId
                if (StoatAPI.userCache[cachedSelfId] == null) {
                    StoatAPI.userCache[cachedSelfId] = User.getPlaceholder(cachedSelfId)
                }
                isConnected.emit(true)
                startWithDestination(
                    if (Experiments.usePolar.isEnabled) Route.Main.Home else Route.Chat
                )
                sessionRecoveryJob = viewModelScope.launch {
                    recoverSavedSession(token, id)
                }
                return@launch
            }

            val online = networkStatus.isOnline()
            isConnected.emit(online)
            if (!online) {
                startWithoutDestination()
                return@launch
            }
            if (token.isNullOrBlank()) {
                startWithDestination(Route.Login.Greeting)
                return@launch
            }

            try {
                if (needsOnboarding(token)) {
                    startWithDestination(Route.Register.Onboarding)
                    return@launch
                }
                StoatAPI.loginAs(token, syncUnreads = false)
                StoatAPI.setSessionId(id)
                StoatAPI.selfId?.let { kvStorage.set("selfId", it) }
                gameActivityController.refresh()
                    syncUnreadCountsAfterStartup()
                startWithDestination(
                    if (Experiments.usePolar.isEnabled) Route.Main.Home else Route.Chat
                )
            } catch (e: HitRateLimitException) {
                Logger.withTag("AppEntrypoint").e("Rate limited while signing in", e)
                toasts.tryEmit(getString(Res.string.rate_limit_toast))
                startWithoutDestination()
            } catch (e: Exception) {
                Logger.withTag("AppEntrypoint").e("Failed to restore the saved session", e)
                isConnected.emit(false)
                startWithoutDestination()
            }
        }
    }

    private suspend fun recoverSavedSession(token: String, id: String) {
        var retryDelayMs = 15_000L
        while (currentCoroutineContext().isActive) {
            if (networkStatus.isOnline()) {
                try {
                    if (needsOnboarding(token)) {
                        startWithDestination(Route.Register.Onboarding)
                        return
                    }
                    StoatAPI.loginAs(token, syncUnreads = false)
                    StoatAPI.setSessionId(id)
                    StoatAPI.selfId?.let { kvStorage.set("selfId", it) }
                    gameActivityController.refresh()
                    syncUnreadCountsAfterStartup()
                    couldNotLogIn.emit(false)
                    return
                } catch (e: CancellationException) {
                    throw e
                } catch (e: HitRateLimitException) {
                    Logger.withTag("AppEntrypoint").w("Rate limited during session recovery", e)
                    toasts.tryEmit(getString(Res.string.rate_limit_toast))
                } catch (e: Exception) {
                    Logger.withTag("AppEntrypoint").w("Session recovery will retry", e)
                }
            }
            delay(retryDelayMs)
            retryDelayMs = (retryDelayMs * 2).coerceAtMost(60_000L)
        }
    }
"""
write_existing(vm, source[:start_index] + new_method + source[end_index:])

# 4. Common API model and routes. This is separate from Status.text so the
# user's manually chosen profile status is never overwritten.
model_path = "core/model/src/commonMain/kotlin/chat/stoat/core/model/schemas/GameActivity.kt"
model_content = r'''package chat.stoat.core.model.schemas

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class GameActivity(
    @SerialName("user_id")
    val userId: String,
    @SerialName("game_name")
    val gameName: String,
    @SerialName("package_name")
    val packageName: String,
    @SerialName("started_at")
    val startedAt: String,
    @SerialName("last_seen_at")
    val lastSeenAt: String,
)

@Serializable
data class GameActivityResponse(
    val activity: GameActivity? = null,
)
'''
write(model_path, model_content)

route_path = "core/api/src/commonMain/kotlin/chat/stoat/api/routes/user/GameActivity.kt"
route_content = r'''package chat.stoat.api.routes.user

import chat.stoat.api.StoatHttp
import chat.stoat.api.StoatJson
import chat.stoat.api.api
import chat.stoat.core.model.schemas.GameActivity
import chat.stoat.core.model.schemas.GameActivityResponse
import io.ktor.client.request.delete
import io.ktor.client.request.get
import io.ktor.client.request.post
import io.ktor.client.request.setBody
import io.ktor.client.statement.bodyAsText
import io.ktor.http.ContentType
import io.ktor.http.contentType
import io.ktor.http.isSuccess
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
private data class PublishGameActivityBody(
    @SerialName("game_name") val gameName: String,
    @SerialName("package_name") val packageName: String,
    @SerialName("started_at") val startedAt: String,
)

suspend fun publishGameActivity(
    gameName: String,
    packageName: String,
    startedAt: String,
): GameActivity? {
    val response = StoatHttp.post("/game-activity".api()) {
        contentType(ContentType.Application.Json)
        setBody(PublishGameActivityBody(gameName, packageName, startedAt))
    }
    val content = response.bodyAsText()
    if (!response.status.isSuccess()) {
        throw IllegalStateException("Game activity publish failed: " + response.status.value)
    }
    return StoatJson.decodeFromString(GameActivityResponse.serializer(), content).activity
}

suspend fun clearGameActivity() {
    val response = StoatHttp.delete("/game-activity".api())
    if (!response.status.isSuccess()) {
        throw IllegalStateException("Game activity clear failed: " + response.status.value)
    }
}

suspend fun fetchGameActivity(userId: String): GameActivity? {
    val response = StoatHttp.get("/game-activity/$userId".api())
    if (response.status.value == 404) return null
    val content = response.bodyAsText()
    if (!response.status.isSuccess()) {
        throw IllegalStateException("Game activity read failed: " + response.status.value)
    }
    return StoatJson.decodeFromString(GameActivityResponse.serializer(), content).activity
}
'''
write(route_path, route_content)

# 5. Platform-neutral control contract; Android supplies the usage-access
# permission screen, foreground service and installed-app list.
controller_path = "shared/src/commonMain/kotlin/chat/stoat/platform/GameActivityController.kt"
controller_content = r'''package chat.stoat.platform

import kotlinx.coroutines.flow.StateFlow

data class GameApplication(
    val packageName: String,
    val label: String,
    val isGameCategory: Boolean,
)

interface GameActivityController {
    val isSupported: Boolean
    val isSharing: StateFlow<Boolean>
    val hasUsageAccess: StateFlow<Boolean>
    val selectedPackages: StateFlow<Set<String>>

    fun enableSharing()
    fun disableSharing()
    fun refresh()
    suspend fun installedApplications(): List<GameApplication>
    fun setApplicationTracked(packageName: String, tracked: Boolean)
}
'''
write(controller_path, controller_content)

# 6. Android controller. Game-category APKs are detected automatically;
# sideloaded/custom APKs with a generic category can be selected manually.
android_controller_path = "app/src/main/java/chat/stoat/platform/AndroidGameActivityController.kt"
android_controller_content = r'''package chat.stoat.platform

import android.app.AppOpsManager
import android.content.Context
import android.content.Intent
import android.content.pm.ApplicationInfo
import android.content.pm.LauncherApps
import android.os.Process
import android.provider.Settings
import androidx.core.content.ContextCompat
import chat.stoat.api.routes.user.clearGameActivity
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.withContext

class AndroidGameActivityController(
    private val context: Context,
) : GameActivityController {
    private val preferences = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    private val sharingState = MutableStateFlow(preferences.getBoolean(KEY_ENABLED, false))
    private val usageAccessState = MutableStateFlow(hasUsageAccess(context))
    private val selectedState = MutableStateFlow(
        preferences.getStringSet(KEY_SELECTED_PACKAGES, emptySet())?.toSet().orEmpty()
    )

    init {
        activeInstance = this
        refresh()
    }

    override val isSupported: Boolean = true
    override val isSharing: StateFlow<Boolean> = sharingState
    override val hasUsageAccess: StateFlow<Boolean> = usageAccessState
    override val selectedPackages: StateFlow<Set<String>> = selectedState

    override fun enableSharing() {
        preferences.edit().putBoolean(KEY_ENABLED, true).apply()
        refresh()
        if (!usageAccessState.value) {
            runCatching {
                context.startActivity(
                    Intent(Settings.ACTION_USAGE_ACCESS_SETTINGS)
                        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                )
            }
        }
    }

    override fun disableSharing() {
        preferences.edit().putBoolean(KEY_ENABLED, false).apply()
        refresh()
        scope.launch { runCatching { clearGameActivity() } }
    }

    override fun refresh() {
        val allowed = hasUsageAccess(context)
        usageAccessState.value = allowed
        sharingState.value = preferences.getBoolean(KEY_ENABLED, false)
        selectedState.value =
            preferences.getStringSet(KEY_SELECTED_PACKAGES, emptySet())?.toSet().orEmpty()

        if (sharingState.value && allowed && chat.stoat.api.StoatAPI.sessionToken.isNotBlank()) {
            startTracker(context)
        } else {
            context.stopService(Intent(context, GameActivityService::class.java))
        }
    }

    override suspend fun installedApplications(): List<GameApplication> = withContext(Dispatchers.IO) {
        val launcherApps = context.getSystemService(LauncherApps::class.java)
        launcherApps.getActivityList(null, Process.myUserHandle())
            .mapNotNull { activity ->
                val info = activity.applicationInfo
                val packageName = info.packageName
                if (packageName == context.packageName) return@mapNotNull null
                val isSystem = info.flags and ApplicationInfo.FLAG_SYSTEM != 0
                if (isSystem) return@mapNotNull null
                GameApplication(
                    packageName = packageName,
                    label = activity.label?.toString()?.takeIf { it.isNotBlank() } ?: packageName,
                    isGameCategory = android.os.Build.VERSION.SDK_INT >= 26 &&
                        info.category == ApplicationInfo.CATEGORY_GAME,
                )
            }
            .distinctBy { it.packageName }
            .sortedWith(compareByDescending<GameApplication> { it.isGameCategory }.thenBy { it.label.lowercase() })
    }

    override fun setApplicationTracked(packageName: String, tracked: Boolean) {
        val next = selectedState.value.toMutableSet()
        if (tracked) next.add(packageName) else next.remove(packageName)
        preferences.edit().putStringSet(KEY_SELECTED_PACKAGES, next).apply()
        selectedState.value = next
    }

    companion object {
        private var activeInstance: AndroidGameActivityController? = null
        private const val PREFS = "duper_game_activity"
        private const val KEY_ENABLED = "sharing_enabled"
        private const val KEY_SELECTED_PACKAGES = "selected_packages"

        fun hasUsageAccess(context: Context): Boolean {
            val appOps = context.getSystemService(Context.APP_OPS_SERVICE) as AppOpsManager
            return runCatching {
                appOps.checkOpNoThrow(
                    AppOpsManager.OPSTR_GET_USAGE_STATS,
                    Process.myUid(),
                    context.packageName,
                ) == AppOpsManager.MODE_ALLOWED
            }.getOrDefault(false)
        }

        fun startTracker(context: Context) {
            val intent = Intent(context, GameActivityService::class.java)
            runCatching {
                if (android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.O) {
                    ContextCompat.startForegroundService(context, intent)
                } else {
                    context.startService(intent)
                }
            }
        }

        fun syncService(context: Context) {
            val preferences = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            val enabled = preferences.getBoolean(KEY_ENABLED, false)
            val instance = activeInstance
            if (instance != null) {
                instance.refresh()
                return
            }
            if (enabled && hasUsageAccess(context) &&
                chat.stoat.api.StoatAPI.sessionToken.isNotBlank()
            ) {
                startTracker(context)
            } else {
                context.stopService(Intent(context, GameActivityService::class.java))
            }
        }

        fun selectedPackages(context: Context): Set<String> =
            context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
                .getStringSet(KEY_SELECTED_PACKAGES, emptySet())?.toSet().orEmpty()
    }
}
'''
write(android_controller_path, android_controller_content)

# 7. Foreground service reads Android's app-usage events locally. It uploads
# only the selected game's name/package and session start time. Heartbeats are
# coalesced to one per minute; no screenshots or screen content are collected.
service_path = "app/src/main/java/chat/stoat/platform/GameActivityService.kt"
service_content = r'''package chat.stoat.platform

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.app.usage.UsageEvents
import android.app.usage.UsageStatsManager
import android.content.Context
import android.content.Intent
import android.content.pm.ApplicationInfo
import android.graphics.Bitmap
import android.graphics.Canvas
import android.os.Build
import android.os.IBinder
import android.util.Log
import chat.stoat.R
import chat.stoat.api.routes.user.clearGameActivity
import chat.stoat.api.routes.user.publishGameActivity
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlin.time.Instant

private data class ForegroundGameCandidate(
    val packageName: String,
    val startedAt: Long,
)

class GameActivityService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var trackingJob: Job? = null
    private var currentPackage: String? = null
    private var currentStartedAt = 0L
    private var lastPublishedAt = 0L
    private var foregroundPackage: String? = null
    private var foregroundStartedAt = 0L
    private var firstUsageQuery = true

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        createNotificationChannel()
        startAsForeground()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (!AndroidGameActivityController.hasUsageAccess(this)) {
            stopSelf()
            return START_NOT_STICKY
        }
        if (trackingJob?.isActive != true) {
            trackingJob = scope.launch { trackingLoop() }
        }
        return START_STICKY
    }

    private fun appIconBitmap(packageName: String): Bitmap? = runCatching {
        val drawable = packageManager.getApplicationIcon(packageName)
        val size = (resources.displayMetrics.density * 64f).toInt().coerceAtLeast(48)
        val bitmap = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(bitmap)
        drawable.setBounds(0, 0, size, size)
        drawable.draw(canvas)
        bitmap
    }.getOrNull()

    private fun startAsForeground(
        packageName: String? = null,
        startedAt: Long = 0L,
    ) {
        val gameLabel = packageName?.let { pkg ->
            runCatching {
                packageManager.getApplicationInfo(pkg, 0)
                    .let { packageManager.getApplicationLabel(it).toString() }
            }.getOrDefault(pkg)
        }
        val builder = if (Build.VERSION.SDK_INT >= 26) {
            Notification.Builder(this, CHANNEL_ID)
        } else {
            @Suppress("DEPRECATION")
            Notification.Builder(this)
        }
        val notificationBuilder = builder
            .setSmallIcon(R.drawable.ic_notification_monochrome)
            .setContentTitle(gameLabel?.let { "Jugando: $it" } ?: "Duper · actividad de juego")
            .setContentText(
                if (gameLabel == null) {
                    "Compartiendo el juego que estás usando"
                } else {
                    val elapsedMinutes = (System.currentTimeMillis() - startedAt)
                        .coerceAtLeast(0L) / 60_000L
                    val hours = elapsedMinutes / 60L
                    val minutes = elapsedMinutes % 60L
                    val duration = if (hours > 0L) {
                        "$hours h $minutes min"
                    } else {
                        "$elapsedMinutes min"
                    }
                    "Tiempo de juego: $duration"
                }
            )
            .setCategory(Notification.CATEGORY_SERVICE)
            .setOngoing(true)
            .setOnlyAlertOnce(true)

        if (packageName != null) {
            appIconBitmap(packageName)?.let(notificationBuilder::setLargeIcon)
        }
        val notification = notificationBuilder.build()

        if (Build.VERSION.SDK_INT >= 34) {
            startForeground(
                NOTIFICATION_ID,
                notification,
                android.content.pm.ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE,
            )
        } else {
            startForeground(NOTIFICATION_ID, notification)
        }
    }

    private fun createNotificationChannel() {
        if (Build.VERSION.SDK_INT < 26) return
        val manager = getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(
            NotificationChannel(
                CHANNEL_ID,
                "Actividad de juego",
                NotificationManager.IMPORTANCE_LOW,
            ).apply {
                description = "Indica cuándo Duper está compartiendo tu juego actual."
            }
        )
    }

    private suspend fun trackingLoop() {
        while (scope.isActive) {
            try {
                val foreground = readForegroundPackage()
                val game = foreground?.takeIf { isTrackedGame(it.packageName) }
                updateActivity(game?.packageName, game?.startedAt ?: System.currentTimeMillis())
            } catch (error: CancellationException) {
                throw error
            } catch (error: Exception) {
                Log.w(TAG, "Game activity scan failed", error)
            }
            delay(POLL_INTERVAL_MS)
        }
    }

    private fun readForegroundPackage(): ForegroundGameCandidate? {
        val manager = getSystemService(Context.USAGE_STATS_SERVICE) as? UsageStatsManager
            ?: return null
        val now = System.currentTimeMillis()
        val from = if (firstUsageQuery) now - INITIAL_LOOKBACK_MS else now - EVENT_OVERLAP_MS
        firstUsageQuery = false
        val events = manager.queryEvents(from, now) ?: return null
        val event = UsageEvents.Event()

        while (events.hasNextEvent()) {
            events.getNextEvent(event)
            val packageName = event.packageName ?: continue
            when (event.eventType) {
                UsageEvents.Event.ACTIVITY_RESUMED,
                UsageEvents.Event.MOVE_TO_FOREGROUND -> {
                    foregroundPackage = packageName
                    foregroundStartedAt = event.timeStamp
                }

                UsageEvents.Event.ACTIVITY_PAUSED,
                UsageEvents.Event.MOVE_TO_BACKGROUND -> {
                    if (foregroundPackage == packageName) {
                        foregroundPackage = null
                        foregroundStartedAt = 0L
                    }
                }

                UsageEvents.Event.KEYGUARD_SHOWN -> {
                    foregroundPackage = null
                    foregroundStartedAt = 0L
                }
            }
        }
        val activePackage = foregroundPackage ?: return null
        return ForegroundGameCandidate(
            packageName = activePackage,
            startedAt = foregroundStartedAt.takeIf { it > 0L } ?: now,
        )
    }

    private fun isTrackedGame(packageName: String): Boolean {
        if (packageName == applicationContext.packageName) return false
        if (packageName in AndroidGameActivityController.selectedPackages(this)) return true
        return runCatching {
            val info = packageManager.getApplicationInfo(packageName, 0)
            Build.VERSION.SDK_INT >= 26 && info.category == ApplicationInfo.CATEGORY_GAME
        }.getOrDefault(false)
    }

    private fun updateActivity(
        packageName: String?,
        foregroundStartedAt: Long = System.currentTimeMillis(),
    ) {
        val now = System.currentTimeMillis()
        if (packageName == null) {
            if (currentPackage != null) {
                currentPackage = null
                currentStartedAt = 0L
                lastPublishedAt = 0L
                scope.launch(Dispatchers.Main) { startAsForeground() }
                scope.launch { runCatching { clearGameActivity() } }
            }
            return
        }

        if (currentPackage != packageName) {
            currentPackage = packageName
            currentStartedAt = foregroundStartedAt
                .coerceIn(now - INITIAL_LOOKBACK_MS, now)
            lastPublishedAt = 0L
        }

        if (lastPublishedAt == 0L || now - lastPublishedAt >= HEARTBEAT_INTERVAL_MS) {
            val pkg = currentPackage ?: return
            val startedAt = currentStartedAt
            val label = runCatching {
                packageManager.getApplicationInfo(pkg, 0).let { packageManager.getApplicationLabel(it).toString() }
            }.getOrDefault(pkg)
            lastPublishedAt = now
            // Keep the persistent Android notification in sync with the game,
            // its app icon and the elapsed play time.
            scope.launch(Dispatchers.Main) { startAsForeground(pkg, startedAt) }
            scope.launch {
                try {
                    publishGameActivity(
                        gameName = label.take(80),
                        packageName = pkg,
                        startedAt = Instant.fromEpochMilliseconds(startedAt).toString(),
                    )
                } catch (error: CancellationException) {
                    throw error
                } catch (error: Exception) {
                    Log.w(TAG, "Could not publish game activity; next heartbeat will retry", error)
                    lastPublishedAt = 0L
                }
            }
        }
    }

    override fun onDestroy() {
        trackingJob?.cancel()
        scope.cancel()
        super.onDestroy()
    }

    companion object {
        private const val TAG = "DuperGameActivity"
        private const val CHANNEL_ID = "duper_game_activity"
        private const val NOTIFICATION_ID = 7314
        private const val POLL_INTERVAL_MS = 15_000L
        private const val HEARTBEAT_INTERVAL_MS = 60_000L
        private const val EVENT_OVERLAP_MS = 120_000L
        private const val INITIAL_LOOKBACK_MS = 12 * 60 * 60 * 1000L
    }
}
'''
write(service_path, service_content)

# 8. Profile UI. The card polls only while a profile sheet is open. Custom
# statuses remain untouched. The owner can opt in and choose sideloaded apps.
ui_path = "shared/src/commonMain/kotlin/chat/stoat/sheets/GameActivityProfileSection.kt"
ui_content = r'''package chat.stoat.sheets

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.Checkbox
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import chat.stoat.api.StoatAPI
import chat.stoat.api.routes.user.fetchGameActivity
import chat.stoat.core.model.schemas.GameActivity
import chat.stoat.platform.GameActivityController
import chat.stoat.platform.GameApplication
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlin.time.Clock
import kotlin.time.Instant
import org.koin.compose.koinInject

@Composable
internal fun GameActivityProfileSection(userId: String) {
    val controller = koinInject<GameActivityController>()
    val isSelf = userId == StoatAPI.selfId
    val sharing by controller.isSharing.collectAsState()
    val hasUsageAccess by controller.hasUsageAccess.collectAsState()
    val selectedPackages by controller.selectedPackages.collectAsState()
    val scope = rememberCoroutineScope()

    var activity by remember(userId) { mutableStateOf<GameActivity?>(null) }
    var nowMillis by remember { mutableLongStateOf(Clock.System.now().toEpochMilliseconds()) }
    var showAppPicker by remember { mutableStateOf(false) }
    var installedApps by remember { mutableStateOf<List<GameApplication>>(emptyList()) }

    LaunchedEffect(userId) {
        while (true) {
            activity = runCatching { fetchGameActivity(userId) }.getOrNull()
            delay(30_000)
        }
    }
    LaunchedEffect(activity?.startedAt) {
        while (true) {
            nowMillis = Clock.System.now().toEpochMilliseconds()
            delay(1_000)
        }
    }

    activity?.let { current ->
        val start = runCatching { Instant.parse(current.startedAt).toEpochMilliseconds() }.getOrNull()
        val elapsedSeconds = start?.let { ((nowMillis - it) / 1000).coerceAtLeast(0) } ?: 0L
        val hours = elapsedSeconds / 3600
        val minutes = (elapsedSeconds % 3600) / 60
        val duration = if (hours > 0) {
            hours.toString() + " h " + minutes.toString() + " min"
        } else {
            minutes.toString() + " min"
        }
        Card(Modifier.fillMaxWidth()) {
            Column(
                Modifier.padding(14.dp),
                verticalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                Text("Jugando ahora", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.primary)
                Text(current.gameName, style = MaterialTheme.typography.titleMedium)
                Text("Tiempo jugando: " + duration, style = MaterialTheme.typography.bodyMedium)
            }
        }
    }

    if (isSelf && controller.isSupported) {
        Card(Modifier.fillMaxWidth()) {
            Column(
                Modifier.padding(14.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Text("Actividad de juego", style = MaterialTheme.typography.titleMedium)
                Text(
                    "Comparte con tus amigos qué juego tienes abierto y cuánto tiempo llevas. Duper solo detecta la aplicación activa; no captura la pantalla ni lee el contenido.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Checkbox(
                        checked = sharing,
                        onCheckedChange = { enabled ->
                            if (enabled) controller.enableSharing() else controller.disableSharing()
                        },
                    )
                    Column(Modifier.weight(1f)) {
                        Text("Compartir mi juego")
                        Text(
                            when {
                                !sharing -> "Desactivado"
                                hasUsageAccess -> "Activo cuando abres un juego"
                                else -> "Falta conceder Acceso a datos de uso"
                            },
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
                if (sharing && !hasUsageAccess) {
                    Button(onClick = { controller.enableSharing() }) {
                        Text("Conceder permiso")
                    }
                }
                OutlinedButton(
                    onClick = {
                        showAppPicker = true
                        scope.launch {
                            installedApps = runCatching { controller.installedApplications() }.getOrDefault(emptyList())
                        }
                    },
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Text("Elegir juegos personalizados")
                }
                Text(
                    "Los juegos marcados aquí se reconocen aunque se hayan instalado mediante un APK y no desde Play Store.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }

    if (isSelf && !controller.isSupported) {
        Card(Modifier.fillMaxWidth()) {
            Text(
                "La actividad de juego se comparte desde Duper para Android. En Windows puedes ver la actividad que compartan tus amigos.",
                modifier = Modifier.padding(14.dp),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }

    if (showAppPicker) {
        AlertDialog(
            onDismissRequest = { showAppPicker = false },
            title = { Text("Juegos instalados") },
            text = {
                if (installedApps.isEmpty()) {
                    Text("No se encontraron aplicaciones con acceso desde el lanzador.")
                } else {
                    LazyColumn(
                        modifier = Modifier
                            .fillMaxWidth()
                            .heightIn(max = 420.dp),
                    ) {
                        items(installedApps, key = { it.packageName }) { app ->
                            Row(
                                verticalAlignment = Alignment.CenterVertically,
                                modifier = Modifier.fillMaxWidth().padding(vertical = 4.dp),
                            ) {
                                Checkbox(
                                    checked = app.packageName in selectedPackages,
                                    onCheckedChange = { checked ->
                                        controller.setApplicationTracked(app.packageName, checked)
                                    },
                                )
                                Column(Modifier.weight(1f)) {
                                    Text(app.label, style = MaterialTheme.typography.bodyMedium)
                                    Text(
                                        app.packageName,
                                        style = MaterialTheme.typography.labelSmall,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    )
                                }
                                if (app.isGameCategory) {
                                    Text("Juego", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.primary)
                                }
                            }
                        }
                    }
                }
            },
            confirmButton = {
                TextButton(onClick = { showAppPicker = false }) { Text("Listo") }
            },
        )
    }
}
'''
write(ui_path, ui_content)

# Insert the game section in the user profile sheet.
sheet = "shared/src/commonMain/kotlin/chat/stoat/sheets/UserInfoSheet.kt"
replace_once(
    sheet,
    """        item(key = "actions") {
            UserActions(
""",
    """        item(key = "game-activity") {
            GameActivityProfileSection(userId = userId)
        }

        item(key = "actions") {
            UserActions(
""",
    "game activity profile card insertion",
)

# Register Android controller in Koin.
app_module = "app/src/main/java/chat/stoat/di/AppModule.kt"
replace_once(
    app_module,
    "import chat.stoat.platform.AndroidNetworkStatus\n",
    "import chat.stoat.platform.AndroidNetworkStatus\nimport chat.stoat.platform.AndroidGameActivityController\nimport chat.stoat.platform.GameActivityController\n",
    "game activity dependency imports",
)
replace_once(
    app_module,
    "    single<NetworkStatus> { AndroidNetworkStatus(androidContext()) }\n",
    "    single<NetworkStatus> { AndroidNetworkStatus(androidContext()) }\n    single<GameActivityController> { AndroidGameActivityController(androidContext()) }\n",
    "register game activity controls",
)

# Android manifest: special-use foreground service, usage access, and launcher
# app visibility so sideloaded launchable apps can be manually selected.
manifest = "app/src/main/AndroidManifest.xml"
replace_once(
    manifest,
    '    <uses-permission android:name="android.permission.FOREGROUND_SERVICE" />\n',
    '    <uses-permission android:name="android.permission.FOREGROUND_SERVICE" />\n'
    '    <uses-permission android:name="android.permission.FOREGROUND_SERVICE_SPECIAL_USE" />\n'
    '    <uses-permission android:name="android.permission.PACKAGE_USAGE_STATS" />\n',
    "game activity permissions",
)
replace_once(
    manifest,
    '    <application\n',
    '    <queries>\n'
    '        <intent>\n'
    '            <action android:name="android.intent.action.MAIN" />\n'
    '            <category android:name="android.intent.category.LAUNCHER" />\n'
    '        </intent>\n'
    '    </queries>\n\n'
    '    <application\n',
    "make launcher apps visible for game picker",
)
service_declaration = '''        <service
            android:name=".platform.GameActivityService"
            android:exported="false"
            android:foregroundServiceType="specialUse">
            <property
                android:name="android.app.PROPERTY_SPECIAL_USE_FGS_SUBTYPE"
                android:value="User-enabled foreground game activity detection and presence updates." />
        </service>

'''
replace_once(
    manifest,
    '        <service\n            android:name=".services.OngoingCallService"',
    service_declaration + '        <service\n            android:name=".services.OngoingCallService"',
    "declare user-enabled game activity foreground service",
)

print("Duper startup fast path and game activity presence applied.")
