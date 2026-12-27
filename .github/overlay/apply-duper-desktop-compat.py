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
