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


# Device-local private notes: no SavedMessages channel and no remote write.
local_notes_file = "core/api/src/commonMain/kotlin/chat/stoat/persistence/DuperLocalNotes.kt"
local_notes_content = r'''package chat.stoat.persistence

import chat.stoat.api.StoatJson
import chat.stoat.core.model.schemas.Message
import kotlinx.serialization.Serializable
import kotlinx.serialization.builtins.ListSerializer

@Serializable
data class DuperLocalNote(val id: String, val message: Message)

object DuperLocalNotes {
    private const val KEY_PREFIX = "duper.local_notes."
    private val serializer = ListSerializer(DuperLocalNote.serializer())

    private fun key(userId: String) = KEY_PREFIX + userId

    suspend fun load(storage: KVStorage, userId: String): List<DuperLocalNote> {
        if (userId.isBlank()) return emptyList()
        val raw = storage.get(key(userId)) ?: return emptyList()
        return runCatching { StoatJson.decodeFromString(serializer, raw) }.getOrDefault(emptyList())
    }

    suspend fun saveMessage(storage: KVStorage, userId: String, message: Message): Boolean {
        require(userId.isNotBlank()) { "No hay una cuenta activa." }
        val messageId = message.id ?: throw IllegalArgumentException("El mensaje no tiene ID.")
        val channelId = message.channel ?: throw IllegalArgumentException("El mensaje no tiene canal.")
        val id = channelId + ":" + messageId
        val current = load(storage, userId)
        val exists = current.any { it.id == id }
        val updated = listOf(DuperLocalNote(id, message)) + current.filterNot { it.id == id }
        storage.set(key(userId), StoatJson.encodeToString(serializer, updated))
        return !exists
    }

    suspend fun remove(storage: KVStorage, userId: String, noteId: String) {
        if (userId.isBlank()) return
        val updated = load(storage, userId).filterNot { it.id == noteId }
        if (updated.isEmpty()) storage.remove(key(userId))
        else storage.set(key(userId), StoatJson.encodeToString(serializer, updated))
    }
}
'''
notes_path = ROOT / local_notes_file
if notes_path.exists():
    if notes_path.read_text(encoding="utf-8") != local_notes_content:
        raise SystemExit("DuperLocalNotes.kt already exists with unexpected content.")
else:
    notes_path.parent.mkdir(parents=True, exist_ok=True)
    notes_path.write_text(local_notes_content, encoding="utf-8")


# Notes now open a local-only dialog from the conversations tab. Replace the
# broken SavedMessages server-channel card and fabricated 1000 conversation rows.
conversations_file = "shared/src/commonMain/kotlin/chat/stoat/screens/main/ConversationsScreen.kt"
conversations_content = r'''package chat.stoat.screens.main

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.exclude
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Card
import androidx.compose.material3.CenterAlignedTopAppBar
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.ListItem
import androidx.compose.material3.NavigationBarDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.ScaffoldDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import chat.stoat.api.StoatAPI
import chat.stoat.core.designsystem.icons.StoatIcons
import chat.stoat.core.designsystem.icons.painter
import chat.stoat.core.model.schemas.ChannelType
import chat.stoat.internals.extensions.zero
import chat.stoat.navigation.Navigator
import chat.stoat.navigation.Route
import chat.stoat.persistence.DuperLocalNote
import chat.stoat.persistence.DuperLocalNotes
import chat.stoat.persistence.KVStorage
import chat.stoat.shared.resources.Res
import chat.stoat.shared.resources.main_tab_conversations
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import org.jetbrains.compose.resources.stringResource
import org.koin.compose.koinInject

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ConversationsScreen(navigator: Navigator) {
    val storage = koinInject<KVStorage>()
    val scope = rememberCoroutineScope()
    val userId = StoatAPI.selfId
    var showLocalNotes by remember { mutableStateOf(false) }
    var localNotes by remember { mutableStateOf<List<DuperLocalNote>>(emptyList()) }
    var notesError by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(showLocalNotes, userId) {
        if (showLocalNotes) {
            notesError = null
            try {
                localNotes = userId?.let { DuperLocalNotes.load(storage, it) }.orEmpty()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (error: Exception) {
                localNotes = emptyList()
                notesError = error.message ?: "No se pudieron abrir las Notas locales."
            }
        }
    }

    if (showLocalNotes) {
        AlertDialog(
            onDismissRequest = { showLocalNotes = false },
            title = { Text("Notas de este teléfono") },
            text = {
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .heightIn(max = 520.dp)
                        .verticalScroll(rememberScrollState()),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    if (notesError != null) {
                        Text(
                            "No se pudieron cargar las notas de este dispositivo: " + notesError,
                            color = androidx.compose.material3.MaterialTheme.colorScheme.error,
                        )
                    } else if (localNotes.isEmpty()) {
                        Text("Todavía no guardaste nada. Mantén pulsado un mensaje y elige «Guardar en Notas».")
                    } else {
                        Text(localNotes.size.toString() + " elementos guardados localmente")
                        localNotes.forEach { note ->
                            Card(Modifier.fillMaxWidth()) {
                                Column(
                                    Modifier.padding(12.dp),
                                    verticalArrangement = Arrangement.spacedBy(6.dp),
                                ) {
                                    Text(
                                        note.message.channel?.let { StoatAPI.channelCache[it]?.name } ?: "Mensaje guardado",
                                        style = androidx.compose.material3.MaterialTheme.typography.titleSmall,
                                    )
                                    note.message.content?.takeIf { it.isNotBlank() }?.let { Text(it) }
                                    note.message.embeds.orEmpty().forEach { embed ->
                                        Text(
                                            embed.poll?.question ?: embed.title ?: embed.siteName ?: "Embed guardado",
                                            style = androidx.compose.material3.MaterialTheme.typography.titleSmall,
                                        )
                                        embed.description?.let { Text(it) }
                                        embed.fields.orEmpty().forEach { field -> Text(field.name + ": " + field.value) }
                                        embed.poll?.options.orEmpty().forEach { option ->
                                            Text(option.text + " · " + option.votes + " votos")
                                        }
                                        embed.url?.let { Text(it) }
                                    }
                                    note.message.attachments?.takeIf { it.isNotEmpty() }?.let {
                                        Text(it.size.toString() + " archivo(s) adjunto(s) referenciado(s)")
                                    }
                                    Text("Guardado en este teléfono · no se sincroniza", style = androidx.compose.material3.MaterialTheme.typography.labelSmall)
                                    TextButton(
                                        onClick = {
                                            val owner = userId ?: return@TextButton
                                            scope.launch {
                                                try {
                                                    DuperLocalNotes.remove(storage, owner, note.id)
                                                    localNotes = localNotes.filterNot { it.id == note.id }
                                                    notesError = null
                                                } catch (cancelled: CancellationException) {
                                                    throw cancelled
                                                } catch (error: Exception) {
                                                    notesError = error.message ?: "No se pudo eliminar la nota."
                                                }
                                            }
                                        },
                                    ) { Text("Eliminar de Notas") }
                                }
                            }
                        }
                    }
                }
            },
            confirmButton = {
                TextButton(onClick = { showLocalNotes = false }) { Text("Cerrar") }
            },
        )
    }

    val conversations = StoatAPI.channelCache.values
        .filter { it.channelType == ChannelType.DirectMessage || it.channelType == ChannelType.Group }
        .filter { if (it.channelType == ChannelType.DirectMessage) it.active == true else true }
        .sortedByDescending { it.lastMessageID ?: it.id }

    Scaffold(
        contentWindowInsets = ScaffoldDefaults.contentWindowInsets.exclude(NavigationBarDefaults.windowInsets),
        topBar = {
            CenterAlignedTopAppBar(
                title = { Text(stringResource(Res.string.main_tab_conversations)) },
                windowInsets = WindowInsets.zero,
            )
        },
    ) { padding ->
        LazyColumn(modifier = Modifier.padding(padding)) {
            item(key = "duper_local_notes") {
                ListItem(
                    leadingContent = {
                        Icon(StoatIcons.NotesChannel.painter(), contentDescription = null)
                    },
                    headlineContent = { Text("Notas") },
                    supportingContent = { Text("Mensajes y embeds guardados solo en este teléfono") },
                    modifier = Modifier.clickable { showLocalNotes = true },
                )
                HorizontalDivider()
            }

            items(conversations, key = { it.id ?: it.hashCode().toString() }) { channel ->
                val otherUserId = channel.recipients?.firstOrNull { it != StoatAPI.selfId }
                val title = channel.name
                    ?: otherUserId?.let { StoatAPI.userCache[it]?.displayName ?: StoatAPI.userCache[it]?.username }
                    ?: if (channel.channelType == ChannelType.Group) "Grupo" else "Mensaje directo"
                ListItem(
                    headlineContent = { Text(title) },
                    supportingContent = {
                        Text(if (channel.channelType == ChannelType.Group) "Grupo" else "Mensaje directo")
                    },
                    modifier = Modifier
                        .fillMaxWidth()
                        .clickable {
                            channel.id?.let { navigator.navigate(Route.Main.Conversation(it)) }
                        }
                        .padding(horizontal = 4.dp),
                )
            }
        }
    }
}
'''
conversations_path = ROOT / conversations_file
if "Remember to fdjhlfhdsfdsjfds" in read(conversations_file):
    conversations_path.write_text(conversations_content, encoding="utf-8")
elif "showLocalNotes" not in read(conversations_file):
    raise SystemExit("ConversationsScreen no longer matches the known Notes placeholder.")


# The message long-press menu stores a complete message snapshot locally.
sheet = "shared/src/commonMain/kotlin/chat/stoat/sheets/MessageContextSheet.kt"
replace_once(
    sheet,
    "import chat.stoat.api.StoatAPI\n",
    "import chat.stoat.api.StoatAPI\nimport chat.stoat.persistence.DuperLocalNotes\nimport chat.stoat.persistence.KVStorage\n",
    "local notes imports",
)
replace_once(
    sheet,
    "import org.jetbrains.compose.resources.stringResource\n",
    "import org.jetbrains.compose.resources.stringResource\nimport org.koin.compose.koinInject\n",
    "local notes injection import",
)
replace_once(
    sheet,
    "    val coroutineScope = rememberCoroutineScope()\n",
    "    val coroutineScope = rememberCoroutineScope()\n    val localNotesStorage = koinInject<KVStorage>()\n",
    "inject local note storage",
)
replace_once(
    sheet,
    r'''            HorizontalDivider()
        }

        SheetButton(
            leadingContent = {
                Icon(
                    painter = StoatIcons.Reply.painter(),''',
    r'''            HorizontalDivider()
        }

        SheetButton(
            leadingContent = {
                Icon(StoatIcons.NotesChannel.painter(), contentDescription = null)
            },
            headlineContent = { Text("Guardar en Notas") },
            onClick = {
                val activeUser = StoatAPI.selfId
                if (activeUser.isNullOrBlank()) {
                    toaster.show("Inicia sesión para guardar este mensaje.")
                    coroutineScope.launch { onHideSheet() }
                } else {
                    coroutineScope.launch {
                        try {
                            val added = DuperLocalNotes.saveMessage(localNotesStorage, activeUser, message)
                            toaster.show(
                                if (added) "Guardado en Notas de este teléfono."
                                else "La copia local ya estaba guardada; se actualizó."
                            )
                        } catch (e: CancellationException) {
                            throw e
                        } catch (e: Exception) {
                            toaster.show("No se pudo guardar en Notas: " + (e.message ?: "error local"))
                        } finally {
                            onHideSheet()
                        }
                    }
                }
            }
        )

        SheetButton(
            leadingContent = {
                Icon(
                    painter = StoatIcons.Reply.painter(),''',
    "save message to local notes",
)


# Catch ordinary HTTP/network exceptions as report failures, not only Error.
report_dialog = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/dialogs/safety/ReportUserDialog.kt"
replace_once(
    report_dialog,
    "import kotlinx.coroutines.launch\n",
    "import kotlinx.coroutines.CancellationException\nimport kotlinx.coroutines.launch\n",
    "report cancellation import",
)
replace_once(
    report_dialog,
    r'''                                } catch (e: Error) {
                                    state.value = UserReportFlowState.Error
                                    Logger.withTag("ReportMessageDialog").e("Failed to report user", e)
                                    return@launch
                                }''',
    r'''                                } catch (e: CancellationException) {
                                    throw e
                                } catch (e: Throwable) {
                                    state.value = UserReportFlowState.Error
                                    Logger.withTag("ReportMessageDialog").e("Failed to report user", e)
                                    return@launch
                                }''',
    "report HTTP and network exceptions",
)

print("Duper local notes, message saving, and report exception handling applied.")
