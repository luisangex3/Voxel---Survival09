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
 * Device-local Duper wallpaper. The image and its crop settings are stored
 * privately on this device and are never uploaded to the account/server.
 */
object DuperWallpaperProvider {
    private const val STORAGE_KEY = "duper/appearance/wallpaper_path"
    private const val SCALE_KEY = "duper/appearance/wallpaper_scale"
    private const val POSITION_X_KEY = "duper/appearance/wallpaper_position_x"
    private const val POSITION_Y_KEY = "duper/appearance/wallpaper_position_y"

    var wallpaperPath by mutableStateOf<String?>(null)
        private set

    var wallpaperScale by mutableStateOf(1f)
        private set

    var wallpaperPositionX by mutableStateOf(0f)
        private set

    var wallpaperPositionY by mutableStateOf(0f)
        private set

    suspend fun load() {
        val storage = StoatAPIHost.storage.kvStorage
        val stored = storage.get(STORAGE_KEY)
        wallpaperPath = stored?.takeIf { value ->
            runCatching { PlatformFile(value).exists() }.getOrDefault(false)
        }
        if (stored != null && wallpaperPath == null) {
            storage.remove(STORAGE_KEY)
        }

        wallpaperScale = storage.get(SCALE_KEY)?.toFloatOrNull()
            ?.takeIf { it.isFinite() }?.coerceIn(1f, 3f) ?: 1f
        wallpaperPositionX = storage.get(POSITION_X_KEY)?.toFloatOrNull()
            ?.takeIf { it.isFinite() }?.coerceIn(-1f, 1f) ?: 0f
        wallpaperPositionY = storage.get(POSITION_Y_KEY)?.toFloatOrNull()
            ?.takeIf { it.isFinite() }?.coerceIn(-1f, 1f) ?: 0f
    }

    fun updateTransform(
        scale: Float = wallpaperScale,
        positionX: Float = wallpaperPositionX,
        positionY: Float = wallpaperPositionY,
    ) {
        wallpaperScale = scale.takeIf { it.isFinite() }?.coerceIn(1f, 3f) ?: 1f
        wallpaperPositionX = positionX.takeIf { it.isFinite() }?.coerceIn(-1f, 1f) ?: 0f
        wallpaperPositionY = positionY.takeIf { it.isFinite() }?.coerceIn(-1f, 1f) ?: 0f
    }

    suspend fun persistTransform() {
        val storage = StoatAPIHost.storage.kvStorage
        storage.set(SCALE_KEY, wallpaperScale.toString())
        storage.set(POSITION_X_KEY, wallpaperPositionX.toString())
        storage.set(POSITION_Y_KEY, wallpaperPositionY.toString())
    }

    suspend fun resetTransform() {
        updateTransform(scale = 1f, positionX = 0f, positionY = 0f)
        persistTransform()
    }

    suspend fun save(source: PlatformFile) {
        val storage = StoatAPIHost.storage.kvStorage
        val oldPath = storage.get(STORAGE_KEY)
        val extension = source.name.substringAfterLast('.', "jpg")
            .lowercase()
            .takeIf { it.matches(Regex("[a-z0-9]{2,5}")) }
            ?: "jpg"

        val directory = FileKit.filesDir / "duper-wallpapers"
        directory.createDirectories()
        val destination = directory / "wallpaper-\${ULID.makeNext()}.$extension"
        source.copyTo(destination)

        val newPath = destination.path
        storage.set(STORAGE_KEY, newPath)
        wallpaperPath = newPath
        resetTransform()

        if (oldPath != null && oldPath != newPath) {
            runCatching { PlatformFile(oldPath).delete(mustExist = false) }
        }
    }

    suspend fun clear() {
        val storage = StoatAPIHost.storage.kvStorage
        val oldPath = storage.get(STORAGE_KEY)
        storage.remove(STORAGE_KEY)
        wallpaperPath = null
        resetTransform()
        if (oldPath != null) {
            runCatching { PlatformFile(oldPath).delete(mustExist = false) }
        }
    }
}
