#!/usr/bin/env python3
"""Attach the active Duper session to private media requests made by Glide.

The Duper files endpoint requires x-session-token, unlike the authenticated
Ktor client used for ordinary API calls. Keep the token scoped to STOAT_FILES
only, and partition Glide's cache by a one-way hash of the session token.
"""
from pathlib import Path

ROOT = Path("for-android")

def read(relative: str) -> str:
    path = ROOT / relative
    if not path.is_file():
        raise SystemExit(f"Missing required source file: {path}")
    return path.read_text(encoding="utf-8")

def write(relative: str, source: str) -> None:
    (ROOT / relative).write_text(source, encoding="utf-8")

def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count == 0 and new in source:
        return source
    if count != 1:
        raise SystemExit(f"{label}: expected one matching block, found {count}")
    return source.replace(old, new, 1)

# Keep session-token changes observable to Compose. A plain Kotlin property
# does not invalidate the app root, so after login/logout Glide could keep using
# the empty or previous account's token for private attachment requests.
api_path = "core/api/src/commonMain/kotlin/chat/stoat/api/StoatAPI.kt"
api_source = read(api_path)
if "import androidx.compose.runtime.mutableStateOf" not in api_source:
    api_source = replace_once(
        api_source,
        "import androidx.compose.runtime.mutableStateMapOf\n",
        "import androidx.compose.runtime.mutableStateMapOf\nimport androidx.compose.runtime.mutableStateOf\n",
        "observable session token import",
    )
old_session_property = """    var sessionToken: String = ""
        private set
"""
new_session_property = """    private val sessionTokenState = mutableStateOf("")
    var sessionToken: String
        get() = sessionTokenState.value
        private set(value) {
            sessionTokenState.value = value
        }
"""
api_source = replace_once(
    api_source,
    old_session_property,
    new_session_property,
    "recompose private image requests after login/logout",
)
write(api_path, api_source)

# 1. Add a composition-local token bridge without making the design-system
# module depend on the network/API module.
common_path = "core/designsystem/src/commonMain/kotlin/chat/stoat/core/designsystem/components/RemoteImage.kt"
common = read(common_path)
if "import androidx.compose.runtime.compositionLocalOf" not in common:
    common = common.replace(
        "import androidx.compose.runtime.Composable\n",
        "import androidx.compose.runtime.Composable\nimport androidx.compose.runtime.compositionLocalOf\n",
        1,
    )
if "val LocalRemoteImageSessionToken" not in common:
    common = common.replace(
        "@Composable\nfun RemoteImage(",
        'val LocalRemoteImageSessionToken = compositionLocalOf { "" }\n\n@Composable\nfun RemoteImage(',
        1,
    )
common = replace_once(
    common,
    "    val density = LocalDensity.current\n    PlatformRemoteImage(\n        url = url,\n",
    "    val density = LocalDensity.current\n"
    "    val sessionToken = LocalRemoteImageSessionToken.current\n"
    "    PlatformRemoteImage(\n"
    "        url = url,\n"
    "        sessionToken = sessionToken,\n",
    "RemoteImage token forwarding",
)
common = replace_once(
    common,
    "internal expect fun PlatformRemoteImage(\n    url: String,\n",
    "internal expect fun PlatformRemoteImage(\n    url: String,\n    sessionToken: String,\n",
    "RemoteImage expect signature",
)
write(common_path, common)

# 2. On Android, wrap only Duper file-server URLs in GlideUrl with the
# session header. The SHA-256 signature prevents private image cache reuse
# after switching accounts on the same device.
android_path = "core/designsystem/src/androidMain/kotlin/chat/stoat/core/designsystem/components/RemoteImage.android.kt"
android = read(android_path)
imports = [
    ("import androidx.compose.runtime.Composable\n", "import androidx.compose.runtime.Composable\nimport androidx.compose.runtime.remember\n"),
    ("import android.graphics.drawable.Drawable\n", "import android.graphics.drawable.Drawable\nimport android.util.Log\n"),
    ("import com.bumptech.glide.load.engine.GlideException\n", "import com.bumptech.glide.load.engine.GlideException\nimport com.bumptech.glide.load.model.GlideUrl\nimport com.bumptech.glide.load.model.LazyHeaders\n"),
    ("import com.bumptech.glide.request.RequestListener\n", "import com.bumptech.glide.request.RequestListener\nimport com.bumptech.glide.signature.ObjectKey\n"),
    ("import com.bumptech.glide.request.target.Target\n", "import com.bumptech.glide.request.target.Target\nimport chat.stoat.core.model.data.STOAT_FILES\nimport java.security.MessageDigest\n"),
]
for old, new in imports:
    if new not in android:
        android = replace_once(android, old, new, "Android Glide import")
android = replace_once(
    android,
    "    url: String,\n    description: String?,\n",
    "    url: String,\n    sessionToken: String,\n    description: String?,\n",
    "Android actual signature",
)
android = replace_once(
    android,
    ") {\n    GlideImage(\n        model = url,\n",
    """) {
    val isPrivateDuperFile = url.startsWith("$STOAT_FILES/")
    val attachSession = isPrivateDuperFile && sessionToken.isNotBlank()
    val cachePartition = remember(sessionToken) {
        if (sessionToken.isBlank()) "" else {
            MessageDigest.getInstance("SHA-256")
                .digest(sessionToken.toByteArray(Charsets.UTF_8))
                .joinToString("") { byte -> (byte.toInt() and 0xff).toString(16).padStart(2, '0') }
        }
    }
    val imageModel: Any = if (attachSession) {
        GlideUrl(
            url,
            LazyHeaders.Builder()
                .addHeader("x-session-token", sessionToken)
                .build()
        )
    } else {
        url
    }

    GlideImage(
        model = imageModel,
""",
    "Android authenticated Glide model",
)
android = replace_once(
    android,
    '''            val cacheAwareRequest = if (cache) {
                request
                    .diskCacheStrategy(DiskCacheStrategy.AUTOMATIC)
                    .skipMemoryCache(false)
            } else {
                request
                    .skipMemoryCache(true)
                    .diskCacheStrategy(DiskCacheStrategy.NONE)
            }
            val rb = if (onError != null) {
                cacheAwareRequest.addListener(ErrorListener(onError))
            } else {
                cacheAwareRequest
            }
''',
    '''            val cacheAwareRequest = if (cache) {
                request
                    .diskCacheStrategy(DiskCacheStrategy.AUTOMATIC)
                    .skipMemoryCache(false)
            } else {
                request
                    .skipMemoryCache(true)
                    .diskCacheStrategy(DiskCacheStrategy.NONE)
            }
            val scopedRequest = if (attachSession) cacheAwareRequest.signature(ObjectKey(cachePartition)) else cacheAwareRequest
            val rb = if (onError != null) {
                scopedRequest.addListener(ErrorListener(onError))
            } else {
                scopedRequest
            }
''',
    "Android Glide session cache isolation",
)

android = replace_once(
    android,
    """    override fun onLoadFailed(
        e: GlideException?,
        model: Any?,
        target: Target<Drawable>,
        isFirstResource: Boolean
    ): Boolean {
        onError()
        return false
    }
""",
    """    override fun onLoadFailed(
        e: GlideException?,
        model: Any?,
        target: Target<Drawable>,
        isFirstResource: Boolean
    ): Boolean {
        Log.e("DuperRemoteImage", "Private/media image load failed: $model", e)
        onError()
        return false
    }
""",
    "log Glide image failure for runtime diagnosis",
)

write(android_path, android)

# 3. Keep the expect/actual contract synchronized on JVM and iOS. Those
# platforms continue using their existing image transport in this patch.
for relative, label in [
    ("core/designsystem/src/jvmMain/kotlin/chat/stoat/core/designsystem/components/RemoteImage.jvm.kt", "JVM"),
    ("core/designsystem/src/iosMain/kotlin/chat/stoat/core/designsystem/components/RemoteImage.ios.kt", "iOS"),
]:
    source = read(relative)
    source = replace_once(
        source,
        "    url: String,\n    description: String?,\n",
        "    url: String,\n    sessionToken: String,\n    description: String?,\n",
        f"{label} actual signature",
    )
    write(relative, source)

# 4. Provide the live API token at the single application composition root.
entry_path = "shared/src/commonMain/kotlin/chat/stoat/AppEntrypoint.kt"
entry = read(entry_path)
if "import chat.stoat.core.designsystem.components.LocalRemoteImageSessionToken" not in entry:
    entry = replace_once(
        entry,
        "import chat.stoat.api.StoatAPI\n",
        "import chat.stoat.api.StoatAPI\n"
        "import chat.stoat.core.designsystem.components.LocalRemoteImageSessionToken\n",
        "AppEntrypoint token local import",
    )
entry = replace_once(
    entry,
    "    CompositionLocalProvider(LocalMediaViewer provides rememberMediaViewerState()) {\n",
    "    CompositionLocalProvider(\n"
    "        LocalMediaViewer provides rememberMediaViewerState(),\n"
    "        LocalRemoteImageSessionToken provides StoatAPI.sessionToken,\n"
    "    ) {\n",
    "Application-wide media session provider",
)
write(entry_path, entry)

print(
    "Authenticated Duper image loading enabled: x-session-token is sent only "
    "to STOAT_FILES URLs, with a per-session SHA-256 cache partition."
)
