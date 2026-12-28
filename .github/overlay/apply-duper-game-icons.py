from pathlib import Path

ROOT = Path("for-android")


def write_new(relative_path: str, content: str) -> None:
    target = ROOT / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        if target.read_text(encoding="utf-8") != content:
            raise SystemExit("Refusing to overwrite unexpected game icon source: " + relative_path)
        return
    target.write_text(content, encoding="utf-8")


def replace_once(relative_path: str, old: str, new: str, label: str) -> None:
    target = ROOT / relative_path
    source = target.read_text(encoding="utf-8")
    if new in source:
        return
    if source.count(old) != 1:
        raise SystemExit("Expected one " + label + " patch point; found " + str(source.count(old)))
    target.write_text(source.replace(old, new, 1), encoding="utf-8")


common = r'''package chat.stoat.screens.chat.views

import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier

@Composable
internal expect fun GameAppIcon(
    packageName: String,
    gameName: String,
    modifier: Modifier,
)
'''

android = r'''package chat.stoat.screens.chat.views

import android.content.Context
import android.content.pm.LauncherApps
import android.graphics.Bitmap
import android.graphics.Canvas
import android.os.Process
import android.util.Log
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.foundation.shape.RoundedCornerShape
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

private val gameIconCache = mutableMapOf<String, ImageBitmap>()

private fun cachedGameIcon(key: String): ImageBitmap? =
    synchronized(gameIconCache) { gameIconCache[key] }

private fun cacheGameIcon(key: String, bitmap: ImageBitmap) {
    synchronized(gameIconCache) {
        if (gameIconCache.size >= 48 && key !in gameIconCache) {
            gameIconCache.keys.firstOrNull()?.let(gameIconCache::remove)
        }
        gameIconCache[key] = bitmap
    }
}

private fun resolveGameIcon(
    context: Context,
    packageName: String,
    gameName: String,
): ImageBitmap? {
    val packageManager = context.packageManager
    val launcherApps = context.getSystemService(Context.LAUNCHER_APPS_SERVICE) as? LauncherApps

    // Use the same visible launcher-app inventory as Duper's game picker.
    // If the backend package id is stale/blank, match the installed app label.
    val activities = runCatching {
        launcherApps?.getActivityList(null, Process.myUserHandle()).orEmpty()
    }.getOrElse { error ->
        Log.w("DuperGameIcon", "Could not enumerate launcher apps", error)
        emptyList()
    }

    val normalizedPackage = packageName.trim()
    val normalizedName = gameName.trim()
    val byPackage = activities.firstOrNull { activity ->
        normalizedPackage.isNotEmpty() &&
            activity.applicationInfo.packageName.equals(normalizedPackage, ignoreCase = true)
    }
    val byName = if (normalizedName.isBlank()) null else activities.firstOrNull { activity ->
        val label = activity.label?.toString()
            ?.takeIf { it.isNotBlank() }
            ?: activity.applicationInfo.loadLabel(packageManager).toString()
        label.trim().equals(normalizedName, ignoreCase = true)
    }

    val drawable = byPackage?.getIcon(0)
        ?: byPackage?.applicationInfo?.loadIcon(packageManager)
        ?: byName?.getIcon(0)
        ?: byName?.applicationInfo?.loadIcon(packageManager)
        ?: runCatching {
            if (normalizedPackage.isNotEmpty()) {
                packageManager.getApplicationIcon(normalizedPackage)
            } else {
                null
            }
        }.getOrNull()
        ?: return null

    val size = 96
    return runCatching {
        Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888).also { bitmap ->
            drawable.mutate().apply {
                setBounds(0, 0, size, size)
                draw(Canvas(bitmap))
            }
        }.asImageBitmap()
    }.onFailure { error ->
        Log.w("DuperGameIcon", "Could not render app icon for $normalizedName ($normalizedPackage)", error)
    }.getOrNull()
}

@Composable
internal actual fun GameAppIcon(
    packageName: String,
    gameName: String,
    modifier: Modifier,
) {
    val context = LocalContext.current
    val cacheKey = packageName.trim().lowercase() + "|" + gameName.trim().lowercase()
    val bitmap by produceState<ImageBitmap?>(initialValue = cachedGameIcon(cacheKey), cacheKey) {
        if (value == null) {
            value = withContext(Dispatchers.IO) {
                resolveGameIcon(context, packageName, gameName)?.also {
                    cacheGameIcon(cacheKey, it)
                }
            }
        }
    }

    if (bitmap != null) {
        Image(
            bitmap = bitmap!!,
            contentDescription = "$gameName icon",
            modifier = modifier.clip(RoundedCornerShape(5.dp)),
        )
    } else {
        Box(
            modifier = modifier
                .clip(RoundedCornerShape(5.dp))
                .background(MaterialTheme.colorScheme.surfaceVariant),
            contentAlignment = Alignment.Center,
        ) {
            Text(
                text = gameName.trim().take(1).uppercase().ifBlank { "?" },
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                fontWeight = FontWeight.Bold,
                style = MaterialTheme.typography.labelSmall,
            )
        }
    }
}
'''
jvm = r'''package chat.stoat.screens.chat.views

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.foundation.shape.RoundedCornerShape

@Composable
internal actual fun GameAppIcon(
    packageName: String,
    gameName: String,
    modifier: Modifier,
) {
    Box(
        modifier = modifier
            .clip(RoundedCornerShape(5.dp))
            .background(MaterialTheme.colorScheme.surfaceVariant),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = gameName.trim().take(1).uppercase().ifBlank { "?" },
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            fontWeight = FontWeight.Bold,
            style = MaterialTheme.typography.labelSmall,
        )
    }
}
'''

write_new("shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/GameAppIcon.kt", common)
write_new("shared/src/androidMain/kotlin/chat/stoat/screens/chat/views/GameAppIcon.android.kt", android)
write_new("shared/src/jvmMain/kotlin/chat/stoat/screens/chat/views/GameAppIcon.jvm.kt", jvm)

row = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/FriendGameStoriesRow.kt"
replace_once(
    row,
    "import androidx.compose.foundation.layout.PaddingValues\n",
    "import androidx.compose.foundation.layout.PaddingValues\nimport androidx.compose.foundation.layout.Row\n",
    "game icon row import",
)
replace_once(
    row,
    '''                        Text(
                            text = story.activity.gameName,
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                            modifier = Modifier.padding(horizontal = 6.dp, vertical = 4.dp),
                        )''',
    '''                        Row(
                            modifier = Modifier.fillMaxWidth().padding(horizontal = 6.dp, vertical = 4.dp),
                            horizontalArrangement = Arrangement.spacedBy(5.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            GameAppIcon(
                                packageName = story.activity.packageName,
                                gameName = story.activity.gameName,
                                modifier = Modifier.size(22.dp),
                            )
                            Text(
                                text = story.activity.gameName,
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                                modifier = Modifier.weight(1f),
                            )
                        }''',
    "game icon beside friend game name",
)


# Android 11+ hides installed packages unless the app declares what it needs.
# Only query apps that expose a launcher icon; do not request QUERY_ALL_PACKAGES.
manifest_path = "app/src/main/AndroidManifest.xml"
manifest = ROOT / manifest_path
manifest_source = manifest.read_text(encoding="utf-8")
launcher_queries = """    <queries>
        <intent>
            <action android:name="android.intent.action.MAIN" />
            <category android:name="android.intent.category.LAUNCHER" />
        </intent>
    </queries>

"""
if 'android.intent.category.LAUNCHER' not in manifest_source.split("<application", 1)[0]:
    permission_anchor = '    <uses-permission android:name="android.permission.INTERNET" />'
    if manifest_source.count(permission_anchor) != 1:
        raise SystemExit("Could not add the launcher-app visibility query to AndroidManifest.xml.")
    manifest_source = manifest_source.replace(permission_anchor, launcher_queries + permission_anchor, 1)
    manifest.write_text(manifest_source, encoding="utf-8")

print("Game activity stories now show installed Android app icons, with a lightweight fallback.")
