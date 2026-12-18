package com.rafaga.share

import android.net.Uri
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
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
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

private val Ink = Color(0xFF0B1220)
private val Panel = Color(0xFF141F31)
private val PanelSoft = Color(0xFF1A2940)
private val Cyan = Color(0xFF42D9E8)
private val Lime = Color(0xFFB9F36B)
private val Muted = Color(0xFF9BAAC0)

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            RafagaTheme {
                RafagaApp()
            }
        }
    }
}

private enum class RafagaTab(val label: String, val symbol: String) {
    HOME("Inicio", "⌂"),
    TRANSFERS("Envíos", "⇄"),
    GROUPS("Grupos", "◎"),
    FILES("Archivos", "▤")
}

@Composable
private fun RafagaTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = darkColorScheme(
            primary = Cyan,
            onPrimary = Ink,
            secondary = Lime,
            background = Ink,
            surface = Panel,
            onSurface = Color(0xFFF3F7FC),
            onBackground = Color(0xFFF3F7FC)
        ),
        content = content
    )
}

@Composable
private fun RafagaApp() {
    var selectedTab by remember { mutableStateOf(RafagaTab.HOME) }
    var selectedCount by remember { mutableStateOf(0) }
    var statusMessage by remember { mutableStateOf("Listo para conectar con dispositivos cercanos") }

    val filePicker = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.OpenMultipleDocuments()
    ) { uris ->
        selectedCount = uris.size
        statusMessage = if (uris.isEmpty()) {
            "No se seleccionaron archivos"
        } else {
            "${uris.size} archivo(s) seleccionados. El motor de envío se implementará en la siguiente etapa."
        }
    }

    val folderPicker = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.OpenDocumentTree()
    ) { uri: Uri? ->
        statusMessage = if (uri != null) {
            "Carpeta seleccionada. La lectura recursiva y el envío se incorporarán al motor de transferencias."
        } else {
            "No se seleccionó ninguna carpeta"
        }
    }

    Scaffold(
        containerColor = Ink,
        bottomBar = {
            NavigationBar(containerColor = Color(0xFF101A2A)) {
                RafagaTab.entries.forEach { tab ->
                    NavigationBarItem(
                        selected = selectedTab == tab,
                        onClick = { selectedTab = tab },
                        icon = { Text(tab.symbol, fontSize = 21.sp, fontWeight = FontWeight.Bold) },
                        label = { Text(tab.label) }
                    )
                }
            }
        }
    ) { padding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 20.dp)
        ) {
            Spacer(Modifier.height(20.dp))
            Header()
            Spacer(Modifier.height(24.dp))

            when (selectedTab) {
                RafagaTab.HOME -> HomeContent(
                    statusMessage = statusMessage,
                    onSendFiles = { filePicker.launch(arrayOf("*/*")) },
                    onSendFolder = { folderPicker.launch(null) },
                    onReceive = {
                        statusMessage = "El receptor local se añadirá junto con el motor de conexiones."
                    }
                )
                RafagaTab.TRANSFERS -> TransfersContent(selectedCount)
                RafagaTab.GROUPS -> PlaceholderContent(
                    symbol = "◎",
                    title = "Comparte en grupo",
                    body = "Crea una sala local, invita varios teléfonos y administra quién puede enviar y recibir."
                )
                RafagaTab.FILES -> PlaceholderContent(
                    symbol = "▤",
                    title = "Tus archivos",
                    body = "Aquí aparecerán los archivos enviados, recibidos y los paquetes listos para instalar."
                )
            }

            Spacer(Modifier.height(28.dp))
        }
    }
}

@Composable
private fun Header() {
    Row(
        modifier = Modifier.fillMaxWidth(),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Box(
            modifier = Modifier
                .size(46.dp)
                .background(
                    Brush.linearGradient(listOf(Cyan, Color(0xFF5689FF))),
                    RoundedCornerShape(15.dp)
                ),
            contentAlignment = Alignment.Center
        ) {
            Text("⚡", fontSize = 25.sp, color = Ink)
        }
        Spacer(Modifier.width(12.dp))
        Column(modifier = Modifier.weight(1f)) {
            Text("RÁFAGA", fontSize = 22.sp, fontWeight = FontWeight.Black, letterSpacing = 1.4.sp)
            Text("Comparte a máxima velocidad", fontSize = 11.sp, color = Muted)
        }
        Surface(color = Color(0xFF183B3B), shape = CircleShape) {
            Row(
                modifier = Modifier.padding(horizontal = 11.dp, vertical = 7.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                Box(Modifier.size(7.dp).background(Lime, CircleShape))
                Spacer(Modifier.width(7.dp))
                Text("LOCAL", fontSize = 10.sp, color = Lime, fontWeight = FontWeight.Bold)
            }
        }
    }
}

@Composable
private fun HomeContent(
    statusMessage: String,
    onSendFiles: () -> Unit,
    onSendFolder: () -> Unit,
    onReceive: () -> Unit
) {
    Column(verticalArrangement = Arrangement.spacedBy(18.dp)) {
        Card(colors = CardDefaults.cardColors(containerColor = Panel), shape = RoundedCornerShape(26.dp)) {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .background(Brush.linearGradient(listOf(Color(0xFF17354B), Color(0xFF17243B), Panel)))
                    .padding(20.dp)
            ) {
                Text("ENVÍA SIN COMPLICACIONES", color = Cyan, fontSize = 10.sp, fontWeight = FontWeight.Bold, letterSpacing = 1.3.sp)
                Spacer(Modifier.height(10.dp))
                Text("Tus archivos.\nA toda velocidad.", fontSize = 29.sp, lineHeight = 34.sp, fontWeight = FontWeight.ExtraBold)
                Spacer(Modifier.height(10.dp))
                Text(
                    "Fotos, vídeos, carpetas completas y paquetes Android en un solo lugar.",
                    color = Muted, fontSize = 13.sp, lineHeight = 19.sp
                )
                Spacer(Modifier.height(20.dp))
                Button(
                    onClick = onSendFiles,
                    modifier = Modifier.fillMaxWidth().height(52.dp),
                    shape = RoundedCornerShape(15.dp),
                    colors = ButtonDefaults.buttonColors(containerColor = Cyan, contentColor = Ink)
                ) {
                    Text("Seleccionar archivos  →", fontWeight = FontWeight.Bold)
                }
                Spacer(Modifier.height(9.dp))
                OutlinedButton(
                    onClick = onSendFolder,
                    modifier = Modifier.fillMaxWidth().height(50.dp),
                    shape = RoundedCornerShape(15.dp)
                ) {
                    Text("▤   Seleccionar carpeta completa", fontWeight = FontWeight.SemiBold)
                }
            }
        }

        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            MetricCard(Modifier.weight(1f), "VELOCIDAD", "— MB/s", "Aún sin conexión")
            MetricCard(Modifier.weight(1f), "DISPOSITIVOS", "0", "Cerca de ti")
        }

        Card(colors = CardDefaults.cardColors(containerColor = Panel), shape = RoundedCornerShape(20.dp)) {
            Column(Modifier.padding(17.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("Dispositivos cercanos", fontSize = 16.sp, fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
                    Text("BUSCAR", color = Cyan, fontSize = 10.sp, fontWeight = FontWeight.Bold)
                }
                Spacer(Modifier.height(14.dp))
                Box(
                    modifier = Modifier.fillMaxWidth().background(PanelSoft, RoundedCornerShape(15.dp)).padding(18.dp),
                    contentAlignment = Alignment.Center
                ) {
                    Column(horizontalAlignment = Alignment.CenterHorizontally) {
                        Text("⌁", fontSize = 30.sp, color = Cyan)
                        Spacer(Modifier.height(5.dp))
                        Text("Todavía no hay dispositivos", fontWeight = FontWeight.SemiBold, fontSize = 13.sp)
                        Text("La detección Wi-Fi estará en la próxima etapa", color = Muted, fontSize = 11.sp)
                    }
                }
                Spacer(Modifier.height(12.dp))
                OutlinedButton(onClick = onReceive, modifier = Modifier.fillMaxWidth()) {
                    Text("Preparar recepción")
                }
            }
        }

        Card(colors = CardDefaults.cardColors(containerColor = Panel), shape = RoundedCornerShape(20.dp)) {
            Column(Modifier.padding(17.dp)) {
                Text("Diseñada para compartir", fontSize = 16.sp, fontWeight = FontWeight.Bold)
                Spacer(Modifier.height(13.dp))
                FeatureLine("⚡", "Alta velocidad", "Conexiones locales directas")
                FeatureLine("↻", "Reanudar envíos", "Continuar después de desconectarse")
                FeatureLine("▤", "Carpetas completas", "Conservar nombres y subcarpetas")
                FeatureLine("▣", "Instalador Android", "APK, splits y archivos OBB compatibles")
            }
        }

        Text(statusMessage, color = Muted, fontSize = 11.sp, lineHeight = 16.sp)
    }
}

@Composable
private fun MetricCard(
    modifier: Modifier = Modifier,
    title: String,
    value: String,
    caption: String
) {
    Card(modifier = modifier, colors = CardDefaults.cardColors(containerColor = Panel), shape = RoundedCornerShape(18.dp)) {
        Column(Modifier.padding(15.dp)) {
            Text(title, color = Muted, fontSize = 9.sp, fontWeight = FontWeight.Bold, letterSpacing = 1.sp)
            Spacer(Modifier.height(7.dp))
            Text(value, fontSize = 20.sp, fontWeight = FontWeight.ExtraBold, color = Cyan)
            Text(caption, fontSize = 10.sp, color = Muted)
        }
    }
}

@Composable
private fun FeatureLine(symbol: String, title: String, description: String) {
    Row(
        modifier = Modifier.fillMaxWidth().padding(vertical = 7.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Box(
            modifier = Modifier.size(38.dp).background(PanelSoft, RoundedCornerShape(12.dp)),
            contentAlignment = Alignment.Center
        ) {
            Text(symbol, fontSize = 19.sp, color = Cyan)
        }
        Spacer(Modifier.width(12.dp))
        Column {
            Text(title, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
            Text(description, fontSize = 10.sp, color = Muted)
        }
    }
}

@Composable
private fun TransfersContent(selectedCount: Int) {
    Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
        Text("Transferencias", fontSize = 25.sp, fontWeight = FontWeight.ExtraBold)
        Text("Tus envíos activos, pendientes y reanudables aparecerán aquí.", color = Muted, fontSize = 13.sp)
        Card(colors = CardDefaults.cardColors(containerColor = Panel), shape = RoundedCornerShape(20.dp)) {
            Column(Modifier.fillMaxWidth().padding(18.dp)) {
                Text("Cola de transferencias", fontWeight = FontWeight.Bold)
                Spacer(Modifier.height(8.dp))
                Text(
                    if (selectedCount > 0) "${selectedCount} archivo(s) seleccionados en esta sesión." else "Todavía no hay transferencias.",
                    color = Muted, fontSize = 12.sp
                )
                Spacer(Modifier.height(8.dp))
                Text("El motor guardará el progreso por bloques para continuar después de una desconexión.", fontSize = 12.sp, color = Muted)
            }
        }
    }
}

@Composable
private fun PlaceholderContent(symbol: String, title: String, body: String) {
    Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
        Text(title, fontSize = 25.sp, fontWeight = FontWeight.ExtraBold)
        Card(colors = CardDefaults.cardColors(containerColor = Panel), shape = RoundedCornerShape(22.dp)) {
            Column(
                modifier = Modifier.fillMaxWidth().padding(24.dp),
                horizontalAlignment = Alignment.CenterHorizontally
            ) {
                Text(symbol, color = Cyan, fontSize = 42.sp)
                Spacer(Modifier.height(10.dp))
                Text(title, fontWeight = FontWeight.Bold, fontSize = 17.sp)
                Spacer(Modifier.height(7.dp))
                Text(body, color = Muted, fontSize = 12.sp, lineHeight = 18.sp)
                Spacer(Modifier.height(12.dp))
                Text("MÓDULO PLANIFICADO", color = Lime, fontSize = 10.sp, fontWeight = FontWeight.Bold, letterSpacing = 1.sp)
            }
        }
    }
}
