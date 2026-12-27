package chat.stoat.screens.services

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items as gridItems
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import chat.stoat.api.StoatAPI
import chat.stoat.api.internals.PermissionBit
import chat.stoat.api.internals.ULID
import chat.stoat.api.internals.hasPermission
import chat.stoat.api.routes.channel.ForumPost
import chat.stoat.api.routes.channel.createForumPost
import chat.stoat.api.routes.channel.fetchForumPosts
import chat.stoat.api.routes.channel.patchChannel
import chat.stoat.api.routes.channel.updateForumPost
import chat.stoat.callbacks.Action
import chat.stoat.callbacks.ActionChannel
import chat.stoat.core.model.data.STOAT_FILES
import chat.stoat.core.model.schemas.Channel
import chat.stoat.core.model.schemas.ForumTag
import chat.stoat.core.designsystem.components.RemoteImage
import chat.stoat.core.designsystem.icons.StoatIcons
import chat.stoat.core.designsystem.icons.painter
import chat.stoat.internals.extensions.rememberChannelPermissions
import chat.stoat.internals.extensions.rememberServerPermissions
import chat.stoat.navigation.ChatRouterDestination
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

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
    var archived by remember(channelId) { mutableStateOf(false) }
    var showComposer by remember { mutableStateOf(false) }
    var showSettings by remember { mutableStateOf(false) }
    var isCreating by remember { mutableStateOf(false) }

    val selectedTagKey = selectedTags.sorted().joinToString(",")

    LaunchedEffect(channelId, query, selectedTagKey, sort, archived) {
        if (query.isNotBlank()) delay(250)
        loading = true
        error = null
        try {
            posts = fetchForumPosts(
                channelId = channelId,
                query = query,
                tagIds = selectedTagKey.split(',').filter { it.isNotBlank() },
                sort = sort,
                archived = archived,
            )
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (e: Exception) {
            error = e.message ?: "No se pudieron cargar las publicaciones."
        } finally {
            loading = false
        }
    }

    suspend fun openPost(post: ForumPost) {
        val id = post.channel.id ?: return
        ActionChannel.send(Action.ChatNavigate(ChatRouterDestination.Channel(id)))
    }

    suspend fun refresh() {
        posts = fetchForumPosts(
            channelId = channelId,
            query = query,
            tagIds = selectedTagKey.split(',').filter { it.isNotBlank() },
            sort = sort,
            archived = archived,
        )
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
        floatingActionButton = {
            if (canPost) {
                androidx.compose.material3.FloatingActionButton(
                    onClick = { showComposer = true },
                ) {
                    Icon(StoatIcons.Add.painter(), contentDescription = "Crear publicación")
                }
            }
        },
    ) { padding ->
        Column(
            Modifier.fillMaxSize().padding(padding),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            channel?.forumGuidelines?.takeIf { it.isNotBlank() }?.let { guidelines ->
                Text(
                    guidelines,
                    modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 4.dp),
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    style = MaterialTheme.typography.bodySmall,
                )
            }

            OutlinedTextField(
                value = query,
                onValueChange = { query = it.take(100) },
                modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp),
                singleLine = true,
                placeholder = { Text("Buscar publicaciones") },
            )

            Row(
                modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                FilterChip(
                    selected = !archived,
                    onClick = { archived = false },
                    label = { Text("Activas") },
                )
                FilterChip(
                    selected = archived,
                    onClick = { archived = true },
                    label = { Text("Archivadas") },
                )
                Spacer(Modifier.weight(1f))
                FilterChip(
                    selected = sort == "activity",
                    onClick = { sort = "activity" },
                    label = { Text("Actividad") },
                )
                FilterChip(
                    selected = sort == "created",
                    onClick = { sort = "created" },
                    label = { Text("Recientes") },
                )
            }

            if (tags.isNotEmpty()) {
                Row(
                    modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    FilterChip(
                        selected = selectedTags.isEmpty(),
                        onClick = { selectedTags = emptySet() },
                        label = { Text("Todas") },
                    )
                    tags.forEach { tag ->
                        FilterChip(
                            selected = tag.id in selectedTags,
                            onClick = {
                                selectedTags = if (tag.id in selectedTags) {
                                    selectedTags - tag.id
                                } else {
                                    selectedTags + tag.id
                                }
                            },
                            label = { Text(tag.name) },
                        )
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

                channel?.forumLayout == "gallery" -> LazyVerticalGrid(
                    columns = GridCells.Adaptive(260.dp),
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
                        )
                    }
                }

                else -> LazyColumn(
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
                        )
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
            onCreate = { title, content, selected ->
                scope.launch {
                    isCreating = true
                    try {
                        val created = createForumPost(
                            channelId = channelId,
                            title = title,
                            content = content,
                            tagIds = selected,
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
            busy = false,
            onDismiss = { showSettings = false },
            onSave = { updatedTags, guidelines, requireTag, layout, sortOrder, archiveMinutes, defaultEmoji ->
                scope.launch {
                    try {
                        patchChannel(
                            channelId = channelId,
                            forumTags = updatedTags,
                            forumGuidelines = guidelines,
                            forumRequireTag = requireTag,
                            forumLayout = layout,
                            forumSortOrder = sortOrder,
                            forumAutoArchiveMinutes = archiveMinutes,
                            defaultReactionEmoji = defaultEmoji,
                        )
                        showSettings = false
                    } catch (e: Exception) {
                        error = e.message ?: "No se pudo guardar la configuración."
                    }
                }
            },
        )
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
) {
    var menuExpanded by remember(post.channel.id) { mutableStateOf(false) }
    val selectedTags = tags.filter { it.id in post.tagIds }
    val attachments = post.starter?.attachments.orEmpty()
    val image = attachments.firstOrNull { item ->
        item.contentType?.startsWith("image/", true) == true ||
            item.filename?.substringAfterLast('.', "")?.lowercase() in setOf("png", "jpg", "jpeg", "gif", "webp")
    }
    Card(
        modifier = Modifier.fillMaxWidth().clickable(onClick = onOpen),
        shape = MaterialTheme.shapes.large,
    ) {
        Column {
            if (image?.id != null) {
                RemoteImage(
                    url = "$STOAT_FILES/attachments/${image.id}/${image.filename.orEmpty()}",
                    description = image.filename,
                    contentScale = ContentScale.Crop,
                    modifier = Modifier.fillMaxWidth().height(150.dp),
                )
            }
            Row(
                Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 10.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(5.dp)) {
                    Text(
                        post.channel.name.orEmpty(),
                        style = MaterialTheme.typography.titleMedium,
                        fontWeight = FontWeight.SemiBold,
                    )
                    if (post.pinned) {
                        Text(
                            "📌 Publicación fijada",
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.primary,
                            fontWeight = FontWeight.SemiBold,
                        )
                    }
                    if (selectedTags.isNotEmpty()) {
                        Row(horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                            selectedTags.forEach { tag ->
                                Text(
                                    tag.name,
                                    color = MaterialTheme.colorScheme.primary,
                                    style = MaterialTheme.typography.labelSmall,
                                )
                            }
                        }
                    }
                }
                Box {
                    IconButton(onClick = { menuExpanded = true }) {
                        Icon(StoatIcons.MoreOptions.painter(), contentDescription = "Opciones de publicación")
                    }
                    DropdownMenu(
                        expanded = menuExpanded,
                        onDismissRequest = { menuExpanded = false },
                    ) {
                        DropdownMenuItem(
                            text = { Text(if (post.archived) "Reabrir" else "Archivar") },
                            onClick = {
                                menuExpanded = false
                                onArchive(!post.archived)
                            },
                        )
                        if (canManage) {
                            DropdownMenuItem(
                                text = { Text(if (post.pinned) "Quitar fijado" else "Fijar publicación") },
                                onClick = {
                                    menuExpanded = false
                                    onPin(!post.pinned)
                                },
                            )
                            DropdownMenuItem(
                                text = { Text(if (post.locked) "Desbloquear" else "Bloquear") },
                                onClick = {
                                    menuExpanded = false
                                    onLock(!post.locked)
                                },
                            )
                        }
                    }
                }
            }
            post.starter?.content?.takeIf { it.isNotBlank() }?.let { content ->
                Text(
                    content,
                    modifier = Modifier.fillMaxWidth().padding(horizontal = 14.dp),
                    maxLines = 4,
                    overflow = TextOverflow.Ellipsis,
                    style = MaterialTheme.typography.bodyMedium,
                )
            }
            Row(
                Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 12.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(
                    post.author?.displayName?.takeIf { it.isNotBlank() }
                        ?: post.author?.username
                        ?: "Usuario",
                    style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Spacer(Modifier.weight(1f))
                Text(
                    "${post.replyCount} respuestas",
                    style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                if (post.locked) {
                    Spacer(Modifier.width(8.dp))
                    Text("Bloqueada", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.error)
                } else if (post.archived) {
                    Spacer(Modifier.width(8.dp))
                    Text("Archivada", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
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
    onCreate: (String, String, List<String>) -> Unit,
) {
    var title by remember { mutableStateOf("") }
    var content by remember { mutableStateOf("") }
    var selected by remember { mutableStateOf<Set<String>>(emptySet()) }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Nueva publicación") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                OutlinedTextField(
                    value = title,
                    onValueChange = { title = it.take(100) },
                    label = { Text("Título") },
                    supportingText = { Text("${title.length}/100") },
                    singleLine = true,
                    enabled = !busy,
                )
                OutlinedTextField(
                    value = content,
                    onValueChange = { content = it.take(2000) },
                    label = { Text("Describe el tema") },
                    minLines = 3,
                    maxLines = 6,
                    enabled = !busy,
                )
                if (tags.isNotEmpty()) {
                    Text("Etiquetas", style = MaterialTheme.typography.titleSmall)
                    tags.forEach { tag ->
                        FilterChip(
                            selected = tag.id in selected,
                            onClick = {
                                selected = if (tag.id in selected) selected - tag.id else selected + tag.id
                            },
                            enabled = !busy && (!tag.moderated || canManage),
                            label = { Text(tag.name) },
                        )
                    }
                }
                if (requireTag && selected.isEmpty()) {
                    Text("Debes seleccionar al menos una etiqueta.", color = MaterialTheme.colorScheme.error)
                }
            }
        },
        confirmButton = {
            Button(
                enabled = !busy && title.isNotBlank() && (!requireTag || selected.isNotEmpty()),
                onClick = { onCreate(title.trim(), content.trim(), selected.toList()) },
            ) {
                if (busy) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                else Text("Publicar")
            }
        },
        dismissButton = {
            TextButton(enabled = !busy, onClick = onDismiss) { Text("Cancelar") }
        },
    )
}

@Composable
private fun ForumSettingsDialog(
    channel: Channel,
    busy: Boolean,
    onDismiss: () -> Unit,
    onSave: (List<ForumTag>, String, Boolean, String, String, Int, String) -> Unit,
) {
    var tags by remember(channel.id) { mutableStateOf(channel.forumTags.orEmpty()) }
    var guidelines by remember(channel.id) { mutableStateOf(channel.forumGuidelines.orEmpty()) }
    var requireTag by remember(channel.id) { mutableStateOf(channel.forumRequireTag == true) }
    var layout by remember(channel.id) { mutableStateOf(channel.forumLayout ?: "list") }
    var sortOrder by remember(channel.id) { mutableStateOf(channel.forumSortOrder ?: "activity") }
    var archiveMinutes by remember(channel.id) { mutableStateOf(channel.forumAutoArchiveMinutes ?: 4320) }
    var defaultEmoji by remember(channel.id) { mutableStateOf(channel.defaultReactionEmoji.orEmpty()) }
    var newTag by remember { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Configuración del foro") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                OutlinedTextField(
                    value = guidelines,
                    onValueChange = { guidelines = it.take(4096) },
                    label = { Text("Reglas y orientación") },
                    minLines = 2,
                    maxLines = 4,
                    enabled = !busy,
                )
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text("Exigir una etiqueta")
                        Text("Obliga a elegir una al publicar.", style = MaterialTheme.typography.labelSmall)
                    }
                    Switch(checked = requireTag, onCheckedChange = { requireTag = it }, enabled = !busy)
                }
                Text("Etiquetas", style = MaterialTheme.typography.titleSmall)
                tags.forEach { tag ->
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(tag.name, modifier = Modifier.weight(1f))
                        FilterChip(
                            selected = tag.moderated,
                            onClick = {
                                tags = tags.map { current ->
                                    if (current.id == tag.id) current.copy(moderated = !current.moderated) else current
                                }
                            },
                            enabled = !busy,
                            label = { Text("Solo mods") },
                        )
                        TextButton(
                            enabled = !busy,
                            onClick = { tags = tags.filterNot { it.id == tag.id } },
                        ) { Text("Quitar") }
                    }
                }
                Row(verticalAlignment = Alignment.CenterVertically) {
                    OutlinedTextField(
                        value = newTag,
                        onValueChange = { newTag = it.take(20) },
                        label = { Text("Nueva etiqueta") },
                        singleLine = true,
                        enabled = !busy && tags.size < 20,
                        modifier = Modifier.weight(1f),
                    )
                    TextButton(
                        enabled = !busy && newTag.isNotBlank() && tags.size < 20 &&
                            tags.none { it.name.equals(newTag.trim(), true) },
                        onClick = {
                            tags = tags + ForumTag(id = ULID.makeNext(), name = newTag.trim(), moderated = false)
                            newTag = ""
                        },
                    ) { Text("Añadir") }
                }
                OutlinedTextField(
                    value = defaultEmoji,
                    onValueChange = { defaultEmoji = it.take(64) },
                    label = { Text("Reacción predeterminada (emoji)") },
                    singleLine = true,
                    enabled = !busy,
                )
                Text("Diseño", style = MaterialTheme.typography.titleSmall)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    FilterChip(selected = layout == "list", onClick = { layout = "list" }, label = { Text("Lista") })
                    FilterChip(selected = layout == "gallery", onClick = { layout = "gallery" }, label = { Text("Galería") })
                }
                Text("Orden predeterminado", style = MaterialTheme.typography.titleSmall)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    FilterChip(selected = sortOrder == "activity", onClick = { sortOrder = "activity" }, label = { Text("Actividad") })
                    FilterChip(selected = sortOrder == "created", onClick = { sortOrder = "created" }, label = { Text("Creación") })
                }
                Text("Archivar por inactividad", style = MaterialTheme.typography.titleSmall)
                Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    listOf(60 to "1 hora", 1440 to "24 horas", 4320 to "3 días", 10080 to "1 semana").forEach { (minutes, label) ->
                        FilterChip(
                            selected = archiveMinutes == minutes,
                            onClick = { archiveMinutes = minutes },
                            label = { Text(label) },
                        )
                    }
                }
            }
        },
        confirmButton = {
            Button(
                enabled = !busy,
                onClick = { onSave(tags, guidelines, requireTag, layout, sortOrder, archiveMinutes, defaultEmoji) },
            ) { Text("Guardar") }
        },
        dismissButton = {
            TextButton(enabled = !busy, onClick = onDismiss) { Text("Cancelar") }
        },
    )
}
