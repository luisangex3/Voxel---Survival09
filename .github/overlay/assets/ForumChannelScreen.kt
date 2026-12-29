package chat.stoat.screens.services

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.rememberLazyGridState
import androidx.compose.foundation.lazy.grid.items as gridItems
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Slider
import androidx.compose.material3.Surface
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import io.github.vinceglb.filekit.dialogs.FileKitMode
import io.github.vinceglb.filekit.dialogs.FileKitType
import io.github.vinceglb.filekit.PlatformFile
import io.github.vinceglb.filekit.dialogs.compose.rememberFilePickerLauncher
import io.github.vinceglb.filekit.mimeType
import io.github.vinceglb.filekit.name
import io.github.vinceglb.filekit.readBytes
import chat.stoat.api.routes.microservices.autumn.uploadToAutumn
import io.ktor.http.ContentType
import kotlin.time.Clock
import kotlin.time.Instant
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.snapshotFlow
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.TextRange
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import chat.stoat.api.StoatAPI
import chat.stoat.api.internals.PermissionBit
import chat.stoat.api.internals.ULID
import chat.stoat.api.internals.hasPermission
import chat.stoat.api.routes.channel.ForumPost
import chat.stoat.api.routes.channel.createForumPost
import chat.stoat.api.routes.channel.fetchForumPosts
import chat.stoat.api.routes.channel.addForumReplyImageToPost
import chat.stoat.api.routes.channel.patchChannel
import chat.stoat.api.routes.channel.leaveDeleteOrCloseChannel
import chat.stoat.api.routes.channel.react
import chat.stoat.api.routes.channel.unreact
import chat.stoat.api.routes.channel.setForumPostFollowed
import chat.stoat.api.routes.channel.updateForumPost
import chat.stoat.api.realtime.frames.receivable.MessageFrame
import chat.stoat.api.realtime.frames.receivable.ChannelDeleteFrame
import chat.stoat.api.realtime.frames.receivable.MessageAppendFrame
import chat.stoat.api.realtime.frames.receivable.MessageUpdateFrame
import chat.stoat.api.realtime.frames.receivable.MessageDeleteFrame
import chat.stoat.api.realtime.frames.receivable.MessageReactFrame
import chat.stoat.api.realtime.frames.receivable.MessageUnreactFrame
import chat.stoat.api.routes.server.patchServer
import chat.stoat.callbacks.Action
import chat.stoat.callbacks.ActionChannel
import chat.stoat.navigation.Route
import chat.stoat.core.model.data.STOAT_FILES
import chat.stoat.core.model.schemas.Channel
import chat.stoat.core.model.schemas.ForumTag
import chat.stoat.core.model.schemas.User
import chat.stoat.core.designsystem.components.RemoteImage
import chat.stoat.composables.markdown.prose.ChatMarkdown
import androidx.compose.foundation.layout.heightIn
import chat.stoat.core.designsystem.icons.StoatIcons
import chat.stoat.core.designsystem.icons.painter
import chat.stoat.internals.extensions.rememberChannelPermissions
import chat.stoat.internals.extensions.rememberServerPermissions
import chat.stoat.screens.chat.ChatRouterDestination
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.flow.collect
import kotlin.math.roundToInt

@Composable
fun ForumChannelScreen(
    channelId: String,
    onToggleDrawer: () -> Unit,
    useDrawer: Boolean,
    useBackButton: Boolean,
) {
    val channel = StoatAPI.channelCache[channelId]
    val scope = rememberCoroutineScope()
    val channelPermissions = rememberChannelPermissions(channelId)
    val serverPermissions = rememberServerPermissions(channel?.server.orEmpty())
    val canPost = channelPermissions.longValue.hasPermission(PermissionBit.SendMessages)
    val canManage = serverPermissions.value?.hasPermission(PermissionBit.ManageChannel) == true
    val tags = channel?.forumTags.orEmpty()

    var posts by remember(channelId) { mutableStateOf<List<ForumPost>>(emptyList()) }
    var loading by remember(channelId) { mutableStateOf(true) }
    var error by remember(channelId) { mutableStateOf<String?>(null) }
    var query by remember(channelId) { mutableStateOf("") }
    var selectedTags by remember(channelId) { mutableStateOf<Set<String>>(emptySet()) }
    var sort by remember(channelId) { mutableStateOf(channel?.forumSortOrder ?: "activity") }
    var viewMode by remember(channelId) { mutableStateOf(channel?.forumLayout ?: "list") }
    var archived by remember(channelId) { mutableStateOf(false) }
    var showComposer by remember { mutableStateOf(false) }
    var showSettings by remember { mutableStateOf(false) }
    var isCreating by remember { mutableStateOf(false) }
    var isSavingSettings by remember { mutableStateOf(false) }
    var showSortMenu by remember { mutableStateOf(false) }
    var showAllTagsMenu by remember { mutableStateOf(false) }
    var guidelinesExpanded by remember(channelId) { mutableStateOf(false) }
    var nextOffset by remember(channelId) { mutableIntStateOf(0) }
    var hasMore by remember(channelId) { mutableStateOf(true) }
    var loadingMore by remember(channelId) { mutableStateOf(false) }
    val listState = rememberLazyListState()
    val gridState = rememberLazyGridState()

    val selectedTagKey = selectedTags.sorted().joinToString(",")
    val latestPosts by rememberUpdatedState(posts)

    LaunchedEffect(channelId, query, selectedTagKey, sort, archived) {
        if (query.isNotBlank()) delay(300)
        loading = true
        loadingMore = false
        error = null
        nextOffset = 0
        hasMore = true
        try {
            val firstPage = fetchForumPosts(
                channelId = channelId,
                query = query,
                tagIds = selectedTagKey.split(',').filter { it.isNotBlank() },
                sort = sort,
                archived = archived,
                offset = 0,
                limit = 50,
            )
            posts = firstPage
            nextOffset = firstPage.size
            hasMore = firstPage.size == 50
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (e: Exception) {
            posts = emptyList()
            error = e.message ?: "No se pudieron cargar las publicaciones."
        } finally {
            loading = false
        }
    }

    suspend fun loadMore() {
        if (loading || loadingMore || !hasMore) return
        loadingMore = true
        try {
            val nextPage = fetchForumPosts(
                channelId = channelId,
                query = query,
                tagIds = selectedTagKey.split(',').filter { it.isNotBlank() },
                sort = sort,
                archived = archived,
                offset = nextOffset,
                limit = 50,
            )
            if (nextPage.isNotEmpty()) {
                val alreadyLoaded = posts.mapNotNull { it.channel.id }.toSet()
                val uniquePage = nextPage.filter { post ->
                    post.channel.id == null || post.channel.id !in alreadyLoaded
                }
                posts = posts + uniquePage
                nextOffset += nextPage.size
            }
            hasMore = nextPage.size == 50
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (e: Exception) {
            error = e.message ?: "No se pudieron cargar más publicaciones."
        } finally {
            loadingMore = false
        }
    }

    // Keep this observer alive while paging. Keying the effect on loadingMore
    // cancels the collector exactly when loadMore() sets loadingMore=true.
    LaunchedEffect(channelId, viewMode) {
        snapshotFlow {
            val lastVisible = if (viewMode == "gallery") {
                gridState.layoutInfo.visibleItemsInfo.lastOrNull()?.index ?: -1
            } else {
                listState.layoutInfo.visibleItemsInfo.lastOrNull()?.index ?: -1
            }
            Triple(lastVisible, posts.size, loading || loadingMore || !hasMore)
        }.collect { (lastVisible, loadedCount, blocked) ->
            if (!blocked && loadedCount > 0 && lastVisible >= loadedCount - 5) {
                loadMore()
            }
        }
    }

    suspend fun openPost(post: ForumPost) {
        val id = post.channel.id ?: return
        ActionChannel.send(Action.ChatNavigate(ChatRouterDestination.Channel(id)))
    }

    suspend fun refresh() {
        loading = true
        nextOffset = 0
        hasMore = true
        try {
            val firstPage = fetchForumPosts(
                channelId = channelId,
                query = query,
                tagIds = selectedTagKey.split(',').filter { it.isNotBlank() },
                sort = sort,
                archived = archived,
                offset = 0,
                limit = 50,
            )
            posts = firstPage
            nextOffset = firstPage.size
            hasMore = firstPage.size == 50
            error = null
        } finally {
            loading = false
        }
    }

    // Refresh only when a realtime event belongs to one of the currently
    // displayed post conversations. A short debounce groups bursts of replies
    // and reactions into one metadata request instead of polling the server.
    LaunchedEffect(channelId, query, selectedTagKey, sort, archived) {
        var refreshJob: Job? = null

        val removedPostIds = mutableSetOf<String>()

        suspend fun refreshRecentPosts() {
            val firstPage = fetchForumPosts(
                channelId = channelId,
                query = query,
                tagIds = selectedTagKey.split(',').filter { it.isNotBlank() },
                sort = sort,
                archived = archived,
                offset = 0,
                limit = 50,
            )
            val freshIds = firstPage.mapNotNull { it.channel.id }.toSet()
            val olderPosts = latestPosts.filter { post ->
                val postId = post.channel.id
                postId != null && postId !in freshIds && postId !in removedPostIds
            }
            val merged = (firstPage + olderPosts).distinctBy { it.channel.id ?: it.createdAt.orEmpty() }
            posts = merged
            // Offsets describe rows fetched from the API, not the merged in-memory list.
            // Retained older pages must not make the next request skip server rows.
            nextOffset = firstPage.size
            hasMore = firstPage.size == 50
            error = null
        }

        fun scheduleRefresh() {
            refreshJob?.cancel()
            refreshJob = launch {
                delay(350)
                try {
                    refreshRecentPosts()
                } catch (cancelled: CancellationException) {
                    throw cancelled
                } catch (e: Exception) {
                    error = e.message ?: "No se pudo actualizar la actividad del foro."
                }
            }
        }

        // ChannelCreate updates the Compose-observable channel cache; this
        // catches new forum posts. Compare against loaded posts so the initial
        // fetch and normal pagination do not cause redundant network requests.
        launch {
            var observedChildIds = StoatAPI.channelCache.values
                .filter { it.parentId == channelId }
                .mapNotNull { it.id }
                .toSet()
            var pendingAddedChannel = false
            var pendingRemovedChannel = false
            snapshotFlow {
                val childIds = StoatAPI.channelCache.values
                    .filter { it.parentId == channelId }
                    .mapNotNull { it.id }
                    .toSet()
                val loadedIds = latestPosts.mapNotNull { it.channel.id }.toSet()
                Triple(childIds, loadedIds, loading || loadingMore)
            }.collect { (childIds, loadedIds, isLoading) ->
                val addedIds = childIds - observedChildIds
                val removedIds = observedChildIds - childIds
                if (addedIds.isNotEmpty()) pendingAddedChannel = true
                if (removedIds.isNotEmpty()) {
                    removedPostIds.addAll(removedIds)
                    pendingRemovedChannel = true
                    posts = latestPosts.filterNot { post ->
                        post.channel.id?.let { it in removedIds } == true
                    }
                }
                observedChildIds = childIds
                if (!isLoading) {
                    val shouldRefreshForAdded = pendingAddedChannel &&
                        (childIds - loadedIds).isNotEmpty()
                    val shouldRefreshForRemoved = pendingRemovedChannel
                    pendingAddedChannel = false
                    pendingRemovedChannel = false
                    if (shouldRefreshForAdded || shouldRefreshForRemoved) scheduleRefresh()
                }
            }
        }

        StoatAPI.wsFrameChannel.collect { frame ->
            val visiblePostIds = latestPosts.mapNotNull { it.channel.id }.toSet()
            if (visiblePostIds.isEmpty()) return@collect

            val affectedChannelId = when (frame) {
                is MessageFrame -> frame.channel
                is MessageAppendFrame -> frame.channel
                is MessageUpdateFrame -> frame.channel
                is MessageDeleteFrame -> frame.channel
                is MessageReactFrame -> frame.channel_id
                is MessageUnreactFrame -> frame.channel_id
                is ChannelDeleteFrame -> frame.id
                else -> null
            }
            if (affectedChannelId != null && affectedChannelId in visiblePostIds) {
                scheduleRefresh()
            }
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = {
                    Column {
                        Text(channel?.name?.let { "#$it" } ?: "Foro", maxLines = 1, overflow = TextOverflow.Ellipsis)
                        Text(
                            "Publicaciones y conversaciones",
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                },
                navigationIcon = {
                    if (useDrawer) {
                        IconButton(onClick = onToggleDrawer) {
                            Icon(StoatIcons.OpenDrawer.painter(), contentDescription = "Abrir servidores")
                        }
                    } else if (useBackButton) {
                        IconButton(onClick = onToggleDrawer) {
                            Icon(StoatIcons.Back.painter(), contentDescription = "Volver")
                        }
                    }
                },
                actions = {
                    if (canManage) {
                        IconButton(onClick = { showSettings = true }) {
                            Icon(StoatIcons.Settings.painter(), contentDescription = "Configurar foro")
                        }
                    }
                },
            )
        },
    ) { padding ->
        Column(
            Modifier.fillMaxSize().padding(padding),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            channel?.forumGuidelines?.takeIf { it.isNotBlank() }?.let { guidelines ->
                Row(
                    modifier = Modifier.fillMaxWidth().padding(start = 12.dp, end = 12.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    TextButton(
                        onClick = { guidelinesExpanded = !guidelinesExpanded },
                        contentPadding = PaddingValues(horizontal = 4.dp, vertical = 2.dp),
                    ) {
                        Icon(
                            StoatIcons.About.painter(),
                            contentDescription = null,
                            modifier = Modifier.size(16.dp),
                        )
                        Spacer(Modifier.width(5.dp))
                        Text("Directrices de publicación")
                        Spacer(Modifier.width(4.dp))
                        Text(if (guidelinesExpanded) "⌃" else "⌄")
                    }
                }
                if (guidelinesExpanded) {
                    Text(
                        guidelines,
                        modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp),
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        style = MaterialTheme.typography.bodySmall,
                    )
                }
            }

            Row(
                modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                OutlinedTextField(
                    value = query,
                    onValueChange = { query = it.take(100) },
                    modifier = Modifier.weight(1f),
                    singleLine = true,
                    shape = RoundedCornerShape(10.dp),
                    placeholder = { Text("Buscar publicaciones") },
                    leadingIcon = {
                        Icon(StoatIcons.Search.painter(), contentDescription = null)
                    },
                    trailingIcon = {
                        if (query.isNotEmpty()) {
                            IconButton(onClick = { query = "" }) {
                                Icon(StoatIcons.ClearSearch.painter(), contentDescription = "Limpiar búsqueda")
                            }
                        }
                    },
                )
                if (canPost && !archived) {
                    Button(
                        onClick = { showComposer = true },
                        shape = RoundedCornerShape(50),
                        contentPadding = PaddingValues(horizontal = 12.dp, vertical = 12.dp),
                    ) {
                        Icon(StoatIcons.Add.painter(), contentDescription = null, modifier = Modifier.size(18.dp))
                        Spacer(Modifier.width(4.dp))
                        Text("Nuevo post", maxLines = 1)
                    }
                }
            }

            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .horizontalScroll(rememberScrollState())
                    .padding(horizontal = 12.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Box {
                    FilterChip(
                        selected = archived || sort != "activity" || viewMode != "list",
                        onClick = { showSortMenu = true },
                        label = { Text("Ordenar y vista") },
                    )
                    DropdownMenu(
                        expanded = showSortMenu,
                        onDismissRequest = { showSortMenu = false },
                    ) {
                        DropdownMenuItem(
                            text = { Text(if (sort == "activity") "✓ Actividad reciente" else "Actividad reciente") },
                            onClick = { sort = "activity"; archived = false; showSortMenu = false },
                        )
                        DropdownMenuItem(
                            text = { Text(if (sort == "created") "✓ Fecha de creación" else "Fecha de creación") },
                            onClick = { sort = "created"; archived = false; showSortMenu = false },
                        )
                        HorizontalDivider()
                        DropdownMenuItem(
                            text = { Text(if (viewMode == "list") "✓ Vista de lista" else "Vista de lista") },
                            onClick = { viewMode = "list"; showSortMenu = false },
                        )
                        DropdownMenuItem(
                            text = { Text(if (viewMode == "gallery") "✓ Vista de galería" else "Vista de galería") },
                            onClick = { viewMode = "gallery"; showSortMenu = false },
                        )
                        HorizontalDivider()
                        DropdownMenuItem(
                            text = { Text(if (archived) "✓ Publicaciones antiguas" else "Publicaciones antiguas") },
                            onClick = { archived = true; showSortMenu = false },
                        )
                        DropdownMenuItem(
                            text = { Text(if (!archived) "✓ Publicaciones activas" else "Publicaciones activas") },
                            onClick = { archived = false; showSortMenu = false },
                        )
                    }
                }

                tags.take(2).forEach { tag ->
                    FilterChip(
                        selected = tag.id in selectedTags,
                        onClick = {
                            selectedTags = if (tag.id in selectedTags) selectedTags - tag.id
                            else selectedTags + tag.id
                        },
                        label = { ForumTagContent(tag) },
                    )
                }

                if (tags.isNotEmpty()) {
                    Box {
                        FilterChip(
                            selected = selectedTags.isEmpty(),
                            onClick = { showAllTagsMenu = true },
                            label = { Text(if (selectedTags.isEmpty()) "Todas  ⌄" else "Etiquetas  ⌄") },
                        )
                        DropdownMenu(
                            expanded = showAllTagsMenu,
                            onDismissRequest = { showAllTagsMenu = false },
                        ) {
                            DropdownMenuItem(
                                text = { Text("Todas las etiquetas") },
                                onClick = {
                                    selectedTags = emptySet()
                                    showAllTagsMenu = false
                                },
                            )
                            tags.forEach { tag ->
                                DropdownMenuItem(
                                    text = {
                                        Row(
                                            verticalAlignment = Alignment.CenterVertically,
                                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                                        ) {
                                            Text(if (tag.id in selectedTags) "✓" else " ")
                                            ForumTagContent(tag)
                                        }
                                    },
                                    onClick = {
                                        selectedTags = if (tag.id in selectedTags) selectedTags - tag.id
                                        else selectedTags + tag.id
                                    },
                                )
                            }
                        }
                    }
                }
            }

            when {
                loading && posts.isEmpty() -> Box(
                    Modifier.fillMaxSize(),
                    contentAlignment = Alignment.Center,
                ) { CircularProgressIndicator() }

                error != null && posts.isEmpty() -> Column(
                    Modifier.fillMaxWidth().padding(24.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    Text(error.orEmpty(), color = MaterialTheme.colorScheme.error)
                    TextButton(onClick = {
                        scope.launch {
                            loading = true
                            try { refresh() } catch (e: Exception) {
                                error = e.message ?: "No se pudo actualizar."
                            } finally { loading = false }
                        }
                    }) { Text("Reintentar") }
                }

                posts.isEmpty() -> Box(
                    Modifier.fillMaxSize(),
                    contentAlignment = Alignment.Center,
                ) {
                    Column(horizontalAlignment = Alignment.CenterHorizontally) {
                        Text(if (archived) "No hay publicaciones archivadas" else "Todavía no hay publicaciones")
                        if (canPost && !archived) {
                            TextButton(onClick = { showComposer = true }) { Text("Crear la primera publicación") }
                        }
                    }
                }

                viewMode == "gallery" -> LazyVerticalGrid(
                    columns = GridCells.Adaptive(160.dp),
                    state = gridState,
                    modifier = Modifier.fillMaxSize(),
                    contentPadding = PaddingValues(start = 12.dp, end = 12.dp, top = 4.dp, bottom = 92.dp),
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    gridItems(posts, key = { it.channel.id ?: it.createdAt.orEmpty() }) { post ->
                        ForumPostCard(
                            post = post,
                            tags = tags,
                            canManage = canManage,
                            onOpen = { scope.launch { openPost(post) } },
                            onArchive = { next ->
                                scope.launch {
                                    runCatching { updateForumPost(post.channel.id ?: return@launch, archived = next) }
                                        .onSuccess { refresh() }
                                        .onFailure { error = it.message ?: "No se pudo archivar." }
                                }
                            },
                            onLock = { next ->
                                scope.launch {
                                    runCatching { updateForumPost(post.channel.id ?: return@launch, locked = next) }
                                        .onSuccess { refresh() }
                                        .onFailure { error = it.message ?: "No se pudo bloquear." }
                                }
                            },
                            onPin = { next ->
                                scope.launch {
                                    runCatching { updateForumPost(post.channel.id ?: return@launch, pinned = next) }
                                        .onSuccess { refresh() }
                                        .onFailure { error = it.message ?: "No se pudo fijar." }
                                }
                            },
                            isGallery = true,
                            onFollow = { next ->
                                scope.launch {
                                    runCatching { setForumPostFollowed(post.channel.id ?: return@launch, next) }
                                        .onSuccess { posts = posts.map { if (it.channel.id == post.channel.id) it.copy(followed = next) else it } }
                                        .onFailure { error = it.message ?: "No se pudo actualizar el seguimiento." }
                                }
                            },
                            onReact = {
                                scope.launch {
                                    val postId = post.channel.id ?: return@launch
                                    val starter = post.starter ?: return@launch
                                    val messageId = starter.id ?: return@launch
                                    val emoji = post.defaultReactionEmoji?.takeIf { it.isNotBlank() } ?: return@launch
                                    val users = starter.reactions?.get(emoji).orEmpty()
                                    runCatching {
                                        if (StoatAPI.selfId != null && StoatAPI.selfId in users) unreact(postId, messageId, emoji)
                                        else react(postId, messageId, emoji)
                                    }.onSuccess { refresh() }
                                        .onFailure { error = it.message ?: "No se pudo reaccionar." }
                                }
                            },
                            onAddPreviewToPost = {
                                scope.launch {
                                    runCatching { addForumReplyImageToPost(post) }
                                        .onSuccess { refresh() }
                                        .onFailure { error = it.message ?: "No se pudo añadir la imagen al post." }
                                }
                            },
                        )
                    }
                    if (loadingMore) {
                        item {
                            Box(Modifier.fillMaxWidth().padding(16.dp), contentAlignment = Alignment.Center) {
                                CircularProgressIndicator(Modifier.size(22.dp), strokeWidth = 2.dp)
                            }
                        }
                    }
                }

                else -> LazyColumn(
                    state = listState,
                    modifier = Modifier.fillMaxSize(),
                    contentPadding = PaddingValues(start = 12.dp, end = 12.dp, top = 4.dp, bottom = 92.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    items(posts, key = { it.channel.id ?: it.createdAt.orEmpty() }) { post ->
                        ForumPostCard(
                            post = post,
                            tags = tags,
                            canManage = canManage,
                            onOpen = { scope.launch { openPost(post) } },
                            onArchive = { next ->
                                scope.launch {
                                    runCatching { updateForumPost(post.channel.id ?: return@launch, archived = next) }
                                        .onSuccess { refresh() }
                                        .onFailure { error = it.message ?: "No se pudo archivar." }
                                }
                            },
                            onLock = { next ->
                                scope.launch {
                                    runCatching { updateForumPost(post.channel.id ?: return@launch, locked = next) }
                                        .onSuccess { refresh() }
                                        .onFailure { error = it.message ?: "No se pudo bloquear." }
                                }
                            },
                            onPin = { next ->
                                scope.launch {
                                    runCatching { updateForumPost(post.channel.id ?: return@launch, pinned = next) }
                                        .onSuccess { refresh() }
                                        .onFailure { error = it.message ?: "No se pudo fijar." }
                                }
                            },
                            isGallery = false,
                            onFollow = { next ->
                                scope.launch {
                                    runCatching { setForumPostFollowed(post.channel.id ?: return@launch, next) }
                                        .onSuccess { posts = posts.map { if (it.channel.id == post.channel.id) it.copy(followed = next) else it } }
                                        .onFailure { error = it.message ?: "No se pudo actualizar el seguimiento." }
                                }
                            },
                            onReact = {
                                scope.launch {
                                    val postId = post.channel.id ?: return@launch
                                    val starter = post.starter ?: return@launch
                                    val messageId = starter.id ?: return@launch
                                    val emoji = post.defaultReactionEmoji?.takeIf { it.isNotBlank() } ?: return@launch
                                    val users = starter.reactions?.get(emoji).orEmpty()
                                    runCatching {
                                        if (StoatAPI.selfId != null && StoatAPI.selfId in users) unreact(postId, messageId, emoji)
                                        else react(postId, messageId, emoji)
                                    }.onSuccess { refresh() }
                                        .onFailure { error = it.message ?: "No se pudo reaccionar." }
                                }
                            },
                            onAddPreviewToPost = {
                                scope.launch {
                                    runCatching { addForumReplyImageToPost(post) }
                                        .onSuccess { refresh() }
                                        .onFailure { error = it.message ?: "No se pudo añadir la imagen al post." }
                                }
                            },
                        )
                    }
                    if (loadingMore) {
                        item(key = "forum-loading-more") {
                            Box(Modifier.fillMaxWidth().padding(16.dp), contentAlignment = Alignment.Center) {
                                CircularProgressIndicator(Modifier.size(22.dp), strokeWidth = 2.dp)
                            }
                        }
                    } else if (hasMore && posts.isNotEmpty()) {
                        item(key = "forum-load-more") {
                            TextButton(
                                onClick = { scope.launch { loadMore() } },
                                modifier = Modifier.fillMaxWidth(),
                            ) { Text("Cargar más publicaciones") }
                        }
                    }
                }
            }
        }
    }

    if (showComposer) {
        ForumCreatePostDialog(
            tags = tags,
            requireTag = channel?.forumRequireTag == true,
            canManage = canManage,
            busy = isCreating,
            onDismiss = { if (!isCreating) showComposer = false },
            onCreate = { title, content, selected, files ->
                scope.launch {
                    isCreating = true
                    try {
                        val uploadedIds = mutableListOf<String>()
                        files.take(10).forEachIndexed { index, file ->
                            val mime = file.mimeType()?.toString() ?: "application/octet-stream"
                            val fallbackName = "forum-attachment-${index + 1}"
                            uploadedIds += uploadToAutumn(
                                file.readBytes(),
                                file.name.ifBlank { fallbackName },
                                "attachments",
                                ContentType.parse(mime),
                            )
                        }
                        val created = createForumPost(
                            channelId = channelId,
                            title = title,
                            content = content,
                            tagIds = selected,
                            attachments = uploadedIds,
                        )
                        showComposer = false
                        created.channel.id?.let { id ->
                            ActionChannel.send(Action.ChatNavigate(ChatRouterDestination.Channel(id)))
                        }
                    } catch (cancelled: CancellationException) {
                        throw cancelled
                    } catch (e: Exception) {
                        error = e.message ?: "No se pudo crear la publicación."
                    } finally {
                        isCreating = false
                    }
                }
            },
        )
    }

    if (showSettings && channel != null) {
        ForumSettingsDialog(
            channel = channel,
            busy = isSavingSettings,
            canManagePermissions = serverPermissions.value?.hasPermission(PermissionBit.ManageRole) == true,
            canDeleteChannel = canManage,
            onDismiss = { if (!isSavingSettings) showSettings = false },
            onDeleteChannel = {
                scope.launch {
                    runCatching { leaveDeleteOrCloseChannel(channelId) }
                        .onSuccess {
                            showSettings = false
                            ActionChannel.send(Action.TopNavigate(Route.Chat))
                        }
                        .onFailure { error = it.message ?: "No se pudo eliminar el canal." }
                }
            },
            onSave = { settings ->
                scope.launch {
                    isSavingSettings = true
                    try {
                        patchChannel(
                            channelId = channelId,
                            name = settings.channelName.trim().take(64),
                            forumTags = settings.tags,
                            forumGuidelines = settings.guidelines,
                            forumRequireTag = settings.requireTag,
                            forumLayout = settings.layout,
                            forumSortOrder = settings.sortOrder,
                            forumAutoArchiveMinutes = settings.archiveMinutes,
                            defaultReactionEmoji = settings.defaultEmoji,
                            nsfw = settings.ageRestricted,
                            slowmode = settings.slowmodeSeconds,
                        )
                        val serverId = channel.server
                        val server = serverId?.let { StoatAPI.serverCache[it] }
                        if (serverId != null && server != null) {
                            val updatedCategories = server.categories.orEmpty().map { category ->
                                val channelIds = category.channels.orEmpty().filterNot { it == channelId }
                                if (category.id == settings.categoryId) {
                                    category.copy(channels = channelIds + channelId)
                                } else {
                                    category.copy(channels = channelIds)
                                }
                            }
                            if (updatedCategories != server.categories.orEmpty()) {
                                patchServer(serverId = serverId, categories = updatedCategories)
                            }
                        }
                        showSettings = false
                    } catch (e: Exception) {
                        error = e.message ?: "No se pudo guardar la configuración."
                    } finally {
                        isSavingSettings = false
                    }
                }
            },
        )
    }
}

@Composable
private fun ForumTagContent(tag: ForumTag) {
    Row(
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        val customEmojiId = tag.emojiId
        val unicodeEmoji = tag.emojiName
        if (!customEmojiId.isNullOrBlank()) {
            RemoteImage(
                url = "$STOAT_FILES/emojis/$customEmojiId",
                description = tag.name,
                contentScale = ContentScale.Fit,
                modifier = Modifier.size(16.dp),
            )
        } else if (!unicodeEmoji.isNullOrBlank()) {
            Text(unicodeEmoji, style = MaterialTheme.typography.labelSmall, maxLines = 1)
        }
        Text(
            tag.name,
            style = MaterialTheme.typography.labelSmall,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
    }
}

private fun relativeForumAge(timestamp: String?): String {
    val instant = timestamp?.let { runCatching { Instant.parse(it) }.getOrNull() } ?: return ""
    val seconds = (Clock.System.now() - instant).inWholeSeconds.coerceAtLeast(0)
    return when {
        seconds < 60 -> "ahora"
        seconds < 3600 -> "hace ${seconds / 60} min"
        seconds < 86400 -> "hace ${seconds / 3600} h"
        seconds < 2592000 -> "hace ${seconds / 86400} d"
        else -> "hace ${seconds / 2592000} mes."
    }
}

@Composable
private fun ForumPostCard(
    post: ForumPost,
    tags: List<ForumTag>,
    canManage: Boolean,
    onOpen: () -> Unit,
    onArchive: (Boolean) -> Unit,
    onLock: (Boolean) -> Unit,
    onPin: (Boolean) -> Unit,
    isGallery: Boolean,
    onFollow: (Boolean) -> Unit,
    onReact: () -> Unit,
    onAddPreviewToPost: () -> Unit,
) {
    var menuExpanded by remember(post.channel.id) { mutableStateOf(false) }
    var useOriginalImage by remember(post.channel.id) { mutableStateOf(false) }
    val selectedTags = tags.filter { it.id in post.tagIds }
    // A forum card can preview an image from either the starter post or a reply.
    // The API hydrates the newest image-bearing reply into post.preview.
    val image = (
        post.starter?.attachments.orEmpty() + post.preview?.attachments.orEmpty()
    ).firstOrNull { item ->
        item.id != null && (
            item.contentType?.startsWith("image/", true) == true ||
            item.filename?.substringAfterLast('.', "")?.lowercase() in
                setOf("png", "jpg", "jpeg", "gif", "webp", "avif", "bmp")
        )
    }
    val age = relativeForumAge(post.lastActivityAt ?: post.createdAt)
    val authorName = post.author?.displayName?.takeIf { it.isNotBlank() }
        ?: post.author?.username ?: "Usuario"
    val lastReplyName = post.lastReplyAuthor?.displayName?.takeIf { it.isNotBlank() }
        ?: post.lastReplyAuthor?.username ?: "Alguien"
    val imageId = image?.id
    // Prefer the canonical attachment URL. The short /attachments/{id} URL
    // remains as a fallback for CDN nodes that expose generated previews.
    val previewUrl = imageId?.let { "$STOAT_FILES/attachments/$it/" + image?.filename.orEmpty() }
    val originalUrl = imageId?.let { "$STOAT_FILES/attachments/$it" }
    val defaultEmoji = post.defaultReactionEmoji?.takeIf { it.isNotBlank() }
    val customDefaultEmoji = defaultEmoji?.let { value ->
        StoatAPI.emojiCache.values.firstOrNull { it.id == value && it.parent?.id == post.channel.server }
    }
    val reactionUsers = defaultEmoji?.let { post.starter?.reactions?.get(it) }.orEmpty()
    val currentUserId = StoatAPI.selfId
    val hasReacted = currentUserId != null && currentUserId in reactionUsers
    val starterAttachmentIds = post.starter?.attachments.orEmpty().mapNotNull { it.id }.toSet()
    val replyImageIds = post.preview?.attachments.orEmpty()
        .filter { attachment ->
            attachment.contentType?.startsWith("image/", ignoreCase = true) == true ||
                attachment.metadata?.type == "Image" ||
                attachment.filename?.substringAfterLast('.', "")?.lowercase() in
                    setOf("png", "jpg", "jpeg", "gif", "webp", "avif", "bmp", "heic")
        }
        .mapNotNull { it.id }
        .distinct()
        .filterNot { it in starterAttachmentIds }
    val canAddPreviewToPost = currentUserId != null &&
        post.starter?.author == currentUserId &&
        post.preview?.author == currentUserId &&
        !post.locked &&
        replyImageIds.isNotEmpty() &&
        starterAttachmentIds.size + replyImageIds.size <= 10
    val galleryImages = (post.starter?.attachments.orEmpty() + post.preview?.attachments.orEmpty())
        .filter { attachment ->
            attachment.id != null && (
                attachment.contentType?.startsWith("image/", true) == true ||
                    attachment.metadata?.type == "Image" ||
                    attachment.filename?.substringAfterLast('.', "")?.lowercase() in
                        setOf("png", "jpg", "jpeg", "gif", "webp", "avif", "bmp", "heic")
                )
        }
        .distinctBy { it.id }
        .take(3)

    Card(
        modifier = Modifier.fillMaxWidth().clickable(onClick = onOpen),
        shape = RoundedCornerShape(9.dp),
        colors = CardDefaults.cardColors(
            containerColor = MaterialTheme.colorScheme.surfaceContainerHigh,
        ),
    ) {
        Column(
            modifier = Modifier.fillMaxWidth().padding(12.dp),
            verticalArrangement = Arrangement.spacedBy(7.dp),
        ) {
            // The tag row is the first visual element in Discord forum cards.
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                selectedTags.take(2).forEach { tag ->
                    Surface(
                        color = MaterialTheme.colorScheme.surfaceContainerHighest,
                        shape = RoundedCornerShape(50),
                    ) {
                        Box(Modifier.padding(horizontal = 8.dp, vertical = 4.dp)) {
                            ForumTagContent(tag)
                        }
                    }
                }
                if (selectedTags.size > 2) {
                    Text(
                        "+" + (selectedTags.size - 2).toString(),
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                Spacer(Modifier.weight(1f))
                if (post.pinned) {
                    Icon(
                        StoatIcons.Pinned.painter(),
                        contentDescription = "Fijada",
                        modifier = Modifier.size(16.dp),
                        tint = MaterialTheme.colorScheme.primary,
                    )
                }
                if (post.locked) {
                    Icon(
                        StoatIcons.Locked.painter(),
                        contentDescription = "Bloqueada",
                        modifier = Modifier.size(16.dp),
                        tint = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                Box {
                    IconButton(
                        onClick = { menuExpanded = true },
                        modifier = Modifier.size(28.dp),
                    ) {
                        Icon(
                            StoatIcons.MoreOptions.painter(),
                            contentDescription = "Opciones de publicación",
                            modifier = Modifier.size(18.dp),
                        )
                    }
                    DropdownMenu(
                        expanded = menuExpanded,
                        onDismissRequest = { menuExpanded = false },
                    ) {
                        DropdownMenuItem(
                            text = { Text(if (post.archived) "Reabrir" else "Archivar") },
                            onClick = { menuExpanded = false; onArchive(!post.archived) },
                        )
                        if (canManage) {
                            DropdownMenuItem(
                                text = { Text(if (post.pinned) "Quitar fijado" else "Fijar publicación") },
                                onClick = { menuExpanded = false; onPin(!post.pinned) },
                            )
                            DropdownMenuItem(
                                text = { Text(if (post.locked) "Desbloquear" else "Bloquear") },
                                onClick = { menuExpanded = false; onLock(!post.locked) },
                            )
                        }
                        DropdownMenuItem(
                            text = { Text(if (post.followed) "Dejar de seguir" else "Seguir publicación") },
                            onClick = { menuExpanded = false; onFollow(!post.followed) },
                        )
                    }
                }
            }

            Text(
                post.channel.name.orEmpty(),
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.SemiBold,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )

            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.Top,
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Column(
                    modifier = Modifier.weight(1f),
                    verticalArrangement = Arrangement.spacedBy(5.dp),
                ) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        ForumUserAvatar(post.author, 18.dp)
                        Text(
                            authorName + " · " + age.ifBlank { "ahora" },
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                    }
                    post.starter?.content?.trim()?.takeIf { it.isNotBlank() }?.let { content ->
                        Text(
                            content.replace('\n', ' '),
                            style = MaterialTheme.typography.bodyMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            maxLines = if (isGallery) 2 else 3,
                            overflow = TextOverflow.Ellipsis,
                        )
                    }
                }

                // Discord list posts keep the cover compact and beside the text.
                if (!isGallery && previewUrl != null) {
                    RemoteImage(
                        url = if (useOriginalImage) originalUrl ?: previewUrl else previewUrl,
                        description = image?.filename ?: "Imagen de publicación",
                        contentScale = ContentScale.Crop,
                        modifier = Modifier
                            .size(84.dp)
                            .clip(MaterialTheme.shapes.medium),
                        onError = { if (!useOriginalImage) useOriginalImage = true },
                    )
                }
            }

            // Discord gallery tiles use a larger image area below the title/excerpt.
            if (isGallery && galleryImages.isNotEmpty()) {
                if (galleryImages.size == 1) {
                    val attachment = galleryImages.first()
                    val url = "$STOAT_FILES/attachments/" + attachment.id + "/" + attachment.filename.orEmpty()
                    RemoteImage(
                        url = url,
                        description = attachment.filename ?: "Imagen de publicación",
                        contentScale = ContentScale.Crop,
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(116.dp)
                            .clip(MaterialTheme.shapes.medium),
                    )
                } else {
                    Row(
                        modifier = Modifier.fillMaxWidth().height(124.dp),
                        horizontalArrangement = Arrangement.spacedBy(4.dp),
                    ) {
                        val first = galleryImages[0]
                        RemoteImage(
                            url = "$STOAT_FILES/attachments/" + first.id + "/" + first.filename.orEmpty(),
                            description = first.filename ?: "Imagen de publicación",
                            contentScale = ContentScale.Crop,
                            modifier = Modifier
                                .weight(1f)
                                .fillMaxHeight()
                                .clip(MaterialTheme.shapes.medium),
                        )
                        Column(
                            modifier = Modifier.weight(1f).fillMaxHeight(),
                            verticalArrangement = Arrangement.spacedBy(4.dp),
                        ) {
                            galleryImages.drop(1).forEach { attachment ->
                                RemoteImage(
                                    url = "$STOAT_FILES/attachments/" + attachment.id + "/" + attachment.filename.orEmpty(),
                                    description = attachment.filename ?: "Imagen de publicación",
                                    contentScale = ContentScale.Crop,
                                    modifier = Modifier
                                        .weight(1f)
                                        .fillMaxWidth()
                                        .clip(MaterialTheme.shapes.medium),
                                )
                            }
                        }
                    }
                }
            }

            if (canAddPreviewToPost) {
                TextButton(
                    onClick = onAddPreviewToPost,
                    modifier = Modifier.align(Alignment.End),
                    contentPadding = PaddingValues(horizontal = 4.dp, vertical = 0.dp),
                ) {
                    Text("Añadir al post")
                }
            }

            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(7.dp),
            ) {
                Icon(
                    StoatIcons.EmbedReplies.painter(),
                    contentDescription = "Respuestas",
                    modifier = Modifier.size(15.dp),
                    tint = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Text(
                    post.replyCount.toString(),
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                if (defaultEmoji != null) {
                    TextButton(
                        onClick = onReact,
                        contentPadding = PaddingValues(horizontal = 4.dp, vertical = 0.dp),
                    ) {
                        if (customDefaultEmoji != null) {
                            RemoteImage(
                                url = "$STOAT_FILES/emojis/${customDefaultEmoji.id}",
                                description = customDefaultEmoji.name ?: "Emoji",
                                contentScale = ContentScale.Fit,
                                modifier = Modifier.size(18.dp),
                            )
                        } else {
                            Text(
                                defaultEmoji + " " + reactionUsers.size.toString(),
                                style = MaterialTheme.typography.labelSmall,
                            )
                        }
                        if (customDefaultEmoji != null) {
                            Text(reactionUsers.size.toString(), style = MaterialTheme.typography.labelSmall)
                        }
                    }
                }
                Spacer(Modifier.weight(1f))
                Text(
                    age.ifBlank { "ahora" },
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 1,
                )
            }
        }
    }
}

@Composable
private fun ForumUserAvatar(user: User?, size: Dp) {
    val avatarId = user?.avatar?.id
    if (!avatarId.isNullOrBlank()) {
        RemoteImage(
            url = "$STOAT_FILES/avatars/$avatarId",
            description = user.displayName ?: user.username ?: "Avatar",
            contentScale = ContentScale.Crop,
            modifier = Modifier.size(size).clip(CircleShape),
        )
    } else {
        val label = user?.displayName?.takeIf { it.isNotBlank() } ?: user?.username.orEmpty()
        val initials = label.split(" ").filter { it.isNotBlank() }.take(2)
            .joinToString("") { it.take(1).uppercase() }.ifBlank { "?" }
        Box(
            modifier = Modifier.size(size).clip(CircleShape).background(MaterialTheme.colorScheme.surfaceVariant),
            contentAlignment = Alignment.Center,
        ) {
            Text(initials, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@Composable
private fun ForumCreatePostDialog(
    tags: List<ForumTag>,
    requireTag: Boolean,
    canManage: Boolean,
    busy: Boolean,
    onDismiss: () -> Unit,
    onCreate: (String, String, List<String>, List<PlatformFile>) -> Unit,
) {
    var title by remember { mutableStateOf("") }
    var content by remember { mutableStateOf("") }
    var selected by remember { mutableStateOf<Set<String>>(emptySet()) }
    var selectedFiles by remember { mutableStateOf<List<PlatformFile>>(emptyList()) }
    val filePicker = rememberFilePickerLauncher(
        type = FileKitType.File(),
        mode = FileKitMode.Multiple(maxItems = 10),
    ) { files ->
        selectedFiles = (selectedFiles + files.orEmpty()).take(10)
    }

    Dialog(
        onDismissRequest = onDismiss,
        properties = DialogProperties(usePlatformDefaultWidth = false),
    ) {
        Surface(
            modifier = Modifier.fillMaxSize(),
            color = MaterialTheme.colorScheme.background,
        ) {
            Column(
                modifier = Modifier.fillMaxSize().padding(horizontal = 18.dp, vertical = 12.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    IconButton(onClick = onDismiss, enabled = !busy) {
                        Icon(StoatIcons.Back.painter(), contentDescription = "Cerrar")
                    }
                    Column(Modifier.weight(1f)) {
                        Text("Nueva publicación", style = MaterialTheme.typography.titleLarge)
                        Text(
                            "Comparte algo con la comunidad",
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
                OutlinedTextField(
                    value = title,
                    onValueChange = { title = it.take(100) },
                    modifier = Modifier.fillMaxWidth(),
                    placeholder = { Text("Título de la publicación") },
                    supportingText = { Text("${title.length}/100") },
                    singleLine = true,
                    enabled = !busy,
                )
                OutlinedTextField(
                    value = content,
                    onValueChange = { content = it.take(2000) },
                    modifier = Modifier.fillMaxWidth().weight(1f),
                    placeholder = { Text("Escribe el contenido de tu publicación...") },
                    minLines = 5,
                    maxLines = 12,
                    enabled = !busy,
                )
                if (tags.isNotEmpty()) {
                    Text("Etiquetas", style = MaterialTheme.typography.titleSmall)
                    Row(
                        modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        tags.forEach { tag ->
                            FilterChip(
                                selected = tag.id in selected,
                                onClick = {
                                    selected = if (tag.id in selected) selected - tag.id else selected + tag.id
                                },
                                enabled = !busy && (!tag.moderated || canManage) &&
                                    (tag.id in selected || selected.size < 5),
                                label = { ForumTagContent(tag) },
                            )
                        }
                    }
                    Text(
                        "${selected.size}/5 etiquetas seleccionadas",
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                if (selectedFiles.isNotEmpty()) {
                    Text(
                        "Archivos adjuntos (${selectedFiles.size}/10)",
                        style = MaterialTheme.typography.titleSmall,
                    )
                    Column(
                        modifier = Modifier.fillMaxWidth().heightIn(max = 120.dp).verticalScroll(rememberScrollState()),
                        verticalArrangement = Arrangement.spacedBy(4.dp),
                    ) {
                        selectedFiles.forEachIndexed { index, file ->
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Icon(
                                    StoatIcons.AttachFile.painter(),
                                    contentDescription = null,
                                    modifier = Modifier.size(18.dp),
                                    tint = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                                Text(
                                    file.name,
                                    modifier = Modifier.weight(1f).padding(start = 8.dp),
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                    style = MaterialTheme.typography.bodySmall,
                                )
                                TextButton(
                                    onClick = { selectedFiles = selectedFiles.filterIndexed { i, _ -> i != index } },
                                    enabled = !busy,
                                ) { Text("Quitar") }
                            }
                        }
                    }
                }
                if (requireTag && selected.isEmpty()) {
                    Text("Debes seleccionar al menos una etiqueta.", color = MaterialTheme.colorScheme.error)
                }
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    TextButton(
                        onClick = { filePicker.launch() },
                        enabled = !busy && selectedFiles.size < 10,
                    ) {
                        Icon(StoatIcons.AttachFile.painter(), contentDescription = null, modifier = Modifier.size(18.dp))
                        Spacer(Modifier.width(5.dp))
                        Text("Adjuntar archivos")
                    }
                    Spacer(Modifier.weight(1f))
                    Button(
                        enabled = !busy && title.isNotBlank() && (!requireTag || selected.isNotEmpty()),
                        onClick = { onCreate(title.trim(), content.trim(), selected.toList(), selectedFiles) },
                    ) {
                        if (busy) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                        else Text("Publicar")
                    }
                }
            }
        }
    }
}


private data class ForumSettingsDraft(
    val channelName: String,
    val tags: List<ForumTag>,
    val guidelines: String,
    val requireTag: Boolean,
    val layout: String,
    val sortOrder: String,
    val archiveMinutes: Int,
    val defaultEmoji: String,
    val categoryId: String?,
    val ageRestricted: Boolean,
    val slowmodeSeconds: Long,
)

@Composable
private fun ForumSettingsDialog(
    channel: Channel,
    busy: Boolean,
    canManagePermissions: Boolean,
    canDeleteChannel: Boolean,
    onDismiss: () -> Unit,
    onDeleteChannel: () -> Unit,
    onSave: (ForumSettingsDraft) -> Unit,
) {
    val scope = rememberCoroutineScope()
    val server = channel.server?.let { StoatAPI.serverCache[it] }
    val availableCategories = server?.categories.orEmpty()
    val existingCategory = channel.id?.let { currentChannelId ->
        availableCategories.firstOrNull { currentChannelId in it.channels.orEmpty() }?.id
    }

    var channelName by remember(channel.id) { mutableStateOf(channel.name.orEmpty()) }
    var tags by remember(channel.id) { mutableStateOf(channel.forumTags.orEmpty()) }
    var guidelinesField by remember(channel.id) {
        mutableStateOf(TextFieldValue(channel.forumGuidelines.orEmpty()))
    }
    var requireTag by remember(channel.id) { mutableStateOf(channel.forumRequireTag == true) }
    var layout by remember(channel.id) { mutableStateOf(channel.forumLayout ?: "list") }
    var sortOrder by remember(channel.id) { mutableStateOf(channel.forumSortOrder ?: "activity") }
    var archiveMinutes by remember(channel.id) { mutableIntStateOf(channel.forumAutoArchiveMinutes ?: 4320) }
    var defaultEmoji by remember(channel.id) { mutableStateOf(channel.defaultReactionEmoji.orEmpty()) }
    var categoryId by remember(channel.id) { mutableStateOf(existingCategory) }
    var ageRestricted by remember(channel.id) { mutableStateOf(channel.nsfw == true) }
    var slowmodeSeconds by remember(channel.id) { mutableStateOf(channel.slowmode ?: 0L) }

    var categoryExpanded by remember { mutableStateOf(false) }
    var slowmodeExpanded by remember { mutableStateOf(false) }
    var reactionExpanded by remember { mutableStateOf(false) }

    var showTagEditor by remember { mutableStateOf(false) }
    var editingTagId by remember { mutableStateOf<String?>(null) }
    var tagEditorName by remember { mutableStateOf("") }
    var tagEditorEmoji by remember { mutableStateOf("") }
    var tagEditorEmojiId by remember { mutableStateOf<String?>(null) }
    var tagEmojiExpanded by remember { mutableStateOf(false) }
    var tagEditorModerated by remember { mutableStateOf(false) }
    var showDeleteConfirmation by remember { mutableStateOf(false) }

    val slowmodeOptions = listOf(
        0L to "Desactivado",
        5L to "5 segundos",
        10L to "10 segundos",
        15L to "15 segundos",
        30L to "30 segundos",
        60L to "1 minuto",
        120L to "2 minutos",
        300L to "5 minutos",
        600L to "10 minutos",
        900L to "15 minutos",
        1800L to "30 minutos",
        3600L to "1 hora",
        7200L to "2 horas",
        21600L to "6 horas",
    )
    val slowmodeLabel = slowmodeOptions.firstOrNull { it.first == slowmodeSeconds }?.second
        ?: "${slowmodeSeconds}s"
    val selectedDefaultServerEmoji = StoatAPI.emojiCache.values
        .firstOrNull { it.id == defaultEmoji && it.parent?.id == channel.server }


    val applyGuidelineFormat: (String, String) -> Unit = { prefix, suffix ->
        val current = guidelinesField
        val start = minOf(current.selection.start, current.selection.end)
            .coerceIn(0, current.text.length)
        val end = maxOf(current.selection.start, current.selection.end)
            .coerceIn(start, current.text.length)
        val selected = current.text.substring(start, end).ifBlank { "texto" }
        val updated = current.text.substring(0, start) +
            prefix + selected + suffix + current.text.substring(end)
        val nextText = updated.take(4096)
        val caret = (start + prefix.length + selected.length + suffix.length)
            .coerceAtMost(nextText.length)
        guidelinesField = TextFieldValue(nextText, TextRange(caret))
    }
    val guidelines = guidelinesField.text
    val codeMarker = 96.toChar().toString()

    val openTagEditor: (ForumTag?) -> Unit = { tag ->
        editingTagId = tag?.id
        tagEditorName = tag?.name.orEmpty()
        tagEditorEmoji = tag?.emojiName.orEmpty()
        tagEditorEmojiId = tag?.emojiId
        tagEmojiExpanded = false
        tagEditorModerated = tag?.moderated ?: false
        showTagEditor = true
    }

    Dialog(
        onDismissRequest = { if (!busy) onDismiss() },
        properties = DialogProperties(usePlatformDefaultWidth = false),
    ) {
        Surface(
            modifier = Modifier.fillMaxSize(),
            color = MaterialTheme.colorScheme.background,
        ) {
            Column(Modifier.fillMaxSize()) {
                Row(
                    modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    IconButton(onClick = onDismiss, enabled = !busy) {
                        Icon(StoatIcons.Back.painter(), contentDescription = "Volver")
                    }
                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(1.dp)) {
                        Text("Ajustes del canal", style = MaterialTheme.typography.titleLarge)
                        Text(
                            "#${channel.name.orEmpty()}",
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                    }
                    TextButton(
                        enabled = !busy && channelName.isNotBlank() && tags.all { it.name.isNotBlank() },
                        onClick = {
                            onSave(
                                ForumSettingsDraft(
                                    channelName = channelName,
                                    tags = tags,
                                    guidelines = guidelines,
                                    requireTag = requireTag,
                                    layout = layout,
                                    sortOrder = sortOrder,
                                    archiveMinutes = archiveMinutes,
                                    defaultEmoji = defaultEmoji.trim(),
                                    categoryId = categoryId,
                                    ageRestricted = ageRestricted,
                                    slowmodeSeconds = slowmodeSeconds,
                                )
                            )
                        },
                    ) {
                        if (busy) CircularProgressIndicator(Modifier.size(16.dp), strokeWidth = 2.dp)
                        else Text("Guardar")
                    }
                }
                HorizontalDivider()
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .weight(1f)
                        .verticalScroll(rememberScrollState())
                        .padding(horizontal = 18.dp, vertical = 16.dp),
                    verticalArrangement = Arrangement.spacedBy(18.dp),
                ) {
                    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text(
                            "NOMBRE DEL CANAL",
                            style = MaterialTheme.typography.labelMedium,
                            fontWeight = FontWeight.Bold,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        OutlinedTextField(
                            value = channelName,
                            onValueChange = { channelName = it.replace(" ", "-").take(64) },
                            modifier = Modifier.fillMaxWidth(),
                            singleLine = true,
                            label = { Text("Nombre") },
                            leadingIcon = { Text("#", style = MaterialTheme.typography.titleMedium) },
                            supportingText = { Text("${channelName.length}/64") },
                            enabled = !busy,
                        )
                    }

                    HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)

                    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text(
                            "CATEGORÍA DEL CANAL",
                            style = MaterialTheme.typography.labelMedium,
                            fontWeight = FontWeight.Bold,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        Box {
                            OutlinedTextField(
                                value = availableCategories.firstOrNull { it.id == categoryId }?.title ?: "Sin categoría",
                                onValueChange = {},
                                readOnly = true,
                                modifier = Modifier.fillMaxWidth().clickable { categoryExpanded = true },
                                label = { Text("Categoría") },
                                trailingIcon = { TextButton(onClick = { categoryExpanded = true }) { Text("Cambiar") } },
                                enabled = !busy,
                            )
                            DropdownMenu(
                                expanded = categoryExpanded,
                                onDismissRequest = { categoryExpanded = false },
                            ) {
                                DropdownMenuItem(
                                    text = { Text("Sin categoría") },
                                    onClick = { categoryId = null; categoryExpanded = false },
                                )
                                availableCategories.forEach { category ->
                                    DropdownMenuItem(
                                        text = { Text(category.title ?: "Categoría") },
                                        onClick = { categoryId = category.id; categoryExpanded = false },
                                    )
                                }
                            }
                        }
                    }
                    if (canManagePermissions) {
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable {
                                    val id = channel.id ?: return@clickable
                                    scope.launch {
                                        ActionChannel.send(Action.TopNavigate(Route.ChannelSettings.Permissions(id)))
                                    }
                                }
                                .padding(vertical = 8.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(12.dp),
                        ) {
                            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                                Text("Permisos del canal", style = MaterialTheme.typography.titleMedium)
                                Text(
                                    "Controla qué roles pueden ver, publicar y moderar este foro.",
                                    style = MaterialTheme.typography.bodySmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                            Icon(StoatIcons.Permissions.painter(), contentDescription = null)
                        }
                    }

                    HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)

                    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text(
                            "DIRECTRICES DE PUBLICACIÓN",
                            style = MaterialTheme.typography.labelMedium,
                            fontWeight = FontWeight.Bold,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        Text(
                            "Indica a los miembros qué deben incluir al crear una publicación.",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        Row(
                            modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                            horizontalArrangement = Arrangement.spacedBy(4.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            TextButton(onClick = { applyGuidelineFormat("**", "**") }, enabled = !busy) { Text("B", fontWeight = FontWeight.Bold) }
                            TextButton(onClick = { applyGuidelineFormat("*", "*") }, enabled = !busy) { Text("I", fontStyle = androidx.compose.ui.text.font.FontStyle.Italic) }
                            TextButton(onClick = { applyGuidelineFormat("__", "__") }, enabled = !busy) { Text("U", textDecoration = androidx.compose.ui.text.style.TextDecoration.Underline) }
                            TextButton(onClick = { applyGuidelineFormat("~~", "~~") }, enabled = !busy) { Text("S", textDecoration = androidx.compose.ui.text.style.TextDecoration.LineThrough) }
                            TextButton(onClick = { applyGuidelineFormat("> ", "") }, enabled = !busy) { Text("❝") }
                            TextButton(onClick = { applyGuidelineFormat(codeMarker, codeMarker) }, enabled = !busy) { Text("</>") }
                            TextButton(onClick = { applyGuidelineFormat("||", "||") }, enabled = !busy) { Text("Spoiler") }
                        }
                        OutlinedTextField(
                            value = guidelinesField,
                            onValueChange = { value ->
                                val text = value.text.take(4096)
                                val start = value.selection.start.coerceAtMost(text.length)
                                val end = value.selection.end.coerceAtMost(text.length)
                                guidelinesField = value.copy(text = text, selection = TextRange(start, end))
                            },
                            modifier = Modifier.fillMaxWidth(),
                            placeholder = { Text("Deja claro cómo deben participar los miembros...") },
                            minLines = 4,
                            maxLines = 8,
                            enabled = !busy,
                            supportingText = { Text("${guidelines.length}/4096") },
                        )
                        if (guidelines.isNotBlank()) {
                            Text("VISTA PREVIA", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            Surface(
                                modifier = Modifier.fillMaxWidth(),
                                color = MaterialTheme.colorScheme.surfaceContainerLow,
                                shape = RoundedCornerShape(10.dp),
                            ) {
                                ChatMarkdown(
                                    content = guidelines,
                                    serverId = channel.server,
                                    modifier = Modifier.padding(12.dp).fillMaxWidth(),
                                )
                            }
                        }
                    }

                    HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)

                    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        Text(
                            "ETIQUETAS",
                            style = MaterialTheme.typography.labelMedium,
                            fontWeight = FontWeight.Bold,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        Text(
                            "Ayuda a organizar las publicaciones en subcategorías para que los miembros puedan encontrarlas fácilmente.",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        if (tags.isNotEmpty()) {
                            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                                tags.forEach { tag ->
                                    Row(
                                        modifier = Modifier.fillMaxWidth(),
                                        verticalAlignment = Alignment.CenterVertically,
                                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                                    ) {
                                        FilterChip(
                                            selected = false,
                                            onClick = { openTagEditor(tag) },
                                            enabled = !busy,
                                            label = { ForumTagContent(tag) },
                                            modifier = Modifier.weight(1f),
                                        )
                                        TextButton(
                                            onClick = { openTagEditor(tag) },
                                            enabled = !busy,
                                            contentPadding = PaddingValues(horizontal = 8.dp),
                                        ) { Text("Editar") }
                                        TextButton(
                                            onClick = { tags = tags.filterNot { it.id == tag.id } },
                                            enabled = !busy,
                                            contentPadding = PaddingValues(horizontal = 4.dp),
                                        ) { Text("Quitar", color = MaterialTheme.colorScheme.error) }
                                    }
                                }
                            }
                        } else {
                            Text(
                                "Todavía no hay etiquetas. Crea la primera para organizar las publicaciones.",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                        Button(
                            onClick = { openTagEditor(null) },
                            enabled = !busy && tags.size < 20,
                            modifier = Modifier.align(Alignment.Start),
                        ) {
                            Text("Crear etiqueta")
                        }
                        HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(12.dp),
                        ) {
                            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                                Text("Obligar a elegir etiquetas")
                                Text(
                                    "Los miembros deberán elegir al menos una etiqueta al crear una publicación.",
                                    style = MaterialTheme.typography.bodySmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                            Switch(
                                checked = requireTag,
                                onCheckedChange = { requireTag = it },
                                enabled = !busy,
                            )
                        }
                    }

                    HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)

                    Column(verticalArrangement = Arrangement.spacedBy(9.dp)) {
                        Text(
                            "REACCIÓN PREDETERMINADA",
                            style = MaterialTheme.typography.labelMedium,
                            fontWeight = FontWeight.Bold,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        Text(
                            "Elige el emoji que se ofrecerá para reaccionar a las publicaciones de este foro.",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        Card(
                            colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainerLow),
                        ) {
                            Row(
                                modifier = Modifier.fillMaxWidth().padding(12.dp),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(12.dp),
                            ) {
                                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                                    Text("Vista previa", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                                    Row(
                                        verticalAlignment = Alignment.CenterVertically,
                                        horizontalArrangement = Arrangement.spacedBy(7.dp),
                                    ) {
                                        if (selectedDefaultServerEmoji != null) {
                                            RemoteImage(
                                                url = "$STOAT_FILES/emojis/${selectedDefaultServerEmoji.id}",
                                                description = selectedDefaultServerEmoji.name ?: "Emoji",
                                                contentScale = ContentScale.Fit,
                                                modifier = Modifier.size(22.dp),
                                            )
                                            Text(selectedDefaultServerEmoji.name.orEmpty() + "  17", style = MaterialTheme.typography.titleMedium)
                                        } else {
                                            Text(
                                                (defaultEmoji.ifBlank { "👍" }) + "  17",
                                                style = MaterialTheme.typography.titleMedium,
                                            )
                                        }
                                    }
                                }
                                Box {
                                    Button(onClick = { reactionExpanded = true }, enabled = !busy) {
                                        Text(if (defaultEmoji.isBlank()) "Seleccionar emoji" else "Cambiar emoji")
                                    }
                                    DropdownMenu(
                                        expanded = reactionExpanded,
                                        onDismissRequest = { reactionExpanded = false },
                                    ) {
                                        listOf("👍", "❤️", "😂", "🔥", "✅", "🎉", "👀", "⭐", "💡", "🚀", "🤔", "💜").forEach { emoji ->
                                            DropdownMenuItem(
                                                text = { Text(emoji, style = MaterialTheme.typography.titleMedium) },
                                                onClick = { defaultEmoji = emoji; reactionExpanded = false },
                                            )
                                        }
                                        StoatAPI.emojiCache.values
                                            .filter { emoji -> emoji.parent?.id == channel.server && !emoji.id.isNullOrBlank() }
                                            .take(60)
                                            .forEach { emoji ->
                                                val emojiId = emoji.id.orEmpty()
                                                DropdownMenuItem(
                                                    text = {
                                                        Row(
                                                            verticalAlignment = Alignment.CenterVertically,
                                                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                                                        ) {
                                                            RemoteImage(
                                                                url = "$STOAT_FILES/emojis/$emojiId",
                                                                description = emoji.name ?: "Emoji",
                                                                contentScale = ContentScale.Fit,
                                                                modifier = Modifier.size(22.dp),
                                                            )
                                                            Text(emoji.name ?: "Emoji")
                                                        }
                                                    },
                                                    onClick = {
                                                        defaultEmoji = emojiId
                                                        reactionExpanded = false
                                                    },
                                                )
                                            }
                                        DropdownMenuItem(
                                            text = { Text("Quitar reacción predeterminada") },
                                            onClick = { defaultEmoji = ""; reactionExpanded = false },
                                        )
                                    }
                                }
                            }
                        }
                        OutlinedTextField(
                            value = if (selectedDefaultServerEmoji == null) defaultEmoji else "",
                            onValueChange = { defaultEmoji = it.take(64) },
                            modifier = Modifier.fillMaxWidth(),
                            label = { Text("Emoji Unicode") },
                            singleLine = true,
                            enabled = !busy,
                        )
                    }

                    HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)

                    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text(
                            "MODO LENTO",
                            style = MaterialTheme.typography.labelMedium,
                            fontWeight = FontWeight.Bold,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        Text(
                            "Limita la frecuencia con la que cada miembro puede crear publicaciones.",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        Text(
                            slowmodeLabel,
                            style = MaterialTheme.typography.titleMedium,
                            fontWeight = FontWeight.SemiBold,
                        )
                        val slowmodeIndex = slowmodeOptions.indexOfFirst { it.first == slowmodeSeconds }
                            .coerceAtLeast(0)
                        Slider(
                            value = slowmodeIndex.toFloat(),
                            onValueChange = { position ->
                                slowmodeSeconds = slowmodeOptions[
                                    position.roundToInt().coerceIn(0, slowmodeOptions.lastIndex)
                                ].first
                            },
                            valueRange = 0f..slowmodeOptions.lastIndex.toFloat(),
                            steps = (slowmodeOptions.size - 2).coerceAtLeast(0),
                            enabled = !busy,
                        )
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                        ) {
                            Text("Desactivado", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            Text("6 horas", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }

                    HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)

                    Column(verticalArrangement = Arrangement.spacedBy(9.dp)) {
                        Text(
                            "DISEÑO PREDETERMINADO",
                            style = MaterialTheme.typography.labelMedium,
                            fontWeight = FontWeight.Bold,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        Text(
                            "Elige cómo se mostrarán las publicaciones cuando los miembros entren al foro por primera vez.",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                            Card(
                                modifier = Modifier.weight(1f).clickable(enabled = !busy) { layout = "list" },
                                colors = CardDefaults.cardColors(
                                    containerColor = if (layout == "list") MaterialTheme.colorScheme.primaryContainer
                                        else MaterialTheme.colorScheme.surfaceContainerLow,
                                ),
                            ) {
                                Column(Modifier.fillMaxWidth().padding(10.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                    Column(verticalArrangement = Arrangement.spacedBy(5.dp)) {
                                        repeat(3) {
                                            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                                                Box(Modifier.size(23.dp, 23.dp).clip(RoundedCornerShape(4.dp)).background(MaterialTheme.colorScheme.surfaceVariant))
                                                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                                                    Box(Modifier.fillMaxWidth(0.72f).height(5.dp).clip(RoundedCornerShape(3.dp)).background(MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.65f)))
                                                    Box(Modifier.fillMaxWidth(0.45f).height(4.dp).clip(RoundedCornerShape(3.dp)).background(MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.3f)))
                                                }
                                            }
                                        }
                                    }
                                    Row(verticalAlignment = Alignment.CenterVertically) {
                                        RadioButton(selected = layout == "list", onClick = { layout = "list" }, enabled = !busy)
                                        Text("Vista de lista", style = MaterialTheme.typography.labelLarge)
                                    }
                                }
                            }
                            Card(
                                modifier = Modifier.weight(1f).clickable(enabled = !busy) { layout = "gallery" },
                                colors = CardDefaults.cardColors(
                                    containerColor = if (layout == "gallery") MaterialTheme.colorScheme.primaryContainer
                                        else MaterialTheme.colorScheme.surfaceContainerLow,
                                ),
                            ) {
                                Column(Modifier.fillMaxWidth().padding(10.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                    Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                                        repeat(2) {
                                            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                                Box(Modifier.fillMaxWidth().height(34.dp).clip(RoundedCornerShape(4.dp)).background(MaterialTheme.colorScheme.surfaceVariant))
                                                Box(Modifier.fillMaxWidth(0.8f).height(4.dp).clip(RoundedCornerShape(3.dp)).background(MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.45f)))
                                            }
                                        }
                                    }
                                    Row(verticalAlignment = Alignment.CenterVertically) {
                                        RadioButton(selected = layout == "gallery", onClick = { layout = "gallery" }, enabled = !busy)
                                        Text("Galería", style = MaterialTheme.typography.labelLarge)
                                    }
                                }
                            }
                        }
                    }

                    HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)

                    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text(
                            "ORDEN PREDETERMINADO",
                            style = MaterialTheme.typography.labelMedium,
                            fontWeight = FontWeight.Bold,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        Row(
                            modifier = Modifier.fillMaxWidth().clickable(enabled = !busy) { sortOrder = "activity" }.padding(vertical = 6.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                                Text("Actividad reciente")
                                Text("Muestra primero las publicaciones con actividad más reciente.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            }
                            RadioButton(selected = sortOrder == "activity", onClick = { sortOrder = "activity" }, enabled = !busy)
                        }
                        Row(
                            modifier = Modifier.fillMaxWidth().clickable(enabled = !busy) { sortOrder = "created" }.padding(vertical = 6.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                                Text("Fecha de creación")
                                Text("Muestra primero las publicaciones nuevas.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            }
                            RadioButton(selected = sortOrder == "created", onClick = { sortOrder = "created" }, enabled = !busy)
                        }
                    }

                    HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)

                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(12.dp),
                    ) {
                        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                            Text("Canal con restricción de edad")
                            Text(
                                "Marca este canal como contenido para adultos.",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                        Switch(
                            checked = ageRestricted,
                            onCheckedChange = { ageRestricted = it },
                            enabled = !busy,
                        )
                    }

                    HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)

                    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text(
                            "OCULTAR DESPUÉS DE INACTIVIDAD",
                            style = MaterialTheme.typography.labelMedium,
                            fontWeight = FontWeight.Bold,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        Text(
                            "Las publicaciones sin actividad pasarán a Publicaciones antiguas después del tiempo seleccionado.",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        Column(verticalArrangement = Arrangement.spacedBy(5.dp)) {
                            listOf(60 to "1 hora", 1440 to "24 horas", 4320 to "3 días", 10080 to "1 semana").forEach { (minutes, label) ->
                                Row(
                                    modifier = Modifier.fillMaxWidth().clickable(enabled = !busy) { archiveMinutes = minutes }.padding(vertical = 3.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                ) {
                                    Text(label, modifier = Modifier.weight(1f))
                                    RadioButton(selected = archiveMinutes == minutes, onClick = { archiveMinutes = minutes }, enabled = !busy)
                                }
                            }
                        }
                    }


                    if (canDeleteChannel) {
                        HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                        Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                            Text(
                                "ELIMINAR CANAL",
                                style = MaterialTheme.typography.labelMedium,
                                fontWeight = FontWeight.Bold,
                                color = MaterialTheme.colorScheme.error,
                            )
                            Text(
                                "Eliminar este foro también elimina sus publicaciones y no se puede deshacer.",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                            TextButton(
                                onClick = { showDeleteConfirmation = true },
                                enabled = !busy,
                            ) {
                                Icon(StoatIcons.Delete.painter(), contentDescription = null, modifier = Modifier.size(16.dp))
                                Spacer(Modifier.width(6.dp))
                                Text("Eliminar canal", color = MaterialTheme.colorScheme.error)
                            }
                        }
                    }

                }
            }
        }
    }

    if (showDeleteConfirmation) {
        AlertDialog(
            onDismissRequest = { if (!busy) showDeleteConfirmation = false },
            title = { Text("Eliminar canal") },
            text = { Text("¿Seguro que quieres eliminar este foro y sus publicaciones? Esta acción no se puede deshacer.") },
            confirmButton = {
                TextButton(
                    onClick = {
                        showDeleteConfirmation = false
                        onDeleteChannel()
                    },
                    enabled = !busy,
                ) { Text("Eliminar", color = MaterialTheme.colorScheme.error) }
            },
            dismissButton = {
                TextButton(onClick = { showDeleteConfirmation = false }, enabled = !busy) {
                    Text("Cancelar")
                }
            },
        )
    }

    if (showTagEditor) {
        AlertDialog(
            onDismissRequest = { if (!busy) showTagEditor = false },
            title = { Text(if (editingTagId == null) "Crear etiqueta" else "Editar etiqueta") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    OutlinedTextField(
                        value = tagEditorName,
                        onValueChange = { tagEditorName = it.take(20) },
                        modifier = Modifier.fillMaxWidth(),
                        label = { Text("Nombre de la etiqueta") },
                        singleLine = true,
                        enabled = !busy,
                        supportingText = { Text("${tagEditorName.length}/20") },
                    )
                    OutlinedTextField(
                        value = tagEditorEmoji,
                        onValueChange = {
                            tagEditorEmoji = it.take(8)
                            if (it.isNotBlank()) tagEditorEmojiId = null
                        },
                        modifier = Modifier.fillMaxWidth(),
                        label = { Text("Emoji Unicode") },
                        singleLine = true,
                        enabled = !busy,
                    )
                    if (tagEditorEmojiId != null || tagEditorEmoji.isNotBlank()) {
                        TextButton(
                            enabled = !busy,
                            onClick = {
                                tagEditorEmojiId = null
                                tagEditorEmoji = ""
                            },
                            contentPadding = PaddingValues(horizontal = 8.dp, vertical = 2.dp),
                        ) { Text("Quitar emoji") }
                    }
                    Box {
                        TextButton(
                            enabled = !busy,
                            onClick = { tagEmojiExpanded = true },
                            contentPadding = PaddingValues(horizontal = 8.dp, vertical = 4.dp),
                        ) {
                            val selectedServerEmoji = StoatAPI.emojiCache.values
                                .firstOrNull { it.id == tagEditorEmojiId }
                            Text(
                                when {
                                    selectedServerEmoji != null -> "Emoji del servidor: ${selectedServerEmoji.name.orEmpty()}"
                                    tagEditorEmojiId != null -> "Emoji del servidor seleccionado"
                                    else -> "Elegir emoji del servidor"
                                }
                            )
                        }
                        DropdownMenu(
                            expanded = tagEmojiExpanded,
                            onDismissRequest = { tagEmojiExpanded = false },
                        ) {
                            StoatAPI.emojiCache.values
                                .filter { emoji -> emoji.parent?.id == channel.server && !emoji.id.isNullOrBlank() }
                                .take(60)
                                .forEach { emoji ->
                                    val emojiId = emoji.id.orEmpty()
                                    DropdownMenuItem(
                                        text = {
                                            Row(
                                                verticalAlignment = Alignment.CenterVertically,
                                                horizontalArrangement = Arrangement.spacedBy(8.dp),
                                            ) {
                                                RemoteImage(
                                                    url = "$STOAT_FILES/emojis/$emojiId",
                                                    description = emoji.name ?: "Emoji",
                                                    contentScale = ContentScale.Fit,
                                                    modifier = Modifier.size(22.dp),
                                                )
                                                Text(emoji.name ?: "Emoji")
                                            }
                                        },
                                        onClick = {
                                            tagEditorEmojiId = emojiId
                                            tagEditorEmoji = ""
                                            tagEmojiExpanded = false
                                        },
                                    )
                                }
                        }
                    }
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text("Solo moderadores")
                            Text("Solo el equipo de moderación podrá usar esta etiqueta.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                        Switch(checked = tagEditorModerated, onCheckedChange = { tagEditorModerated = it }, enabled = !busy)
                    }
                }
            },
            confirmButton = {
                Button(
                    enabled = !busy && tagEditorName.isNotBlank(),
                    onClick = {
                        val current = tags.firstOrNull { it.id == editingTagId }
                        val next = ForumTag(
                            id = current?.id ?: ULID.makeNext(),
                            name = tagEditorName.trim(),
                            moderated = tagEditorModerated,
                            emojiId = tagEditorEmojiId
                                ?: if (tagEditorEmoji.isNotBlank()) null else current?.emojiId,
                            emojiName = tagEditorEmoji.trim().takeIf { it.isNotBlank() },
                        )
                        tags = if (current == null) tags + next
                        else tags.map { if (it.id == current.id) next else it }
                        showTagEditor = false
                    },
                ) { Text("Guardar") }
            },
            dismissButton = {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    if (editingTagId != null) {
                        TextButton(
                            onClick = {
                                tags = tags.filterNot { it.id == editingTagId }
                                showTagEditor = false
                            },
                            enabled = !busy,
                        ) { Text("Eliminar", color = MaterialTheme.colorScheme.error) }
                    }
                    TextButton(onClick = { showTagEditor = false }, enabled = !busy) { Text("Cancelar") }
                }
            },
        )
    }
}

