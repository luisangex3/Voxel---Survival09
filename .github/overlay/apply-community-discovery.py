from pathlib import Path
import re

ROOT = Path("for-android")

def replace_once(relative_path: str, old: str, new: str) -> None:
    path = ROOT / relative_path
    source = path.read_text(encoding="utf-8")
    if new in source:
        return
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"Expected one discovery patch point in {relative_path}, found {count}; text={old[:140]!r}; refusing partial changes.")
    path.write_text(source.replace(old, new, 1), encoding="utf-8")

# Extend the cached server model with Duper's public discovery metadata.
# Register the discovery screen ViewModel with the existing shared Koin module.
viewmodel_module = "shared/src/commonMain/kotlin/chat/stoat/di/SharedViewModelModule.kt"
replace_once(
    viewmodel_module,
    "import chat.stoat.screens.settings.SessionSettingsScreenViewModel\n",
    "import chat.stoat.screens.settings.SessionSettingsScreenViewModel\n"
    "import chat.stoat.screens.services.DiscoverScreenViewModel\n",
)
replace_once(
    viewmodel_module,
    "    viewModelOf(::SessionSettingsScreenViewModel)\n",
    "    viewModelOf(::SessionSettingsScreenViewModel)\n"
    "    viewModelOf(::DiscoverScreenViewModel)\n",
)

server_model = "core/model/src/commonMain/kotlin/chat/stoat/core/model/schemas/Server.kt"
replace_once(
    server_model,
    "    val discoverable: Boolean? = null\n) {",
    "    val discoverable: Boolean? = null,\n"
    "    @SerialName(\"discovery_category\") val discoveryCategory: String? = null,\n"
    "    @SerialName(\"discovery_tags\") val discoveryTags: List<String>? = null,\n"
    "    @SerialName(\"discoverable_at\") val discoverableAt: String? = null,\n"
    "    @SerialName(\"member_count\") val memberCount: Long? = null\n"
    ") {",
)
replace_once(
    server_model,
    "            discoverable = other.discoverable ?: discoverable\n",
    "            discoverable = other.discoverable ?: discoverable,\n"
    "            discoveryCategory = other.discoveryCategory ?: discoveryCategory,\n"
    "            discoveryTags = other.discoveryTags ?: discoveryTags,\n"
    "            discoverableAt = other.discoverableAt ?: discoverableAt,\n"
    "            memberCount = other.memberCount ?: memberCount\n",
)

# Extend the existing server update API with discovery settings.
server_api = "core/api/src/commonMain/kotlin/chat/stoat/api/routes/server/Server.kt"
replace_once(
    server_api,
    "    systemMessages: Map<String, String>? = null,\n    remove: List<String> = emptyList(),",
    "    systemMessages: Map<String, String>? = null,\n"
    "    discoverable: Boolean? = null,\n"
    "    discoveryCategory: String? = null,\n"
    "    discoveryTags: List<String>? = null,\n"
    "    remove: List<String> = emptyList(),",
)
replace_once(
    server_api,
    "    banner?.let { body[\"banner\"] = JsonPrimitive(it) }\n",
    "    banner?.let { body[\"banner\"] = JsonPrimitive(it) }\n"
    "    discoverable?.let { body[\"discoverable\"] = JsonPrimitive(it) }\n"
    "    discoveryCategory?.let { body[\"discovery_category\"] = JsonPrimitive(it) }\n"
    "    discoveryTags?.let {\n"
    "        body[\"discovery_tags\"] = StoatJson.encodeToJsonElement(\n"
    "            ListSerializer(String.serializer()),\n"
    "            it,\n"
    "        )\n"
    "    }\n",
)

discovery_api = r"""package chat.stoat.api.routes.server

import chat.stoat.api.StoatAPI
import chat.stoat.api.StoatHttp
import chat.stoat.api.StoatJson
import chat.stoat.api.api
import chat.stoat.api.apiError
import chat.stoat.core.model.schemas.Channel
import chat.stoat.core.model.schemas.Server
import io.ktor.client.request.get
import io.ktor.client.request.parameter
import io.ktor.client.request.post
import io.ktor.client.statement.bodyAsText
import io.ktor.http.isSuccess
import kotlinx.coroutines.CancellationException
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class DiscoveryMedia(
    @SerialName("_id") val id: String? = null,
    val tag: String? = null,
    val filename: String? = null,
)

@Serializable
data class DiscoverableCommunity(
    @SerialName("_id") val id: String = "",
    val name: String = "",
    val description: String? = null,
    val icon: DiscoveryMedia? = null,
    val banner: DiscoveryMedia? = null,
    val flags: Long = 0,
    val category: String = "community",
    val tags: List<String> = emptyList(),
    @SerialName("member_count") val memberCount: Long = 0,
    @SerialName("published_at") val publishedAt: String? = null,
    @SerialName("preview_available") val previewAvailable: Boolean = false,
    @SerialName("preview_channels") val previewChannels: List<DiscoveryPreviewChannel> = emptyList(),
)

@Serializable
data class DiscoveryPreviewChannel(
    val id: String = "",
    val name: String = "",
    val description: String? = null,
)

@Serializable
data class CommunityDiscoveryPage(
    val items: List<DiscoverableCommunity> = emptyList(),
    val total: Int = 0,
    val offset: Int = 0,
    val limit: Int = 20,
    @SerialName("has_more") val hasMore: Boolean = false,
)

@Serializable
data class DiscoverCommunityJoinResult(
    val type: String? = null,
    val channels: List<Channel> = emptyList(),
    val server: Server? = null,
)

suspend fun fetchDiscoverableCommunities(
    query: String = "",
    category: String? = null,
    sort: String = "popular",
    offset: Int = 0,
    limit: Int = 20,
): CommunityDiscoveryPage {
    val response = StoatHttp.get("/discover/servers".api()) {
        if (query.isNotBlank()) parameter("q", query.take(64))
        if (category != null) parameter("category", category)
        parameter("sort", sort)
        parameter("offset", offset.coerceAtLeast(0))
        parameter("limit", limit.coerceIn(1, 24))
    }
    val content = response.bodyAsText()
    if (!response.status.isSuccess()) {
        throw Exception(apiError(content, response.status.value))
    }
    return StoatJson.decodeFromString(CommunityDiscoveryPage.serializer(), content)
}

suspend fun fetchDiscoverableCommunity(serverId: String): DiscoverableCommunity {
    val response = StoatHttp.get(("/discover/servers/" + serverId).api())
    val content = response.bodyAsText()
    if (!response.status.isSuccess()) {
        throw Exception(apiError(content, response.status.value))
    }
    return StoatJson.decodeFromString(DiscoverableCommunity.serializer(), content)
}

suspend fun joinDiscoverableCommunity(serverId: String): DiscoverCommunityJoinResult {
    val response = StoatHttp.post(("/servers/" + serverId + "/join").api())
    val content = response.bodyAsText()
    if (!response.status.isSuccess()) {
        throw Exception(apiError(content, response.status.value))
    }
    val result = StoatJson.decodeFromString(DiscoverCommunityJoinResult.serializer(), content)
    result.server?.let { server ->
        server.id?.let { id ->
            StoatAPI.serverCache[id] = server.copy(channels = result.channels.mapNotNull { it.id })
        }
    }
    result.channels.forEach { channel ->
        channel.id?.let { id -> StoatAPI.channelCache[id] = channel }
    }
    val joinedServerId = result.server?.id
    val selfId = StoatAPI.selfId
    if (joinedServerId != null && selfId != null) {
        try {
            fetchMember(joinedServerId, selfId)
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            // Membership is persisted server-side; the channel screen can retry
            // the cache fill without undoing a successful join.
        }
    }
    return result
}
"""
(ROOT / "core/api/src/commonMain/kotlin/chat/stoat/api/routes/server/Discovery.kt").write_text(discovery_api, encoding="utf-8")

discover_screen = r"""package chat.stoat.screens.services

import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TextField
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import chat.stoat.api.routes.server.CommunityDiscoveryPage
import chat.stoat.api.routes.server.DiscoverableCommunity
import chat.stoat.api.routes.server.fetchDiscoverableCommunities
import chat.stoat.api.routes.server.fetchDiscoverableCommunity
import chat.stoat.api.routes.server.joinDiscoverableCommunity
import chat.stoat.callbacks.Action
import chat.stoat.callbacks.ActionChannel
import chat.stoat.core.designsystem.components.IconPlaceholder
import chat.stoat.core.designsystem.components.RemoteImage
import chat.stoat.core.designsystem.icons.StoatIcons
import chat.stoat.core.designsystem.icons.painter
import chat.stoat.core.model.data.STOAT_FILES
import chat.stoat.screens.chat.ChatRouterDestination
import chat.stoat.navigation.Navigator
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

private data class DiscoveryCategory(val id: String?, val label: String)

private val discoveryCategories = listOf(
    DiscoveryCategory(null, "Todas"),
    DiscoveryCategory("gaming", "Juegos"),
    DiscoveryCategory("anime", "Anime"),
    DiscoveryCategory("technology", "Tecnología"),
    DiscoveryCategory("programming", "Programación"),
    DiscoveryCategory("education", "Educación"),
    DiscoveryCategory("music", "Música"),
    DiscoveryCategory("entertainment", "Entretenimiento"),
    DiscoveryCategory("art", "Arte y diseño"),
    DiscoveryCategory("science", "Ciencia"),
    DiscoveryCategory("community", "Comunidad"),
    DiscoveryCategory("other", "Otros"),
)

private fun categoryLabel(value: String): String =
    discoveryCategories.firstOrNull { it.id == value }?.label ?: "Comunidad"

class DiscoverScreenViewModel : ViewModel() {
    var query by mutableStateOf("")
        private set
    var category by mutableStateOf<String?>(null)
        private set
    var sort by mutableStateOf("popular")
        private set
    var communities by mutableStateOf<List<DiscoverableCommunity>>(emptyList())
        private set
    var total by mutableStateOf(0)
        private set
    var hasMore by mutableStateOf(false)
        private set
    var loading by mutableStateOf(false)
        private set
    var error by mutableStateOf<String?>(null)
        private set
    var selected by mutableStateOf<DiscoverableCommunity?>(null)
        private set
    var detailLoading by mutableStateOf(false)
        private set
    var joiningId by mutableStateOf<String?>(null)
        private set
    var actionError by mutableStateOf<String?>(null)
        private set

    private var searchJob: Job? = null
    private var loadJob: Job? = null

    fun updateQuery(value: String) {
        query = value.take(64)
        scheduleRefresh()
    }

    fun selectCategory(value: String?) {
        if (category == value) return
        category = value
        scheduleRefresh()
    }

    fun toggleSort() {
        sort = if (sort == "popular") "recent" else "popular"
        scheduleRefresh()
    }

    fun initialLoad() {
        scheduleRefresh(immediate = true)
    }

    private fun scheduleRefresh(immediate: Boolean = false) {
        searchJob?.cancel()
        searchJob = viewModelScope.launch {
            if (!immediate) delay(350)
            loadPage(reset = true)
        }
    }

    fun loadMore() {
        if (loading || !hasMore) return
        loadJob?.cancel()
        loadJob = viewModelScope.launch { loadPage(reset = false) }
    }

    private suspend fun loadPage(reset: Boolean) {
        if (loading) return
        loading = true
        error = null
        val offset = if (reset) 0 else communities.size
        try {
            val page: CommunityDiscoveryPage = fetchDiscoverableCommunities(
                query = query,
                category = category,
                sort = sort,
                offset = offset,
                limit = 20,
            )
            communities = if (reset) page.items else communities + page.items
            total = page.total
            hasMore = page.hasMore
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            error = e.message ?: "No se pudieron cargar las comunidades."
            if (reset) {
                communities = emptyList()
                total = 0
                hasMore = false
            }
        } finally {
            loading = false
        }
    }

    fun openCommunity(community: DiscoverableCommunity) {
        selected = community
        actionError = null
        detailLoading = true
        viewModelScope.launch {
            try {
                selected = fetchDiscoverableCommunity(community.id)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                actionError = e.message ?: "No se pudo cargar la comunidad."
            } finally {
                detailLoading = false
            }
        }
    }

    fun closeCommunity() {
        selected = null
        actionError = null
    }

    fun joinCommunity(community: DiscoverableCommunity) {
        if (joiningId != null) return
        joiningId = community.id
        actionError = null
        viewModelScope.launch {
            try {
                val joined = joinDiscoverableCommunity(community.id)
                selected = null
                val serverId = joined.server?.id
                val firstChannel = joined.channels.firstOrNull { it.id != null }?.id
                if (firstChannel != null) {
                    ActionChannel.send(Action.ChatNavigate(ChatRouterDestination.Channel(firstChannel)))
                } else if (serverId != null) {
                    ActionChannel.send(Action.ChatNavigate(ChatRouterDestination.NoCurrentChannel(serverId)))
                } else {
                    actionError = "La comunidad se unió, pero no se recibió su servidor."
                }
                scheduleRefresh(immediate = true)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                actionError = e.message ?: "No se pudo unir a la comunidad."
            } finally {
                joiningId = null
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DiscoverScreen(
    navigator: Navigator,
    viewModel: DiscoverScreenViewModel = org.koin.compose.viewmodel.koinViewModel(),
) {
    LaunchedEffect(Unit) { viewModel.initialLoad() }

    Scaffold(
        topBar = {
            TopAppBar(
                title = {
                    Column {
                        Text("Explorar comunidades", maxLines = 1, overflow = TextOverflow.Ellipsis)
                        Text(
                            "Encuentra tu próxima comunidad",
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                },
                navigationIcon = {
                    IconButton(onClick = { navigator.popBackStack() }) {
                        Icon(
                            painter = StoatIcons.Back.painter(),
                            contentDescription = "Volver",
                        )
                    }
                },
            )
        },
    ) { padding ->
        Column(
            Modifier
                .padding(padding)
                .fillMaxSize(),
        ) {
            TextField(
                value = viewModel.query,
                onValueChange = viewModel::updateQuery,
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 16.dp, vertical = 8.dp),
                singleLine = true,
                placeholder = { Text("Buscar comunidades") },
            )

            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .horizontalScroll(rememberScrollState())
                    .padding(horizontal = 12.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                discoveryCategories.forEach { item ->
                    FilterChip(
                        selected = viewModel.category == item.id,
                        onClick = { viewModel.selectCategory(item.id) },
                        label = { Text(item.label) },
                    )
                }
            }

            Row(
                Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 16.dp, vertical = 8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(
                    if (viewModel.sort == "popular") "Más populares" else "Más recientes",
                    style = MaterialTheme.typography.titleSmall,
                    modifier = Modifier.weight(1f),
                )
                TextButton(onClick = viewModel::toggleSort) {
                    Text(if (viewModel.sort == "popular") "Ver recientes" else "Ver populares")
                }
            }

            if (viewModel.error != null && viewModel.communities.isEmpty()) {
                Column(
                    Modifier
                        .fillMaxWidth()
                        .padding(32.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    Text(viewModel.error ?: "")
                    Spacer(Modifier.height(12.dp))
                    OutlinedButton(onClick = viewModel::initialLoad) {
                        Text("Reintentar")
                    }
                }
            } else if (viewModel.loading && viewModel.communities.isEmpty()) {
                Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                    CircularProgressIndicator()
                }
            } else if (viewModel.communities.isEmpty()) {
                Box(
                    Modifier
                        .fillMaxSize()
                        .padding(32.dp),
                    contentAlignment = Alignment.Center,
                ) {
                    Column(horizontalAlignment = Alignment.CenterHorizontally) {
                        Text("Todavía no hay comunidades públicas.")
                        Text(
                            "Cuando alguien publique su servidor, aparecerá aquí.",
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            style = MaterialTheme.typography.bodySmall,
                        )
                    }
                }
            } else {
                LazyColumn(
                    modifier = Modifier.fillMaxSize(),
                    contentPadding = androidx.compose.foundation.layout.PaddingValues(
                        start = 16.dp,
                        end = 16.dp,
                        top = 4.dp,
                        bottom = 24.dp,
                    ),
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    items(viewModel.communities, key = { it.id }) { community ->
                        CommunityCard(
                            community = community,
                            onClick = { viewModel.openCommunity(community) },
                        )
                    }
                    item {
                        if (viewModel.hasMore) {
                            OutlinedButton(
                                onClick = viewModel::loadMore,
                                enabled = !viewModel.loading,
                                modifier = Modifier.fillMaxWidth(),
                            ) {
                                if (viewModel.loading) {
                                    CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                                    Spacer(Modifier.width(8.dp))
                                }
                                Text("Cargar más comunidades")
                            }
                        } else {
                            Text(
                                viewModel.communities.size.toString() + " de " + viewModel.total + " comunidades",
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(12.dp),
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                style = MaterialTheme.typography.labelSmall,
                            )
                        }
                    }
                }
            }
        }
    }

    val selected = viewModel.selected
    if (selected != null) {
        ModalBottomSheet(onDismissRequest = viewModel::closeCommunity) {
            CommunityDetails(
                community = selected,
                loading = viewModel.detailLoading,
                joining = viewModel.joiningId == selected.id,
                error = viewModel.actionError,
                onJoin = { viewModel.joinCommunity(selected) },
            )
        }
    }
}

@Composable
private fun CommunityCard(
    community: DiscoverableCommunity,
    onClick: () -> Unit,
) {
    Card(
        onClick = onClick,
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column {
            val banner = community.banner
            if (banner != null && banner.id != null) {
                RemoteImage(
                    url = STOAT_FILES + "/banners/" + banner.id + "/" + (banner.filename ?: "") + "?width=960&height=360&quality=78&resize=cover",
                    description = null,
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(112.dp),
                    contentScale = ContentScale.Crop,
                    allowAnimation = false,
                )
            } else {
                Box(
                    Modifier
                        .fillMaxWidth()
                        .height(76.dp)
                        .background(MaterialTheme.colorScheme.surfaceVariant),
                )
            }

            Row(
                Modifier.padding(14.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                CommunityIcon(community, Modifier.size(54.dp))
                Spacer(Modifier.width(12.dp))
                Column(Modifier.weight(1f)) {
                    Text(
                        community.name,
                        style = MaterialTheme.typography.titleMedium,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                    Text(
                        community.description.orEmpty().ifBlank { "Sin descripción" },
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        maxLines = 2,
                        overflow = TextOverflow.Ellipsis,
                    )
                    Spacer(Modifier.height(6.dp))
                    Text(
                        community.memberCount.toString() + " miembros  ·  " + categoryLabel(community.category),
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
        }
    }
}

@Composable
private fun CommunityIcon(
    community: DiscoverableCommunity,
    modifier: Modifier = Modifier,
) {
    val iconId = community.icon?.id
    if (iconId != null) {
        RemoteImage(
            url = STOAT_FILES + "/icons/" + iconId + "?width=144&height=144&quality=76&resize=cover",
            description = community.name,
            modifier = modifier.clip(CircleShape),
            allowAnimation = false,
            contentScale = ContentScale.Crop,
        )
    } else {
        IconPlaceholder(
            name = community.name,
            modifier = modifier.clip(CircleShape),
        )
    }
}

@Composable
private fun CommunityDetails(
    community: DiscoverableCommunity,
    loading: Boolean,
    joining: Boolean,
    error: String?,
    onJoin: () -> Unit,
) {
    Column(
        Modifier
            .fillMaxWidth()
            .padding(horizontal = 20.dp)
            .padding(bottom = 28.dp),
    ) {
        val banner = community.banner
        if (banner != null && banner.id != null) {
            RemoteImage(
                url = STOAT_FILES + "/banners/" + banner.id + "/" + (banner.filename ?: "") + "?width=960&height=360&quality=78&resize=cover",
                description = null,
                modifier = Modifier
                    .fillMaxWidth()
                    .height(150.dp)
                    .clip(MaterialTheme.shapes.large),
                contentScale = ContentScale.Crop,
                allowAnimation = false,
            )
            Spacer(Modifier.height(12.dp))
        }

        Row(verticalAlignment = Alignment.CenterVertically) {
            CommunityIcon(community, Modifier.size(64.dp))
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f)) {
                Text(community.name, style = MaterialTheme.typography.titleLarge)
                Text(
                    community.memberCount.toString() + " miembros · " + categoryLabel(community.category),
                    style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }

        Spacer(Modifier.height(16.dp))
        Text("Acerca de esta comunidad", style = MaterialTheme.typography.titleSmall)
        Text(
            community.description.orEmpty().ifBlank { "Esta comunidad todavía no tiene descripción." },
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )

        if (community.tags.isNotEmpty()) {
            Spacer(Modifier.height(12.dp))
            Text("Temas", style = MaterialTheme.typography.titleSmall)
            Row(
                Modifier
                    .fillMaxWidth()
                    .horizontalScroll(rememberScrollState()),
                horizontalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                community.tags.forEach { tag ->
                    FilterChip(
                        selected = false,
                        onClick = {},
                        label = { Text(tag) },
                    )
                }
            }
        }

        if (community.previewChannels.isNotEmpty()) {
            Spacer(Modifier.height(14.dp))
            Text("Canales públicos", style = MaterialTheme.typography.titleSmall)
            community.previewChannels.forEach { channel ->
                Row(
                    Modifier
                        .fillMaxWidth()
                        .padding(vertical = 4.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text("#", color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Spacer(Modifier.width(8.dp))
                    Column(Modifier.weight(1f)) {
                        Text(channel.name, style = MaterialTheme.typography.bodyMedium)
                        if (!channel.description.isNullOrBlank()) {
                            Text(
                                channel.description.orEmpty(),
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }
                }
            }
        }

        if (loading) {
            Spacer(Modifier.height(10.dp))
            CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp)
        }
        if (error != null) {
            Spacer(Modifier.height(8.dp))
            Text(error, color = MaterialTheme.colorScheme.error)
        }

        Spacer(Modifier.height(18.dp))
        Button(
            onClick = onJoin,
            enabled = !joining,
            modifier = Modifier.fillMaxWidth(),
        ) {
            if (joining) {
                CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                Spacer(Modifier.width(8.dp))
            }
            Text(if (joining) "Uniéndote..." else "Unirse a la comunidad")
        }
    }
}
"""
(ROOT / "shared/src/commonMain/kotlin/chat/stoat/screens/services/DiscoverScreen.kt").write_text(discover_screen, encoding="utf-8")

# Add publication controls to the existing server overview settings.
settings_file = "shared/src/commonMain/kotlin/chat/stoat/screens/settings/server/ServerSettingsOverview.kt"
replace_once(
    settings_file,
    "import androidx.compose.foundation.layout.Box\n",
    "import androidx.compose.foundation.layout.Box\n"
    "import androidx.compose.foundation.layout.Column\n"
    "import androidx.compose.foundation.layout.Row\n",
)
replace_once(
    settings_file,
    "import androidx.compose.material3.TextField\n",
    "import androidx.compose.material3.TextField\n"
    "import androidx.compose.material3.Switch\n",
)
replace_once(
    settings_file,
    "    var serverDescription by mutableStateOf(\"\")\n        private set\n",
    "    var serverDescription by mutableStateOf(\"\")\n        private set\n"
    "    var discoverable by mutableStateOf(false)\n        private set\n"
    "    var discoveryCategory by mutableStateOf(\"community\")\n        private set\n"
    "    var discoveryTagsText by mutableStateOf(\"\")\n        private set\n",
)
replace_once(
    settings_file,
    "                    serverDescription != server.description.orEmpty() ||\n",
    "                    serverDescription != server.description.orEmpty() ||\n"
    "                    discoverable != (server.discoverable ?: false) ||\n"
    "                    discoveryCategory != (server.discoveryCategory ?: \"community\") ||\n"
    "                    discoveryTagsText != server.discoveryTags.orEmpty().joinToString(\", \") ||\n",
)
replace_once(
    settings_file,
    "                serverDescription.trim().length <= 1024 &&\n",
    "                serverDescription.trim().length <= 1024 &&\n"
    "                discoveryCategory in setOf(\"gaming\", \"anime\", \"technology\", \"programming\", \"education\", \"music\", \"entertainment\", \"art\", \"science\", \"community\", \"other\") &&\n"
    "                discoveryTagsText.split(',').map { it.trim() }.filter { it.isNotEmpty() }.size <= 5 &&\n",
)
replace_once(
    settings_file,
    "    fun updateServerDescription(value: String) {\n        if (value.length <= 1024) serverDescription = value\n    }\n",
    "    fun updateServerDescription(value: String) {\n        if (value.length <= 1024) serverDescription = value\n    }\n\n"
    "    fun updateDiscoverable(value: Boolean) { discoverable = value }\n"
    "    fun updateDiscoveryCategory(value: String) { discoveryCategory = value }\n"
    "    fun updateDiscoveryTags(value: String) { if (value.length <= 140) discoveryTagsText = value }\n",
)
replace_once(
    settings_file,
    "                    systemMessages = if (systemMessagesChanged) {\n",
    "                    discoverable = discoverable.takeIf { it != (server.discoverable ?: false) },\n"
    "                    discoveryCategory = discoveryCategory.takeIf { it != (server.discoveryCategory ?: \"community\") },\n"
    "                    discoveryTags = discoveryTagsText.split(',').map { it.trim() }.filter { it.isNotEmpty() }.distinct().take(5)\n"
    "                        .takeIf { it != server.discoveryTags.orEmpty() },\n"
    "                    systemMessages = if (systemMessagesChanged) {\n",
)
replace_once(
    settings_file,
    "        serverDescription = server.description.orEmpty()\n",
    "        serverDescription = server.description.orEmpty()\n"
    "        discoverable = server.discoverable ?: false\n"
    "        discoveryCategory = server.discoveryCategory ?: \"community\"\n"
    "        discoveryTagsText = server.discoveryTags.orEmpty().joinToString(\", \")\n",
)
replace_once(
    settings_file,
    "        ServerInfoFields(viewModel)\n        SystemMessageFields(viewModel, channels)\n",
    "        ServerInfoFields(viewModel)\n        DiscoverySettingsFields(viewModel)\n        SystemMessageFields(viewModel, channels)\n",
)

anchor = "@Composable\nprivate fun SystemMessageFields("
source = (ROOT / settings_file).read_text(encoding="utf-8")
if anchor not in source:
    raise SystemExit("Could not find server settings discovery insertion point.")
if "private fun DiscoverySettingsFields(" not in source:
    component = r"""
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun DiscoverySettingsFields(viewModel: ServerSettingsOverviewViewModel) {
    val labels = mapOf(
        "gaming" to "Juegos",
        "anime" to "Anime y manga",
        "technology" to "Tecnología",
        "programming" to "Programación",
        "education" to "Educación",
        "music" to "Música",
        "entertainment" to "Entretenimiento",
        "art" to "Arte y diseño",
        "science" to "Ciencia",
        "community" to "Comunidad",
        "other" to "Otros",
    )
    var expanded by remember { mutableStateOf(false) }

    Text(
        text = "Explorador de comunidades",
        style = MaterialTheme.typography.titleMedium,
        modifier = Modifier.padding(horizontal = 16.dp, vertical = 12.dp),
    )
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp, vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Text("Aparecer en Explorar", style = MaterialTheme.typography.bodyLarge)
            Text(
                "Permite que otras personas encuentren y se unan a este servidor.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        Switch(
            checked = viewModel.discoverable,
            onCheckedChange = viewModel::updateDiscoverable,
            enabled = !viewModel.saving,
        )
    }

    ExposedDropdownMenuBox(
        expanded = expanded,
        onExpandedChange = { if (!viewModel.saving) expanded = it },
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp, vertical = 6.dp),
    ) {
        TextField(
            value = labels[viewModel.discoveryCategory] ?: "Comunidad",
            onValueChange = {},
            readOnly = true,
            enabled = !viewModel.saving,
            label = { Text("Categoría pública") },
            trailingIcon = { ExposedDropdownMenuDefaults.TrailingIcon(expanded) },
            modifier = Modifier
                .menuAnchor(ExposedDropdownMenuAnchorType.PrimaryNotEditable, !viewModel.saving)
                .fillMaxWidth(),
        )
        ExposedDropdownMenu(
            expanded = expanded,
            onDismissRequest = { expanded = false },
        ) {
            labels.forEach { (id, label) ->
                DropdownMenuItem(
                    text = { Text(label) },
                    onClick = {
                        viewModel.updateDiscoveryCategory(id)
                        expanded = false
                    },
                )
            }
        }
    }

    TextField(
        value = viewModel.discoveryTagsText,
        onValueChange = viewModel::updateDiscoveryTags,
        label = { Text("Etiquetas") },
        placeholder = { Text("minecraft, supervivencia, español") },
        supportingText = { Text("Hasta 5 etiquetas, separadas por comas.") },
        enabled = !viewModel.saving,
        singleLine = true,
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp, vertical = 6.dp),
    )
}
"""
    source = source.replace(anchor, component + "\n" + anchor, 1)
    (ROOT / settings_file).write_text(source, encoding="utf-8")

# Replace the legacy directory label regardless of the previous branding text.
def set_string_resource(relative_path: str, key: str, value: str) -> None:
    path = ROOT / relative_path
    source = path.read_text(encoding="utf-8")
    pattern = rf'(<string\s+name="{re.escape(key)}"[^>]*>).*?(</string>)'
    updated, count = re.subn(pattern, lambda match: match.group(1) + value + match.group(2), source, count=1, flags=re.DOTALL)
    if count == 0:
        return
    if count != 1:
        raise SystemExit(f"Expected exactly one string resource {key!r} in {relative_path}, found {count}.")
    if updated != source:
        path.write_text(updated, encoding="utf-8")

discover_es = "shared/src/commonMain/composeResources/values-es/strings.xml"
set_string_resource(discover_es, "discover", "Explorar comunidades")
set_string_resource(discover_es, "discover_alt", "Explorar comunidades")
discover_es_419 = "shared/src/commonMain/composeResources/values-b+es+419/strings.xml"
set_string_resource(discover_es_419, "discover", "Explorar comunidades")
set_string_resource(discover_es_419, "discover_alt", "Explorar comunidades")
discover_en = "shared/src/commonMain/composeResources/values/strings.xml"
set_string_resource(discover_en, "discover", "Explore communities")

print("Duper Community Discovery Android screens, API client and server publishing settings applied.")
