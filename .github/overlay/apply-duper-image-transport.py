#!/usr/bin/env python3
"""Retry private Duper CDN images through the authenticated Ktor client."""
from pathlib import Path

ROOT = Path("for-android")


def read(relative: str) -> str:
    path = ROOT / relative
    if not path.is_file():
        raise SystemExit(f"Missing required source file: {path}")
    return path.read_text(encoding="utf-8")


def write(relative: str, source: str) -> None:
    (ROOT / relative).write_text(source, encoding="utf-8")


def replace_once(relative: str, old: str, new: str, label: str) -> None:
    source = read(relative)
    if new in source:
        return
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected one match in {relative}, found {count}.")
    write(relative, source.replace(old, new, 1))


def add_import(relative: str, anchor: str, line: str, label: str) -> None:
    source = read(relative)
    if line in source:
        return
    if source.count(anchor) != 1:
        raise SystemExit(f"{label}: import anchor not unique in {relative}.")
    write(relative, source.replace(anchor, anchor + line, 1))


# A common composition local keeps core/designsystem independent from core/api.
common = "core/designsystem/src/commonMain/kotlin/chat/stoat/core/designsystem/components/RemoteImage.kt"
add_import(
    common,
    "import androidx.compose.runtime.Composable\n",
    "import androidx.compose.runtime.compositionLocalOf\n",
    "RemoteImage fallback local import",
)
source = read(common)
fallback_local = 'val LocalRemoteImageFallbackFetcher = compositionLocalOf<suspend (String) -> ByteArray?> { { _ -> null } }\n\n'
if "val LocalRemoteImageFallbackFetcher" not in source:
    anchor = 'val LocalRemoteImageSessionToken = compositionLocalOf { "" }\n\n'
    if source.count(anchor) != 1:
        raise SystemExit("Could not locate the authenticated RemoteImage token local.")
    write(common, source.replace(anchor, anchor + fallback_local, 1))


# Use StoatHttp for the retry. Its SessionTokenHeader plugin attaches the active
# x-session-token and uses Duper's normal Ktor engine and retry configuration.
entry = "shared/src/commonMain/kotlin/chat/stoat/AppEntrypoint.kt"
add_import(
    entry,
    "import chat.stoat.core.designsystem.components.LocalRemoteImageSessionToken\n",
    "import chat.stoat.core.designsystem.components.LocalRemoteImageFallbackFetcher\n",
    "AppEntrypoint fallback local import",
)
for line in [
    "import chat.stoat.api.StoatHttp\n",
    "import io.ktor.client.request.get\n",
    "import io.ktor.client.statement.readRawBytes\n",
    "import io.ktor.http.isSuccess\n",
]:
    add_import(entry, "import chat.stoat.api.StoatAPI\n", line, "AppEntrypoint Ktor fallback import")

replace_once(
    entry,
    "        LocalRemoteImageSessionToken provides StoatAPI.sessionToken,\n",
    """        LocalRemoteImageSessionToken provides StoatAPI.sessionToken,
        LocalRemoteImageFallbackFetcher provides { url ->
            runCatching {
                val response = StoatHttp.get(url)
                if (response.status.isSuccess()) response.readRawBytes() else null
            }.getOrNull()
        },
""",
    "provide the authenticated Ktor image fallback",
)


# First try Glide with x-session-token. If that request fails, retry with
# StoatHttp and let Glide decode the returned ByteArray.
android = "core/designsystem/src/androidMain/kotlin/chat/stoat/core/designsystem/components/RemoteImage.android.kt"
for line in [
    "import androidx.compose.foundation.layout.Box\n",
    "import androidx.compose.runtime.LaunchedEffect\n",
    "import androidx.compose.runtime.getValue\n",
    "import androidx.compose.runtime.mutableStateOf\n",
    "import androidx.compose.runtime.remember\n",
    "import androidx.compose.runtime.setValue\n",
]:
    add_import(android, "import androidx.compose.runtime.Composable\n", line, "Android fallback import")

source = read(android)
if "val fallbackFetcher = LocalRemoteImageFallbackFetcher.current" not in source:
    anchor = '    val isPrivateDuperFile = url.startsWith("$STOAT_FILES/")\n'
    injected = anchor + """    val fallbackFetcher = LocalRemoteImageFallbackFetcher.current
    var useHttpFallback by remember(url, sessionToken) { mutableStateOf(false) }
    var httpFallbackBytes by remember(url, sessionToken) { mutableStateOf<ByteArray?>(null) }
    var httpFallbackFinished by remember(url, sessionToken) { mutableStateOf(false) }

    LaunchedEffect(url, useHttpFallback) {
        if (useHttpFallback) {
            val bytes = runCatching { fallbackFetcher(url) }.getOrNull()
            httpFallbackBytes = bytes
            httpFallbackFinished = true
            if (bytes == null) onError?.invoke()
        }
    }
"""
    if source.count(anchor) != 1:
        raise SystemExit("Could not locate the Android private CDN URL check.")
    write(android, source.replace(anchor, injected, 1))

replace_once(
    android,
    """    val imageModel: Any = if (attachSession) {
        GlideUrl(
            url,
            LazyHeaders.Builder()
                .addHeader("x-session-token", sessionToken)
                .build()
        )
    } else {
        url
    }
""",
    """    val directImageModel: Any = if (attachSession) {
        GlideUrl(
            url,
            LazyHeaders.Builder()
                .addHeader("x-session-token", sessionToken)
                .build()
        )
    } else {
        url
    }
    val imageModel: Any = httpFallbackBytes ?: directImageModel
    val showHttpFallbackState = useHttpFallback &&
        (!httpFallbackFinished || httpFallbackBytes == null)
    val handleImageLoadFailure: () -> Unit = {
        if (isPrivateDuperFile && !useHttpFallback) {
            useHttpFallback = true
        } else {
            onError?.invoke()
        }
    }
""",
    "use authenticated Ktor fallback after direct Glide failure",
)

replace_once(
    android,
    "cacheAwareRequest.signature(ObjectKey(cachePartition))",
    'cacheAwareRequest.signature(ObjectKey(cachePartition + "|" + url))',
    "partition private image cache by session and URL",
)

replace_once(
    android,
    """            val rb = if (onError != null) {
                scopedRequest.addListener(ErrorListener(onError))
            } else {
                scopedRequest
            }
""",
    """            val rb = if (onError != null || isPrivateDuperFile) {
                scopedRequest.addListener(ErrorListener(handleImageLoadFailure))
            } else {
                scopedRequest
            }
""",
    "retry failed direct Glide loads through StoatHttp",
)

# Keep the measured bounds while the authenticated fallback is downloading.
source = read(android)
if "if (showHttpFallbackState)" not in source:
    start_marker = "    GlideImage(\n        model = imageModel,\n"
    end_marker = "\n    )\n}\n\nprivate class ErrorListener"
    if source.count(start_marker) != 1:
        raise SystemExit("Could not locate the Android GlideImage call.")
    start = source.index(start_marker)
    end = source.find(end_marker, start)
    if end < 0:
        raise SystemExit("Could not locate the end of the Android GlideImage call.")
    image_call = source[start:end + len("\n    )")]
    indented_call = "\n".join("    " + line if line else line for line in image_call.splitlines())
    wrapper = """    if (showHttpFallbackState) {
        Box(modifier = modifier)
    } else {
""" + indented_call + """
    }"""
    source = source[:start] + wrapper + source[end + len("\n    )"):]
    write(android, source)


# The full-screen image viewer uses ZoomableGlideImage directly, so it must
# attach the same session header instead of relying on RemoteImage's local.
viewer = "app/src/main/java/chat/stoat/composables/media/ImageViewer.kt"
for line in [
    "import chat.stoat.api.StoatAPI\n",
    "import com.bumptech.glide.load.model.GlideUrl\n",
    "import com.bumptech.glide.load.model.LazyHeaders\n",
]:
    add_import(viewer, "import android.content.ContentValues\n", line, "authenticated full-screen image viewer")

resource_url_expr = (
    '$STOAT_FILES/' + '$' + '{resource.tag ?: "attachments"}' + '/' +
    '$' + '{resource.id}' + '/' + '$' + '{resource.filename}'
)
old_viewer_block = (
    '    val resourceUrl = "' + resource_url_expr + '"\n'
    + '\n    val context = LocalContext.current\n'
)
new_viewer_block = (
    '    val resourceUrl = "' + resource_url_expr + '"\n'
    + '    val authenticatedResourceModel = remember(resourceUrl, StoatAPI.sessionToken) {\n'
    + '        GlideUrl(\n'
    + '            resourceUrl,\n'
    + '            LazyHeaders.Builder()\n'
    + '                .addHeader(StoatAPI.TOKEN_HEADER_NAME, StoatAPI.sessionToken)\n'
    + '                .build(),\n'
    + '        )\n'
    + '    }\n'
    + '\n    val context = LocalContext.current\n'
)
replace_once(
    viewer,
    old_viewer_block,
    new_viewer_block,
    "authenticate full-screen attachment previews",
)
replace_once(
    viewer,
    "                    model = resourceUrl,\n",
    "                    model = authenticatedResourceModel,\n",
    "open full-screen attachments with authenticated Glide",
)

print(
    "Authenticated image fallback enabled: direct Glide plus StoatHttp retry, "
    "session-partitioned cache, and authenticated full-screen viewer."
)
