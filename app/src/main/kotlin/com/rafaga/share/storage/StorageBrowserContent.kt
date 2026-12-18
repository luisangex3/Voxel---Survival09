package com.rafaga.share.storage

import android.net.Uri
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Checkbox
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.documentfile.provider.DocumentFile
import java.io.File

private val BrowserBackground = Color(0xFF303030)
private val BrowserCard = Color(0xFF1B1B1B)
private val BrowserText = Color(0xFFF2F2F2)
private val BrowserMuted = Color(0xFF9E9E9E)
private val BrowserAccent = Color(0xFF19B8E8)

@Composable
fun StorageBrowserContent(
    treeUri: Uri?,
    appFolder: File,
    onRequestFolderPermission: () -> Unit,
    onClose: () -> Unit,
    onAddSelected: (List<Uri>) -> Unit,
    onZipFolder: (DocumentFile) -> Unit
) {
    val context = LocalContext.current
    val root = remember(treeUri, appFolder) {
        if (treeUri != null) {
            DocumentFile.fromTreeUri(context, treeUri)
        } else {
            appFolder.mkdirs()
            DocumentFile.fromFile(appFolder)
        }
    }
    val navigation = remember(treeUri) { mutableStateListOf<DocumentFile>() }
    var search by remember { mutableStateOf("") }
    val selected = remember(treeUri) { mutableStateListOf<Uri>() }
    val current = navigation.lastOrNull() ?: root

    LaunchedEffect(treeUri) {
        navigation.clear()
        selected.clear()
    }

    val entries by produceState<List<DocumentFile>>(
        initialValue = emptyList(),
        key1 = current?.uri,
        key2 = search
    ) {
        value = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) {
            runCatching {
                current?.listFiles()
                    ?.filter { item ->
                        search.isBlank() || (item.name ?: "").contains(search, ignoreCase = true)
                    }
                    ?.sortedWith(
                        compareByDescending<DocumentFile> { it.isDirectory }
                            .thenBy { it.name?.lowercase() ?: "" }
                    )
                    ?: emptyList()
            }.getOrDefault(emptyList())
        }
    }

    Column(
        modifier = Modifier.fillMaxSize().background(BrowserBackground)
    ) {
        Row(
            modifier = Modifier.fillMaxWidth().background(Color(0xFF333333)).padding(horizontal = 12.dp, vertical = 10.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            TextButton(onClick = {
                if (navigation.isNotEmpty()) navigation.removeAt(navigation.lastIndex) else onClose()
            }) {
                Text(if (navigation.isEmpty()) "Cerrar" else "Atrás", color = BrowserAccent)
            }
            Column(modifier = Modifier.weight(1f)) {
                Text("Almacenamiento", color = BrowserText, fontWeight = FontWeight.Bold, fontSize = 17.sp)
                Text(
                    current?.name ?: "Elige una carpeta",
                    color = BrowserMuted,
                    fontSize = 11.sp,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis
                )
            }
            TextButton(onClick = onRequestFolderPermission) {
                Text("Añadir carpeta", color = BrowserAccent, fontSize = 11.sp)
            }
        }

        if (treeUri == null) {
            Column(
                modifier = Modifier.fillMaxWidth().padding(16.dp).clip(RoundedCornerShape(12.dp))
                    .background(BrowserCard).padding(16.dp)
            ) {
                Text("Explora tus archivos desde RÁFAGA", color = BrowserText, fontSize = 16.sp, fontWeight = FontWeight.SemiBold)
                Spacer(Modifier.height(8.dp))
                Text(
                    "Para mostrar carpetas del almacenamiento del teléfono dentro de esta pantalla, concede acceso a una carpeta una vez. Después podrás navegar, seleccionar archivos y comprimir carpetas desde RÁFAGA.",
                    color = BrowserMuted,
                    fontSize = 12.sp,
                    lineHeight = 18.sp
                )
                Spacer(Modifier.height(12.dp))
                TextButton(onClick = onRequestFolderPermission) {
                    Text("Elegir carpeta del teléfono", color = BrowserAccent)
                }
                Spacer(Modifier.height(8.dp))
                Text(
                    "También puedes seleccionar archivos de las categorías de Inicio o explorar la carpeta privada de RÁFAGA.",
                    color = BrowserMuted,
                    fontSize = 11.sp
                )
            }
        } else {
            Row(
                modifier = Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 8.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text("Buscar", color = BrowserMuted, fontSize = 12.sp)
                Spacer(Modifier.width(8.dp))
                androidx.compose.material3.OutlinedTextField(
                    value = search,
                    onValueChange = { search = it },
                    modifier = Modifier.weight(1f),
                    singleLine = true,
                    placeholder = { Text("Nombre del archivo", fontSize = 12.sp) }
                )
            }

            Column(
                modifier = Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(horizontal = 10.dp)
            ) {
                if (entries.isEmpty()) {
                    Text(
                        "Esta carpeta está vacía o Android no permite mostrar su contenido.",
                        color = BrowserMuted,
                        modifier = Modifier.fillMaxWidth().padding(24.dp),
                        fontSize = 12.sp
                    )
                }
                entries.forEach { item ->
                    val itemUri = item.uri
                    val isSelected = selected.contains(itemUri)
                    Row(
                        modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(9.dp))
                            .background(BrowserCard).padding(horizontal = 8.dp, vertical = 6.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Text(
                            if (item.isDirectory) "📁" else fileGlyph(item.name),
                            fontSize = 22.sp,
                            modifier = Modifier.width(38.dp)
                        )
                        Column(
                            modifier = Modifier.weight(1f).clickable(enabled = item.isDirectory) {
                                navigation.add(item)
                                search = ""
                            }.padding(vertical = 7.dp)
                        ) {
                            Text(
                                item.name ?: "Archivo",
                                color = BrowserText,
                                fontSize = 13.sp,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis
                            )
                            Text(
                                if (item.isDirectory) "Carpeta" else formatSize(item.length()),
                                color = BrowserMuted,
                                fontSize = 10.sp
                            )
                        }
                        if (item.isDirectory) {
                            TextButton(onClick = { onZipFolder(item) }) {
                                Text("ZIP", color = BrowserAccent, fontSize = 11.sp)
                            }
                            TextButton(onClick = { navigation.add(item); search = "" }) {
                                Text("Abrir", color = BrowserText, fontSize = 11.sp)
                            }
                        } else {
                            Checkbox(
                                checked = isSelected,
                                onCheckedChange = { checked ->
                                    if (checked) {
                                        if (!selected.contains(itemUri)) selected.add(itemUri)
                                    } else selected.remove(itemUri)
                                }
                            )
                        }
                    }
                    Spacer(Modifier.height(5.dp))
                }
            }
        }

        Row(
            modifier = Modifier.fillMaxWidth().background(Color(0xFF252525)).padding(horizontal = 14.dp, vertical = 10.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Text(
                selected.size.toString() + " archivo(s)",
                color = BrowserMuted,
                fontSize = 12.sp,
                modifier = Modifier.weight(1f)
            )
            TextButton(
                enabled = selected.isNotEmpty(),
                onClick = { onAddSelected(selected.toList()) }
            ) {
                Text("Añadir al envío", color = if (selected.isNotEmpty()) BrowserAccent else BrowserMuted)
            }
        }
    }
}

private fun fileGlyph(name: String?): String {
    val extension = name?.substringAfterLast('.', "")?.lowercase().orEmpty()
    return when (extension) {
        "zip", "rar", "7z", "tar", "gz", "apks", "xapk" -> "🗜️"
        "apk" -> "📦"
        "jpg", "jpeg", "png", "webp", "gif", "heic" -> "🖼️"
        "mp4", "mkv", "mov", "avi", "webm" -> "🎞️"
        "mp3", "ogg", "wav", "flac", "m4a" -> "🎵"
        "pdf" -> "📕"
        "txt", "md" -> "📝"
        else -> "📄"
    }
}

private fun formatSize(size: Long): String {
    if (size <= 0L) return "Tamaño desconocido"
    val mb = size / (1024.0 * 1024.0)
    return if (mb >= 1024.0) String.format("%.2f GB", mb / 1024.0)
    else if (mb >= 1.0) String.format("%.1f MB", mb)
    else String.format("%.0f KB", size / 1024.0)
}
