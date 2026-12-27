from pathlib import Path

ROOT = Path("for-android")


def read(relative_path: str) -> str:
    return (ROOT / relative_path).read_text(encoding="utf-8")


def write(relative_path: str, source: str) -> None:
    (ROOT / relative_path).write_text(source, encoding="utf-8")


def replace_once(relative_path: str, old: str, new: str, label: str) -> None:
    source = read(relative_path)
    if new:
        if new in source:
            return
    elif old not in source:
        return
    count = source.count(old)
    if count != 1:
        raise SystemExit(
            f"Expected one patch point for {label} in {relative_path}, found {count}."
        )
    write(relative_path, source.replace(old, new, 1))


def replace_block(relative_path: str, start_marker: str, end_marker: str, replacement: str, label: str) -> None:
    source = read(relative_path)
    if replacement.rstrip() in source:
        return
    if source.count(start_marker) != 1:
        raise SystemExit(f"Expected one start marker for {label} in {relative_path}.")
    start = source.index(start_marker)
    end = source.find(end_marker, start + len(start_marker))
    if end < 0:
        raise SystemExit(f"Could not find end marker for {label} in {relative_path}.")
    source = source[:start] + replacement.rstrip() + source[end:]
    write(relative_path, source)


def add_import(relative_path: str, package_line: str, import_line: str) -> None:
    source = read(relative_path)
    if import_line in source:
        return

    # Insert after the complete top-level import block. Do not assume there is
    # an extra blank line after the package declaration: some patched Stoat
    # files have only a single newline there, which previously glued two
    # imports together and made Kotlin parse later imports as declarations.
    lines = source.splitlines(keepends=True)
    package_index = next(
        (i for i, line in enumerate(lines) if line.rstrip("\r\n") == package_line.rstrip("\r\n")),
        None,
    )
    if package_index is None:
        raise SystemExit(f"Could not find package line in {relative_path}.")

    insert_at = package_index + 1
    while insert_at < len(lines) and not lines[insert_at].strip():
        insert_at += 1
    while insert_at < len(lines) and lines[insert_at].lstrip().startswith("import "):
        insert_at += 1

    newline = "\r\n" if any(line.endswith("\r\n") for line in lines) else "\n"
    lines.insert(insert_at, import_line + newline)
    write(relative_path, "".join(lines))


# ---------------------------------------------------------------------------
# Fast swipe-to-reply: the previous 450 px threshold was too large on phones.
# Remove the per-message size state and let the overlay match the measured row.
# ---------------------------------------------------------------------------
regular = "shared/src/commonMain/kotlin/chat/stoat/composables/screens/chat/atoms/RegularMessage.kt"
replace_once(
    regular,
    "const val SWIPE_TO_REPLY_THRESHOLD = -450f",
    "const val SWIPE_TO_REPLY_THRESHOLD = -112f",
    "shorten swipe-to-reply gesture distance",
)
add_import(
    regular,
    "package chat.stoat.composables.screens.chat.atoms\n",
    "import androidx.compose.foundation.layout.fillMaxSize",
)
replace_once(
    regular,
    "    var messageHeight by remember { mutableIntStateOf(0) }\n",
    "",
    "remove redundant measured message-height state",
)
replace_once(
    regular,
    """                .onSizeChanged {
                    // FIXME:
                    // This whole onSizeChanged pattern is, technically a workaround. LazyColumn
                    // doesn't support the usual idiomatic ways to make an item as tall as the
                    // tallest item in the row (intrinsic sizing; fill parent etc.)
                    // This workaround may bite us performance-wise!
                    if (messageHeight != it.height) messageHeight = it.height
                }
""",
    "",
    "remove per-row size-change recomposition",
)
old_indicator = """        with(LocalDensity.current) {
            val msgHeightAsDp = messageHeight.toDp()
            BoxWithConstraints(Modifier.height(msgHeightAsDp)) {
                Row(
                    Modifier
                        .height(msgHeightAsDp)
                        .requiredHeightIn(max = msgHeightAsDp) // must not cause message to be taller
                        .offset(
                            x = with(LocalDensity.current) {
                                maxWidth - abs(
                                    animOffsetX
                                ).toDp()
                            }
                        )
                        .background(indicatorBackground)
                        .fillMaxWidth()
                        .padding(start = 16.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(
                        8.dp,
                        Alignment.Start
                    )
                ) {
                    Icon(
                        painter = StoatIcons.Reply.painter(),
                        contentDescription = null,
                        modifier = Modifier.size(
                            min(
                                msgHeightAsDp - 4.dp,
                                24.dp
                            )
                        ),
                        tint = indicatorForeground
                    )
                    AnimatedContent(
                        targetState = canReleaseToSend,
                        transitionSpec = {
                            fadeIn(animationSpec = spring()) togetherWith
                                    fadeOut(animationSpec = spring())
                        },
                        label = "Swipe to Reply indicator label"
                    ) {
                        Text(
                            when (it) {
                                true -> stringResource(
                                    Res.string.swipe_to_reply_release
                                )

                                else -> stringResource(
                                    Res.string.swipe_to_reply_keep_swiping
                                )
                            },
                            color = indicatorForeground,
                            modifier = Modifier.fillMaxWidth()
                        )
                    }
                }
            }
        }
"""
new_indicator = """        BoxWithConstraints(Modifier.fillMaxSize()) {
            val indicatorHeight = maxHeight
            Row(
                Modifier
                    .fillMaxSize()
                    .offset(
                        x = with(LocalDensity.current) {
                            maxWidth - abs(animOffsetX).toDp()
                        }
                    )
                    .background(indicatorBackground)
                    .padding(start = 16.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.Start)
            ) {
                Icon(
                    painter = StoatIcons.Reply.painter(),
                    contentDescription = null,
                    modifier = Modifier.size(min(indicatorHeight - 4.dp, 24.dp)),
                    tint = indicatorForeground
                )
                AnimatedContent(
                    targetState = canReleaseToSend,
                    transitionSpec = {
                        fadeIn(animationSpec = spring()) togetherWith
                            fadeOut(animationSpec = spring())
                    },
                    label = "Swipe to Reply indicator label"
                ) {
                    Text(
                        when (it) {
                            true -> stringResource(Res.string.swipe_to_reply_release)
                            else -> stringResource(Res.string.swipe_to_reply_keep_swiping)
                        },
                        color = indicatorForeground,
                        modifier = Modifier.fillMaxWidth()
                    )
                }
            }
        }
"""
replace_once(regular, old_indicator, new_indicator, "measure swipe indicator from its parent row")

# ---------------------------------------------------------------------------
# Inline image previews: use a safe aspect-ratio fallback when old files do
# not have dimensions. MIME metadata is attached by the API below.
# ---------------------------------------------------------------------------
attachment_file = "shared/src/commonMain/kotlin/chat/stoat/composables/chat/MessageAttachment.kt"
new_image_attachment = """@Composable
fun ImageAttachment(attachment: AutumnResource) {
    val url = "$STOAT_FILES/attachments/" + attachment.id + "/" + (attachment.filename ?: "")
    var spoilerShown by remember { mutableStateOf(false) }
    val isSpoiler = attachment.filename?.startsWith("SPOILER_") == true
    val imageWidth = attachment.metadata?.width?.toInt()?.takeIf { it > 0 }
    val imageHeight = attachment.metadata?.height?.toInt()?.takeIf { it > 0 }
    val imageAspectRatio = if (imageWidth != null && imageHeight != null) {
        (imageWidth.toFloat() / imageHeight.toFloat()).coerceIn(0.45f, 2.4f)
    } else {
        4f / 3f
    }

    val previewModifier = Modifier
        .fillMaxWidth()
        .aspectRatio(imageAspectRatio)
        .clip(MaterialTheme.shapes.medium)

    Box {
        RemoteImage(
            url = url,
            contentScale = ContentScale.Fit,
            modifier = previewModifier,
            description = attachment.filename ?: "Image",
            blurred = isSpoiler && !spoilerShown
        )
        if (isSpoiler && !spoilerShown) {
            Box(
                modifier = previewModifier
                    .clickable { spoilerShown = true }
                    .background(MaterialTheme.colorScheme.surfaceContainer.copy(alpha = 0.78f)),
                contentAlignment = Alignment.Center
            ) {
                Box(
                    modifier = Modifier
                        .clip(MaterialTheme.shapes.medium)
                        .background(MaterialTheme.colorScheme.surfaceContainerHigh)
                        .padding(8.dp)
                ) {
                    Text(stringResource(Res.string.attachment_spoiler))
                }
            }
        }
    }
}

"""
replace_block(
    attachment_file,
    "@Composable\nfun ImageAttachment(attachment: AutumnResource) {",
    "\n@Composable\nfun VideoPlayButton()",
    new_image_attachment,
    "make image previews responsive and safe without dimensions",
)

# ---------------------------------------------------------------------------
# Role icon tap: cache the highest-role calculation per message identity and
# open a small name popup when the role artwork is tapped, like Discord.
# ---------------------------------------------------------------------------
message_file = "shared/src/commonMain/kotlin/chat/stoat/composables/chat/Message.kt"
add_import(message_file, "package chat.stoat.composables.chat\n", "import chat.stoat.internals.DuperPerformanceSettings")
replace_once(
    message_file,
    "    Column(modifier.animateContentSize()) {\n",
    """    Column(
        modifier.then(
            if (DuperPerformanceSettings.isLowEndDevice) Modifier else Modifier.animateContentSize()
        )
    ) {
""",
    "skip per-message size animations on low-RAM devices",
)
add_import(message_file, "package chat.stoat.composables.chat\n", "import androidx.compose.material3.DropdownMenu")
add_import(message_file, "package chat.stoat.composables.chat\n", "import androidx.compose.material3.DropdownMenuItem")
add_import(message_file, "package chat.stoat.composables.chat\n", "import chat.stoat.core.model.schemas.Role")

new_role_helpers = """@Composable
fun authorRole(message: MessageSchema): Role? {
    val serverId = StoatAPI.channelCache[message.channel]?.server ?: return null
    val authorId = message.author ?: return null
    val serverRoles = StoatAPI.serverCache[serverId]?.roles
    val memberRoles = StoatAPI.members.getMember(serverId, authorId)?.roles
    return remember(serverId, authorId, serverRoles, memberRoles) {
        Roles.resolveHighestRole(serverId, authorId)
    }
}

@Composable
fun authorColour(message: MessageSchema, highestRole: Role?): Brush {
    if (message.masquerade?.colour != null) {
        return BrushCompat.parseColour(message.masquerade!!.colour!!)
    }

    return highestRole?.colour?.let { BrushCompat.parseColour(it) }
        ?: Brush.solidColor(LocalContentColor.current)
}

@Composable
fun authorColour(message: MessageSchema): Brush =
    authorColour(message, authorRole(message))
"""
replace_block(
    message_file,
    "@Composable\nfun authorColour(message: MessageSchema): Brush {",
    "\n@Composable\nfun authorRoleIcon(message: MessageSchema): AutumnResource? {",
    new_role_helpers,
    "memoize author highest-role lookup without removing adjacent author helpers",
)
replace_once(
    message_file,
    "                            Row(verticalAlignment = Alignment.CenterVertically) {\n                                Text(\n",
    "                            Row(verticalAlignment = Alignment.CenterVertically) {\n                                val roleForMessage = authorRole(message)\n                                Text(\n",
    "resolve one author role for name colour and icon",
)
replace_once(
    message_file,
    "                                        brush = authorColour(message)\n",
    "                                        brush = authorColour(message, roleForMessage)\n",
    "reuse cached role colour",
)
old_role_icon = """                                val roleIcon = authorRoleIcon(message)
                                if (roleIcon != null) {
                                    Spacer(modifier = Modifier.width(4.dp))

                                    RemoteImage(
                                        url = "$STOAT_FILES/icons/" + roleIcon.id,
                                        contentScale = ContentScale.Fit,
                                        description = null,
                                        modifier = Modifier
                                            .size(16.dp)
                                    )
                                }
"""
new_role_icon = """                                val roleIcon = roleForMessage?.icon
                                val roleName = roleForMessage?.name?.takeIf { it.isNotBlank() }
                                val roleAccent = roleForMessage?.colour?.let { BrushCompat.parseColour(it) }
                                    ?: Brush.solidColor(MaterialTheme.colorScheme.primary)
                                var showRoleName by remember(roleIcon?.id, roleName) {
                                    mutableStateOf(false)
                                }
                                if (roleIcon != null) {
                                    Spacer(modifier = Modifier.width(4.dp))
                                    Box {
                                        Box(
                                            modifier = Modifier
                                                .size(22.dp)
                                                .clip(MaterialTheme.shapes.small)
                                                .background(MaterialTheme.colorScheme.surfaceContainer)
                                                .clickable { showRoleName = !showRoleName },
                                            contentAlignment = Alignment.Center
                                        ) {
                                            RemoteImage(
                                                url = "$STOAT_FILES/icons/" + roleIcon.id,
                                                contentScale = ContentScale.Fit,
                                                description = roleName ?: "Role",
                                                modifier = Modifier.size(18.dp)
                                            )
                                        }
                                        DropdownMenu(
                                            expanded = showRoleName,
                                            onDismissRequest = { showRoleName = false },
                                            modifier = Modifier.width(220.dp)
                                        ) {
                                            Column(
                                                modifier = Modifier
                                                    .fillMaxWidth()
                                                    .padding(horizontal = 14.dp, vertical = 12.dp),
                                                verticalArrangement = Arrangement.spacedBy(10.dp)
                                            ) {
                                                Row(
                                                    verticalAlignment = Alignment.CenterVertically,
                                                    horizontalArrangement = Arrangement.spacedBy(10.dp)
                                                ) {
                                                    Box(
                                                        modifier = Modifier
                                                            .size(38.dp)
                                                            .clip(MaterialTheme.shapes.medium)
                                                            .background(MaterialTheme.colorScheme.surfaceContainerHigh),
                                                        contentAlignment = Alignment.Center
                                                    ) {
                                                        RemoteImage(
                                                            url = "$STOAT_FILES/icons/" + roleIcon.id,
                                                            contentScale = ContentScale.Fit,
                                                            description = roleName ?: "Role",
                                                            modifier = Modifier.size(26.dp)
                                                        )
                                                    }
                                                    Column(
                                                        modifier = Modifier.weight(1f),
                                                        verticalArrangement = Arrangement.spacedBy(3.dp)
                                                    ) {
                                                        Text(
                                                            "ROL DEL SERVIDOR",
                                                            style = MaterialTheme.typography.labelSmall,
                                                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                                                            fontWeight = FontWeight.SemiBold
                                                        )
                                                        Text(
                                                            roleName ?: "Rol",
                                                            style = MaterialTheme.typography.titleSmall,
                                                            color = MaterialTheme.colorScheme.onSurface,
                                                            fontWeight = FontWeight.Bold,
                                                            maxLines = 2,
                                                            overflow = TextOverflow.Ellipsis
                                                        )
                                                    }
                                                }
                                                Box(
                                                    modifier = Modifier
                                                        .fillMaxWidth()
                                                        .height(1.dp)
                                                        .background(MaterialTheme.colorScheme.outlineVariant)
                                                )
                                                Row(
                                                    verticalAlignment = Alignment.CenterVertically,
                                                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                                                ) {
                                                    Box(
                                                        modifier = Modifier
                                                            .size(8.dp)
                                                            .clip(MaterialTheme.shapes.small)
                                                            .background(roleAccent)
                                                    )
                                                    Text(
                                                        "Rol asignado al miembro",
                                                        style = MaterialTheme.typography.labelMedium,
                                                        color = MaterialTheme.colorScheme.onSurfaceVariant
                                                    )
                                                }
                                            }
                                        }
                                    }
                                }
"""

source = read(message_file)
if old_role_icon in source:
    source = source.replace(old_role_icon, new_role_icon, 1)
else:
    # Upstream overlays may reformat the role icon block. Replace the whole
    # short region immediately before message badges rather than relying on
    # whitespace in the original source.
    badges_marker = "InlineBadges("
    badges_position = source.find(badges_marker)
    icon_position = source.find("STOAT_FILES/icons/", 0, badges_position)
    role_start = max(
        source.rfind("val roleIcon", 0, icon_position),
        source.rfind("authorRoleIcon(message)", 0, icon_position),
    )
    if badges_position < 0 or icon_position < 0 or role_start < 0:
        start = max(0, source.find("Row(verticalAlignment = Alignment.CenterVertically)", source.find("authorColour(message, roleForMessage)")) - 500)
        raise SystemExit(
            "Could not identify the transformed role icon block. Context:\\n" +
            source[start:start + 1600]
        )
    # Use actual line boundaries and guard the package/import header. This
    # fallback must never prepend composable code before the Kotlin package.
    start = source.rfind("\n", 0, role_start) + 1
    end = source.rfind("\n", 0, badges_position) + 1
    package_marker = "package chat.stoat.composables.chat"
    if (
        source.splitlines()[0].strip() != package_marker
        or start <= source.find("\nimport ")
        or end <= start
        or "InlineBadges(" not in source[end:]
    ):
        raise SystemExit("Role icon fallback boundaries are unsafe; refusing to rewrite Message.kt.")
    source = source[:start] + new_role_icon + source[end:]
    if (
        source.splitlines()[0].strip() != package_marker
        or source.count("val roleIcon = roleForMessage?.icon") != 1
    ):
        raise SystemExit("Role icon fallback damaged the Message.kt header or generated duplicate code.")
write(message_file, source)

# ---------------------------------------------------------------------------
# Poll card: Discord-inspired answer rows, selection controls, live result
# bars, clear status, and Vote / Show results actions.
# ---------------------------------------------------------------------------
embed_file = "shared/src/commonMain/kotlin/chat/stoat/composables/chat/Embed.kt"
for import_line in [
    "import androidx.compose.foundation.border",
    "import androidx.compose.foundation.layout.Box",
    "import androidx.compose.foundation.layout.fillMaxHeight",
    "import androidx.compose.foundation.layout.fillMaxSize",
    "import androidx.compose.foundation.shape.CircleShape",
    "import androidx.compose.material3.Button",
]:
    add_import(embed_file, "package chat.stoat.composables.chat\n", import_line)

discord_poll_card = """@Composable
fun PollCard(
    poll: MessagePoll,
    canEnd: Boolean,
    onVote: suspend (String) -> MessagePoll,
    onRemoveVote: suspend (String) -> MessagePoll,
    onEnd: suspend () -> MessagePoll,
) {
    val scope = rememberCoroutineScope()
    var currentPoll by remember(poll.id) { mutableStateOf(poll) }
    var selectedOptionIds by remember(poll.id) { mutableStateOf(poll.myVotes.toSet()) }
    var isBusy by remember(poll.id) { mutableStateOf(false) }
    var showResults by remember(poll.id) {
        mutableStateOf(poll.isClosed || poll.myVotes.isNotEmpty())
    }
    var errorText by remember(poll.id) { mutableStateOf<String?>(null) }

    LaunchedEffect(poll) {
        if (poll.id == currentPoll.id && !isBusy &&
            poll.totalVotes >= currentPoll.totalVotes
        ) {
            currentPoll = poll
            selectedOptionIds = poll.myVotes.toSet()
            if (poll.isClosed || poll.myVotes.isNotEmpty()) showResults = true
        }
    }

    fun submitVote() {
        if (isBusy || currentPoll.isClosed) return
        val previous = currentPoll.myVotes.toSet()
        val next = selectedOptionIds
        if (previous == next) {
            if (previous.isNotEmpty()) showResults = true
            return
        }

        scope.launch {
            isBusy = true
            errorText = null
            try {
                var updated = currentPoll
                (previous - next).forEach { optionId ->
                    updated = onRemoveVote(optionId)
                }
                (next - previous).forEach { optionId ->
                    updated = onVote(optionId)
                }
                currentPoll = updated
                selectedOptionIds = updated.myVotes.toSet()
                showResults = true
            } catch (e: Exception) {
                errorText = e.message ?: "No se pudo actualizar la encuesta."
            } finally {
                isBusy = false
            }
        }
    }

    fun finishPoll() {
        if (isBusy || currentPoll.isClosed) return
        scope.launch {
            isBusy = true
            errorText = null
            try {
                currentPoll = onEnd()
                showResults = true
            } catch (e: Exception) {
                errorText = e.message ?: "No se pudo cerrar la encuesta."
            } finally {
                isBusy = false
            }
        }
    }

    val resultsVisible = showResults || currentPoll.isClosed
    val previousVotes = currentPoll.myVotes.toSet()
    val voteChanged = selectedOptionIds != previousVotes

    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(12.dp))
            .background(MaterialTheme.colorScheme.surfaceContainer)
            .border(
                width = 1.dp,
                color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.65f),
                shape = RoundedCornerShape(12.dp),
            )
            .padding(14.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Text(
                text = "ENCUESTA",
                color = MaterialTheme.colorScheme.primary,
                style = MaterialTheme.typography.labelMedium,
                fontWeight = FontWeight.Bold,
            )
            Spacer(Modifier.weight(1f))
            Text(
                text = if (currentPoll.allowMultiselect) "Varias respuestas" else "Una respuesta",
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                style = MaterialTheme.typography.labelSmall,
            )
        }

        Text(
            text = currentPoll.question,
            color = MaterialTheme.colorScheme.onSurface,
            style = MaterialTheme.typography.titleMedium,
            fontWeight = FontWeight.Bold,
        )

        currentPoll.options.sortedBy { it.position }.forEach { option ->
            val selected = option.id in selectedOptionIds
            val percentage = if (currentPoll.totalVotes > 0) {
                (option.votes.toFloat() / currentPoll.totalVotes.toFloat()).coerceIn(0f, 1f)
            } else {
                0f
            }
            val percentLabel = (percentage * 100).toInt()

            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(9.dp))
                    .background(
                        if (selected) MaterialTheme.colorScheme.primary.copy(alpha = 0.10f)
                        else MaterialTheme.colorScheme.surfaceContainerHigh
                    )
                    .border(
                        width = 1.dp,
                        color = if (selected) MaterialTheme.colorScheme.primary.copy(alpha = 0.7f)
                        else MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.55f),
                        shape = RoundedCornerShape(9.dp),
                    )
                    .clickable(enabled = !currentPoll.isClosed && !isBusy) {
                        selectedOptionIds = if (currentPoll.allowMultiselect) {
                            if (selected) selectedOptionIds - option.id
                            else selectedOptionIds + option.id
                        } else {
                            if (selected) emptySet() else setOf(option.id)
                        }
                    }
                    .padding(horizontal = 12.dp, vertical = 10.dp),
                verticalArrangement = Arrangement.spacedBy(7.dp),
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(9.dp),
                ) {
                    Box(
                        modifier = Modifier
                            .size(18.dp)
                            .clip(CircleShape)
                            .border(
                                1.5.dp,
                                if (selected) MaterialTheme.colorScheme.primary
                                else MaterialTheme.colorScheme.outline,
                                CircleShape,
                            )
                            .background(
                                if (selected) MaterialTheme.colorScheme.primary
                                else MaterialTheme.colorScheme.surface,
                            ),
                        contentAlignment = Alignment.Center,
                    ) {
                        if (selected) {
                            Text(
                                text = "✓",
                                color = MaterialTheme.colorScheme.onPrimary,
                                style = MaterialTheme.typography.labelSmall,
                                fontWeight = FontWeight.Bold,
                            )
                        }
                    }

                    Text(
                        text = option.text,
                        modifier = Modifier.weight(1f),
                        color = MaterialTheme.colorScheme.onSurface,
                        style = MaterialTheme.typography.bodyMedium,
                    )

                    if (resultsVisible) {
                        Text(
                            text = "$percentLabel%",
                            color = if (selected) MaterialTheme.colorScheme.primary
                            else MaterialTheme.colorScheme.onSurfaceVariant,
                            style = MaterialTheme.typography.labelMedium,
                            fontWeight = FontWeight.SemiBold,
                        )
                    }
                }

                if (resultsVisible) {
                    Box(
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(6.dp)
                            .clip(RoundedCornerShape(50))
                            .background(MaterialTheme.colorScheme.surfaceVariant),
                    ) {
                        if (percentage > 0f) {
                            Box(
                                modifier = Modifier
                                    .fillMaxWidth(percentage)
                                    .fillMaxHeight()
                                    .background(
                                        if (selected) MaterialTheme.colorScheme.primary
                                        else MaterialTheme.colorScheme.secondary,
                                    ),
                            )
                        }
                    }
                    Text(
                        text = option.votes.toString() + " votos",
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        style = MaterialTheme.typography.labelSmall,
                    )
                }
            }
        }

        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            Text(
                text = currentPoll.totalVotes.toString() + " votos",
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                style = MaterialTheme.typography.labelSmall,
            )
            Text("·", color = MaterialTheme.colorScheme.onSurfaceVariant)
            Text(
                text = if (currentPoll.isClosed) "Encuesta cerrada" else "Encuesta abierta",
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                style = MaterialTheme.typography.labelSmall,
            )
            Spacer(Modifier.weight(1f))
        }

        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            TextButton(
                enabled = !isBusy,
                onClick = { showResults = !showResults },
            ) {
                Text(if (resultsVisible) "Ocultar resultados" else "Mostrar resultados")
            }
            if (canEnd && !currentPoll.isClosed) {
                TextButton(
                    enabled = !isBusy,
                    onClick = { finishPoll() },
                ) {
                    Text("Finalizar")
                }
            }
            Spacer(Modifier.weight(1f))
            Button(
                enabled = !isBusy && !currentPoll.isClosed &&
                    (voteChanged || currentPoll.myVotes.isNotEmpty()),
                onClick = { submitVote() },
            ) {
                Text(if (currentPoll.myVotes.isEmpty()) "Votar" else "Actualizar voto")
            }
        }

        if (isBusy) {
            Text(
                text = "Guardando voto…",
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                style = MaterialTheme.typography.labelSmall,
            )
        }
        errorText?.let {
            Text(
                text = it,
                color = MaterialTheme.colorScheme.error,
                style = MaterialTheme.typography.bodySmall,
            )
        }
    }
}

"""
replace_block(
    embed_file,
    "@Composable\nfun PollCard(",
    "\n@Composable\nfun Embed(",
    discord_poll_card,
    "replace basic poll placeholder with Discord-style voting card",
)

# ---------------------------------------------------------------------------
# FCM profile pictures: the server now sends a short-lived Storage signed URL.
# A missing/expired URL falls back to the sender's initials instead of dropping
# the entire notification.
# ---------------------------------------------------------------------------
handler_file = "app/src/main/java/chat/stoat/c2dm/HandlerService.kt"
# Push avatar fallback is already implemented by apply-composer-notifications.py.

print("Duper chat polish applied: shorter swipe reply, lighter row measurement, inline image previews, role-name popups, Discord-style polls, and notification avatar fallback.")
