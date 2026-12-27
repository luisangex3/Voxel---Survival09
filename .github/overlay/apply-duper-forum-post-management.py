#!/usr/bin/env python3
"""Allow authors to edit/delete their forum posts and add image replies."""
from pathlib import Path

ROOT = Path("for-android")


def read(relative: str) -> str:
    path = ROOT / relative
    if not path.is_file():
        raise SystemExit(f"Missing required source file: {path}")
    return path.read_text(encoding="utf-8")


def write(relative: str, content: str) -> None:
    path = ROOT / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def replace_once(relative: str, old: str, new: str, label: str) -> None:
    source = read(relative)
    if new in source:
        return
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected one match in {relative}; found {count}.")
    write(relative, source.replace(old, new, 1))


# Extend the forum response model with an optional image-bearing reply preview.
forum_api = "core/api/src/commonMain/kotlin/chat/stoat/api/routes/channel/Forum.kt"
replace_once(
    forum_api,
    """    val starter: Message? = null,
    val author: User? = null,
""",
    """    val starter: Message? = null,
    val preview: Message? = null,
    val author: User? = null,
""",
    "add forum image preview model",
)
replace_once(
    forum_api,
    """suspend fun updateForumPost(
""",
    """suspend fun editForumPost(
    channelId: String,
    starterMessageId: String,
    title: String,
    content: String,
    tagIds: List<String>,
    imageAttachmentIds: List<String> = emptyList(),
) {
    patchChannel(
        channelId = channelId,
        name = title.trim().take(100),
        forumTagIds = tagIds.distinct().take(10),
        archived = false,
    )
    editMessage(
        channelId = channelId,
        messageId = starterMessageId,
        newContent = content.trim().take(2000),
        attachments = imageAttachmentIds.distinct().take(10),
    )
}

suspend fun deleteForumPost(channelId: String) {
    leaveDeleteOrCloseChannel(channelId)
}

suspend fun updateForumPost(
""",
    "add owner post edit and delete helpers",
)

screen = "shared/src/commonMain/kotlin/chat/stoat/screens/services/ForumChannelScreen.kt"

# Add the API helpers to the forum screen imports.
source = read(screen)
api_import = "import chat.stoat.api.routes.channel.editForumPost\n"
if api_import not in source:
    anchor = "import chat.stoat.api.routes.channel.createForumPost\n"
    if source.count(anchor) != 1:
        raise SystemExit("Could not add the forum edit API import.")
    source = source.replace(anchor, anchor + api_import, 1)
if "import chat.stoat.api.routes.channel.deleteForumPost\n" not in source:
    anchor = "import chat.stoat.api.routes.channel.fetchForumPosts\n"
    if source.count(anchor) != 1:
        raise SystemExit("Could not add the forum delete API import.")
    source = source.replace(anchor, anchor + "import chat.stoat.api.routes.channel.deleteForumPost\n", 1)
write(screen, source)

# Track edit/delete dialogs in the parent screen. The current Discord-style
# forum screen no longer has the old showTagMenu state, so use a stable anchor
# shared by the current list/filters layout and the earlier implementation.
screen_source = read(screen)
if "var editingPost by remember" not in screen_source:
    anchor = "    var guidelinesExpanded by remember(channelId) { mutableStateOf(false) }"
    if screen_source.count(anchor) != 1:
        raise SystemExit("Could not find the forum screen state anchor for edit/delete dialogs.")
    state_block = """    var editingPost by remember { mutableStateOf<ForumPost?>(null) }
    var deletingPost by remember { mutableStateOf<ForumPost?>(null) }
    var isEditingPost by remember { mutableStateOf(false) }
    var isDeletingPost by remember { mutableStateOf(false) }
"""
    write(screen, screen_source.replace(anchor, state_block + anchor, 1))

# Both list and gallery cards get the signed-in identity and owner actions.
screen_source = read(screen)
old_card_args = """                            post = post,
                            tags = tags,
                            canManage = canManage,
                            onOpen = { scope.launch { openPost(post) } },
"""
new_card_args = """                            post = post,
                            tags = tags,
                            canManage = canManage,
                            currentUserId = StoatAPI.selfId,
                            onEdit = { editingPost = post },
                            onDelete = { deletingPost = post },
                            onOpen = { scope.launch { openPost(post) } },
"""
if new_card_args not in screen_source:
    count = screen_source.count(old_card_args)
    if count != 2:
        raise SystemExit(f"Expected 2 forum card call sites, found {count}.")
    screen_source = screen_source.replace(old_card_args, new_card_args)
    write(screen, screen_source)

# Open a full-screen editor for the author or a moderator.
dialog_block = r'''    val postBeingEdited = editingPost
    if (postBeingEdited != null) {
        ForumEditPostDialog(
            post = postBeingEdited,
            tags = tags,
            requireTag = channel?.forumRequireTag == true,
            canManage = canManage,
            busy = isEditingPost,
            onDismiss = { if (!isEditingPost) editingPost = null },
            onSave = { title, content, selected, files ->
                scope.launch {
                    isEditingPost = true
                    try {
                        val postChannelId = postBeingEdited.channel.id
                            ?: throw IllegalStateException("La publicación no tiene un ID válido.")
                        val starterId = postBeingEdited.starter?.id
                            ?: throw IllegalStateException("No se encontró el mensaje inicial de la publicación.")
                        val uploadedIds = mutableListOf<String>()
                        files.take(10).forEachIndexed { index, file ->
                            val mime = file.mimeType()?.toString() ?: "application/octet-stream"
                            uploadedIds += uploadToAutumn(
                                file.readBytes(),
                                file.name.ifBlank { "forum-attachment-${index + 1}" },
                                "attachments",
                                ContentType.parse(mime),
                            )
                        }
                        editForumPost(
                            channelId = postChannelId,
                            starterMessageId = starterId,
                            title = title,
                            content = content,
                            tagIds = selected,
                            imageAttachmentIds = uploadedIds,
                        )
                        editingPost = null
                        refresh()
                    } catch (cancelled: CancellationException) {
                        throw cancelled
                    } catch (e: Exception) {
                        error = e.message ?: "No se pudo editar la publicación."
                    } finally {
                        isEditingPost = false
                    }
                }
            },
        )
    }

    val postBeingDeleted = deletingPost
    if (postBeingDeleted != null) {
        AlertDialog(
            onDismissRequest = { if (!isDeletingPost) deletingPost = null },
            title = { Text("Eliminar publicación") },
            text = { Text("Se eliminará esta publicación y su conversación. Esta acción no se puede deshacer.") },
            confirmButton = {
                Button(
                    enabled = !isDeletingPost,
                    onClick = {
                        scope.launch {
                            isDeletingPost = true
                            try {
                                val postChannelId = postBeingDeleted.channel.id
                                    ?: throw IllegalStateException("La publicación no tiene un ID válido.")
                                deleteForumPost(postChannelId)
                                deletingPost = null
                                refresh()
                            } catch (cancelled: CancellationException) {
                                throw cancelled
                            } catch (e: Exception) {
                                error = e.message ?: "No se pudo eliminar la publicación."
                            } finally {
                                isDeletingPost = false
                            }
                        }
                    },
                    colors = androidx.compose.material3.ButtonDefaults.buttonColors(
                        containerColor = MaterialTheme.colorScheme.error,
                    ),
                ) {
                    if (isDeletingPost) CircularProgressIndicator(Modifier.size(16.dp), strokeWidth = 2.dp)
                    else Text("Eliminar")
                }
            },
            dismissButton = {
                TextButton(onClick = { deletingPost = null }, enabled = !isDeletingPost) {
                    Text("Cancelar")
                }
            },
        )
    }

'''
screen_source = read(screen)
if "val postBeingEdited = editingPost" not in screen_source:
    anchor = """    if (showSettings && channel != null) {
"""
    if screen_source.count(anchor) != 1:
        raise SystemExit("Could not insert edit/delete dialogs before forum settings.")
    screen_source = screen_source.replace(anchor, dialog_block + anchor, 1)
    write(screen, screen_source)

# Add owner controls to both gallery and list cards.
replace_once(
    screen,
    """private fun ForumPostCard(
    post: ForumPost,
    tags: List<ForumTag>,
    canManage: Boolean,
    onOpen: () -> Unit,
    onArchive: (Boolean) -> Unit,
""",
    """private fun ForumPostCard(
    post: ForumPost,
    tags: List<ForumTag>,
    canManage: Boolean,
    currentUserId: String?,
    onEdit: () -> Unit,
    onDelete: () -> Unit,
    onOpen: () -> Unit,
    onArchive: (Boolean) -> Unit,
""",
    "extend forum card owner actions",
)
replace_once(
    screen,
    """    var menuExpanded by remember(post.channel.id) { mutableStateOf(false) }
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
""",
    """    var menuExpanded by remember(post.channel.id) { mutableStateOf(false) }
    var useOriginalImage by remember(post.channel.id) { mutableStateOf(false) }
    val selectedTags = tags.filter { it.id in post.tagIds }
    val isOwnPost = currentUserId != null &&
        (post.author?.id == currentUserId || post.starter?.author == currentUserId)
    val image = (post.preview?.attachments.orEmpty() + post.starter?.attachments.orEmpty())
        .firstOrNull { item ->
            item.id != null && (
                item.contentType?.startsWith("image/", true) == true ||
                item.metadata?.type == "Image" ||
                item.filename?.substringAfterLast('.', "")?.lowercase() in
                    setOf("png", "jpg", "jpeg", "gif", "webp", "avif", "bmp", "heic")
            )
        }
""",
    "show image replies and owner metadata on forum cards",
)

# Add edit/delete actions in the same menu as archive/pin/lock.
# The screen may format the Compose DropdownMenu call on one or multiple lines.
# Accept the current multiline form first and retain an idempotent fallback.
menu_anchors = [
    """                    DropdownMenu(
                        expanded = menuExpanded,
                        onDismissRequest = { menuExpanded = false },
                    ) {
                        DropdownMenuItem(
                            text = { Text(if (post.archived) "Reabrir" else "Archivar") },
""",
    """                    DropdownMenu(expanded = menuExpanded, onDismissRequest = { menuExpanded = false }) {
                        DropdownMenuItem(
                            text = { Text(if (post.archived) "Reabrir" else "Archivar") },
""",
]
menu_source = read(screen)
menu_injected = False
if "Text(\"Editar publicación\")" in menu_source and "Text(\"Eliminar publicación\")" in menu_source:
    menu_injected = True
else:
    for menu_anchor in menu_anchors:
        if menu_source.count(menu_anchor) == 1:
            menu_replacement = menu_anchor.replace(
                "                        DropdownMenuItem(\n                            text = { Text(if (post.archived) \"Reabrir\" else \"Archivar\") },\n",
                """                        if ((isOwnPost || canManage) && !post.locked) {
                            DropdownMenuItem(
                                text = { Text("Editar publicación") },
                                onClick = { menuExpanded = false; onEdit() },
                            )
                        }
                        if (isOwnPost || canManage) {
                            DropdownMenuItem(
                                text = { Text("Eliminar publicación") },
                                onClick = { menuExpanded = false; onDelete() },
                            )
                        }
                        DropdownMenuItem(
                            text = { Text(if (post.archived) "Reabrir" else "Archivar") },
""",
                1,
            )
            if menu_replacement == menu_anchor:
                raise SystemExit("Could not construct the owner-actions menu replacement.")
            write(screen, menu_source.replace(menu_anchor, menu_replacement, 1))
            menu_injected = True
            break
    if not menu_injected:
        raise SystemExit("Could not locate the forum post dropdown menu for owner actions.")

# Archiving/reopening is a post-management action, so it belongs to the same
# author/moderator-only menu group as edit and delete (not visible to everyone).
replace_once(
    screen,
    """                        DropdownMenuItem(
                            text = { Text(if (post.archived) "Reabrir" else "Archivar") },
                            onClick = { menuExpanded = false; onArchive(!post.archived) },
                        )
""",
    """                        if ((isOwnPost && !post.locked) || canManage) {
                            DropdownMenuItem(
                                text = { Text(if (post.archived) "Reabrir" else "Archivar") },
                                onClick = { menuExpanded = false; onArchive(!post.archived) },
                            )
                        }
""",
    "restrict archive and reopen to post owner or moderators",
)

# Full-screen edit UI, matching the Discord forum composer layout.
edit_dialog = r'''@Composable
private fun ForumEditPostDialog(
    post: ForumPost,
    tags: List<ForumTag>,
    requireTag: Boolean,
    canManage: Boolean,
    busy: Boolean,
    onDismiss: () -> Unit,
    onSave: (String, String, List<String>, List<PlatformFile>) -> Unit,
) {
    var title by remember(post.channel.id) { mutableStateOf(post.channel.name.orEmpty()) }
    var content by remember(post.channel.id) { mutableStateOf(post.starter?.content.orEmpty()) }
    var selected by remember(post.channel.id) { mutableStateOf(post.tagIds.toSet()) }
    var selectedFiles by remember(post.channel.id) { mutableStateOf<List<PlatformFile>>(emptyList()) }
    val existingAttachmentCount = post.starter?.attachments.orEmpty().size.coerceAtMost(10)
    val availableAttachmentSlots = (10 - existingAttachmentCount).coerceAtLeast(0)
    val filePicker = rememberFilePickerLauncher(
        type = FileKitType.File(),
        mode = FileKitMode.Multiple(maxItems = 10),
    ) { files ->
        selectedFiles = (selectedFiles + files.orEmpty()).take(availableAttachmentSlots)
    }

    Dialog(
        onDismissRequest = onDismiss,
        properties = DialogProperties(usePlatformDefaultWidth = false),
    ) {
        androidx.compose.material3.Surface(
            modifier = Modifier.fillMaxSize(),
            color = MaterialTheme.colorScheme.background,
        ) {
            Column(
                modifier = Modifier.fillMaxSize().padding(horizontal = 18.dp, vertical = 12.dp),
                verticalArrangement = Arrangement.spacedBy(14.dp),
            ) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    IconButton(onClick = onDismiss, enabled = !busy) {
                        Icon(StoatIcons.Back.painter(), contentDescription = "Cerrar")
                    }
                    Column(Modifier.weight(1f)) {
                        Text("Editar publicación", style = MaterialTheme.typography.titleMedium)
                        Text(
                            "Actualiza el título, el contenido y las etiquetas.",
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
                OutlinedTextField(
                    value = title,
                    onValueChange = { title = it.take(100) },
                    modifier = Modifier.fillMaxWidth(),
                    placeholder = { Text("Título") },
                    supportingText = { Text(title.length.toString() + "/100") },
                    singleLine = true,
                    enabled = !busy,
                )
                OutlinedTextField(
                    value = content,
                    onValueChange = { content = it.take(2000) },
                    modifier = Modifier.fillMaxWidth().weight(1f),
                    placeholder = { Text("Escribir un mensaje...") },
                    minLines = 5,
                    maxLines = 12,
                    enabled = !busy,
                )
                if (tags.isNotEmpty()) {
                    Text("Etiquetas (${selected.size}/5)", style = MaterialTheme.typography.titleSmall)
                    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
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
                }
                Text(
                    if (existingAttachmentCount > 0)
                        "Los archivos actuales se conservan. Puedes añadir $availableAttachmentSlots archivos más."
                    else
                        "Puedes adjuntar imágenes, vídeos y otros archivos a esta publicación (máximo 10).",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                if (selectedFiles.isNotEmpty()) {
                    Text("Adjuntos (${existingAttachmentCount + selectedFiles.size}/10)", style = MaterialTheme.typography.titleSmall)
                    Column(
                        modifier = Modifier.fillMaxWidth().heightIn(max = 120.dp).verticalScroll(rememberScrollState()),
                        verticalArrangement = Arrangement.spacedBy(4.dp),
                    ) {
                        selectedFiles.forEachIndexed { index, file ->
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Text(
                                    file.name,
                                    modifier = Modifier.weight(1f),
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
                        enabled = !busy && selectedFiles.size < availableAttachmentSlots,
                    ) {
                        Text("＋ Adjuntar archivos")
                    }
                    Spacer(Modifier.weight(1f))
                    Button(
                        enabled = !busy && title.isNotBlank() && (!requireTag || selected.isNotEmpty()),
                        onClick = { onSave(title.trim(), content.trim(), selected.toList(), selectedFiles) },
                    ) {
                        if (busy) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                        else Text("Guardar cambios")
                    }
                }
            }
        }
    }
}

'''
screen_source = read(screen)
if "private fun ForumEditPostDialog(" not in screen_source:
    insert_before = "@Composable\nprivate fun ForumSettingsDialog("
    if screen_source.count(insert_before) != 1:
        raise SystemExit("Could not find forum settings dialog insertion point.")
    screen_source = screen_source.replace(insert_before, edit_dialog + insert_before, 1)
    write(screen, screen_source)


# Editing a forum starter must append new attachments to the original post message,
# not create a second reply. Keep the existing starter attachments intact.
message_api = "core/api/src/commonMain/kotlin/chat/stoat/api/routes/channel/Channel.kt"
replace_once(
    message_api,
    """data class EditMessageBody(
    val content: String?
)""",
    """data class EditMessageBody(
    val content: String?,
    val attachments: List<String>? = null,
)""",
    "support attachment IDs in the message edit body",
)
replace_once(
    message_api,
    """suspend fun editMessage(channelId: String, messageId: String, newContent: String? = null) {""",
    """suspend fun editMessage(
    channelId: String,
    messageId: String,
    newContent: String? = null,
    attachments: List<String>? = null,
) {""",
    "accept attachments when editing a message",
)
replace_once(
    message_api,
    """            EditMessageBody(
                content = newContent
            )""",
    """            EditMessageBody(
                content = newContent,
                attachments = attachments,
            )""",
    "serialize edited message attachments",
)

print("Forum posts now support owner editing, deletion, and image replies that become list/gallery thumbnails.")
