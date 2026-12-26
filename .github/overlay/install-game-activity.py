from __future__ import annotations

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
            "refusing to apply a partial game-activity patch."
        )
    path.write_text(source.replace(old, new, 1), encoding="utf-8")

service_path = ROOT / "app/src/main/java/chat/stoat/services/GameActivityDetectionService.kt"
service_source = r'''package chat.stoat.services

import android.app.AppOpsManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.app.usage.UsageEvents
import android.app.usage.UsageStatsManager
import android.content.Context
import android.content.Intent
import android.content.pm.ApplicationInfo
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.os.Process
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import chat.stoat.R
import chat.stoat.activities.MainActivity
import chat.stoat.api.StoatAPI
import chat.stoat.api.routes.user.clearGameActivity
import chat.stoat.api.routes.user.publishGameActivity
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch

/**
 * Publishes a game only after the user explicitly enables Android Usage Access.
 * It reads foreground-app events, not screen contents, notifications, or game data.
 */
class GameActivityDetectionService : Service() {
    companion object {
        const val PREFERENCES = "duper_game_activity"
        const val KEY_ENABLED = "enabled"
        const val KEY_PROMPT_DISMISSED_AT = "prompt_dismissed_at"
        const val KEY_PERMISSION_REMINDER_AT = "permission_reminder_at"

        private const val CHANNEL_ID = "duper_game_activity"
        private const val NOTIFICATION_ID = 68
        private const val ACTION_DISABLE = "chat.stoat.services.GAME_ACTIVITY_DISABLE"
        private const val PREF_POLL_MS = 25_000L
        private const val EVENT_LOOKBACK_MS = 24 * 60 * 60 * 1000L
        private const val MAX_EVENT_OVERLAP_MS = 1_000L

        private val KNOWN_GAMES = setOf(
            "com.mojang.minecraftpe",
            "com.supercell.brawlstars",
            "com.supercell.clashroyale",
            "com.supercell.clashofclans",
            "com.dts.freefireth",
            "com.dts.freefiremax",
            "com.tencent.ig",
            "com.pubg.imobile",
            "com.activision.callofduty.shooter",
            "com.roblox.client",
            "com.miHoYo.GenshinImpact",
            "com.HoYoverse.hkrpgoversea",
            "com.epicgames.fortnite",
            "com.mobile.legends",
            "com.riotgames.league.wildrift",
            "com.kurogame.wutheringwaves.global",
            "com.bandainamcoent.dblegends_ww",
            "com.ea.gp.apexlegendsmobilefps"
        )

        fun start(context: Context) {
            val intent = Intent(context, GameActivityDetectionService::class.java)
            ContextCompat.startForegroundService(context, intent)
        }
    }

    private data class ForegroundApp(
        val packageName: String,
        val resumedAt: Long,
    )

    private val serviceScope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var trackingJob: Job? = null
    private var queryFrom = System.currentTimeMillis() - EVENT_LOOKBACK_MS
    private var currentForegroundPackage: String? = null
    private var currentForegroundStartedAt = 0L
    private var publishedPackage: String? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        createNotificationChannel()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_DISABLE) {
            getSharedPreferences(PREFERENCES, MODE_PRIVATE).edit()
                .putBoolean(KEY_ENABLED, false)
                .putLong(KEY_PROMPT_DISMISSED_AT, System.currentTimeMillis())
                .apply()
            trackingJob?.cancel()
            serviceScope.launch {
                clearPublishedActivity()
                stopForeground(STOP_FOREGROUND_REMOVE)
                stopSelf(startId)
            }
            return START_NOT_STICKY
        }

        val serviceType = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE
        } else {
            0
        }
        ServiceCompat.startForeground(
            this,
            NOTIFICATION_ID,
            buildNotification(),
            serviceType,
        )

        if (trackingJob?.isActive != true) {
            trackingJob = serviceScope.launch { trackForegroundGame() }
        }
        return START_STICKY
    }

    private suspend fun trackForegroundGame() {
        while (currentCoroutineContext().isActive) {
            val preferences = getSharedPreferences(PREFERENCES, MODE_PRIVATE)
            if (!preferences.getBoolean(KEY_ENABLED, false)) {
                clearPublishedActivity()
                stopForeground(STOP_FOREGROUND_REMOVE)
                stopSelf()
                return
            }

            if (StoatAPI.selfId.isNullOrBlank() || StoatAPI.sessionToken.isBlank()) {
                clearPublishedActivity()
                stopForeground(STOP_FOREGROUND_REMOVE)
                stopSelf()
                return
            }

            if (!hasUsageAccess()) {
                clearPublishedActivity()
                stopForeground(STOP_FOREGROUND_REMOVE)
                stopSelf()
                return
            }

            val foreground = try {
                readForegroundApp()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: SecurityException) {
                null
            } catch (_: Exception) {
                null
            }

            if (foreground == null || isOwnApp(foreground.packageName)) {
                clearPublishedActivity()
                currentForegroundPackage = null
                currentForegroundStartedAt = 0L
            } else {
                val appInfo = try {
                    packageManager.getApplicationInfo(foreground.packageName, 0)
                } catch (_: Exception) {
                    null
                }
                val isGame = foreground.packageName in KNOWN_GAMES ||
                    appInfo?.category == ApplicationInfo.CATEGORY_GAME

                if (isGame) {
                    if (currentForegroundPackage != foreground.packageName) {
                        currentForegroundPackage = foreground.packageName
                        val now = System.currentTimeMillis()
                        currentForegroundStartedAt = foreground.resumedAt
                            .coerceIn(now - 7L * 24L * 60L * 60L * 1000L, now)
                    }

                    val gameName = appInfo?.let {
                        packageManager.getApplicationLabel(it).toString()
                    }?.takeIf { it.isNotBlank() }
                        ?: foreground.packageName.substringAfterLast('.')

                    try {
                        publishGameActivity(
                            gameName = gameName,
                            packageName = foreground.packageName,
                            startedAtEpochMillis = currentForegroundStartedAt,
                        )
                        publishedPackage = foreground.packageName
                    } catch (cancelled: CancellationException) {
                        throw cancelled
                    } catch (_: Exception) {
                        // Keep the service alive and retry on the next heartbeat.
                    }
                } else {
                    clearPublishedActivity()
                    currentForegroundPackage = null
                    currentForegroundStartedAt = 0L
                }
            }

            delay(PREF_POLL_MS)
        }
    }

    private fun readForegroundApp(): ForegroundApp? {
        val usageStats = getSystemService(Context.USAGE_STATS_SERVICE) as UsageStatsManager
        val now = System.currentTimeMillis()
        val events = usageStats.queryEvents(queryFrom, now) ?: return null
        val event = UsageEvents.Event()

        while (events.hasNextEvent()) {
            events.getNextEvent(event)
            when (event.eventType) {
                UsageEvents.Event.ACTIVITY_RESUMED,
                UsageEvents.Event.MOVE_TO_FOREGROUND -> {
                    currentForegroundPackage = event.packageName
                    currentForegroundStartedAt = event.timeStamp
                }
                UsageEvents.Event.ACTIVITY_PAUSED,
                UsageEvents.Event.MOVE_TO_BACKGROUND -> {
                    if (currentForegroundPackage == event.packageName) {
                        currentForegroundPackage = null
                        currentForegroundStartedAt = 0L
                    }
                }
            }
        }
        queryFrom = (now - MAX_EVENT_OVERLAP_MS).coerceAtLeast(queryFrom)
        val packageName = currentForegroundPackage ?: return null
        return ForegroundApp(packageName, currentForegroundStartedAt)
    }

    private fun hasUsageAccess(): Boolean {
        val appOps = getSystemService(Context.APP_OPS_SERVICE) as AppOpsManager
        return appOps.checkOpNoThrow(
            AppOpsManager.OPSTR_GET_USAGE_STATS,
            Process.myUid(),
            packageName,
        ) == AppOpsManager.MODE_ALLOWED
    }

    private fun isOwnApp(appPackage: String): Boolean =
        appPackage == packageName || appPackage.startsWith("chat.revolt.")

    private suspend fun clearPublishedActivity() {
        if (publishedPackage == null) return
        try {
            clearGameActivity()
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (_: Exception) {
            // The backend also expires stale activity after its safety timeout.
        } finally {
            publishedPackage = null
        }
    }

    private fun createNotificationChannel() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        val channel = NotificationChannel(
            CHANNEL_ID,
            "Actividad de juego",
            NotificationManager.IMPORTANCE_LOW,
        ).apply {
            description = "Indica a tus amigos qué juego estás usando."
            setShowBadge(false)
        }
        getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
    }

    private fun buildNotification(): Notification {
        val openApp = PendingIntent.getActivity(
            this,
            680,
            Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val disableIntent = PendingIntent.getService(
            this,
            681,
            Intent(this, GameActivityDetectionService::class.java).setAction(ACTION_DISABLE),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )

        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_notification_monochrome)
            .setContentTitle("Duper")
            .setContentText("Compartiendo el juego activo con tus amigos")
            .setContentIntent(openApp)
            .setCategory(NotificationCompat.CATEGORY_SERVICE)
            .setPriority(NotificationCompat.PRIORITY_LOW)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .addAction(
                R.drawable.ic_notification_monochrome,
                "Desactivar",
                disableIntent,
            )
            .build()
    }

    override fun onDestroy() {
        trackingJob?.cancel()
        serviceScope.cancel()
        super.onDestroy()
    }
}
'''
if service_path.exists():
    existing = service_path.read_text(encoding="utf-8")
    if existing != service_source:
        raise SystemExit("GameActivityDetectionService already exists with different code.")
else:
    service_path.parent.mkdir(parents=True, exist_ok=True)
    service_path.write_text(service_source, encoding="utf-8")

main_activity = "app/src/main/java/chat/stoat/activities/MainActivity.kt"
replace_once(
    main_activity,
    "import android.content.Intent\n",
    "import android.app.AppOpsManager\n"
    "import android.content.Context\n"
    "import android.content.Intent\n"
    "import android.os.Process\n"
    "import android.provider.Settings\n"
    "import android.widget.Toast\n",
)
replace_once(
    main_activity,
    "import androidx.appcompat.app.AppCompatActivity\n",
    "import androidx.appcompat.app.AlertDialog\n"
    "import androidx.appcompat.app.AppCompatActivity\n"
    "import androidx.core.content.ContextCompat\n",
)
replace_once(
    main_activity,
    "import androidx.core.content.ContextCompat\n",
    "import androidx.core.content.ContextCompat\n"
    "import androidx.lifecycle.lifecycleScope\n"
    "import kotlinx.coroutines.Job\n"
    "import kotlinx.coroutines.delay\n"
    "import kotlinx.coroutines.isActive\n"
    "import kotlinx.coroutines.launch\n",
)
replace_once(
    main_activity,
    "import chat.stoat.c2dm.NotificationDeepLink\n",
    "import chat.stoat.c2dm.NotificationDeepLink\n"
    "import chat.stoat.services.GameActivityDetectionService\n",
)
replace_once(
    main_activity,
    "    private val viewModel: AppEntrypointViewModel by viewModel()\n",
    "    private val viewModel: AppEntrypointViewModel by viewModel()\n"
    "    private var gameActivitySyncJob: Job? = null\n"
    "    private var gameActivityPromptVisible = false\n",
)
replace_once(
    main_activity,
    "        window.statusBarColor = Color.Transparent.toArgb()\n    }\n\n    // Same as above",
    "        window.statusBarColor = Color.Transparent.toArgb()\n"
    "        gameActivitySyncJob?.cancel()\n"
    "        gameActivitySyncJob = lifecycleScope.launch {\n"
    "            while (isActive && !isFinishing) {\n"
    "                syncGameActivityTracking()\n"
    "                val prefs = getSharedPreferences(GameActivityDetectionService.PREFERENCES, Context.MODE_PRIVATE)\n"
    "                val signedIn = !StoatAPI.selfId.isNullOrBlank() && StoatAPI.sessionToken.isNotBlank()\n"
    "                val enabled = prefs.getBoolean(GameActivityDetectionService.KEY_ENABLED, false)\n"
    "                val dismissedAt = prefs.getLong(GameActivityDetectionService.KEY_PROMPT_DISMISSED_AT, 0L)\n"
    "                val dismissedRecently = dismissedAt > 0L && System.currentTimeMillis() - dismissedAt < 7L * 24L * 60L * 60L * 1000L\n"
    "                if (signedIn && ((enabled && hasGameActivityUsageAccess()) || (!enabled && dismissedRecently))) break\n"
    "                delay(2_500L)\n"
    "            }\n"
    "        }\n"
    "    }\n\n"
    "    override fun onPause() {\n"
    "        gameActivitySyncJob?.cancel()\n"
    "        gameActivitySyncJob = null\n"
    "        super.onPause()\n"
    "    }\n\n"
    "    private fun hasGameActivityUsageAccess(): Boolean {\n"
    "        val appOps = getSystemService(Context.APP_OPS_SERVICE) as AppOpsManager\n"
    "        return appOps.checkOpNoThrow(\n"
    "            AppOpsManager.OPSTR_GET_USAGE_STATS,\n"
    "            Process.myUid(),\n"
    "            packageName,\n"
    "        ) == AppOpsManager.MODE_ALLOWED\n"
    "    }\n\n"
    "    /** Explicit opt-in: Usage Access is required to identify the foreground game. */\n"
    "    private fun syncGameActivityTracking() {\n"
    "        if (StoatAPI.selfId.isNullOrBlank() || StoatAPI.sessionToken.isBlank()) return\n"
    "        val prefs = getSharedPreferences(GameActivityDetectionService.PREFERENCES, Context.MODE_PRIVATE)\n"
    "        val enabled = prefs.getBoolean(GameActivityDetectionService.KEY_ENABLED, false)\n"
    "        if (enabled) {\n"
    "            if (hasGameActivityUsageAccess()) {\n"
    "                ContextCompat.startForegroundService(\n"
    "                    this,\n"
    "                    Intent(this, GameActivityDetectionService::class.java),\n"
    "                )\n"
    "            } else {\n"
    "                val now = System.currentTimeMillis()\n"
    "                val remindedAt = prefs.getLong(GameActivityDetectionService.KEY_PERMISSION_REMINDER_AT, 0L)\n"
    "                if (now - remindedAt >= 24L * 60L * 60L * 1000L) {\n"
    "                    Toast.makeText(\n"
    "                        this,\n"
    "                        \"Activa el acceso de uso de Duper para compartir tu juego activo.\",\n"
    "                        Toast.LENGTH_LONG,\n"
    "                    ).show()\n"
    "                    prefs.edit().putLong(GameActivityDetectionService.KEY_PERMISSION_REMINDER_AT, now).apply()\n"
    "                }\n"
    "            }\n"
    "            return\n"
    "        }\n\n"
    "        val now = System.currentTimeMillis()\n"
    "        val dismissedAt = prefs.getLong(GameActivityDetectionService.KEY_PROMPT_DISMISSED_AT, 0L)\n"
    "        if (now - dismissedAt < 7L * 24L * 60L * 60L * 1000L || gameActivityPromptVisible) return\n"
    "        gameActivityPromptVisible = true\n"
    "        AlertDialog.Builder(this)\n"
    "            .setTitle(\"Actividad de juego\")\n"
    "            .setMessage(\n"
    "                \"Duper puede mostrar en tu perfil el juego que tienes abierto. Para detectarlo necesita el permiso especial Acceso de uso. Solo consulta qué aplicación está en primer plano; no lee tu pantalla, mensajes, notificaciones ni datos del juego. Puedes detenerlo desde la notificación permanente de Duper.\"\n"
    "            )\n"
    "            .setCancelable(false)\n"
    "            .setPositiveButton(\"Configurar\") { _, _ ->\n"
    "                gameActivityPromptVisible = false\n"
    "                prefs.edit().putBoolean(GameActivityDetectionService.KEY_ENABLED, true).apply()\n"
    "                try {\n"
    "                    startActivity(Intent(Settings.ACTION_USAGE_ACCESS_SETTINGS))\n"
    "                } catch (_: Exception) {\n"
    "                    Toast.makeText(this, \"No se pudieron abrir los ajustes de Acceso de uso.\", Toast.LENGTH_LONG).show()\n"
    "                }\n"
    "            }\n"
    "            .setNegativeButton(\"Ahora no\") { _, _ ->\n"
    "                gameActivityPromptVisible = false\n"
    "                prefs.edit().putLong(GameActivityDetectionService.KEY_PROMPT_DISMISSED_AT, now).apply()\n"
    "            }\n"
    "            .show()\n"
    "    }\n\n"
    "    // Same as above",
)
# Ensure the service is not repeatedly offered while the user is still viewing the profile.
manifest = ROOT / "app/src/main/AndroidManifest.xml"
manifest_source = manifest.read_text(encoding="utf-8")
permission_marker = '    <uses-permission android:name="android.permission.FOREGROUND_SERVICE_MICROPHONE" />'
permission_addition = (
    permission_marker + "\n"
    '    <uses-permission android:name="android.permission.PACKAGE_USAGE_STATS" tools:ignore="ProtectedPermissions" />\n'
    '    <uses-permission android:name="android.permission.FOREGROUND_SERVICE_SPECIAL_USE" />'
)
if permission_addition not in manifest_source:
    if manifest_source.count(permission_marker) != 1:
        raise SystemExit("Could not find the manifest foreground-service permission insertion point.")
    manifest_source = manifest_source.replace(permission_marker, permission_addition, 1)

if "<queries>" not in manifest_source:
    manifest_source = manifest_source.replace(
        '    <application\n',
        '    <queries>\n'
        '        <!-- Allows labels for launcher-visible apps found in Usage Access events. -->\n'
        '        <intent>\n'
        '            <action android:name="android.intent.action.MAIN" />\n'
        '            <category android:name="android.intent.category.LAUNCHER" />\n'
        '        </intent>\n'
        '    </queries>\n\n'
        '    <application\n',
        1,
    )

service_marker = (
    '        <service\n'
    '            android:name=".services.OngoingCallService"\n'
    '            android:exported="false"\n'
    '            android:foregroundServiceType="phoneCall|microphone" />'
)
service_addition = (
    service_marker + "\n\n"
    '        <service\n'
    '            android:name=".services.GameActivityDetectionService"\n'
    '            android:exported="false"\n'
    '            android:foregroundServiceType="specialUse">\n'
    '            <property\n'
    '                android:name="android.app.PROPERTY_SPECIAL_USE_FGS_SUBTYPE"\n'
    '                android:value="Detects the foreground game only after the user explicitly enables Usage Access, and publishes the game name to the user profile."\n'
    '            />\n'
    '        </service>'
)
if service_addition not in manifest_source:
    if manifest_source.count(service_marker) != 1:
        raise SystemExit("Could not find the service manifest insertion point.")
    manifest_source = manifest_source.replace(service_marker, service_addition, 1)

manifest.write_text(manifest_source, encoding="utf-8")
print("Foreground game detection service and explicit Usage Access opt-in installed.")
