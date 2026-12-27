package chat.stoat.platform

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import chat.stoat.api.StoatAPIHost
import chat.stoat.api.internals.ULID
import io.github.vinceglb.filekit.FileKit
import io.github.vinceglb.filekit.PlatformFile
import io.github.vinceglb.filekit.copyTo
import io.github.vinceglb.filekit.createDirectories
import io.github.vinceglb.filekit.delete
import io.github.vinceglb.filekit.div
import io.github.vinceglb.filekit.exists
import io.github.vinceglb.filekit.filesDir
import io.github.vinceglb.filekit.name
import io.github.vinceglb.filekit.path

/**
 * Device-local Duper wallpaper. Only the copied private-app file path is kept
 * in DataStore; the selected gallery URI is never required after the copy.
 */
object DuperWallpaperProvider {
    private const val STORAGE_KEY = "duper/appearance/wallpaper_path"

    var wallpaperPath by mutableStateOf<String?>(null)
        private set

    suspend fun load() {
        val stored = StoatAPIHost.storage.kvStorage.get(STORAGE_KEY)
        wallpaperPath = stored?.takeIf { value ->
            runCatching { PlatformFile(value).exists() }.getOrDefault(false)
        }
        if (stored != null && wallpaperPath == null) {
            StoatAPIHost.storage.kvStorage.remove(STORAGE_KEY)
        }
    }

    suspend fun save(source: PlatformFile) {
        val oldPath = StoatAPIHost.storage.kvStorage.get(STORAGE_KEY)
        val extension = source.name.substringAfterLast('.', "jpg")
            .lowercase()
            .takeIf { it.matches(Regex("[a-z0-9]{2,5}")) }
            ?: "jpg"

        val directory = FileKit.filesDir / "duper-wallpapers"
        directory.createDirectories()
        val destination = directory / "wallpaper-\${ULID.makeNext()}.$extension"
        source.copyTo(destination)

        val newPath = destination.path
        StoatAPIHost.storage.kvStorage.set(STORAGE_KEY, newPath)
        wallpaperPath = newPath

        if (oldPath != null && oldPath != newPath) {
            runCatching { PlatformFile(oldPath).delete(mustExist = false) }
        }
    }

    suspend fun clear() {
        val oldPath = StoatAPIHost.storage.kvStorage.get(STORAGE_KEY)
        StoatAPIHost.storage.kvStorage.remove(STORAGE_KEY)
        wallpaperPath = null
        if (oldPath != null) {
            runCatching { PlatformFile(oldPath).delete(mustExist = false) }
        }
    }
}
