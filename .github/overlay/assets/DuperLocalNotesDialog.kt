package chat.stoat.screens.main

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.weight
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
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
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import chat.stoat.api.StoatAPI
import chat.stoat.persistence.DuperLocalNote
import chat.stoat.persistence.DuperLocalNotes
import chat.stoat.persistence.KVStorage
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import org.koin.compose.koinInject

@Composable
fun DuperLocalNotesDialog(onDismiss: () -> Unit) {
    val storage = koinInject<KVStorage>()
    val scope = rememberCoroutineScope()
    val userId = StoatAPI.selfId
    var notes by remember(userId) { mutableStateOf<List<DuperLocalNote>>(emptyList()) }
    var loading by remember(userId) { mutableStateOf(true) }
    var loadError by remember(userId) { mutableStateOf<String?>(null) }
    var actionError by remember { mutableStateOf<String?>(null) }
    var reloadKey by remember { mutableStateOf(0) }
    var deletingId by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(userId, reloadKey) {
        if (userId.isNullOrBlank()) {
            loading = false
            loadError = "Inicia sesión para consultar tus notas."
            return@LaunchedEffect
        }
        loading = true
        loadError = null
        try {
            notes = DuperLocalNotes.load(storage, userId)
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (error: Exception) {
            loadError = error.message ?: "No se pudieron abrir las notas de este dispositivo."
        } finally {
            loading = false
        }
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
                modifier = Modifier.fillMaxSize().padding(horizontal = 18.dp, vertical = 10.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text("Notas", style = MaterialTheme.typography.headlineSmall, modifier = Modifier.weight(1f))
                    TextButton(onClick = onDismiss) { Text("Cerrar") }
                }
                Text(
                    "Mensajes que guardaste en este dispositivo. No se sincronizan con otros teléfonos.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                HorizontalDivider()
                actionError?.let {
                    Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
                }
                when {
                    loading -> {
                        Column(
                            modifier = Modifier.fillMaxWidth().weight(1f),
                            horizontalAlignment = Alignment.CenterHorizontally,
                            verticalArrangement = Arrangement.Center,
                        ) {
                            CircularProgressIndicator()
                            Text("Cargando notas…", color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }
                    loadError != null -> {
                        Column(
                            modifier = Modifier.fillMaxWidth().weight(1f),
                            horizontalAlignment = Alignment.CenterHorizontally,
                            verticalArrangement = Arrangement.Center,
                        ) {
                            Text(loadError!!, color = MaterialTheme.colorScheme.error)
                            Button(onClick = { reloadKey++ }) { Text("Reintentar") }
                        }
                    }
                    notes.isEmpty() -> {
                        Column(
                            modifier = Modifier.fillMaxWidth().weight(1f),
                            horizontalAlignment = Alignment.CenterHorizontally,
                            verticalArrangement = Arrangement.Center,
                        ) {
                            Text("Todavía no tienes notas guardadas.", style = MaterialTheme.typography.titleMedium)
                            Text(
                                "Mantén pulsado un mensaje y selecciona «Guardar en Notas».",
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }
                    else -> {
                        Text(notes.size.toString() + " elementos", style = MaterialTheme.typography.labelMedium)
                        LazyColumn(
                            modifier = Modifier.fillMaxWidth().weight(1f),
                            verticalArrangement = Arrangement.spacedBy(8.dp),
                        ) {
                            items(notes, key = { it.id }) { note ->
                                Card(Modifier.fillMaxWidth()) {
                                    Column(
                                        modifier = Modifier.fillMaxWidth().padding(12.dp),
                                        verticalArrangement = Arrangement.spacedBy(7.dp),
                                    ) {
                                        Text(
                                            note.message.channel?.let { StoatAPI.channelCache[it]?.name }
                                                ?: "Mensaje guardado",
                                            style = MaterialTheme.typography.labelLarge,
                                            color = MaterialTheme.colorScheme.primary,
                                        )
                                        note.message.content?.takeIf { it.isNotBlank() }?.let { content ->
                                            Text(content)
                                        }
                                        note.message.embeds.orEmpty().forEach { embed ->
                                            Text(
                                                embed.poll?.question ?: embed.title ?: embed.siteName ?: "Contenido guardado",
                                                style = MaterialTheme.typography.titleSmall,
                                            )
                                            embed.description?.let { Text(it) }
                                            embed.fields.orEmpty().forEach { field ->
                                                Text(field.name + ": " + field.value)
                                            }
                                            embed.poll?.options.orEmpty().forEach { option ->
                                                Text(option.text + " · " + option.votes + " votos")
                                            }
                                            embed.url?.let {
                                                Text(it, maxLines = 2, overflow = TextOverflow.Ellipsis)
                                            }
                                        }
                                        note.message.attachments?.takeIf { it.isNotEmpty() }?.let {
                                            Text(
                                                it.size.toString() + " archivo(s) referenciado(s)",
                                                style = MaterialTheme.typography.labelSmall,
                                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                            )
                                        }
                                        Row(
                                            modifier = Modifier.fillMaxWidth(),
                                            horizontalArrangement = Arrangement.End,
                                        ) {
                                            TextButton(
                                                enabled = deletingId == null,
                                                onClick = {
                                                    val owner = userId ?: return@TextButton
                                                    deletingId = note.id
                                                    scope.launch {
                                                        try {
                                                            DuperLocalNotes.remove(storage, owner, note.id)
                                                            notes = notes.filterNot { it.id == note.id }
                                                            actionError = null
                                                        } catch (cancelled: CancellationException) {
                                                            throw cancelled
                                                        } catch (error: Exception) {
                                                            actionError = error.message ?: "No se pudo eliminar la nota."
                                                        } finally {
                                                            deletingId = null
                                                        }
                                                    }
                                                },
                                            ) {
                                                if (deletingId == note.id) {
                                                    CircularProgressIndicator(Modifier.size(16.dp), strokeWidth = 2.dp)
                                                } else {
                                                    Text("Eliminar")
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
