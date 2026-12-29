from pathlib import Path

ROOT = Path("for-android")
path = ROOT / "core/designsystem/src/jvmMain/kotlin/chat/stoat/core/designsystem/components/RemoteImage.jvm.kt"
content = r'''package chat.stoat.core.designsystem.components

import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.layout.ContentScale
import coil3.compose.AsyncImage
import coil3.compose.LocalPlatformContext
import coil3.request.ImageRequest
import coil3.request.crossfade

@Composable
internal actual fun PlatformRemoteImage(
    url: String,
    @Suppress("UNUSED_PARAMETER") sessionToken: String,
    description: String?,
    modifier: Modifier,
    contentScale: ContentScale,
    allowAnimation: Boolean,
    blurred: Boolean,
    onError: (() -> Unit)?,
    @Suppress("UNUSED_PARAMETER") cache: Boolean,
) {
    AsyncImage(
        model = ImageRequest.Builder(LocalPlatformContext.current)
            .data(url)
            .crossfade(!blurred && allowAnimation)
            .apply { if (blurred) size(SPOILER_DECODE_SIZE_PX) }
            .build(),
        contentDescription = description,
        contentScale = contentScale,
        modifier = modifier,
        onError = onError?.let { { _ -> it() } },
    )
}

private const val SPOILER_DECODE_SIZE_PX = 128
'''
current = path.read_text(encoding="utf-8")
if current != content:
    path.write_text(content, encoding="utf-8")
print("Desktop JVM image loader restored to Coil 3 APIs supported by the pinned dependency.")


# The shared game-activity profile section is also rendered on desktop. Register
# an explicit no-op implementation so opening any profile cannot fail Koin
# injection. Activity publishing/usage tracking intentionally remains Android-only.
desktop_main = ROOT / "desktop/src/main/kotlin/chat/stoat/desktop/Main.kt"
desktop_source = desktop_main.read_text(encoding="utf-8")

def replace_desktop_once(old: str, new: str, label: str) -> None:
    global desktop_source
    if new in desktop_source:
        return
    if desktop_source.count(old) != 1:
        raise SystemExit(f"Expected one desktop patch point for {label}; found {desktop_source.count(old)}")
    desktop_source = desktop_source.replace(old, new, 1)

replace_desktop_once(
    "import chat.stoat.platform.NetworkStatus\\n",
    "import chat.stoat.platform.NetworkStatus\\n"
    "import chat.stoat.platform.GameActivityController\\n"
    "import chat.stoat.platform.GameApplication\\n"
    "import kotlinx.coroutines.flow.MutableStateFlow\\n"
    "import kotlinx.coroutines.flow.StateFlow\\n",
    "desktop game activity imports",
)

desktop_controller = """private class DesktopGameActivityController : GameActivityController {
    private val sharing = MutableStateFlow(false)
    private val usageAccess = MutableStateFlow(false)
    private val trackedPackages = MutableStateFlow<Set<String>>(emptySet())

    override val isSupported: Boolean = false
    override val isSharing: StateFlow<Boolean> = sharing
    override val hasUsageAccess: StateFlow<Boolean> = usageAccess
    override val selectedPackages: StateFlow<Set<String>> = trackedPackages

    override fun enableSharing() = Unit
    override fun disableSharing() = Unit
    override fun refresh() = Unit
    override suspend fun installedApplications(): List<GameApplication> = emptyList()
    override fun setApplicationTracked(packageName: String, tracked: Boolean) = Unit
}

"""
replace_desktop_once(
    "private val desktopModule = module {\\n",
    desktop_controller + "private val desktopModule = module {\\n",
    "desktop no-op game activity controller",
)
replace_desktop_once(
    "    single<NetworkStatus> { NetworkStatus { true } }\\n",
    "    single<NetworkStatus> { NetworkStatus { true } }\\n"
    "    single<GameActivityController> { DesktopGameActivityController() }\\n",
    "register desktop game activity controller",
)
desktop_main.write_text(desktop_source, encoding="utf-8")
print("Desktop Koin now provides a safe Android-only game-activity placeholder.")
