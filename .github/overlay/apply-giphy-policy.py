from pathlib import Path

ROOT = Path("for-android")


def replace_once(path: str, old: str, new: str, label: str) -> None:
    target = ROOT / path
    source = target.read_text(encoding="utf-8")
    if new in source:
        return
    count = source.count(old)
    if count != 1:
        raise SystemExit(
            "Expected one patch point for " + label + " in " + path +
            ", found " + str(count) + "."
        )
    target.write_text(source.replace(old, new, 1), encoding="utf-8")


# GIPHY explicitly requires direct client-side media requests and forbids
# caching its API responses, media URLs, or media assets. Keep the normal
# RemoteImage cache behaviour unchanged for every other provider.
common_image = "core/designsystem/src/commonMain/kotlin/chat/stoat/core/designsystem/components/RemoteImage.kt"
replace_once(
    common_image,
    "    onError: (() -> Unit)? = null,\n",
    "    onError: (() -> Unit)? = null,\n    cache: Boolean = true,\n",
    "add opt-out for provider media caching",
)
replace_once(
    common_image,
    "        onError = onError,\n",
    "        onError = onError,\n        cache = cache,\n",
    "forward image cache policy",
)
replace_once(
    common_image,
    "    onError: (() -> Unit)?,\n)\n",
    "    onError: (() -> Unit)?,\n    cache: Boolean,\n)\n",
    "extend common RemoteImage contract",
)

android_image = "core/designsystem/src/androidMain/kotlin/chat/stoat/core/designsystem/components/RemoteImage.android.kt"
replace_once(
    android_image,
    "import com.bumptech.glide.load.engine.GlideException\n",
    "import com.bumptech.glide.load.engine.DiskCacheStrategy\nimport com.bumptech.glide.load.engine.GlideException\n",
    "import Glide cache policy",
)
replace_once(
    android_image,
    "    onError: (() -> Unit)?,\n) {\n",
    "    onError: (() -> Unit)?,\n    cache: Boolean,\n) {\n",
    "extend Android RemoteImage contract",
)
replace_once(
    android_image,
    "            val rb = if (onError != null) request.addListener(ErrorListener(onError)) else request\n",
    """            val cacheAwareRequest = if (cache) {
                request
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
""",
    "disable Glide memory and disk cache for GIPHY",
)

for platform in ("jvmMain", "iosMain"):
    image_path = (
        "core/designsystem/src/" + platform +
        "/kotlin/chat/stoat/core/designsystem/components/RemoteImage." +
        ("jvm.kt" if platform == "jvmMain" else "ios.kt")
    )
    replace_once(
        image_path,
        "import coil3.request.ImageRequest\n",
        "import coil3.request.CachePolicy\nimport coil3.request.ImageRequest\nimport coil3.request.diskCachePolicy\nimport coil3.request.memoryCachePolicy\n",
        "import Coil cache policy for " + platform,
    )
    replace_once(
        image_path,
        "    onError: (() -> Unit)?,\n) {\n",
        "    onError: (() -> Unit)?,\n    cache: Boolean,\n) {\n",
        "extend " + platform + " RemoteImage contract",
    )
    replace_once(
        image_path,
        "            .apply { if (blurred) size(SPOILER_DECODE_SIZE_PX) }\n",
        """            .apply {
                if (blurred) size(SPOILER_DECODE_SIZE_PX)
                if (!cache) {
                    memoryCachePolicy(CachePolicy.DISABLED)
                    diskCachePolicy(CachePolicy.DISABLED)
                }
            }
""",
        "disable Coil memory and disk cache for GIPHY on " + platform,
    )


# The API accepts search strings up to 50 characters. SecondaryTabRow is
# experimental in the pinned Material 3 version.
picker_path = "shared/src/commonMain/kotlin/chat/stoat/composables/gifbox/MultiProviderGifPicker.kt"
replace_once(
    picker_path,
    "import androidx.compose.material3.Button\n",
    "import androidx.compose.material3.Button\nimport androidx.compose.material3.ExperimentalMaterial3Api\n",
    "import Material 3 opt-in",
)
replace_once(
    picker_path,
    "@Composable\nfun MultiProviderGifPicker(\n",
    "@OptIn(ExperimentalMaterial3Api::class)\n@Composable\nfun MultiProviderGifPicker(\n",
    "opt in to provider tabs API",
)
replace_once(
    picker_path,
    "onValueChange = { query = it.take(100) }",
    "onValueChange = { query = it.take(50) }",
    "respect GIPHY search length limit",
)
replace_once(
    picker_path,
    "                        modifier = Modifier.fillMaxSize(),\n                    )\n",
    "                        modifier = Modifier.fillMaxSize(),\n                        cache = false,\n                    )\n",
    "do not cache GIPHY still previews",
)


# Do not send GIPHY media through January's image/video proxy. Other external
# provider embeds retain their existing behaviour.
embed_path = "shared/src/commonMain/kotlin/chat/stoat/composables/gifbox/GifboxEmbed.kt"
replace_once(
    embed_path,
    """    fun isProviderGif(embed: Embed): Boolean {
""",
    """    fun isGiphyUrl(url: String?): Boolean {
        if (url.isNullOrBlank()) return false
        val parsed = runCatching { Url(url) }.getOrNull() ?: return false
        if (parsed.protocol.name != "https") return false
        val host = parsed.host.removePrefix("www.")
        return host == "giphy.com" || host.endsWith(".giphy.com")
    }

    fun isGiphy(embed: Embed): Boolean =
        isGiphyUrl(embed.originalURL) || isGiphyUrl(embed.url)

    fun isProviderGif(embed: Embed): Boolean {
""",
    "identify GIPHY embeds for direct loading",
)
replace_once(
    embed_path,
    "    val image = embed.image?.takeIf { !it.url.isNullOrBlank() }\n",
    "    val image = embed.image?.takeIf { !it.url.isNullOrBlank() }\n    val isGiphy = ProviderGifEmbeds.isGiphy(embed)\n",
    "identify GIPHY media rendering path",
)
replace_once(
    embed_path,
    "            val proxied = !GifboxEmbeds.isGifbox(embed)\n",
    "            val proxied = !GifboxEmbeds.isGifbox(embed) && !ProviderGifEmbeds.isProviderGif(embed)\n",
    "load Tenor and GIPHY provider video directly instead of through January proxy",
)
replace_once(
    embed_path,
    """            val posterUrl = if (proxied) {
                image?.url?.let(::asJanuaryProxyUrl)
            } else {
                embed.special?.posterURL
            }
""",
    """            val posterUrl = when {
                proxied -> image?.url?.let(::asJanuaryProxyUrl)
                isGiphy -> image?.url ?: embed.special?.posterURL
                else -> embed.special?.posterURL
            }
""",
    "load GIPHY poster directly",
)
replace_once(
    embed_path,
    "                url = asJanuaryProxyUrl(image.url!!),\n",
    "                url = if (ProviderGifEmbeds.isProviderGif(embed)) image.url!! else asJanuaryProxyUrl(image.url!!),\n",
    "load Tenor and GIPHY provider image media directly",
)
replace_once(
    embed_path,
    "                allowAnimation = true,\n                modifier = mediaModifier,\n",
    "                allowAnimation = true,\n                modifier = mediaModifier,\n                cache = !isGiphy,\n",
    "disable GIPHY embed image cache",
)


# GIPHY also prohibits persisting media URLs as favourites. The user can still
# send, open, and copy a GIF; only the synced favourite action is disabled.
favourites_path = "shared/src/commonMain/kotlin/chat/stoat/internals/GifFavourites.kt"
replace_once(
    favourites_path,
    "import chat.stoat.api.settings.SyncedSettings\n",
    "import chat.stoat.api.settings.SyncedSettings\nimport io.ktor.http.Url\n",
    "import URL parser for provider favourite policy",
)
replace_once(
    favourites_path,
    "    fun canFavourite(gif: GifboxGif): Boolean = gif.media.preview != null\n",
    """    fun canFavourite(gif: GifboxGif): Boolean {
        if (gif.media.preview == null) return false
        val host = runCatching { Url(gif.url).host.removePrefix("www.") }.getOrNull()
            ?: return true
        return host != "giphy.com" && !host.endsWith(".giphy.com")
    }
""",
    "avoid persisting GIPHY media URLs in synced favourites",
)


# The details sheet should follow the same no-cache policy for GIPHY thumbnails.
sheet_path = "shared/src/commonMain/kotlin/chat/stoat/composables/gifbox/GifboxSheet.kt"
replace_once(
    sheet_path,
    "    details?.let { GifboxSheetHeader(it, isGifbox) }\n",
    "    details?.let { GifboxSheetHeader(it, isGifbox, cache = !ProviderGifEmbeds.isGiphyUrl(it.url)) }\n",
    "pass no-cache provider policy to GIF details sheet",
)
replace_once(
    sheet_path,
    "private fun GifboxSheetHeader(gif: GifboxGif, isGifbox: Boolean) {\n",
    "private fun GifboxSheetHeader(gif: GifboxGif, isGifbox: Boolean, cache: Boolean) {\n",
    "extend GIF details header cache setting",
)
replace_once(
    sheet_path,
    "                image != null -> RemoteImage(image.url, description = null, modifier = thumbModifier)\n",
    "                image != null -> RemoteImage(image.url, description = null, modifier = thumbModifier, cache = cache)\n",
    "disable cached GIPHY detail thumbnail",
)


# Video posters are also provider media. Ensure GIPHY's poster frame follows
# the same no-cache rule, while every other provider keeps normal behaviour.
video_common = "shared/src/commonMain/kotlin/chat/stoat/composables/media/LoopingVideo.kt"
replace_once(
    video_common,
    "    contentScale: ContentScale = ContentScale.Crop,\n)\n",
    "    contentScale: ContentScale = ContentScale.Crop,\n    cachePoster: Boolean = true,\n)\n",
    "add poster cache opt-out to LoopingVideo",
)

video_android = "shared/src/androidMain/kotlin/chat/stoat/composables/media/LoopingVideo.android.kt"
replace_once(
    video_android,
    "    contentScale: ContentScale,\n) {\n",
    "    contentScale: ContentScale,\n    cachePoster: Boolean,\n) {\n",
    "extend Android LoopingVideo poster policy",
)
replace_once(
    video_android,
    """                        contentScale = contentScale,
                        modifier = Modifier.fillMaxSize(),
""",
    """                        contentScale = contentScale,
                        modifier = Modifier.fillMaxSize(),
                        cache = cachePoster,
""",
    "disable GIPHY poster cache on Android",
)

video_ios = "shared/src/iosMain/kotlin/chat/stoat/composables/media/Media.ios.kt"
replace_once(
    video_ios,
    "    contentScale: ContentScale,\n) {\n",
    "    contentScale: ContentScale,\n    cachePoster: Boolean,\n) {\n",
    "extend iOS LoopingVideo poster policy",
)
replace_once(
    video_ios,
    """                contentScale = contentScale,
                modifier = Modifier.fillMaxSize(),
""",
    """                contentScale = contentScale,
                modifier = Modifier.fillMaxSize(),
                cache = cachePoster,
""",
    "disable GIPHY poster cache on iOS",
)

video_jvm = "shared/src/jvmMain/kotlin/chat/stoat/composables/media/DesktopMedia.jvm.kt"
replace_once(
    video_jvm,
    "    contentScale: ContentScale,\n) {\n",
    "    contentScale: ContentScale,\n    cachePoster: Boolean,\n) {\n",
    "extend desktop LoopingVideo poster policy",
)
replace_once(
    video_jvm,
    "RemoteImage(url = posterUrl, description = null, modifier = modifier, contentScale = contentScale)",
    "RemoteImage(url = posterUrl, description = null, modifier = modifier, contentScale = contentScale, cache = cachePoster)",
    "disable GIPHY poster cache on desktop",
)

replace_once(
    embed_path,
    """            LoopingVideo(
                url = url,
                posterUrl = posterUrl,
                modifier = mediaModifier,
            )
""",
    """            LoopingVideo(
                url = url,
                posterUrl = posterUrl,
                modifier = mediaModifier,
                cachePoster = !isGiphy,
            )
""",
    "disable GIPHY video poster cache",
)
replace_once(
    sheet_path,
    "video != null -> LoopingVideo(video.url, gif.media.posterUrl, thumbModifier)",
    "video != null -> LoopingVideo(video.url, gif.media.posterUrl, thumbModifier, cachePoster = cache)",
    "apply no-cache rule to GIPHY detail video poster",
)

print("GIPHY policy applied: direct client media loads, no memory/disk cache, no January proxy, 50-character search limit, and no synced GIPHY favourites.")
