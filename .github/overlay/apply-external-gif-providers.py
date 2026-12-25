from pathlib import Path
import json
import os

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


API_PATH = "core/api/src/commonMain/kotlin/chat/stoat/api/routes/microservices/giphy/GiphyApi.kt"
API_TEMPLATE = r'''package chat.stoat.api.routes.microservices.giphy

import chat.stoat.api.StoatAPIHost
import chat.stoat.api.StoatJson
import chat.stoat.api.routes.microservices.gifbox.GifboxGif
import chat.stoat.api.routes.microservices.gifbox.GifboxMedia
import chat.stoat.api.routes.microservices.gifbox.GifboxMediaSet
import io.ktor.client.HttpClient
import io.ktor.client.request.get
import io.ktor.client.request.parameter
import io.ktor.client.statement.bodyAsText
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/**
 * Direct, unauthenticated GIPHY client. It intentionally does not use StoatHttp:
 * that client injects Duper's session token into every request.
 *
 * Only small static stills are requested for the picker. GIF/MP4 bytes are never
 * downloaded to Duper or uploaded to Supabase.
 */
object GiphyApi {
    private const val API_KEY = ""
    private const val PAGE_SIZE = 18

    val isConfigured: Boolean
        get() = API_KEY.isNotBlank()

    private val http by lazy {
        HttpClient(StoatAPIHost.platform.createHttpEngine()) {
            expectSuccess = false
        }
    }

    suspend fun search(query: String): List<GifboxGif> {
        check(isConfigured) {
            "Falta configurar la clave API de GIPHY."
        }

        val endpoint = if (query.isBlank()) {
            "https://api.giphy.com/v1/gifs/trending"
        } else {
            "https://api.giphy.com/v1/gifs/search"
        }

        val response = http.get(endpoint) {
            parameter("api_key", API_KEY)
            parameter("limit", PAGE_SIZE)
            parameter("offset", 0)
            parameter("rating", "pg-13")
            parameter("lang", "es")
            parameter("bundle", "messaging_non_clips")
            if (query.isNotBlank()) parameter("q", query.trim())
        }

        if (response.status.value !in 200..299) {
            throw IllegalStateException(
                "GIPHY respondió con el estado " + response.status.value + "."
            )
        }

        val payload = StoatJson.decodeFromString<GiphyResponse>(response.bodyAsText())
        return payload.data.mapNotNull { item ->
            val shareUrl = item.url.takeIf { it.startsWith("https://") } ?: return@mapNotNull null
            val rendition = item.images?.fixedWidthSmallStill
                ?: item.images?.fixedHeightSmallStill
                ?: item.images?.downsizedStill
                ?: item.images?.fixedWidthSmall
                ?: return@mapNotNull null
            val previewUrl = rendition.url?.takeIf { it.startsWith("https://") }
                ?: return@mapNotNull null
            val media = GifboxMedia(
                url = previewUrl,
                width = rendition.width?.toIntOrNull() ?: 160,
                height = rendition.height?.toIntOrNull() ?: 120,
            )
            GifboxGif(
                id = "",
                title = item.title.ifBlank { "GIF de GIPHY" },
                url = shareUrl,
                media = GifboxMediaSet(thumbnail = media),
            )
        }.distinctBy { it.url }
    }
}

@Serializable
private data class GiphyResponse(
    val data: List<GiphyItem> = emptyList(),
)

@Serializable
private data class GiphyItem(
    val url: String = "",
    val title: String = "",
    val images: GiphyImages? = null,
)

@Serializable
private data class GiphyImages(
    @SerialName("fixed_width_small_still")
    val fixedWidthSmallStill: GiphyRendition? = null,
    @SerialName("fixed_height_small_still")
    val fixedHeightSmallStill: GiphyRendition? = null,
    @SerialName("downsized_still")
    val downsizedStill: GiphyRendition? = null,
    @SerialName("fixed_width_small")
    val fixedWidthSmall: GiphyRendition? = null,
)

@Serializable
private data class GiphyRendition(
    val url: String? = null,
    val width: String? = null,
    val height: String? = null,
)
'''

api_key = os.environ.get("DUPER_GIPHY_ANDROID_API_KEY", "").strip()
api_source = API_TEMPLATE.replace(
    'private const val API_KEY = ""',
    "private const val API_KEY = " + json.dumps(api_key),
)
api_target = ROOT / API_PATH
api_target.parent.mkdir(parents=True, exist_ok=True)
api_target.write_text(api_source, encoding="utf-8")


PICKER_PATH = "shared/src/commonMain/kotlin/chat/stoat/composables/gifbox/MultiProviderGifPicker.kt"
PICKER_SOURCE = r'''package chat.stoat.composables.gifbox

import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.SecondaryTabRow
import androidx.compose.material3.Tab
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import chat.stoat.api.routes.microservices.giphy.GiphyApi
import chat.stoat.api.routes.microservices.gifbox.GifboxGif
import chat.stoat.api.routes.microservices.gifbox.GifboxMedia
import chat.stoat.api.routes.microservices.gifbox.GifboxMediaSet
import chat.stoat.core.designsystem.components.RemoteImage
import io.ktor.http.Url
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay

@Composable
fun MultiProviderGifPicker(
    state: GifPickerState,
    onGifSelected: (GifboxGif) -> Unit,
    onGifLongPress: (GifboxGif) -> Unit,
    onSearchFocus: (Boolean) -> Unit,
    bottomInset: Dp,
) {
    var selectedSource by remember { mutableIntStateOf(0) }

    Column(Modifier.fillMaxSize()) {
        SecondaryTabRow(selectedTabIndex = selectedSource) {
            listOf("Gifbox", "GIPHY", "Desde enlace").forEachIndexed { index, title ->
                Tab(
                    selected = selectedSource == index,
                    onClick = {
                        if (selectedSource != index) {
                            selectedSource = index
                            onSearchFocus(false)
                        }
                    },
                    text = { Text(title, maxLines = 1) },
                )
            }
        }

        Spacer(Modifier.height(8.dp))

        when (selectedSource) {
            0 -> GifPicker(
                state = state,
                onGifSelected = onGifSelected,
                onGifLongPress = onGifLongPress,
                onSearchFocus = onSearchFocus,
                bottomInset = bottomInset,
            )
            1 -> GiphyBrowser(
                onGifSelected = onGifSelected,
                onGifLongPress = onGifLongPress,
                onSearchFocus = onSearchFocus,
                bottomInset = bottomInset,
            )
            else -> ExternalGifLink(
                onGifSelected = onGifSelected,
                onSearchFocus = onSearchFocus,
                bottomInset = bottomInset,
            )
        }
    }
}

@Composable
private fun GiphyBrowser(
    onGifSelected: (GifboxGif) -> Unit,
    onGifLongPress: (GifboxGif) -> Unit,
    onSearchFocus: (Boolean) -> Unit,
    bottomInset: Dp,
) {
    if (!GiphyApi.isConfigured) {
        Column(
            modifier = Modifier.fillMaxSize().padding(horizontal = 16.dp, vertical = 12.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Text("La búsqueda de GIPHY necesita una clave API.")
            Text(
                "Añade DUPER_GIPHY_ANDROID_API_KEY en GitHub > Settings > Secrets and variables > Actions. La pestaña «Desde enlace» funciona sin esa clave.",
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                style = MaterialTheme.typography.bodySmall,
            )
            Text(
                "Powered by GIPHY",
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                style = MaterialTheme.typography.labelSmall,
            )
        }
        return
    }

    var query by remember { mutableStateOf("") }
    var gifs by remember { mutableStateOf<List<GifboxGif>>(emptyList()) }
    var isLoading by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(query) {
        if (query.isNotBlank()) delay(350)
        isLoading = true
        error = null
        try {
            gifs = GiphyApi.search(query)
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            error = e.message ?: "No se pudieron cargar los GIFs."
            gifs = emptyList()
        } finally {
            isLoading = false
        }
    }

    Column(
        modifier = Modifier.fillMaxSize(),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        OutlinedTextField(
            value = query,
            onValueChange = { query = it.take(100) },
            modifier = Modifier.fillMaxWidth().onFocusChanged { onSearchFocus(it.isFocused) },
            singleLine = true,
            placeholder = { Text("Buscar GIFs en GIPHY") },
        )

        Text(
            "Powered by GIPHY",
            modifier = Modifier.padding(start = 4.dp),
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            style = MaterialTheme.typography.labelSmall,
        )

        if (isLoading && gifs.isEmpty()) {
            Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                CircularProgressIndicator()
            }
        } else if (error != null) {
            Box(Modifier.fillMaxSize().padding(16.dp), contentAlignment = Alignment.Center) {
                Text(error ?: "Error")
            }
        } else if (gifs.isEmpty()) {
            Box(Modifier.fillMaxSize().padding(16.dp), contentAlignment = Alignment.Center) {
                Text("No se encontraron GIFs.")
            }
        } else {
            GiphyGrid(
                gifs = gifs,
                onGifSelected = onGifSelected,
                onGifLongPress = onGifLongPress,
                bottomInset = bottomInset,
            )
        }
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun GiphyGrid(
    gifs: List<GifboxGif>,
    onGifSelected: (GifboxGif) -> Unit,
    onGifLongPress: (GifboxGif) -> Unit,
    bottomInset: Dp,
) {
    LazyVerticalGrid(
        columns = GridCells.Fixed(2),
        horizontalArrangement = Arrangement.spacedBy(8.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
        contentPadding = PaddingValues(bottom = bottomInset + 8.dp),
        modifier = Modifier.fillMaxSize(),
    ) {
        items(gifs, key = { it.url }) { gif ->
            val preview = gif.media.previewImage ?: gif.media.preview
            val ratio = if (preview != null && preview.width > 0 && preview.height > 0) {
                (preview.width.toFloat() / preview.height.toFloat()).coerceIn(0.55f, 2.2f)
            } else {
                1f
            }
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .aspectRatio(ratio)
                    .clip(MaterialTheme.shapes.medium)
                    .background(MaterialTheme.colorScheme.surfaceContainerHigh)
                    .combinedClickable(
                        onClick = { onGifSelected(gif) },
                        onLongClick = { onGifLongPress(gif) },
                    ),
                contentAlignment = Alignment.Center,
            ) {
                preview?.let {
                    RemoteImage(
                        url = it.url,
                        description = gif.title,
                        modifier = Modifier.fillMaxSize(),
                    )
                }
            }
        }
    }
}

@Composable
private fun ExternalGifLink(
    onGifSelected: (GifboxGif) -> Unit,
    onSearchFocus: (Boolean) -> Unit,
    bottomInset: Dp,
) {
    var link by remember { mutableStateOf("") }
    val normalized = remember(link) { normalizeExternalGifLink(link) }

    Column(
        modifier = Modifier.fillMaxSize().padding(horizontal = 12.dp, vertical = 8.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Text("Pega el enlace de un GIF de GIPHY, Tenor u otro servicio.")
        OutlinedTextField(
            value = link,
            onValueChange = { link = it.take(2048) },
            modifier = Modifier.fillMaxWidth().onFocusChanged { onSearchFocus(it.isFocused) },
            singleLine = true,
            placeholder = { Text("https://...") },
        )
        Button(
            onClick = {
                val url = normalized ?: return@Button
                onGifSelected(
                    GifboxGif(
                        id = "",
                        title = "GIF externo",
                        url = url,
                    )
                )
                link = ""
                onSearchFocus(false)
            },
            enabled = normalized != null,
            modifier = Modifier.fillMaxWidth(),
        ) {
            Text("Enviar GIF")
        }
        Text(
            "Duper enviará el enlace, no subirá el archivo. La vista previa depende de que el servicio permita generar un embed.",
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            style = MaterialTheme.typography.bodySmall,
        )
        Spacer(Modifier.height(bottomInset))
    }
}

private fun normalizeExternalGifLink(raw: String): String? {
    val candidate = raw.trim().removeSurrounding("<", ">")
    if (candidate.isBlank() || candidate.length > 2048) return null
    val parsed = runCatching { Url(candidate) }.getOrNull() ?: return null
    if (parsed.protocol.name != "https" || parsed.host.isBlank()) return null
    return parsed.toString()
}
'''

picker_target = ROOT / PICKER_PATH
picker_target.parent.mkdir(parents=True, exist_ok=True)
picker_target.write_text(PICKER_SOURCE, encoding="utf-8")


composer_path = "shared/src/commonMain/kotlin/chat/stoat/composables/emoji/ComposerPicker.kt"
composer = (ROOT / composer_path).read_text(encoding="utf-8")
old_import = "import chat.stoat.composables.gifbox.GifPicker\n"
new_import = "import chat.stoat.composables.gifbox.MultiProviderGifPicker\n"
if new_import not in composer:
    if composer.count(old_import) != 1:
        raise SystemExit("Could not locate ComposerPicker GifPicker import.")
    composer = composer.replace(old_import, new_import, 1)

old_call = """            GifPicker(
                state = gifPickerState,
                onGifSelected = onGifSelected,
                onGifLongPress = onGifLongPress,
                onSearchFocus = onSearchFocus,
                bottomInset = bottomInset,
            )"""
new_call = """            MultiProviderGifPicker(
                state = gifPickerState,
                onGifSelected = onGifSelected,
                onGifLongPress = onGifLongPress,
                onSearchFocus = onSearchFocus,
                bottomInset = bottomInset,
            )"""
if new_call not in composer:
    if composer.count(old_call) != 1:
        raise SystemExit("Could not locate the GifPicker call in ComposerPicker.")
    composer = composer.replace(old_call, new_call, 1)
(ROOT / composer_path).write_text(composer, encoding="utf-8")


embed_path = "shared/src/commonMain/kotlin/chat/stoat/composables/gifbox/GifboxEmbed.kt"
embed = (ROOT / embed_path).read_text(encoding="utf-8")
old_hosts = '        return parsed.host.removePrefix("www.") in providerHosts'
new_hosts = '''        val host = parsed.host.removePrefix("www.")
        return providerHosts.any { host == it || host.endsWith("." + it) }'''
if new_hosts not in embed:
    if embed.count(old_hosts) != 1:
        raise SystemExit("Could not locate provider-host validation in GifboxEmbed.")
    embed = embed.replace(old_hosts, new_hosts, 1)
(ROOT / embed_path).write_text(embed, encoding="utf-8")

print("External GIF sources applied: Gifbox, client-side GIPHY search, and manual HTTPS links. GIF media stays on its provider CDN; only its URL is sent in messages.")
if not api_key:
    print("GIPHY search remains inactive until DUPER_GIPHY_ANDROID_API_KEY is added to GitHub Actions secrets. Manual links are ready.")
