from pathlib import Path

ROOT = Path("for-android")

def read(relative_path: str) -> str:
    return (ROOT / relative_path).read_text(encoding="utf-8")

def write(relative_path: str, content: str) -> None:
    path = ROOT / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")

def replace_once(relative_path: str, old: str, new: str, label: str) -> None:
    source = read(relative_path)
    if new and new in source:
        return
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"Expected one patch point for {label} in {relative_path}, found {count}.")
    write(relative_path, source.replace(old, new, 1))

def add_import(relative_path: str, package_line: str, import_line: str) -> None:
    source = read(relative_path)
    if import_line in source:
        return
    if package_line not in source:
        raise SystemExit(f"Could not locate package declaration in {relative_path}.")
    write(relative_path, source.replace(package_line, package_line + import_line, 1))

def create_source(relative_path: str, content: str) -> None:
    path = ROOT / relative_path
    if path.exists():
        existing = path.read_text(encoding="utf-8")
        if existing == content:
            return
        raise SystemExit(f"Refusing to overwrite existing source file {relative_path}.")
    write(relative_path, content)

# 1) Preserve the poll payload while decoding message embeds. Unknown JSON keys
# were previously ignored, which silently discarded the poll object.
model = "core/model/src/commonMain/kotlin/chat/stoat/core/model/schemas/Messages.kt"
replace_once(
    model,
    """    val height: Long? = null,
    val size: String? = null
)

@Serializable
data class Image(""",
    """    val height: Long? = null,
    val size: String? = null,
    val poll: Poll? = null
)

@Serializable
data class Poll(
    val id: String = "",
    val question: String = "",
    @SerialName("created_by") val createdBy: String? = null,
    @SerialName("allow_multiselect") val allowMultiselect: Boolean = false,
    @SerialName("expires_at") val expiresAt: String? = null,
    @SerialName("closed_at") val closedAt: String? = null,
    @SerialName("is_closed") val isClosed: Boolean = false,
    @SerialName("total_votes") val totalVotes: Int = 0,
    @SerialName("my_votes") val myVotes: List<String> = emptyList(),
    val options: List<PollOption> = emptyList(),
)

@Serializable
data class PollOption(
    val id: String = "",
    val text: String = "",
    val position: Int = 0,
    val votes: Int = 0,
    @SerialName("me_voted") val meVoted: Boolean = false,
)

@Serializable
data class Image(""",
    "decode poll objects inside message embeds",
)

# 2) Add authenticated client routes matching the Supabase API contract.
poll_routes = "core/api/src/commonMain/kotlin/chat/stoat/api/routes/channel/Poll.kt"
create_source(
    poll_routes,
    """package chat.stoat.api.routes.channel

import chat.stoat.api.StoatHttp
import chat.stoat.api.StoatJson
import chat.stoat.api.api
import chat.stoat.api.apiError
import chat.stoat.api.internals.ULID
import chat.stoat.core.model.schemas.Message
import chat.stoat.core.model.schemas.Poll
import io.ktor.client.request.delete
import io.ktor.client.request.get
import io.ktor.client.request.post
import io.ktor.client.request.put
import io.ktor.client.request.setBody
import io.ktor.client.statement.bodyAsText
import io.ktor.http.ContentType
import io.ktor.http.contentType
import io.ktor.http.isSuccess
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
private data class CreatePollRequest(
    val question: String,
    val options: List<String>,
    @SerialName("allow_multiselect") val allowMultiselect: Boolean,
    @SerialName("duration_hours") val durationHours: Int,
    val nonce: String = ULID.makeNext(),
)

@Serializable
private data class CastPollVoteRequest(
    @SerialName("option_id") val optionId: String,
)

private suspend fun io.ktor.client.statement.HttpResponse.readPollResponse(): String {
    val responseBody = bodyAsText()
    if (!status.isSuccess()) {
        throw Exception(apiError(responseBody, status.value))
    }
    return responseBody
}

suspend fun createPoll(
    channelId: String,
    question: String,
    options: List<String>,
    allowMultiselect: Boolean = false,
    durationHours: Int = 24,
): Message {
    val response = StoatHttp.post(("/channels/" + channelId + "/polls").api()) {
        contentType(ContentType.Application.Json)
        setBody(
            CreatePollRequest(
                question = question,
                options = options,
                allowMultiselect = allowMultiselect,
                durationHours = durationHours,
            )
        )
    }
    return StoatJson.decodeFromString(Message.serializer(), response.readPollResponse())
}

suspend fun fetchPoll(channelId: String, pollId: String): Poll {
    val response = StoatHttp.get(("/channels/" + channelId + "/polls/" + pollId).api())
    return StoatJson.decodeFromString(Poll.serializer(), response.readPollResponse())
}

suspend fun castPollVote(channelId: String, pollId: String, optionId: String): Poll {
    val response = StoatHttp.put(("/channels/" + channelId + "/polls/" + pollId + "/votes").api()) {
        contentType(ContentType.Application.Json)
        setBody(CastPollVoteRequest(optionId))
    }
    return StoatJson.decodeFromString(Poll.serializer(), response.readPollResponse())
}

suspend fun removePollVote(channelId: String, pollId: String, optionId: String): Poll {
    val response = StoatHttp.delete(
        ("/channels/" + channelId + "/polls/" + pollId + "/votes/" + optionId).api()
    )
    return StoatJson.decodeFromString(Poll.serializer(), response.readPollResponse())
}

suspend fun endPoll(channelId: String, pollId: String): Poll {
    val response = StoatHttp.post(("/channels/" + channelId + "/polls/" + pollId + "/end").api())
    return StoatJson.decodeFromString(Poll.serializer(), response.readPollResponse())
}
""",
)

# 3) Render poll cards, vote results and closed state in the message stream.
poll_embed = "shared/src/commonMain/kotlin/chat/stoat/composables/chat/PollEmbed.kt"
create_source(
    poll_embed,
    """package chat.stoat.composables.chat

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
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
import androidx.compose.ui.unit.dp
import chat.stoat.api.StoatAPI
import chat.stoat.api.routes.channel.castPollVote
import chat.stoat.api.routes.channel.endPoll
import chat.stoat.api.routes.channel.removePollVote
import chat.stoat.core.model.schemas.Poll
import kotlinx.coroutines.launch

@Composable
fun PollEmbed(
    poll: Poll,
    channelId: String,
    messageId: String,
) {
    var currentPoll by remember(poll.id) { mutableStateOf(poll) }
    var pendingVotes by remember(poll.id) { mutableStateOf(poll.myVotes.toSet()) }
    var busy by remember(poll.id) { mutableStateOf(false) }
    var errorText by remember(poll.id) { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()

    LaunchedEffect(poll) {
        currentPoll = poll
        pendingVotes = poll.myVotes.toSet()
    }

    fun applyPollUpdate(updated: Poll) {
        currentPoll = updated
        pendingVotes = updated.myVotes.toSet()
        errorText = null
        val cachedMessage = StoatAPI.messageCache[messageId] ?: return
        val updatedEmbeds = cachedMessage.embeds?.map { embed ->
            if (embed.type.equals("poll", ignoreCase = true) && embed.poll?.id == updated.id) {
                embed.copy(poll = updated)
            } else {
                embed
            }
        }
        if (updatedEmbeds != null) {
            StoatAPI.messageCache[messageId] = cachedMessage.copy(embeds = updatedEmbeds)
        }
    }

    fun submitSingleVote(optionId: String) {
        scope.launch {
            busy = true
            errorText = null
            try {
                val updated = if (optionId in currentPoll.myVotes) {
                    removePollVote(channelId, currentPoll.id, optionId)
                } else {
                    castPollVote(channelId, currentPoll.id, optionId)
                }
                applyPollUpdate(updated)
            } catch (error: Exception) {
                errorText = error.message ?: "No se pudo registrar el voto."
            } finally {
                busy = false
            }
        }
    }

    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(16.dp))
            .background(MaterialTheme.colorScheme.surfaceContainer)
            .padding(14.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Text(
            text = "Encuesta",
            style = MaterialTheme.typography.labelMedium,
            color = MaterialTheme.colorScheme.primary,
        )
        Text(
            text = currentPoll.question,
            style = MaterialTheme.typography.titleMedium,
        )
        Text(
            text = currentPoll.totalVotes.toString() + " votos · " +
                if (currentPoll.isClosed) "Cerrada" else "Abierta",
            style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )

        val optionVotesTotal = currentPoll.options.sumOf { it.votes }.coerceAtLeast(1)
        currentPoll.options.forEach { option ->
            val selected = if (currentPoll.allowMultiselect) {
                option.id in pendingVotes
            } else {
                option.id in currentPoll.myVotes
            }
            val progress = (option.votes.toFloat() / optionVotesTotal.toFloat()).coerceIn(0f, 1f)

            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(12.dp))
                    .background(
                        if (selected) MaterialTheme.colorScheme.primaryContainer
                        else MaterialTheme.colorScheme.surfaceVariant
                    )
                    .clickable(enabled = !currentPoll.isClosed && !busy) {
                        if (currentPoll.allowMultiselect) {
                            pendingVotes = if (option.id in pendingVotes) {
                                pendingVotes - option.id
                            } else {
                                pendingVotes + option.id
                            }
                        } else {
                            submitSingleVote(option.id)
                        }
                    }
                    .padding(horizontal = 12.dp, vertical = 10.dp),
                verticalArrangement = Arrangement.spacedBy(7.dp),
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Text(
                        text = (if (selected) "✓  " else "") + option.text,
                        style = MaterialTheme.typography.bodyMedium,
                        modifier = Modifier.weight(1f),
                    )
                    Text(
                        text = option.votes.toString(),
                        style = MaterialTheme.typography.labelMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(5.dp)
                        .clip(RoundedCornerShape(50))
                        .background(MaterialTheme.colorScheme.outlineVariant),
                ) {
                    Box(
                        modifier = Modifier
                            .fillMaxWidth(progress)
                            .fillMaxHeight()
                            .background(MaterialTheme.colorScheme.primary),
                    )
                }
            }
        }

        if (currentPoll.allowMultiselect && !currentPoll.isClosed) {
            Button(
                onClick = {
                    scope.launch {
                        busy = true
                        errorText = null
                        try {
                            var latest = currentPoll
                            val previousVotes = currentPoll.myVotes.toSet()
                            (previousVotes - pendingVotes).forEach { optionId ->
                                latest = removePollVote(channelId, currentPoll.id, optionId)
                            }
                            (pendingVotes - previousVotes).forEach { optionId ->
                                latest = castPollVote(channelId, currentPoll.id, optionId)
                            }
                            applyPollUpdate(latest)
                        } catch (error: Exception) {
                            errorText = error.message ?: "No se pudieron guardar los votos."
                            runCatching {
                                applyPollUpdate(chat.stoat.api.routes.channel.fetchPoll(channelId, currentPoll.id))
                            }
                        } finally {
                            busy = false
                        }
                    }
                },
                enabled = !busy && pendingVotes != currentPoll.myVotes.toSet(),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text(if (busy) "Guardando…" else "Guardar voto")
            }
        }

        if (!currentPoll.isClosed && currentPoll.createdBy == StoatAPI.selfId) {
            TextButton(
                onClick = {
                    scope.launch {
                        busy = true
                        errorText = null
                        try {
                            applyPollUpdate(endPoll(channelId, currentPoll.id))
                        } catch (error: Exception) {
                            errorText = error.message ?: "No se pudo cerrar la encuesta."
                        } finally {
                            busy = false
                        }
                    }
                },
                enabled = !busy,
                modifier = Modifier.align(Alignment.End),
            ) {
                Text("Cerrar encuesta")
            }
        }

        if (busy && currentPoll.allowMultiselect) {
            Text("Actualizando…", style = MaterialTheme.typography.labelSmall)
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
""",
)

# 4) Build a compact poll creator with 2-10 options, multi-select and expiry.
poll_composer = "shared/src/commonMain/kotlin/chat/stoat/composables/chat/PollComposerDialog.kt"
create_source(
    poll_composer,
    """package chat.stoat.composables.chat

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch

@Composable
fun PollComposerDialog(
    onDismissRequest: () -> Unit,
    onCreate: suspend (String, List<String>, Boolean, Int) -> Unit,
) {
    var question by remember { mutableStateOf("") }
    val options = remember { mutableStateListOf("", "") }
    var allowMultiselect by remember { mutableStateOf(false) }
    var durationHours by remember { mutableStateOf(24) }
    var durationMenuExpanded by remember { mutableStateOf(false) }
    var submitting by remember { mutableStateOf(false) }
    var errorText by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()

    val cleanOptions = options.map { it.trim() }
    val isValid = question.trim().isNotEmpty() &&
        question.trim().length <= 300 &&
        cleanOptions.size in 2..10 &&
        cleanOptions.all { it.isNotEmpty() && it.length <= 55 } &&
        cleanOptions.map { it.lowercase() }.distinct().size == cleanOptions.size

    AlertDialog(
        onDismissRequest = { if (!submitting) onDismissRequest() },
        title = { Text("Crear encuesta") },
        text = {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .heightIn(max = 540.dp)
                    .verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                OutlinedTextField(
                    value = question,
                    onValueChange = { question = it.take(300) },
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text("Pregunta") },
                    supportingText = { Text(question.length.toString() + "/300") },
                    maxLines = 3,
                )
                options.forEachIndexed { index, option ->
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        OutlinedTextField(
                            value = option,
                            onValueChange = { options[index] = it.take(55) },
                            modifier = Modifier.weight(1f),
                            label = { Text("Opción " + (index + 1).toString()) },
                            singleLine = true,
                        )
                        if (options.size > 2) {
                            TextButton(
                                onClick = { options.removeAt(index) },
                                enabled = !submitting,
                            ) {
                                Text("Quitar")
                            }
                        }
                    }
                }
                TextButton(
                    onClick = { if (options.size < 10) options.add("") },
                    enabled = options.size < 10 && !submitting,
                ) {
                    Text("Añadir opción (" + options.size.toString() + "/10)")
                }
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Checkbox(
                        checked = allowMultiselect,
                        onCheckedChange = { allowMultiselect = it },
                        enabled = !submitting,
                    )
                    Text("Permitir elegir varias opciones")
                }
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Text("Finaliza en")
                    TextButton(
                        onClick = { durationMenuExpanded = true },
                        enabled = !submitting,
                    ) {
                        Text(
                            when (durationHours) {
                                1 -> "1 hora"
                                4 -> "4 horas"
                                8 -> "8 horas"
                                72 -> "3 días"
                                168 -> "7 días"
                                else -> "24 horas"
                            }
                        )
                    }
                    DropdownMenu(
                        expanded = durationMenuExpanded,
                        onDismissRequest = { durationMenuExpanded = false },
                    ) {
                        listOf(
                            1 to "1 hora",
                            4 to "4 horas",
                            8 to "8 horas",
                            24 to "24 horas",
                            72 to "3 días",
                            168 to "7 días",
                        ).forEach { (hours, label) ->
                            DropdownMenuItem(
                                text = { Text(label) },
                                onClick = {
                                    durationHours = hours
                                    durationMenuExpanded = false
                                },
                            )
                        }
                    }
                }
                errorText?.let { Text(it, color = androidx.compose.material3.MaterialTheme.colorScheme.error) }
            }
        },
        confirmButton = {
            Button(
                enabled = isValid && !submitting,
                onClick = {
                    scope.launch {
                        submitting = true
                        errorText = null
                        try {
                            onCreate(question.trim(), cleanOptions, allowMultiselect, durationHours)
                            onDismissRequest()
                        } catch (error: Exception) {
                            errorText = error.message ?: "No se pudo crear la encuesta."
                        } finally {
                            submitting = false
                        }
                    }
                },
            ) {
                if (submitting) CircularProgressIndicator()
                else Text("Publicar")
            }
        },
        dismissButton = {
            TextButton(onClick = onDismissRequest, enabled = !submitting) {
                Text("Cancelar")
            }
        },
    )
}
""",
)

# 5) Put an obvious "Encuesta" action inside the existing + attachment panel.
attachment_pane = "shared/src/commonMain/kotlin/chat/stoat/composables/media/AttachmentPane.kt"
replace_once(
    attachment_pane,
    """    onOpenFiles: () -> Unit,
    expanded: Boolean,""",
    """    onOpenFiles: () -> Unit,
    onCreatePoll: () -> Unit = {},
    expanded: Boolean,""",
    "add poll action to attachment pane",
)
replace_once(
    attachment_pane,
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
    "show poll creation beside camera and documents",
)

# 6) Add the poll creator action to both the embedded picker and compact dropdown.
screen = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/channel/ChannelScreen.kt"
add_import(
    screen,
    "package chat.stoat.screens.chat.views.channel\n",
    "import chat.stoat.composables.chat.PollComposerDialog\n",
)
replace_once(
    screen,
    """    var attachmentPaneExpanded by remember { mutableStateOf(false) }
    // 0 is the regular pane height, 1 is fully expanded; follows the finger while dragging""",
    """    var attachmentPaneExpanded by remember { mutableStateOf(false) }
    var pollComposerShown by remember { mutableStateOf(false) }
    if (pollComposerShown) {
        PollComposerDialog(
            onDismissRequest = { pollComposerShown = false },
            onCreate = { question, options, allowMultiselect, durationHours ->
                viewModel.createPoll(question, options, allowMultiselect, durationHours)
            },
        )
    }
    // 0 is the regular pane height, 1 is fully expanded; follows the finger while dragging""",
    "show poll creation dialog from channel composer",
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
    "open poll creator from the attachment panel",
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
    "show poll creation in compact attachment menu",
)

# 7) Route the parsed poll embed to its interactive card in the message stream.
message = "shared/src/commonMain/kotlin/chat/stoat/composables/chat/Message.kt"
replace_once(
    message,
    """                                when (embed.type) {
                                    "Website", "Text" -> {""",
    """                                if (embed.type.equals("poll", ignoreCase = true)) {
                                    val poll = embed.poll
                                    val pollChannelId = message.channel
                                    val pollMessageId = message.id
                                    if (poll != null && pollChannelId != null && pollMessageId != null) {
                                        Spacer(modifier = Modifier.height(8.dp))
                                        PollEmbed(
                                            poll = poll,
                                            channelId = pollChannelId,
                                            messageId = pollMessageId,
                                        )
                                        Spacer(modifier = Modifier.height(8.dp))
                                    } else {
                                        Text(
                                            text = "No se pudo cargar esta encuesta.",
                                            color = MaterialTheme.colorScheme.error,
                                            style = MaterialTheme.typography.bodySmall,
                                        )
                                    }
                                    return@forEach
                                }

                                when (embed.type) {
                                    "Website", "Text" -> {""",
    "render poll embeds as interactive cards",
)

# 8) Add atomic poll creation to the channel view model and consume realtime updates.
vm = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/channel/ChannelScreenViewModel.kt"
add_import(
    vm,
    "package chat.stoat.screens.chat.views.channel\n",
    "import chat.stoat.api.realtime.frames.receivable.PollUpdateFrame\n",
)
add_import(
    vm,
    "package chat.stoat.screens.chat.views.channel\n",
    "import chat.stoat.api.routes.channel.createPoll as createPollMessage\n",
)
replace_once(
    vm,
    """    fun sendPendingMessage() {
        sendMessageInternal(contentOverride = null, attachmentsOverride = null)
    }""",
    """    suspend fun createPoll(
        question: String,
        options: List<String>,
        allowMultiselect: Boolean,
        durationHours: Int,
    ) {
        val targetChannelId = channel?.id
            ?: throw IllegalStateException("El canal ya no está disponible.")
        if (isSending) throw IllegalStateException("Espera a que termine el envío actual.")

        isSending = true
        try {
            val createdMessage = createPollMessage(
                channelId = targetChannelId,
                question = question,
                options = options,
                allowMultiselect = allowMultiselect,
                durationHours = durationHours,
            )
            val messageId = createdMessage.id
                ?: throw IllegalStateException("El servidor no devolvió el mensaje de la encuesta.")
            val parsedAst = parseAst(createdMessage.content)
            StoatAPI.messageCache[messageId] = createdMessage
            val newItem = ChannelScreenItem.RegularMessage(createdMessage, parsedAst)

            updateItems(targetChannelId) { current ->
                if (current.any { it.messageIdOrNull() == messageId }) {
                    current.map { item ->
                        if (item.messageIdOrNull() == messageId) newItem else item
                    }
                } else {
                    listOf(newItem) + current
                }
            }
        } finally {
            isSending = false
        }
    }

    fun sendPendingMessage() {
        sendMessageInternal(contentOverride = null, attachmentsOverride = null)
    }""",
    "create poll messages and insert the returned message into the chat",
)
replace_once(
    vm,
    """                    is MessageReactFrame -> {""",
    """                    is PollUpdateFrame -> {
                        if (it.channel != channel?.id) return@onEach
                        val updatedMessage = StoatAPI.messageCache[it.id] ?: return@onEach
                        updateItems(it.channel) { current ->
                            current.map { item ->
                                if (item is ChannelScreenItem.RegularMessage && item.message.id == it.id) {
                                    item.copy(message = updatedMessage)
                                } else {
                                    item
                                }
                            }
                        }
                    }

                    is MessageReactFrame -> {""",
    "refresh poll cards when votes arrive over realtime",
)

# 9) Define the realtime frame sent by the poll API, preserving private vote state.
frames = "core/api/src/commonMain/kotlin/chat/stoat/api/realtime/frames/receivable/ReceivableFrames.kt"
add_import(
    frames,
    "package chat.stoat.api.realtime.frames.receivable\n",
    "import chat.stoat.core.model.schemas.Poll\n",
)
replace_once(
    frames,
    """@Serializable
data class MessageDeleteFrame(""",
    """@Serializable
data class PollUpdateFrame(
    val type: String = "PollUpdate",
    val channel: String,
    val id: String,
    val poll: Poll,
)

@Serializable
data class MessageDeleteFrame(""",
    "decode realtime poll update frames",
)

realtime = "core/api/src/commonMain/kotlin/chat/stoat/api/realtime/RealtimeSocket.kt"
add_import(
    realtime,
    "package chat.stoat.api.realtime\n",
    "import chat.stoat.api.realtime.frames.receivable.PollUpdateFrame\n",
)
replace_once(
    realtime,
    """            "MessageAppend" -> {
                val messageAppendFrame =""",
    """            "PollUpdate" -> {
                val pollUpdateFrame = StoatJson.decodeFromString(
                    PollUpdateFrame.serializer(),
                    rawFrame,
                )
                val cachedMessage = StoatAPI.messageCache[pollUpdateFrame.id]
                if (cachedMessage != null) {
                    val previousPoll = cachedMessage.embeds
                        ?.firstOrNull { it.type.equals("poll", ignoreCase = true) }
                        ?.poll
                    val incomingPoll = if (previousPoll != null) {
                        pollUpdateFrame.poll.copy(
                            myVotes = previousPoll.myVotes,
                            options = pollUpdateFrame.poll.options.map { option ->
                                option.copy(meVoted = option.id in previousPoll.myVotes)
                            },
                        )
                    } else {
                        pollUpdateFrame.poll
                    }
                    val updatedEmbeds = cachedMessage.embeds?.map { embed ->
                        if (embed.type.equals("poll", ignoreCase = true) &&
                            embed.poll?.id == incomingPoll.id
                        ) {
                            embed.copy(poll = incomingPoll)
                        } else {
                            embed
                        }
                    }
                    if (updatedEmbeds != null) {
                        StoatAPI.messageCache[pollUpdateFrame.id] =
                            cachedMessage.copy(embeds = updatedEmbeds)
                    }
                    StoatAPI.wsFrameChannel.emit(pollUpdateFrame.copy(poll = incomingPoll))
                } else {
                    StoatAPI.wsFrameChannel.emit(pollUpdateFrame)
                }
            }

            "MessageAppend" -> {
                val messageAppendFrame =""",
    "apply incoming poll result updates without wiping the current user's votes",
)

print("Duper poll creation, rendering, voting and realtime updates applied.")
