from pathlib import Path

ROOT = Path("for-android")


def read(relative_path: str) -> str:
    return (ROOT / relative_path).read_text(encoding="utf-8")


def write(relative_path: str, content: str) -> None:
    path = ROOT / relative_path
    path.write_text(content, encoding="utf-8")


def replace_once(relative_path: str, old: str, new: str, label: str) -> None:
    source = read(relative_path)
    if new and new in source:
        return
    count = source.count(old)
    if count == 0 and not new:
        return
    if count != 1:
        raise SystemExit(f"Expected one patch point for {label} in {relative_path}, found {count}.")
    write(relative_path, source.replace(old, new, 1))


def replace_region(relative_path: str, start_marker: str, end_marker: str, replacement: str, label: str) -> None:
    source = read(relative_path)
    if replacement and replacement in source:
        return
    start = source.find(start_marker)
    if start < 0:
        if not replacement:
            return
        raise SystemExit(f"Could not find start of {label} in {relative_path}.")
    if source.find(start_marker, start + len(start_marker)) >= 0:
        raise SystemExit(f"Found multiple starts for {label} in {relative_path}.")
    end = source.find(end_marker, start + len(start_marker))
    if end < 0:
        raise SystemExit(f"Could not find end of {label} in {relative_path}.")
    write(relative_path, source[:start] + replacement + source[end:])


def add_import(relative_path: str, package_line: str, import_line: str) -> None:
    source = read(relative_path)
    if import_line in source:
        return
    if package_line not in source:
        raise SystemExit(f"Could not find package declaration in {relative_path}.")
    write(relative_path, source.replace(package_line, package_line + import_line, 1))


# Existing poll models, REST routes, cards and realtime updates are supplied by
# apply-runtime-fixes.py. This patch repairs the poll composer and its UX only.

field = "shared/src/commonMain/kotlin/chat/stoat/composables/chat/MessageField.kt"
replace_once(
    field,
    "    onCreatePoll: (String, List<String>, Boolean, Int) -> Unit = { _, _, _, _ -> },\n",
    "",
    "remove the poll callback from the regular message field",
)
replace_once(
    field,
    """    var isPollDialogOpen by remember { mutableStateOf(false) }
    var pollQuestion by remember { mutableStateOf("") }
    val pollOptions = remember { mutableStateListOf("", "") }
    var pollAllowMultiselect by remember { mutableStateOf(false) }
    var pollDurationHours by remember { mutableStateOf(24) }
""",
    "",
    "remove duplicate poll form state",
)
replace_region(
    field,
    "    if (isPollDialogOpen) {",
    "    val messageFieldShape = RoundedCornerShape(28.dp)",
    "",
    "move the poll dialog out of the text composer",
)
replace_once(
    field,
    "    if (isPollDialogOpen) {\n",
    "",
    "remove leftover poll dialog condition after the embed builder patch",
)
replace_once(
    field,
    """                    AnimatedVisibility(visible = !editMode && !disabled) {
                        Text(
                            text = "📊",
                            modifier = Modifier
                                .size(32.dp)
                                .clip(CircleShape)
                                .clickable(enabled = !isRecordingVoiceMessage) {
                                    focusManager.clearFocus()
                                    isPollDialogOpen = true
                                }
                                .padding(4.dp),
                            style = MaterialTheme.typography.bodyLarge,
                        )
                    }

""",
    "",
    "remove standalone chart emoji next to send",
)

dialog = "shared/src/commonMain/kotlin/chat/stoat/composables/chat/PollComposerDialog.kt"
dialog_content = "package chat.stoat.composables.chat\n\nimport androidx.compose.foundation.layout.Arrangement\nimport androidx.compose.foundation.layout.Column\nimport androidx.compose.foundation.layout.Row\nimport androidx.compose.foundation.layout.fillMaxWidth\nimport androidx.compose.foundation.layout.heightIn\nimport androidx.compose.foundation.layout.padding\nimport androidx.compose.foundation.rememberScrollState\nimport androidx.compose.foundation.verticalScroll\nimport androidx.compose.material3.AlertDialog\nimport androidx.compose.material3.Button\nimport androidx.compose.material3.Checkbox\nimport androidx.compose.material3.CircularProgressIndicator\nimport androidx.compose.material3.DropdownMenu\nimport androidx.compose.material3.DropdownMenuItem\nimport androidx.compose.material3.MaterialTheme\nimport androidx.compose.material3.OutlinedTextField\nimport androidx.compose.material3.Text\nimport androidx.compose.material3.TextButton\nimport androidx.compose.runtime.Composable\nimport androidx.compose.runtime.getValue\nimport androidx.compose.runtime.mutableStateListOf\nimport androidx.compose.runtime.mutableStateOf\nimport androidx.compose.runtime.remember\nimport androidx.compose.runtime.rememberCoroutineScope\nimport androidx.compose.runtime.setValue\nimport androidx.compose.ui.Alignment\nimport androidx.compose.ui.Modifier\nimport androidx.compose.ui.unit.dp\nimport kotlinx.coroutines.launch\n\n@Composable\nfun PollComposerDialog(\n    onDismissRequest: () -> Unit,\n    onCreate: suspend (String, List<String>, Boolean, Int) -> Unit,\n) {\n    var question by remember { mutableStateOf(\"\") }\n    val options = remember { mutableStateListOf(\"\", \"\") }\n    var allowMultiselect by remember { mutableStateOf(false) }\n    var durationHours by remember { mutableStateOf(24) }\n    var durationMenuExpanded by remember { mutableStateOf(false) }\n    var submitting by remember { mutableStateOf(false) }\n    var errorText by remember { mutableStateOf<String?>(null) }\n    val scope = rememberCoroutineScope()\n\n    val cleanOptions = options.map { it.trim() }\n    val isValid = question.trim().isNotEmpty() &&\n        question.trim().length <= 300 &&\n        cleanOptions.size in 2..10 &&\n        cleanOptions.all { it.isNotEmpty() && it.length <= 55 } &&\n        cleanOptions.map { it.lowercase() }.distinct().size == cleanOptions.size\n\n    AlertDialog(\n        onDismissRequest = { if (!submitting) onDismissRequest() },\n        title = { Text(\"Crear encuesta\") },\n        text = {\n            Column(\n                modifier = Modifier\n                    .fillMaxWidth()\n                    .heightIn(max = 540.dp)\n                    .verticalScroll(rememberScrollState())\n                    .padding(vertical = 4.dp),\n                verticalArrangement = Arrangement.spacedBy(10.dp),\n            ) {\n                OutlinedTextField(\n                    value = question,\n                    onValueChange = { question = it.take(300) },\n                    modifier = Modifier.fillMaxWidth(),\n                    label = { Text(\"Pregunta\") },\n                    supportingText = { Text(question.length.toString() + \"/300\") },\n                    maxLines = 3,\n                    enabled = !submitting,\n                )\n                options.forEachIndexed { index, option ->\n                    Row(\n                        verticalAlignment = Alignment.CenterVertically,\n                        horizontalArrangement = Arrangement.spacedBy(6.dp),\n                    ) {\n                        OutlinedTextField(\n                            value = option,\n                            onValueChange = { options[index] = it.take(55) },\n                            modifier = Modifier.weight(1f),\n                            label = { Text(\"Opción \" + (index + 1).toString()) },\n                            singleLine = true,\n                            enabled = !submitting,\n                        )\n                        if (options.size > 2) {\n                            TextButton(\n                                onClick = { options.removeAt(index) },\n                                enabled = !submitting,\n                            ) { Text(\"Quitar\") }\n                        }\n                    }\n                }\n                TextButton(\n                    onClick = { if (options.size < 10) options.add(\"\") },\n                    enabled = options.size < 10 && !submitting,\n                ) {\n                    Text(\"Añadir opción (\" + options.size.toString() + \"/10)\")\n                }\n                Row(verticalAlignment = Alignment.CenterVertically) {\n                    Checkbox(\n                        checked = allowMultiselect,\n                        onCheckedChange = { allowMultiselect = it },\n                        enabled = !submitting,\n                    )\n                    Text(\"Permitir elegir varias opciones\")\n                }\n                Row(\n                    verticalAlignment = Alignment.CenterVertically,\n                    horizontalArrangement = Arrangement.spacedBy(8.dp),\n                ) {\n                    Text(\"Finaliza en\")\n                    TextButton(\n                        onClick = { durationMenuExpanded = true },\n                        enabled = !submitting,\n                    ) {\n                        Text(\n                            when (durationHours) {\n                                1 -> \"1 hora\"\n                                4 -> \"4 horas\"\n                                8 -> \"8 horas\"\n                                72 -> \"3 días\"\n                                168 -> \"7 días\"\n                                else -> \"24 horas\"\n                            }\n                        )\n                    }\n                    DropdownMenu(\n                        expanded = durationMenuExpanded,\n                        onDismissRequest = { durationMenuExpanded = false },\n                    ) {\n                        listOf(\n                            1 to \"1 hora\",\n                            4 to \"4 horas\",\n                            8 to \"8 horas\",\n                            24 to \"24 horas\",\n                            72 to \"3 días\",\n                            168 to \"7 días\",\n                        ).forEach { (hours, label) ->\n                            DropdownMenuItem(\n                                text = { Text(label) },\n                                onClick = {\n                                    durationHours = hours\n                                    durationMenuExpanded = false\n                                },\n                            )\n                        }\n                    }\n                }\n                errorText?.let { error ->\n                    Text(\n                        text = error,\n                        color = MaterialTheme.colorScheme.error,\n                        style = MaterialTheme.typography.bodySmall,\n                    )\n                }\n            }\n        },\n        confirmButton = {\n            Button(\n                enabled = isValid && !submitting,\n                onClick = {\n                    submitting = true\n                    errorText = null\n                    scope.launch {\n                        try {\n                            onCreate(question.trim(), cleanOptions, allowMultiselect, durationHours)\n                            onDismissRequest()\n                        } catch (error: Exception) {\n                            errorText = error.message ?: \"No se pudo crear la encuesta. Comprueba tu conexión.\"\n                        } finally {\n                            submitting = false\n                        }\n                    }\n                },\n            ) {\n                if (submitting) CircularProgressIndicator()\n                else Text(\"Publicar\")\n            }\n        },\n        dismissButton = {\n            TextButton(onClick = onDismissRequest, enabled = !submitting) {\n                Text(\"Cancelar\")\n            }\n        },\n    )\n}\n"
dialog_path = ROOT / dialog
dialog_path.parent.mkdir(parents=True, exist_ok=True)
if dialog_path.exists():
    if dialog_path.read_text(encoding="utf-8") != dialog_content:
        raise SystemExit("PollComposerDialog.kt already exists with unexpected content.")
else:
    dialog_path.write_text(dialog_content, encoding="utf-8")


screen = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/channel/ChannelScreen.kt"
add_import(
    screen,
    "package chat.stoat.screens.chat.views.channel\n",
    "import chat.stoat.composables.chat.PollComposerDialog\n",
)
replace_once(
    screen,
    """    var attachmentPaneExpanded by remember { mutableStateOf(false) }
""",
    """    var attachmentPaneExpanded by remember { mutableStateOf(false) }
    var pollComposerShown by remember { mutableStateOf(false) }
    if (pollComposerShown) {
        PollComposerDialog(
            onDismissRequest = { pollComposerShown = false },
            onCreate = { question, options, multiselect, duration ->
                viewModel.sendPoll(question, options, multiselect, duration)
            },
        )
    }
""",
    "add the poll creation dialog at channel scope",
)
replace_once(
    screen,
    """                                                        onCreatePoll = { question, options, multiselect, duration ->
                                                            viewModel.sendPoll(question, options, multiselect, duration)
                                                        },
""",
    "",
    "remove old poll callback from the text field",
)
replace_once(
    screen,
    """                                                            onOpenFiles = {
                                                                openDocumentPickerCallback()
                                                                viewModel.activePane =
                                                                    ChannelScreenActivePane.None
                                                            },
                                                            expanded = attachmentPaneExpanded,""",
    """                                                            onOpenFiles = {
                                                                openDocumentPickerCallback()
                                                                viewModel.activePane =
                                                                    ChannelScreenActivePane.None
                                                            },
                                                            onCreatePoll = {
                                                                pollComposerShown = true
                                                                viewModel.activePane =
                                                                    ChannelScreenActivePane.None
                                                            },
                                                            expanded = attachmentPaneExpanded,""",
    "open the poll creator from the full attachment panel",
)
replace_once(
    screen,
    """                                                        DropdownMenuItem(
                                                            leadingIcon = {
                                                                Icon(
                                                                    painter = StoatIcons.PhotoLibrary.painter(),
                                                                    contentDescription = null // Provided by text below
                                                                )
                                                            },
                                                            text = { Text(stringResource(Res.string.file_picker_chip_photo_picker)) },
                                                            onClick = {
                                                                openPhotoPickerCallback()
                                                                viewModel.activePane =
                                                                    ChannelScreenActivePane.None
                                                            }
                                                        )""",
    """                                                        DropdownMenuItem(
                                                            leadingIcon = {
                                                                Icon(
                                                                    painter = StoatIcons.PhotoLibrary.painter(),
                                                                    contentDescription = null // Provided by text below
                                                                )
                                                            },
                                                            text = { Text(stringResource(Res.string.file_picker_chip_photo_picker)) },
                                                            onClick = {
                                                                openPhotoPickerCallback()
                                                                viewModel.activePane =
                                                                    ChannelScreenActivePane.None
                                                            }
                                                        )
                                                        DropdownMenuItem(
                                                            leadingIcon = {
                                                                Icon(
                                                                    painter = StoatIcons.Add.painter(),
                                                                    contentDescription = null
                                                                )
                                                            },
                                                            text = { Text("Crear encuesta") },
                                                            onClick = {
                                                                pollComposerShown = true
                                                                viewModel.activePane =
                                                                    ChannelScreenActivePane.None
                                                            }
                                                        )""",
    "add the survey action to the compact attachment dropdown",
)

pane = "shared/src/commonMain/kotlin/chat/stoat/composables/media/AttachmentPane.kt"
replace_once(
    pane,
    """    onOpenFiles: () -> Unit,
    expanded: Boolean,""",
    """    onOpenFiles: () -> Unit,
    onCreatePoll: () -> Unit = {},
    expanded: Boolean,""",
    "add the poll action callback to AttachmentPane",
)
replace_once(
    pane,
    """            AttachmentPaneButton(
                painter = StoatIcons.AttachFile.painter(),
                label = stringResource(Res.string.file_picker_chip_documents),
                onClick = onOpenFiles,
                colors = ButtonDefaults.filledTonalButtonColors(),
                modifier = Modifier.weight(1f),
            )
        }""",
    """            AttachmentPaneButton(
                painter = StoatIcons.AttachFile.painter(),
                label = stringResource(Res.string.file_picker_chip_documents),
                onClick = onOpenFiles,
                colors = ButtonDefaults.filledTonalButtonColors(),
                modifier = Modifier.weight(1f),
            )
            AttachmentPaneButton(
                painter = StoatIcons.Add.painter(),
                label = "Encuesta",
                onClick = onCreatePoll,
                colors = ButtonDefaults.filledTonalButtonColors(),
                modifier = Modifier.weight(1f),
            )
        }""",
    "show the Encuesta icon in the plus panel",
)

vm = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/channel/ChannelScreenViewModel.kt"
old_send_poll = """    fun sendPoll(
        question: String,
        options: List<String>,
        allowMultiselect: Boolean,
        durationHours: Int,
    ) {
        if (isSending || editingMessage != null) return
        val targetChannelId = channel?.id ?: return
        isSending = true
        viewModelScope.launch {
            try {
                val message = createPoll(
                    channelId = targetChannelId,
                    question = question,
                    options = options,
                    allowMultiselect = allowMultiselect,
                    durationHours = durationHours,
                )
                if (channelId != targetChannelId) return@launch
                val newItem = messagesToItems(listOf(message)).firstOrNull() ?: return@launch
                updateItems(targetChannelId) { current ->
                    listOf(newItem) + current.filterNot {
                        it is ChannelScreenItem.RegularMessage && it.message.id == message.id
                    }
                }
                hasUnseenNewMessages = false
                canLoadNewer = false
                message.id?.let { messageId ->
                    runCatching { ackChannel(targetChannelId, messageId) }
                }
                scrollRequest = ChannelScrollRequest.Bottom(++requestSequence)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                Logger.withTag("ChannelScreenViewModel").e("Failed to create poll", e)
            } finally {
                isSending = false
            }
        }
    }
"""
new_send_poll = """    suspend fun sendPoll(
        question: String,
        options: List<String>,
        allowMultiselect: Boolean,
        durationHours: Int,
    ) {
        if (isSending || editingMessage != null) {
            throw IllegalStateException("Termina la acción actual antes de crear una encuesta.")
        }
        val targetChannelId = channel?.id
            ?: throw IllegalStateException("El canal ya no está disponible.")
        isSending = true
        try {
            val message = createPoll(
                channelId = targetChannelId,
                question = question,
                options = options,
                allowMultiselect = allowMultiselect,
                durationHours = durationHours,
            )
            if (channelId != targetChannelId) {
                throw IllegalStateException("El canal cambió antes de publicar la encuesta.")
            }
            val newItem = messagesToItems(listOf(message)).firstOrNull()
                ?: throw IllegalStateException("El servidor no devolvió la encuesta.")
            updateItems(targetChannelId) { current ->
                listOf(newItem) + current.filterNot {
                    it is ChannelScreenItem.RegularMessage && it.message.id == message.id
                }
            }
            hasUnseenNewMessages = false
            canLoadNewer = false
            scrollRequest = ChannelScrollRequest.Bottom(++requestSequence)
        } finally {
            isSending = false
        }
    }
"""
replace_region(
    vm,
    "    fun sendPoll(",
    "\n    /**\n     * Sends [attachment]",
    new_send_poll,
    "return poll creation errors to the form",
)


# Final guard: older composer overlays can leave the old poll icon's click
# lambda after removing its state/dialog. Remove that obsolete UI block and
# fail early if any reference to the deleted state survives.
message_field_source = read(field)
poll_icon_marker = 'text = "📊"'
if poll_icon_marker in message_field_source:
    icon_index = message_field_source.find(poll_icon_marker)
    block_start = message_field_source.rfind("                    AnimatedVisibility(", 0, icon_index)
    if block_start >= 0:
        open_brace = message_field_source.find("{", block_start)
        if open_brace >= 0:
            depth = 0
            block_end = -1
            for position in range(open_brace, len(message_field_source)):
                character = message_field_source[position]
                if character == "{":
                    depth += 1
                elif character == "}":
                    depth -= 1
                    if depth == 0:
                        block_end = position + 1
                        break
            if block_end > block_start:
                if block_end < len(message_field_source) and message_field_source[block_end:block_end + 2] == "\n\n":
                    block_end += 2
                elif block_end < len(message_field_source) and message_field_source[block_end:block_end + 1] == "\n":
                    block_end += 1
                message_field_source = (
                    message_field_source[:block_start] +
                    message_field_source[block_end:]
                )
message_field_source = message_field_source.replace("isPollDialogOpen = true", "Unit")
remaining_poll_references = [
    f"{index + 1}: {line}"
    for index, line in enumerate(message_field_source.splitlines())
    if "isPollDialogOpen" in line
]
if remaining_poll_references:
    raise SystemExit(
        "Obsolete poll dialog references remain in MessageField.kt:\n" +
        "\n".join(remaining_poll_references)
    )
write(field, message_field_source)


print("Duper poll creation now lives in the + panel and reports publish failures.")
