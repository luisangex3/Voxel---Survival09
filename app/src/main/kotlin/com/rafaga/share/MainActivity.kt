package com.rafaga.share

import android.net.Uri
import android.content.ClipData
import android.content.Context
import android.content.Intent
import android.Manifest
import org.json.JSONObject
import com.google.zxing.BarcodeFormat
import com.google.zxing.EncodeHintType
import com.google.zxing.qrcode.QRCodeWriter
import com.google.zxing.qrcode.decoder.ErrorCorrectionLevel
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions
import android.app.Activity
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.media.ThumbnailUtils
import android.os.Handler
import android.os.Looper
import android.util.Size as AndroidSize
import androidx.compose.foundation.Image
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.produceState
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.core.content.FileProvider
import com.rafaga.share.storage.FolderZipPacker
import com.rafaga.share.storage.StorageBrowserContent
import androidx.documentfile.provider.DocumentFile
import com.rafaga.share.transfer.HotspotTransferEngine
import com.rafaga.share.installer.ApkInstallResult
import com.rafaga.share.installer.ApkPackageInstaller
import com.rafaga.share.transfer.HotspotInvite
import com.rafaga.share.transfer.IncomingConnectionRequest
import com.rafaga.share.transfer.NearbyPeer
import com.rafaga.share.transfer.NearbyTransferListener
import com.rafaga.share.transfer.TransferHistoryStore
import com.rafaga.share.transfer.TransferRecord
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.File
import java.util.concurrent.Executors
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.os.StatFs
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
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
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TextField
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

private val Background = Color(0xFF303030)
private val HeaderColor = Color(0xFF333333)
private val CardColor = Color(0xFF1B1B1B)
private val CardSoft = Color(0xFF252525)
private val TextMain = Color(0xFFF2F2F2)
private val TextMuted = Color(0xFF9E9E9E)
private val Cyan = Color(0xFF19B8E8)
private val Blue = Color(0xFF4057F4)
private val Pink = Color(0xFFF20A50)
private val Purple = Color(0xFF7933ED)
private val Green = Color(0xFF00CDA5)

private fun createInviteQrPayload(invite: HotspotInvite, deviceName: String): String =
    JSONObject()
        .put("app", "rafaga")
        .put("version", 1)
        .put("ssid", invite.ssid)
        .put("password", invite.password)
        .put("security", invite.securityType)
        .put("host", invite.hostAddress)
        .put("token", invite.pairingToken)
        .put("mode", if (invite.existingWifi) "existing-wifi" else "hotspot")
        .put("port", 45872)
        .put("device", deviceName)
        .put("createdAt", System.currentTimeMillis())
        .toString()

@Composable
private fun QrCodeImage(payload: String, modifier: Modifier = Modifier) {
    val bitmap = remember(payload) {
        runCatching {
            val hints = hashMapOf<EncodeHintType, Any>(
                EncodeHintType.MARGIN to 1,
                EncodeHintType.ERROR_CORRECTION to ErrorCorrectionLevel.M
            )
            val matrix = QRCodeWriter().encode(payload, BarcodeFormat.QR_CODE, 640, 640, hints)
            val pixels = IntArray(matrix.width * matrix.height) { index ->
                if (matrix[index % matrix.width, index / matrix.width]) {
                    android.graphics.Color.BLACK
                } else {
                    android.graphics.Color.WHITE
                }
            }
            Bitmap.createBitmap(matrix.width, matrix.height, Bitmap.Config.ARGB_8888).apply {
                setPixels(pixels, 0, matrix.width, 0, 0, matrix.width, matrix.height)
            }
        }.getOrNull()
    }
    if (bitmap != null) {
        Image(
            bitmap = bitmap.asImageBitmap(),
            contentDescription = "Código QR para unirse al grupo RÁFAGA",
            modifier = modifier
        )
    } else {
        Text("No se pudo generar el código QR.", color = TextMuted, fontSize = 11.sp)
    }
}

class MainActivity : ComponentActivity() {
    private val incomingSharedUris = mutableStateOf<List<Uri>>(emptyList())

    @Suppress("DEPRECATION")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        incomingSharedUris.value = extractSharedUris(intent)
        window.statusBarColor = android.graphics.Color.rgb(48, 48, 48)
        window.navigationBarColor = android.graphics.Color.rgb(48, 48, 48)
        window.decorView.systemUiVisibility = 0
        setContent {
            val sharedUris by incomingSharedUris
            RafagaTheme {
                Surface(modifier = Modifier.fillMaxSize(), color = Background) {
                    RafagaApp(
                        incomingSharedUris = sharedUris,
                        onConsumeSharedUris = { incomingSharedUris.value = emptyList() }
                    )
                }
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        incomingSharedUris.value = extractSharedUris(intent)
    }

    @Suppress("DEPRECATION")
    private fun extractSharedUris(source: Intent?): List<Uri> {
        if (source == null) return emptyList()
        val result = linkedSetOf<Uri>()
        when (source.action) {
            Intent.ACTION_SEND -> {
                val uri = if (Build.VERSION.SDK_INT >= 33) {
                    source.getParcelableExtra(Intent.EXTRA_STREAM, Uri::class.java)
                } else {
                    source.getParcelableExtra(Intent.EXTRA_STREAM) as? Uri
                }
                uri?.let(result::add)
                source.data?.let(result::add)
            }
            Intent.ACTION_SEND_MULTIPLE -> {
                val list = if (Build.VERSION.SDK_INT >= 33) {
                    source.getParcelableArrayListExtra(Intent.EXTRA_STREAM, Uri::class.java)
                } else {
                    source.getParcelableArrayListExtra<Uri>(Intent.EXTRA_STREAM)
                }
                list?.filterNotNull()?.forEach(result::add)
            }
        }
        source.clipData?.let { clip ->
            for (index in 0 until clip.itemCount) {
                clip.getItemAt(index).uri?.let(result::add)
            }
        }
        return result.toList()
    }
}

private enum class RafagaTab(val title: String, val icon: String) {
    HOME("Inicio", "home"),
    HISTORY("Historial", "history"),
    ME("Yo", "person")
}

private data class StorageSnapshot(
    val total: Long,
    val used: Long,
    val available: Long
) {
    val usedRatio: Float
        get() = if (total > 0L) (used.toFloat() / total.toFloat()).coerceIn(0f, 1f) else 0f
}

private fun readStorage(path: String): StorageSnapshot? = try {
    val stat = StatFs(path)
    val total = stat.totalBytes
    val available = stat.availableBytes
    StorageSnapshot(total, (total - available).coerceAtLeast(0L), available)
} catch (_: Exception) {
    null
}

private fun formatBytes(value: Long): String {
    if (value <= 0L) return "0 GB"
    val gb = value / (1024.0 * 1024.0 * 1024.0)
    return if (gb >= 1.0) String.format(java.util.Locale.getDefault(), "%.1f GB", gb)
    else String.format(java.util.Locale.getDefault(), "%.0f MB", value / (1024.0 * 1024.0))
}

@Composable
private fun RafagaTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = darkColorScheme(
            primary = Cyan,
            secondary = Pink,
            background = Background,
            surface = CardColor,
            onSurface = TextMain,
            onBackground = TextMain
        ),
        content = content
    )
}

@Composable
private fun RafagaApp(
    incomingSharedUris: List<Uri> = emptyList(),
    onConsumeSharedUris: () -> Unit = {}
) {
    val context = LocalContext.current
    val historyStore = remember(context) { TransferHistoryStore(context) }
    val apkInstaller = remember(context) { ApkPackageInstaller(context) }
    val apkExecutor = remember { Executors.newSingleThreadExecutor() }
    val mainHandler = remember { Handler(Looper.getMainLooper()) }

    var selectedTab by remember { mutableStateOf(RafagaTab.HOME) }
    var selectedFiles by remember { mutableStateOf<List<Uri>>(emptyList()) }
    var showStorageBrowser by remember { mutableStateOf(false) }
    val storagePreferences = remember(context) {
        context.getSharedPreferences("rafaga-storage", 0)
    }
    var storageTarget by remember { mutableStateOf("internal") }
    var internalStorageTreeUri by remember(storagePreferences) {
        mutableStateOf(
            storagePreferences.getString(
                "internal_tree_uri",
                storagePreferences.getString("tree_uri", null)
            )?.let(Uri::parse)
        )
    }
    var sdStorageTreeUri by remember(storagePreferences) {
        mutableStateOf(storagePreferences.getString("sd_tree_uri", null)?.let(Uri::parse))
    }
    val storageTreeUri = if (storageTarget == "sd") sdStorageTreeUri else internalStorageTreeUri

    var dialogTitle by remember { mutableStateOf<String?>(null) }
    var dialogMessage by remember { mutableStateOf<String?>(null) }
    val devicePreferences = remember(context) { context.getSharedPreferences("rafaga-device", Context.MODE_PRIVATE) }
    var deviceName by remember(devicePreferences) {
        mutableStateOf(devicePreferences.getString("device_name", Build.MODEL.ifBlank { "Mi dispositivo" }) ?: "Mi dispositivo")
    }
    var showEditDeviceName by remember { mutableStateOf(false) }
    var editDeviceNameText by remember { mutableStateOf(deviceName) }
    var selectingApksForInstall by remember { mutableStateOf(false) }
    var connectionStatus by remember { mutableStateOf("Todavía no estás buscando dispositivos") }
    var pendingConnection by remember { mutableStateOf<IncomingConnectionRequest?>(null) }
    var pendingConnectionResponse by remember { mutableStateOf<((Boolean) -> Unit)?>(null) }
    var pendingGroupRole by remember { mutableStateOf<String?>(null) }
    var hotspotInvite by remember { mutableStateOf<HotspotInvite?>(null) }
    var showCreateGroupDialog by remember { mutableStateOf(false) }
    var pendingQrInvite by remember { mutableStateOf<HotspotInvite?>(null) }
    var showJoinHotspotDialog by remember { mutableStateOf(false) }
    var joinSsid by remember { mutableStateOf("") }
    var joinPassword by remember { mutableStateOf("") }
    var joinHostAddress by remember { mutableStateOf("") }
    var joinSecurityType by remember { mutableStateOf(1) }
    var joinPairingToken by remember { mutableStateOf("") }
    var isSearchingPeers by remember { mutableStateOf(false) }
    var isJoiningGroup by remember { mutableStateOf(false) }
    var isHostingGroup by remember { mutableStateOf(false) }
    var waitingForQrWifi by remember { mutableStateOf(false) }
    var wifiPanelAttempted by remember { mutableStateOf(false) }
    var wifiPanelResultTick by remember { mutableStateOf(0) }
    var pendingWifiAction by remember { mutableStateOf<String?>(null) }
    var waitingForWifiAction by remember { mutableStateOf(false) }

    LaunchedEffect(incomingSharedUris) {
        if (incomingSharedUris.isNotEmpty()) {
            incomingSharedUris.forEach { uri ->
                runCatching {
                    context.contentResolver.takePersistableUriPermission(
                        uri,
                        Intent.FLAG_GRANT_READ_URI_PERMISSION
                    )
                }
            }
            selectedFiles = (selectedFiles + incomingSharedUris).distinct()
            selectedTab = RafagaTab.HOME
            dialogTitle = "Archivos compartidos con RÁFAGA"
            dialogMessage = incomingSharedUris.size.toString() +
                " archivo(s) recibidos desde otra aplicación. Conecta un teléfono cercano y pulsa Enviar."
            onConsumeSharedUris()
        }
    }

    val connectedPeers = remember { mutableStateListOf<NearbyPeer>() }
    val discoveredPeers = remember { mutableStateListOf<NearbyPeer>() }
    val transferRows = remember(historyStore) {
        mutableStateListOf<TransferRecord>().apply {
            addAll(historyStore.recent())
        }
    }

    val engine = remember(context, historyStore) {
        runCatching {
            HotspotTransferEngine(
                context = context,
                history = historyStore,
                listener = object : NearbyTransferListener {
                    override fun onPeerFound(peer: NearbyPeer) {
                        if (connectedPeers.none { it.endpointId == peer.endpointId } &&
                            discoveredPeers.none { it.endpointId == peer.endpointId }
                        ) discoveredPeers.add(peer)
                    }

                    override fun onPeerLost(endpointId: String) {
                        discoveredPeers.removeAll { it.endpointId == endpointId }
                    }

                    override fun onConnectionRequest(
                        request: IncomingConnectionRequest,
                        respond: (Boolean) -> Unit
                    ) {
                        pendingConnection = request
                        pendingConnectionResponse = respond
                    }

                    override fun onConnectionChanged(
                        endpointId: String,
                        deviceName: String,
                        connected: Boolean,
                        peerId: String
                    ) {
                        if (connected) {
                            discoveredPeers.removeAll { it.endpointId == endpointId }
                            val peer = NearbyPeer(endpointId, deviceName, peerId)
                            if (connectedPeers.none { it.endpointId == endpointId }) {
                                connectedPeers.add(peer)
                            }
                            isJoiningGroup = false
                            connectionStatus = "Conectado con " + deviceName
                        } else {
                            isJoiningGroup = false
                            connectedPeers.removeAll { it.endpointId == endpointId }
                            connectionStatus = "Conexión interrumpida con " + deviceName
                            transferRows.replaceAll { row ->
                                val sameDevice = if (peerId.isNotBlank()) row.peerId == peerId else row.peerName == deviceName
                                if (sameDevice && (row.status == "SENDING" || row.status == "RECEIVING")) {
                                    row.copy(status = "PAUSED", updatedAt = System.currentTimeMillis())
                                } else row
                            }
                        }
                    }

                    override fun onTransferChanged(record: TransferRecord) {
                        val index = transferRows.indexOfFirst { it.id == record.id }
                        if (index >= 0) transferRows[index] = record else transferRows.add(0, record)
                    }

                    override fun onFileReceived(record: TransferRecord) {
                        val index = transferRows.indexOfFirst { it.id == record.id }
                        if (index >= 0) transferRows[index] = record else transferRows.add(0, record)
                    }

                    override fun onHotspotReady(invite: HotspotInvite) {
                        hotspotInvite = invite
                        isHostingGroup = true
                    }

                    override fun onStatus(message: String) {
                        connectionStatus = message
                    }

                    override fun onError(message: String) {
                        connectionStatus = message
                        isSearchingPeers = false
                        isJoiningGroup = false
                        isHostingGroup = false
                        dialogTitle = "Conexión"
                        dialogMessage = message
                    }
                }
            )
        }.getOrNull()
    }

    val wifiPanelLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.StartActivityForResult()
    ) {
        wifiPanelResultTick += 1
    }

    val qrScannerLauncher = rememberLauncherForActivityResult(ScanContract()) { result ->
        val raw = result.contents
        if (!raw.isNullOrBlank()) {
            runCatching {
                val invite = JSONObject(raw)
                require(invite.optString("app") == "rafaga" && invite.optInt("version") == 1) {
                    "Este código QR no pertenece a RÁFAGA."
                }
                val ssid = invite.optString("ssid").trim()
                val password = invite.optString("password")
                val host = invite.optString("host").trim()
                val security = invite.optInt("security", 1)
                val pairingToken = invite.optString("token")
                val existingWifi = invite.optString("mode") == "existing-wifi"
                require(pairingToken.length in 32..64) { "El código de invitación está incompleto." }
                require(ssid.isNotBlank() && ssid.length <= 32) { "El código no contiene un nombre de red válido." }
                require(password.length <= 63) { "La contraseña del grupo no es válida." }
                require(host.isBlank() || host.matches(Regex("[0-9.]+"))) { "La dirección del grupo no es válida." }
                joinSsid = ssid
                joinPassword = password
                joinHostAddress = host
                require(security in 0..5) { "El modo de seguridad de este grupo no es compatible." }
                joinSecurityType = security
                joinPairingToken = pairingToken
                val scannedInvite = HotspotInvite(ssid, password, host, security, pairingToken, existingWifi)
                wifiPanelAttempted = false
                waitingForQrWifi = false
                if (existingWifi) {
                    pendingQrInvite = scannedInvite
                } else if (Build.VERSION.SDK_INT < 29) {
                    showJoinHotspotDialog = true
                    connectionStatus = "QR leído. Conéctate al punto de acceso desde Ajustes Wi-Fi y vuelve a RÁFAGA."
                } else {
                    pendingQrInvite = scannedInvite
                }
            }.onFailure { error ->
                dialogTitle = "Código QR no válido"
                dialogMessage = error.message ?: "No se pudieron leer los datos de conexión."
            }
        }
    }

    fun scanRafagaQr() {
        val options = ScanOptions().apply {
            setDesiredBarcodeFormats(ScanOptions.QR_CODE)
            setPrompt("Escanea el QR del teléfono que creó el grupo")
            setBeepEnabled(false)
            setOrientationLocked(false)
        }
        qrScannerLauncher.launch(options)
    }

    LaunchedEffect(connectedPeers.size) {
        if (connectedPeers.isNotEmpty() && isSearchingPeers) {
            engine?.stopDiscovery()
            isSearchingPeers = false
            discoveredPeers.clear()
        }
    }

    val permissionLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.RequestMultiplePermissions()
    ) { results ->
        if (results.values.all { it }) {
            when (pendingGroupRole) {
                "host" -> {
                    hotspotInvite = null
                    engine?.startHostingGroup()
                    connectionStatus = "Creando una red local RÁFAGA…"
                }
                "join" -> {
                    engine?.startJoiningGroup()
                    showJoinHotspotDialog = true
                    connectionStatus = "Introduce los datos de la red que creó el otro teléfono."
                }
                "join-qr" -> {
                    pendingQrInvite?.let { invite ->
                        engine?.joinHotspot(invite.ssid, invite.password, invite.hostAddress, invite.securityType, invite.pairingToken)
                    }
                    pendingQrInvite = null
                    connectionStatus = "Solicitando conexión a la red RÁFAGA…"
                }
                "host-wifi" -> {
                    engine?.startHostingOnCurrentWifi()
                    connectionStatus = "Preparando grupo en la Wi-Fi actual…"
                }
                "search" -> {
                    engine?.startDiscovery()
                    isSearchingPeers = true
                }
                else -> {
                    engine?.startHostingGroup()
                    connectionStatus = "Creando una red local RÁFAGA…"
                }
            }
            pendingGroupRole = null
        } else {
            pendingGroupRole = null
            pendingQrInvite = null
            isSearchingPeers = false
            isJoiningGroup = false
            isHostingGroup = false
            connectionStatus = "Necesitamos permisos de dispositivos cercanos para buscar teléfonos."
            dialogTitle = "Permisos necesarios"
            dialogMessage = "Permite el acceso a dispositivos cercanos para que RÁFAGA pueda encontrar otros teléfonos. No se usa esta información para determinar tu ubicación."
        }
    }

    LaunchedEffect(pendingQrInvite, wifiPanelResultTick) {
        val invite = pendingQrInvite ?: return@LaunchedEffect
        val wifiManager = context.applicationContext.getSystemService(Context.WIFI_SERVICE) as? android.net.wifi.WifiManager
        if (wifiManager?.isWifiEnabled == false) {
            waitingForQrWifi = true
            dialogTitle = "Activa el Wi-Fi"
            dialogMessage = "RÁFAGA conservará esta invitación. Enciende el Wi-Fi y pulsa «Reintentar conexión»."
            if (!wifiPanelAttempted) {
                wifiPanelAttempted = true
                runCatching {
                    val intent = if (Build.VERSION.SDK_INT >= 29) {
                        Intent(Settings.Panel.ACTION_WIFI)
                    } else {
                        Intent(Settings.ACTION_WIFI_SETTINGS)
                    }
                    wifiPanelLauncher.launch(intent)
                }
            }
            return@LaunchedEffect
        }
        waitingForQrWifi = false
        wifiPanelAttempted = false
        isJoiningGroup = true
        if (invite.existingWifi) {
            engine?.connectToCurrentWifi(invite.hostAddress, invite.pairingToken)
            pendingQrInvite = null
            return@LaunchedEffect
        }
        if (Build.VERSION.SDK_INT < 29) return@LaunchedEffect
        val requiredPermission = if (Build.VERSION.SDK_INT >= 33) {
            Manifest.permission.NEARBY_WIFI_DEVICES
        } else {
            Manifest.permission.ACCESS_FINE_LOCATION
        }
        if (context.checkSelfPermission(requiredPermission) == PackageManager.PERMISSION_GRANTED) {
            engine?.joinHotspot(invite.ssid, invite.password, invite.hostAddress, invite.securityType, invite.pairingToken)
            pendingQrInvite = null
        } else {
            pendingGroupRole = "join-qr"
            permissionLauncher.launch(arrayOf(requiredPermission))
        }
    }

    val filePicker = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.OpenMultipleDocuments()
    ) { uris ->
        if (uris.isNotEmpty()) {
            if (selectingApksForInstall) {
                apkExecutor.execute {
                    val result = apkInstaller.installSelected(uris)
                    mainHandler.post {
                        when (result) {
                            is ApkInstallResult.NeedsPermission -> {
                                dialogTitle = "Permitir instalaciones"
                                dialogMessage = "Android necesita que autorices a RÁFAGA como fuente de instalación. Activa el permiso y vuelve a seleccionar el APK."
                                context.startActivity(result.settingsIntent)
                            }
                            is ApkInstallResult.Ready -> {
                                dialogTitle = "Preparando instalación"
                                dialogMessage = "Conjunto validado para " + result.packageName +
                                    ". Android mostrará su confirmación de instalación." +
                                    if (result.obbFilesPreserved > 0) {
                                        " Se conservaron " + result.obbFilesPreserved +
                                            " archivo(s) OBB en el almacenamiento privado de RÁFAGA; su ubicación final depende de los permisos que permita Android."
                                    } else ""
                            }
                            is ApkInstallResult.Rejected -> {
                                dialogTitle = "No se puede instalar"
                                dialogMessage = result.reason
                            }
                        }
                    }
                }
            } else {
                uris.forEach { uri ->
                    runCatching {
                        context.contentResolver.takePersistableUriPermission(
                            uri,
                            android.content.Intent.FLAG_GRANT_READ_URI_PERMISSION
                        )
                    }
                }
                selectedFiles = uris
                dialogTitle = "Archivos preparados"
                dialogMessage = uris.size.toString() + " archivo(s) seleccionados. Conecta con un dispositivo cercano y pulsa Enviar para comenzar."
            }
        }
        selectingApksForInstall = false
    }

    val folderPicker = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.OpenDocumentTree()
    ) { uri: Uri? ->
        if (uri != null) {
            runCatching {
                context.contentResolver.takePersistableUriPermission(
                    uri,
                    Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION
                )
            }
            val preferenceKey = if (storageTarget == "sd") "sd_tree_uri" else "internal_tree_uri"
            storagePreferences.edit().putString(preferenceKey, uri.toString()).apply()
            if (storageTarget == "sd") {
                sdStorageTreeUri = uri
            } else {
                internalStorageTreeUri = uri
            }
            showStorageBrowser = true
            connectionStatus = "Carpeta autorizada. Ya puedes navegarla desde RÁFAGA."
        }
    }

    fun pickFiles(mime: String = "*/*") {
        selectingApksForInstall = false
        filePicker.launch(arrayOf(mime))
    }

    fun pickLocalApkForInstall() {
        selectingApksForInstall = true
        filePicker.launch(arrayOf("*/*"))
    }

    fun startLocalConnection(groupRole: String? = null) {
        val wifiManager = context.applicationContext.getSystemService(Context.WIFI_SERVICE) as? android.net.wifi.WifiManager
        if (wifiManager?.isWifiEnabled == false) {
            pendingWifiAction = groupRole
            waitingForWifiAction = true
            dialogTitle = "Activa el Wi-Fi"
            dialogMessage = "RÁFAGA conservará esta acción. Enciende el Wi-Fi y vuelve a la aplicación para continuar automáticamente."
            runCatching {
                val intent = if (Build.VERSION.SDK_INT >= 29) {
                    Intent(Settings.Panel.ACTION_WIFI)
                } else {
                    Intent(Settings.ACTION_WIFI_SETTINGS)
                }
                wifiPanelLauncher.launch(intent)
            }
            return
        }
        val wifiEngine = engine
        if (wifiEngine == null) {
            connectionStatus = "Este teléfono no pudo iniciar la red Wi‑Fi local."
            dialogTitle = "Hotspot local no disponible"
            dialogMessage = "Comprueba que el Wi‑Fi esté activado y que el teléfono no tenga otro punto de acceso activo. RÁFAGA utiliza una red local sin Internet."
            return
        }

        isHostingGroup = groupRole == "host" || groupRole == "host-wifi"
        val required = mutableListOf<String>()
        if (Build.VERSION.SDK_INT >= 33) {
            required += Manifest.permission.NEARBY_WIFI_DEVICES
        } else {
            required += Manifest.permission.ACCESS_FINE_LOCATION
        }

        val missing = required.filter {
            context.checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED
        }
        pendingGroupRole = groupRole
        if (groupRole == "host") hotspotInvite = null
        if (missing.isEmpty()) {
            when (groupRole) {
                "host" -> {
                    hotspotInvite = null
                    wifiEngine.startHostingGroup()
                    connectionStatus = "Creando una red local RÁFAGA…"
                }
                "host-wifi" -> {
                    hotspotInvite = null
                    wifiEngine.startHostingOnCurrentWifi()
                    connectionStatus = "Preparando grupo en la Wi-Fi actual…"
                }
                "search" -> {
                    wifiEngine.startDiscovery()
                    isSearchingPeers = true
                }
                "join" -> {
                    wifiEngine.startJoiningGroup()
                    showJoinHotspotDialog = true
                    connectionStatus = "Introduce los datos del teléfono que comparte."
                }
                else -> {
                    wifiEngine.startHostingGroup()
                    connectionStatus = "Creando una red local RÁFAGA…"
                }
            }
            pendingGroupRole = null
        } else {
            permissionLauncher.launch(missing.toTypedArray())
        }
    }

    LaunchedEffect(wifiPanelResultTick) {
        val action = pendingWifiAction ?: return@LaunchedEffect
        val wifiManager = context.applicationContext.getSystemService(Context.WIFI_SERVICE) as? android.net.wifi.WifiManager
        if (wifiManager?.isWifiEnabled == true) {
            pendingWifiAction = null
            waitingForWifiAction = false
            dialogTitle = null
            dialogMessage = null
            startLocalConnection(action)
        } else {
            waitingForWifiAction = true
            dialogTitle = "Wi-Fi todavía apagado"
            dialogMessage = "La acción sigue guardada. Enciende el Wi-Fi y pulsa «Reintentar» para continuar."
        }
    }

    fun sendSelectedFiles() {
        if (connectedPeers.isEmpty()) {
            dialogTitle = "Conecta un dispositivo"
            dialogMessage = "Primero conecta con uno o varios teléfonos cercanos para enviar los archivos seleccionados."
            return
        }
        if (selectedFiles.isEmpty()) {
            dialogTitle = "Selecciona archivos"
            dialogMessage = "Elige fotos, vídeos, música, documentos o APK antes de enviar."
            return
        }
        connectedPeers.toList().forEach { peer ->
            engine?.sendUris(peer.endpointId, selectedFiles)
        }
        connectionStatus = "Enviando " + selectedFiles.size + " archivo(s) a " + connectedPeers.size + " dispositivo(s)"
    }

    fun copyHotspotInvite(invite: HotspotInvite) {
        val security = when (invite.securityType) {
            0 -> "OPEN"
            2 -> "WPA2/WPA3"
            3 -> "WPA3"
            4 -> "OWE TRANSITION"
            5 -> "OWE"
            else -> "WPA2"
        }
        val address = invite.hostAddress.ifBlank { "Automática en Android 10+" }
        val details = if (invite.existingWifi) {
            "RÁFAGA\nModo: misma Wi-Fi\nDirección: $address\nPuerto: 45872\nEl receptor debe estar conectado a la misma red."
        } else {
            "RÁFAGA\nRed: ${invite.ssid}\nContraseña: ${invite.password}\nSeguridad: $security\nDirección: $address\nPuerto: 45872"
        }
        val clipboard = context.getSystemService(Context.CLIPBOARD_SERVICE) as android.content.ClipboardManager
        clipboard.setPrimaryClip(ClipData.newPlainText("Conexión RÁFAGA", details))
        dialogTitle = "Datos copiados"
        dialogMessage = "Comparte el nombre de red, contraseña y dirección con el otro teléfono."
    }

    fun pauseTransfer(record: TransferRecord) {
        engine?.pauseTransfer(record.id)
    }

    fun resumeTransfer(record: TransferRecord) {
        if (record.sourceUri.isBlank()) {
            dialogTitle = "No se puede reanudar"
            dialogMessage = "El archivo original ya no está disponible. Selecciónalo otra vez para crear un nuevo envío."
            return
        }

        val peer = if (record.peerId.isNotBlank()) {
            connectedPeers.firstOrNull { it.peerId == record.peerId }
        } else {
            connectedPeers.firstOrNull { it.name == record.peerName }
        }
        if (peer == null) {
            selectedTab = RafagaTab.HOME
            startLocalConnection("join")
            dialogTitle = "Reconectando dispositivo"
            dialogMessage = "Conecta con " + record.peerName + ". Cuando vuelva a estar conectado, RÁFAGA podrá continuar desde el último bloque confirmado."
            return
        }

        val source = runCatching { Uri.parse(record.sourceUri) }.getOrNull()
        if (source == null) {
            dialogTitle = "Archivo de origen no disponible"
            dialogMessage = "Selecciona nuevamente el archivo original. El receptor conservará los bloques que ya recibió."
            return
        }

        engine?.sendUris(peer.endpointId, listOf(source))
        connectionStatus = "Reanudando " + record.name + " con " + peer.name
    }

    fun installReceivedApk(record: TransferRecord) {
        if (record.localUri.isBlank()) return
        val uri = Uri.parse(record.localUri)
        apkExecutor.execute {
            val result = apkInstaller.installSelected(listOf(uri))
            mainHandler.post {
                when (result) {
                    is ApkInstallResult.NeedsPermission -> {
                        dialogTitle = "Permitir instalaciones"
                        dialogMessage = "Activa el permiso para permitir que RÁFAGA solicite la instalación y vuelve a tocar Instalar."
                        context.startActivity(result.settingsIntent)
                    }
                    is ApkInstallResult.Ready -> {
                        dialogTitle = "Preparando instalación"
                        dialogMessage = "Paquete validado para " + result.packageName +
                            ". Confirma la instalación en Android." +
                            if (result.obbFilesPreserved > 0) {
                                " Se conservaron " + result.obbFilesPreserved +
                                    " archivo(s) OBB en el almacenamiento privado de RÁFAGA; su ubicación final depende de los permisos que permita Android."
                            } else ""
                    }
                    is ApkInstallResult.Rejected -> {
                        dialogTitle = "APK no válido"
                        dialogMessage = result.reason
                    }
                }
            }
        }
    }

    fun shareableUri(record: TransferRecord): Uri? {
        if (record.localUri.isBlank()) return null
        return runCatching {
            val stored = Uri.parse(record.localUri)
            if (stored.scheme == "file") {
                val path = stored.path ?: return null
                FileProvider.getUriForFile(
                    context,
                    context.packageName + ".fileprovider",
                    File(path)
                )
            } else {
                stored
            }
        }.getOrNull()
    }

    fun openReceivedFile(record: TransferRecord) {
        val uri = shareableUri(record)
        if (uri == null) {
            dialogTitle = "Archivo no disponible"
            dialogMessage = "No se pudo localizar el archivo recibido."
            return
        }
        try {
            val type = record.mimeType.takeIf { it.isNotBlank() } ?: "*/*"
            val viewIntent = Intent(Intent.ACTION_VIEW).apply {
                setDataAndType(uri, type)
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            }
            context.startActivity(Intent.createChooser(viewIntent, "Abrir archivo"))
        } catch (_: Exception) {
            dialogTitle = "No hay una aplicación compatible"
            dialogMessage = "No encontramos una aplicación que pueda abrir este archivo. Puedes compartirlo con otra app."
        }
    }

    fun shareReceivedFile(record: TransferRecord) {
        val uri = shareableUri(record)
        if (uri == null) {
            dialogTitle = "Archivo no disponible"
            dialogMessage = "No se pudo localizar el archivo recibido."
            return
        }
        try {
            val shareIntent = Intent(Intent.ACTION_SEND).apply {
                type = record.mimeType.takeIf { it.isNotBlank() } ?: "*/*"
                putExtra(Intent.EXTRA_STREAM, uri)
                clipData = ClipData.newUri(context.contentResolver, record.name, uri)
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            }
            context.startActivity(Intent.createChooser(shareIntent, "Compartir archivo"))
        } catch (_: Exception) {
            dialogTitle = "No se pudo compartir"
            dialogMessage = "No pudimos abrir el menú para compartir este archivo."
        }
    }

        fun shareRafagaApk() {
        try {
            val sourceApk = File(context.applicationInfo.sourceDir)
            if (!sourceApk.isFile || sourceApk.length() <= 0L) {
                throw IllegalStateException("Android no encontró el APK instalado de RÁFAGA.")
            }

            val shareDirectory = File(context.cacheDir, "shared").apply {
                if (!exists() && !mkdirs()) {
                    throw IllegalStateException("No se pudo preparar el APK para compartir.")
                }
            }
            val version = runCatching {
                context.packageManager.getPackageInfo(context.packageName, 0).versionName
            }.getOrNull() ?: "0.6.0"
            val sharedApk = File(shareDirectory, "Rafaga-$version.apk")
            sourceApk.copyTo(sharedApk, overwrite = true)

            val uri = FileProvider.getUriForFile(
                context,
                context.packageName + ".fileprovider",
                sharedApk
            )
            val intent = Intent(Intent.ACTION_SEND).apply {
                type = "application/vnd.android.package-archive"
                putExtra(Intent.EXTRA_STREAM, uri)
                clipData = ClipData.newUri(context.contentResolver, "RÁFAGA $version", uri)
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            }
            context.startActivity(Intent.createChooser(intent, "Compartir RÁFAGA"))
        } catch (error: Exception) {
            dialogTitle = "No se pudo compartir RÁFAGA"
            dialogMessage = error.message ?: "No se pudo preparar el APK instalado."
        }
    }

DisposableEffect(engine) {
        onDispose {
            engine?.stopAll()
            historyStore.close()
            apkExecutor.shutdown()
        }
    }

    Column(modifier = Modifier.fillMaxSize().background(Background)) {
        TopBar(
            tab = selectedTab,
            onHistory = { selectedTab = RafagaTab.HISTORY },
            onAdd = { pickFiles() },
            onMail = {
                dialogTitle = "Soporte RÁFAGA"
                dialogMessage = "Aquí tendremos ayuda, reportes de errores y contacto del proyecto."
            },
            onSettings = {
                dialogTitle = "Ajustes"
                dialogMessage = "En esta sección configuraremos el nombre del dispositivo, las conexiones, las notificaciones, el almacenamiento y el idioma."
            }
        )

        Box(modifier = Modifier.weight(1f)) {
            if (showStorageBrowser) {
                StorageBrowserContent(
                    treeUri = storageTreeUri,
                    appFolder = File(context.getExternalFilesDir(null) ?: context.filesDir, "Rafaga/Outbox"),
                    onRequestFolderPermission = { folderPicker.launch(null) },
                    onClose = { showStorageBrowser = false },
                    onAddSelected = { uris ->
                        selectedFiles = (selectedFiles + uris).distinct()
                        showStorageBrowser = false
                        dialogTitle = "Archivos listos para enviar"
                        dialogMessage = uris.size.toString() + " archivo(s) añadidos a la selección de envío."
                    },
                    onZipFolder = { folder ->
                        apkExecutor.execute {
                            val result = runCatching {
                                FolderZipPacker.createZip(context, folder)
                            }
                            mainHandler.post {
                                result.onSuccess { zipFile ->
                                    selectedFiles = (selectedFiles + Uri.fromFile(zipFile)).distinct()
                                    showStorageBrowser = false
                                    dialogTitle = "Carpeta comprimida"
                                    dialogMessage = "Se creó " + zipFile.name + " y se añadió a la cola de envío."
                                }.onFailure { error ->
                                    dialogTitle = "No se pudo comprimir la carpeta"
                                    dialogMessage = error.message ?: "No se pudo crear el archivo ZIP."
                                }
                            }
                        }
                    }
                )
            } else when (selectedTab) {
                RafagaTab.HOME -> HomeContent(
                    onPickCategory = { pickFiles(it) },
                    onPickFolder = { folderPicker.launch(null) },
                    onBrowseStorage = { target ->
                        storageTarget = target
                        val savedTree = if (target == "sd") sdStorageTreeUri else internalStorageTreeUri
                        if (savedTree == null) folderPicker.launch(null)
                        else showStorageBrowser = true
                    },
                    onHistory = { selectedTab = RafagaTab.HISTORY },
                    connectedPeers = connectedPeers,
                    discoveredPeers = discoveredPeers,
                    connectionStatus = connectionStatus,
                    selectedCount = selectedFiles.size,
                    receivedFiles = transferRows.filter { it.direction == "RECEIVED" && it.status == "COMPLETED" },
                    hotspotInvite = hotspotInvite,
                    qrPayload = hotspotInvite?.let { createInviteQrPayload(it, deviceName) }.orEmpty(),
                    onCopyInvite = { copyHotspotInvite(it) },
                    onCreateGroup = { showCreateGroupDialog = true },
                    onJoinGroup = { scanRafagaQr() },
                    onSearchPeers = { startLocalConnection("search") },
                    onStopSearch = {
                        engine?.stopDiscovery()
                        discoveredPeers.clear()
                        isSearchingPeers = false
                    },
                    onStopGroup = {
                        engine?.stopLocalConnection()
                        hotspotInvite = null
                        pendingQrInvite = null
                        discoveredPeers.clear()
                        isSearchingPeers = false
                        isJoiningGroup = false
                        isHostingGroup = false
                        pendingWifiAction = null
                        waitingForWifiAction = false
                        waitingForQrWifi = false
                    },
                    searchingPeers = isSearchingPeers,
                    isJoiningGroup = isJoiningGroup,
                    isHostingGroup = isHostingGroup,
                    onConnectPeer = { peer ->
                        isJoiningGroup = true
                        engine?.requestConnection(peer.endpointId)
                        connectionStatus = "Conectando con " + peer.name + "…"
                    },
                    onManualJoin = {
                        joinPairingToken = ""
                        startLocalConnection("join")
                    },
                    onSendSelected = { sendSelectedFiles() },
                    onInstallReceivedApk = { installReceivedApk(it) },
                    onOpenReceivedFile = { openReceivedFile(it) },
                    onShareReceivedFile = { shareReceivedFile(it) },
                    onDialog = { title, message ->
                        dialogTitle = title
                        dialogMessage = message
                    }
                )
                RafagaTab.HISTORY -> HistoryContent(
                    selectedCount = selectedFiles.size,
                    records = transferRows,
                    onInstallApk = { installReceivedApk(it) },
                    onOpenFile = { openReceivedFile(it) },
                    onShareFile = { shareReceivedFile(it) },
                    onPause = { pauseTransfer(it) },
                    onResume = { resumeTransfer(it) },
                    onDialog = { title, message ->
                        dialogTitle = title
                        dialogMessage = message
                    },
                    onSelectFiles = {
                        selectedTab = RafagaTab.HOME
                        pickFiles()
                    }
                )
                RafagaTab.ME -> ProfileContent(
                    deviceName = deviceName,
                    onShareApp = { shareRafagaApk() },
                    onEditName = {
                        editDeviceNameText = deviceName
                        showEditDeviceName = true
                    },
                    onHistory = { selectedTab = RafagaTab.HISTORY },
                    onInstallLocalApk = { pickLocalApkForInstall() },
                    onDialog = { title, message ->
                        dialogTitle = title
                        dialogMessage = message
                    }
                )
            }
        }

        BottomNavigation(
            selected = selectedTab,
            onSelect = { selectedTab = it }
        )
    }

    if (showEditDeviceName) {
        AlertDialog(
            onDismissRequest = { showEditDeviceName = false },
            containerColor = CardColor,
            titleContentColor = TextMain,
            textContentColor = TextMuted,
            title = { Text("Nombre del dispositivo", fontWeight = FontWeight.Bold) },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("Este nombre aparecerá cuando otros teléfonos encuentren o reciban archivos de este dispositivo.", color = TextMuted, fontSize = 12.sp)
                    TextField(
                        value = editDeviceNameText,
                        onValueChange = { editDeviceNameText = it.take(28) },
                        singleLine = true,
                        label = { Text("Nombre visible") }
                    )
                }
            },
            confirmButton = {
                TextButton(onClick = {
                    val clean = editDeviceNameText.trim()
                    if (clean.isBlank()) {
                        dialogTitle = "Nombre no válido"
                        dialogMessage = "Escribe un nombre para identificar este teléfono."
                    } else {
                        deviceName = clean
                        devicePreferences.edit().putString("device_name", clean).apply()
                        engine?.refreshDeviceIdentity()
                        showEditDeviceName = false
                    }
                }) { Text("Guardar", color = Cyan) }
            },
            dismissButton = {
                TextButton(onClick = { showEditDeviceName = false }) { Text("Cancelar", color = TextMuted) }
            }
        )
    }

    if (dialogTitle != null) {
        AlertDialog(
            onDismissRequest = {
                if (waitingForQrWifi) {
                    pendingQrInvite = null
                    waitingForQrWifi = false
                    wifiPanelAttempted = false
                }
                if (waitingForWifiAction) {
                    pendingWifiAction = null
                    waitingForWifiAction = false
                }
                dialogTitle = null
                dialogMessage = null
            },
            containerColor = CardColor,
            titleContentColor = TextMain,
            textContentColor = TextMuted,
            title = { Text(dialogTitle!!, fontWeight = FontWeight.Bold) },
            text = { Text(dialogMessage.orEmpty(), lineHeight = 20.sp) },
            confirmButton = {
                TextButton(onClick = {
                    if ((waitingForQrWifi && pendingQrInvite != null) || (waitingForWifiAction && pendingWifiAction != null)) {
                        dialogTitle = null
                        dialogMessage = null
                        val intent = if (Build.VERSION.SDK_INT >= 29) {
                            Intent(Settings.Panel.ACTION_WIFI)
                        } else {
                            Intent(Settings.ACTION_WIFI_SETTINGS)
                        }
                        wifiPanelLauncher.launch(intent)
                    } else {
                        dialogTitle = null
                        dialogMessage = null
                    }
                }) {
                    Text(
                        when {
                            waitingForQrWifi -> "Reintentar conexión"
                            waitingForWifiAction -> "Abrir ajustes Wi-Fi"
                            else -> "Entendido"
                        },
                        color = Cyan
                    )
                }
            }
        )
    }

    if (showCreateGroupDialog) {
        AlertDialog(
            onDismissRequest = { showCreateGroupDialog = false },
            containerColor = CardColor,
            titleContentColor = TextMain,
            textContentColor = TextMuted,
            title = { Text("Crear grupo RÁFAGA", fontWeight = FontWeight.Bold) },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text(
                        "Elige cómo quieres conectar los teléfonos. No se necesita Internet.",
                        color = TextMuted,
                        fontSize = 12.sp,
                        lineHeight = 18.sp
                    )
                    TextButton(onClick = {
                        showCreateGroupDialog = false
                        startLocalConnection("host")
                    }) {
                        RafagaIcon("wifi", color = Green, modifier = Modifier.size(20.dp))
                        Spacer(Modifier.width(8.dp))
                        Text("Crear punto de acceso RÁFAGA + QR", color = Green)
                    }
                    TextButton(onClick = {
                        showCreateGroupDialog = false
                        startLocalConnection("host-wifi")
                    }) {
                        RafagaIcon("wifi", color = Cyan, modifier = Modifier.size(20.dp))
                        Spacer(Modifier.width(8.dp))
                        Text("Usar la Wi-Fi actual", color = Cyan)
                    }
                }
            },
            confirmButton = {
                TextButton(onClick = { showCreateGroupDialog = false }) {
                    Text("Cancelar", color = Pink)
                }
            }
        )
    }

    if (showJoinHotspotDialog) {
        val legacyAndroid = Build.VERSION.SDK_INT < 29
        AlertDialog(
            onDismissRequest = { showJoinHotspotDialog = false },
            containerColor = CardColor,
            titleContentColor = TextMain,
            textContentColor = TextMuted,
            title = { Text("Unirse a RÁFAGA", fontWeight = FontWeight.Bold) },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(9.dp)) {
                    Text(
                        if (legacyAndroid)
                            "Escribe los datos del teléfono que creó el grupo. Después abre Ajustes Wi‑Fi, conecta a esa red y vuelve aquí."
                        else
                            "Escribe los datos que te compartió el otro teléfono. Android mostrará su propia ventana para confirmar la conexión.",
                        color = TextMuted,
                        fontSize = 12.sp,
                        lineHeight = 17.sp
                    )
                    TextField(value = joinSsid, onValueChange = { joinSsid = it }, label = { Text("Nombre de la red Wi‑Fi") }, singleLine = true)
                    TextField(value = joinPassword, onValueChange = { joinPassword = it }, label = { Text("Contraseña") }, singleLine = true)
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("Seguridad de la red", color = TextMuted, fontSize = 11.sp, modifier = Modifier.weight(1f))
                        TextButton(onClick = { joinSecurityType = 1 }) {
                            Text("WPA2", color = if (joinSecurityType == 1) Cyan else TextMuted)
                        }
                        TextButton(onClick = { joinSecurityType = 3 }) {
                            Text("WPA3", color = if (joinSecurityType == 3) Cyan else TextMuted)
                        }
                        TextButton(onClick = {
                            joinSecurityType = 5
                            joinPassword = ""
                        }) {
                            Text("OWE", color = if (joinSecurityType == 5) Cyan else TextMuted)
                        }
                    }
                    if (legacyAndroid) {
                        TextField(value = joinHostAddress, onValueChange = { joinHostAddress = it }, label = { Text("Dirección del teléfono (IP)") }, singleLine = true)
                    } else {
                        Text("La dirección del teléfono se detectará automáticamente al conectarse.", color = TextMuted, fontSize = 10.sp)
                    }
                }
            },
            confirmButton = {
                TextButton(onClick = {
                    if (joinSsid.isBlank() || (legacyAndroid && joinHostAddress.isBlank())) {
                        dialogTitle = "Faltan datos"
                        dialogMessage = if (legacyAndroid) "Escribe el nombre de red y la dirección IP del teléfono que creó el grupo." else "Escribe el nombre de red que creó el otro teléfono."
                    } else if (legacyAndroid) {
                        context.startActivity(Intent(Settings.ACTION_WIFI_SETTINGS))
                        connectionStatus = "Conéctate a " + joinSsid + " en Ajustes Wi‑Fi y vuelve para tocar «Ya me conecté»."
                    } else {
                        showJoinHotspotDialog = false
                        isJoiningGroup = true
                        engine?.joinHotspot(joinSsid, joinPassword, joinHostAddress, joinSecurityType)
                    }
                }) {
                    Text(if (legacyAndroid) "Abrir ajustes Wi‑Fi" else "Conectar", color = Cyan)
                }
            },
            dismissButton = {
                if (legacyAndroid) {
                    TextButton(onClick = {
                        showJoinHotspotDialog = false
                        isJoiningGroup = true
                        engine?.connectToCurrentWifi(joinHostAddress, joinPairingToken)
                    }) {
                        Text("Ya me conecté", color = Green)
                    }
                } else {
                    TextButton(onClick = { showJoinHotspotDialog = false }) {
                        Text("Cancelar", color = Pink)
                    }
                }
            }
        )
    }

    val authRequest = pendingConnection
    if (authRequest != null) {
        AlertDialog(
            onDismissRequest = {
                pendingConnectionResponse?.invoke(false)
                pendingConnectionResponse = null
                pendingConnection = null
            },
            containerColor = CardColor,
            titleContentColor = TextMain,
            textContentColor = TextMuted,
            title = { Text("Verifica el dispositivo", fontWeight = FontWeight.Bold) },
            text = {
                Column {
                    Text(authRequest.deviceName + " quiere conectarse a RÁFAGA.")
                    Spacer(Modifier.height(12.dp))
                    Text("Comprueba que este código coincida en ambos teléfonos:", color = TextMuted)
                    Spacer(Modifier.height(8.dp))
                    Text(authRequest.authenticationDigits, color = Cyan, fontSize = 28.sp, fontWeight = FontWeight.Bold)
                }
            },
            confirmButton = {
                TextButton(onClick = {
                    pendingConnectionResponse?.invoke(true)
                    pendingConnectionResponse = null
                    pendingConnection = null
                }) {
                    Text("Aceptar conexión", color = Cyan)
                }
            },
            dismissButton = {
                TextButton(onClick = {
                    pendingConnectionResponse?.invoke(false)
                    pendingConnectionResponse = null
                    pendingConnection = null
                }) {
                    Text("Rechazar", color = Pink)
                }
            }
        )
    }
}

@Composable
private fun TopBar(
    tab: RafagaTab,
    onHistory: () -> Unit,
    onAdd: () -> Unit,
    onMail: () -> Unit,
    onSettings: () -> Unit
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .height(58.dp)
            .background(HeaderColor)
            .padding(horizontal = 18.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Box(modifier = Modifier.width(46.dp))
        Text(
            text = if (tab == RafagaTab.HISTORY) "Transferir Archivos" else tab.title,
            modifier = Modifier.weight(1f),
            color = Color(0xFFD9D7F5),
            fontSize = 20.sp,
            fontWeight = FontWeight.Bold,
            textAlign = TextAlign.Center
        )
        when (tab) {
            RafagaTab.HOME -> {
                HeaderAction("history", onHistory)
                Spacer(Modifier.width(14.dp))
                HeaderAction("plus", onAdd)
            }
            RafagaTab.HISTORY -> {
                HeaderAction("plus", onAdd)
            }
            RafagaTab.ME -> {
                HeaderAction("mail", onMail)
                Spacer(Modifier.width(14.dp))
                HeaderAction("settings", onSettings)
            }
        }
    }
}

@Composable
private fun HeaderAction(icon: String, onClick: () -> Unit) {
    Box(
        modifier = Modifier
            .size(40.dp)
            .clip(CircleShape)
            .clickable(onClick = onClick),
        contentAlignment = Alignment.Center
    ) {
        RafagaIcon(icon, color = Color(0xFFE5E5E5), modifier = Modifier.size(28.dp))
    }
}

@Composable
private fun BottomNavigation(
    selected: RafagaTab,
    onSelect: (RafagaTab) -> Unit
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .height(76.dp)
            .background(HeaderColor)
            .padding(horizontal = 10.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        RafagaTab.entries.forEach { tab ->
            val active = selected == tab
            val tint = if (active) Pink else Color(0xFFE3E3E3)
            Column(
                modifier = Modifier
                    .weight(1f)
                    .height(70.dp)
                    .clip(RoundedCornerShape(12.dp))
                    .clickable { onSelect(tab) }
                    .padding(top = 8.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(5.dp)
            ) {
                RafagaIcon(
                    name = if (active && tab == RafagaTab.HOME) "home_filled" else tab.icon,
                    color = tint,
                    modifier = Modifier.size(28.dp),
                    stroke = if (active) 2.6f else 1.9f
                )
                Text(
                    tab.title,
                    color = tint,
                    fontSize = 12.sp,
                    fontWeight = if (active) FontWeight.SemiBold else FontWeight.Normal
                )
            }
        }
    }
}

@Composable
private fun HomeContent(
    onPickCategory: (String) -> Unit,
    onPickFolder: () -> Unit,
    onBrowseStorage: (String) -> Unit,
    onHistory: () -> Unit,
    connectedPeers: List<NearbyPeer>,
    discoveredPeers: List<NearbyPeer>,
    connectionStatus: String,
    selectedCount: Int,
    receivedFiles: List<TransferRecord>,
    hotspotInvite: HotspotInvite?,
    qrPayload: String,
    onCopyInvite: (HotspotInvite) -> Unit,
    onCreateGroup: () -> Unit,
    onJoinGroup: () -> Unit,
    onSearchPeers: () -> Unit,
    onStopSearch: () -> Unit,
    onStopGroup: () -> Unit,
    searchingPeers: Boolean,
    isJoiningGroup: Boolean,
    isHostingGroup: Boolean,
    onConnectPeer: (NearbyPeer) -> Unit,
    onManualJoin: () -> Unit,
    onSendSelected: () -> Unit,
    onInstallReceivedApk: (TransferRecord) -> Unit,
    onOpenReceivedFile: (TransferRecord) -> Unit,
    onShareReceivedFile: (TransferRecord) -> Unit,
    onDialog: (String, String) -> Unit
) {
    val context = LocalContext.current
    val internalPath = remember(context) { Environment.getExternalStorageDirectory().absolutePath }
    val internal = remember(internalPath) { readStorage(internalPath) }
    val sdPath = remember { context.getExternalFilesDirs(null).drop(1).firstOrNull { it != null }?.absolutePath }
    val sd = remember(sdPath) { sdPath?.let { readStorage(it) } }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 5.dp)
            .padding(bottom = 18.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp)
    ) {
        GroupActions(
            onCreate = onCreateGroup,
            onJoin = onJoinGroup
        )

        hotspotInvite?.let { invite ->
            HotspotInviteCard(invite = invite, qrPayload = qrPayload, onCopy = { onCopyInvite(invite) })
        }

        if (hotspotInvite != null || connectedPeers.isNotEmpty() || isJoiningGroup || isHostingGroup) {
            TextButton(
                onClick = onStopGroup,
                modifier = Modifier.fillMaxWidth()
            ) {
                Text("■", color = Pink, fontSize = 15.sp)
                Spacer(Modifier.width(7.dp))
                Text(
                    if (isJoiningGroup && connectedPeers.isEmpty()) "Cancelar conexión y liberar Wi-Fi"
                    else "Detener grupo y liberar Wi-Fi",
                    color = Pink,
                    fontSize = 12.sp
                )
            }
        }

        SectionCard {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("Conexión local", color = TextMain, fontSize = 17.sp, fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
                Box(
                    modifier = Modifier
                        .clip(CircleShape)
                        .background(if (connectedPeers.isNotEmpty()) Green.copy(alpha = 0.15f) else CardSoft)
                        .padding(horizontal = 10.dp, vertical = 5.dp)
                ) {
                    Text(
                        if (connectedPeers.isNotEmpty()) "CONECTADO" else "SIN CONEXIÓN",
                        color = if (connectedPeers.isNotEmpty()) Green else TextMuted,
                        fontSize = 9.sp,
                        fontWeight = FontWeight.Bold
                    )
                }
            }
            Spacer(Modifier.height(8.dp))
            Text(connectionStatus, color = TextMuted, fontSize = 11.sp, lineHeight = 16.sp)
            if (connectedPeers.isNotEmpty()) {
                Spacer(Modifier.height(12.dp))
                connectedPeers.forEach { peer ->
                    Row(
                        modifier = Modifier.fillMaxWidth().padding(vertical = 5.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Box(
                            modifier = Modifier.size(38.dp).background(Color(0xFF183B36), RoundedCornerShape(11.dp)),
                            contentAlignment = Alignment.Center
                        ) {
                            RafagaIcon("phone", color = Green, modifier = Modifier.size(22.dp))
                        }
                        Spacer(Modifier.width(10.dp))
                        Column(modifier = Modifier.weight(1f)) {
                            Text(peer.name, color = TextMain, fontSize = 13.sp, fontWeight = FontWeight.Medium)
                            Text("Conectado a la red local", color = Green, fontSize = 10.sp)
                        }
                        RafagaIcon("check", color = Green, modifier = Modifier.size(21.dp))
                    }
                }
            } else {
                Spacer(Modifier.height(10.dp))
                Text(
                    "Crea una red RÁFAGA en este teléfono o únete a la red de otro. No necesitas Wi‑Fi de casa ni datos móviles.",
                    color = TextMuted,
                    fontSize = 11.sp,
                    lineHeight = 16.sp
                )
                Spacer(Modifier.height(7.dp))
                Row(verticalAlignment = Alignment.CenterVertically) {
                    TextButton(onClick = onSearchPeers, enabled = !searchingPeers) {
                        RafagaIcon(if (searchingPeers) "wifi" else "search", color = Cyan, modifier = Modifier.size(18.dp))
                        Spacer(Modifier.width(7.dp))
                        Text(if (searchingPeers) "Buscando teléfonos…" else "Buscar teléfonos en esta Wi-Fi", color = Cyan)
                    }
                    if (searchingPeers) {
                        Spacer(Modifier.weight(1f))
                        TextButton(onClick = onStopSearch) {
                            Text("Detener", color = Pink, fontSize = 11.sp)
                        }
                    }
                }
                if (discoveredPeers.isNotEmpty()) {
                    Spacer(Modifier.height(5.dp))
                    Text("TELÉFONOS ENCONTRADOS", color = TextMuted, fontSize = 9.sp, fontWeight = FontWeight.Bold)
                    discoveredPeers.forEach { peer ->
                        Row(
                            modifier = Modifier.fillMaxWidth().padding(vertical = 4.dp),
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            RafagaIcon("phone", color = Cyan, modifier = Modifier.size(20.dp))
                            Spacer(Modifier.width(8.dp))
                            Text(peer.name, color = TextMain, fontSize = 12.sp, modifier = Modifier.weight(1f))
                            TextButton(onClick = { onConnectPeer(peer) }) {
                                Text("Conectar", color = Green)
                            }
                        }
                    }
                }
                TextButton(onClick = onManualJoin) {
                    Text("Introducir datos manualmente", color = TextMuted, fontSize = 11.sp)
                }
            }
            if (selectedCount > 0) {
                Spacer(Modifier.height(12.dp))
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(selectedCount.toString() + " archivo(s) seleccionados", color = TextMain, fontSize = 12.sp, modifier = Modifier.weight(1f))
                    Text(
                        "Enviar  →",
                        color = Cyan,
                        fontWeight = FontWeight.Bold,
                        fontSize = 13.sp,
                        modifier = Modifier
                            .clip(RoundedCornerShape(8.dp))
                            .clickable(onClick = onSendSelected)
                            .padding(horizontal = 10.dp, vertical = 7.dp)
                    )
                }
            }
        }

        SectionCard {
            Text("Seleccionar archivos", color = TextMain, fontSize = 17.sp, fontWeight = FontWeight.SemiBold)
            Spacer(Modifier.height(16.dp))
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceEvenly
            ) {
                FileCategory("App", "apps", Color(0xFF25C9DE)) { onPickCategory("application/vnd.android.package-archive") }
                FileCategory("Galería", "image", Green) { onPickCategory("image/*") }
                FileCategory("Video", "video", Purple) { onPickCategory("video/*") }
                FileCategory("Música", "music", Pink) { onPickCategory("audio/*") }
            }
            Spacer(Modifier.height(16.dp))
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .height(48.dp)
                    .clip(CircleShape)
                    .background(Pink)
                    .clickable { onPickCategory("*/*") },
                contentAlignment = Alignment.Center
            ) {
                Text("SELECCIONAR ARCHIVOS", color = Color.White, fontSize = 14.sp, fontWeight = FontWeight.SemiBold)
            }
            Spacer(Modifier.height(18.dp))
            StorageLine(
                title = "Memoria de dispositivo",
                icon = "phone",
                snapshot = internal,
                emptyLabel = "No disponible",
                onClick = { onBrowseStorage("internal") }
            )
            Spacer(Modifier.height(15.dp))
            StorageLine(
                title = "Tarjeta SD",
                icon = "sd",
                snapshot = sd,
                emptyLabel = "No detectada",
                onClick = { onBrowseStorage("sd") }
            )
            Text(
                "Explorar archivos y carpetas desde RÁFAGA",
                color = Cyan,
                fontSize = 13.sp,
                modifier = Modifier
                    .align(Alignment.End)
                    .clip(RoundedCornerShape(8.dp))
                    .clickable { onBrowseStorage("internal") }
                    .padding(top = 12.dp, start = 6.dp, end = 6.dp, bottom = 4.dp)
            )
            Text(
                "Autorizar otra carpeta del teléfono",
                color = TextMuted,
                fontSize = 11.sp,
                modifier = Modifier
                    .align(Alignment.End)
                    .clip(RoundedCornerShape(8.dp))
                    .clickable(onClick = onPickFolder)
                    .padding(top = 4.dp, start = 6.dp, end = 6.dp, bottom = 4.dp)
            )
        }

        SectionCard {
            Text("Archivos recibidos", color = TextMain, fontSize = 17.sp)
            Spacer(Modifier.height(12.dp))
            val latest = receivedFiles.take(3)
            if (latest.isEmpty()) {
                Row(
                    modifier = Modifier.fillMaxWidth().padding(vertical = 10.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Box(
                        modifier = Modifier.size(58.dp).background(Color(0xFF3A2730), RoundedCornerShape(8.dp)),
                        contentAlignment = Alignment.Center
                    ) {
                        RafagaIcon("file", color = Pink, modifier = Modifier.size(29.dp))
                    }
                    Spacer(Modifier.width(14.dp))
                    Column(modifier = Modifier.weight(1f)) {
                        Text("Aún no hay archivos", color = TextMain, fontSize = 14.sp, fontWeight = FontWeight.Medium)
                        Text("Las imágenes, vídeos y APK que recibas aparecerán aquí.", color = TextMuted, fontSize = 11.sp)
                    }
                }
            } else {
                latest.forEach { record ->
                    TransferRecordCard(
                        record = record,
                        compact = true,
                        onInstall = { onInstallReceivedApk(record) },
                        onOpen = { onOpenReceivedFile(record) },
                        onShare = { onShareReceivedFile(record) }
                    )
                }
            }
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .height(44.dp)
                    .background(Blue)
                    .clip(RoundedCornerShape(2.dp))
                    .clickable(onClick = onHistory),
                contentAlignment = Alignment.Center
            ) {
                Text("Ver historial de transferencias", color = Color.White, fontSize = 14.sp, fontWeight = FontWeight.Medium)
            }
        }

        SectionCard {
            Text("Bandeja de entrada", color = TextMain, fontSize = 17.sp)
            Spacer(Modifier.height(18.dp))
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically
            ) {
                val usedPercent = ((internal?.usedRatio ?: 0f) * 100).toInt()
                StorageGauge(percent = usedPercent)
                Spacer(Modifier.width(14.dp))
                Column(
                    modifier = Modifier.weight(1f),
                    horizontalAlignment = Alignment.CenterHorizontally
                ) {
                    Text("Espacio disponible", color = TextMain, fontSize = 13.sp)
                    Text(
                        (internal?.let { formatBytes(it.available) + " disponible/" + formatBytes(it.total) + " total" } ?: "Sin información"),
                        color = TextMuted,
                        fontSize = 11.sp,
                        textAlign = TextAlign.Center
                    )
                    Spacer(Modifier.height(8.dp))
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        RafagaIcon("settings", color = Color(0xFF7774F5), modifier = Modifier.size(20.dp))
                        Spacer(Modifier.width(8.dp))
                        Text(
                            "Establecer ubicación de archivos",
                            color = Color(0xFF9993FF),
                            fontSize = 12.sp,
                            textAlign = TextAlign.Center,
                            modifier = Modifier.clickable {
                                onDialog("Ubicación de archivos", "Podrás elegir una carpeta de destino mediante el selector seguro de Android.")
                            }
                        )
                    }
                }
            }
            Spacer(Modifier.height(20.dp))
            Text("Todos los archivos transferidos", color = TextMain, fontSize = 16.sp)
            Spacer(Modifier.height(16.dp))
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween
            ) {
                TransferredCategory("App", "apps", Color(0xFF25C9DE), receivedFiles.count { it.name.endsWith(".apk", true) || it.name.endsWith(".apks", true) || it.name.endsWith(".xapk", true) })
                TransferredCategory("Galería", "image", Green, receivedFiles.count { it.mimeType.startsWith("image/") })
                TransferredCategory("Video", "video", Purple, receivedFiles.count { it.mimeType.startsWith("video/") })
                TransferredCategory("Música", "music", Pink, receivedFiles.count { it.mimeType.startsWith("audio/") })
            }
        }
    }
}

@Composable
private fun GroupActions(onCreate: () -> Unit, onJoin: () -> Unit) {
    Row(
        modifier = Modifier.fillMaxWidth().padding(top = 14.dp, bottom = 6.dp),
        horizontalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        GroupActionCard(
            title = "Crear grupo",
            subtitle = "Compartir mi red local",
            icon = "share",
            tint = Pink,
            modifier = Modifier.weight(1f),
            onClick = onCreate
        )
        GroupActionCard(
            title = "Escanear QR",
            subtitle = "Conectarse sin escribir claves",
            icon = "devices",
            tint = Cyan,
            modifier = Modifier.weight(1f),
            onClick = onJoin
        )
    }
}

@Composable
private fun GroupActionCard(
    title: String,
    subtitle: String,
    icon: String,
    tint: Color,
    modifier: Modifier = Modifier,
    onClick: () -> Unit
) {
    Column(
        modifier = modifier
            .clip(RoundedCornerShape(16.dp))
            .background(CardColor)
            .clickable(onClick = onClick)
            .padding(horizontal = 14.dp, vertical = 16.dp)
    ) {
        Box(
            modifier = Modifier.size(44.dp).clip(RoundedCornerShape(13.dp)).background(tint.copy(alpha = 0.16f)),
            contentAlignment = Alignment.Center
        ) {
            RafagaIcon(icon, color = tint, modifier = Modifier.size(25.dp), stroke = 2.2f)
        }
        Spacer(Modifier.height(12.dp))
        Text(title, color = TextMain, fontSize = 16.sp, fontWeight = FontWeight.Bold)
        Spacer(Modifier.height(4.dp))
        Text(subtitle, color = TextMuted, fontSize = 11.sp, lineHeight = 15.sp)
    }
}

@Composable
private fun HotspotInviteCard(invite: HotspotInvite, qrPayload: String, onCopy: () -> Unit) {
    SectionCard {
        Text(
            if (invite.existingWifi) "Escanea para conectar en esta Wi-Fi" else "Escanea para unirte",
            color = TextMain,
            fontSize = 15.sp,
            fontWeight = FontWeight.Bold
        )
        Spacer(Modifier.height(10.dp))
        Box(
            modifier = Modifier.fillMaxWidth(),
            contentAlignment = Alignment.Center
        ) {
            Box(
                modifier = Modifier.clip(RoundedCornerShape(18.dp)).background(Color.White).padding(12.dp),
                contentAlignment = Alignment.Center
            ) {
                QrCodeImage(qrPayload, Modifier.size(190.dp))
            }
        }
        Spacer(Modifier.height(8.dp))
        Text(
            if (invite.existingWifi)
                "El otro teléfono debe estar conectado a esta misma Wi-Fi. Escanea y se conectará directamente a RÁFAGA."
            else
                "El otro teléfono escanea este código y Android le pedirá confirmar la conexión Wi-Fi.",
            color = TextMuted,
            fontSize = 11.sp,
            lineHeight = 16.sp,
            textAlign = TextAlign.Center
        )
        Spacer(Modifier.height(8.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            Box(
                modifier = Modifier.size(42.dp).background(Color(0xFF173C36), RoundedCornerShape(12.dp)),
                contentAlignment = Alignment.Center
            ) {
                RafagaIcon("wifi", color = Green, modifier = Modifier.size(24.dp))
            }
            Spacer(Modifier.width(11.dp))
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    if (invite.existingWifi) "RÁFAGA está activo en tu Wi-Fi"
                    else "Tu red RÁFAGA está activa",
                    color = TextMain,
                    fontSize = 15.sp,
                    fontWeight = FontWeight.Bold
                )
                Text(
                    if (invite.existingWifi) "El otro teléfono debe estar en esta misma Wi-Fi."
                    else "El otro teléfono debe unirse a esta red.",
                    color = TextMuted,
                    fontSize = 11.sp
                )
            }
            Text("ACTIVA", color = Green, fontSize = 10.sp, fontWeight = FontWeight.Bold)
        }
        Spacer(Modifier.height(13.dp))
        if (invite.existingWifi) {
            InviteValue("Modo", "Red Wi-Fi existente")
        } else {
            InviteValue("Nombre de red", invite.ssid)
            InviteValue("Contraseña", invite.password.ifBlank { "Red abierta" })
            InviteValue(
                "Seguridad",
                when (invite.securityType) {
                    0 -> "Abierta"
                    2 -> "WPA2 / WPA3"
                    3 -> "WPA3"
                    4 -> "OWE transition"
                    5 -> "OWE"
                    else -> "WPA2"
                }
            )
        }
        InviteValue(
            "Dirección",
            if (invite.hostAddress.isBlank()) "Automática al conectar" else invite.hostAddress + ":45872"
        )
        Spacer(Modifier.height(10.dp))
        TextButton(onClick = onCopy) {
            RafagaIcon("share", color = Cyan, modifier = Modifier.size(18.dp))
            Spacer(Modifier.width(7.dp))
            Text("Copiar datos para el otro teléfono", color = Cyan)
        }
        Text(
            "No utiliza Internet ni datos móviles. Mantén RÁFAGA abierta mientras el otro teléfono se conecta.",
            color = TextMuted,
            fontSize = 10.sp,
            lineHeight = 15.sp
        )
    }
}

@Composable
private fun InviteValue(label: String, value: String) {
    Row(
        modifier = Modifier.fillMaxWidth().padding(vertical = 3.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Text(label, color = TextMuted, fontSize = 11.sp, modifier = Modifier.weight(0.36f))
        Text(value, color = TextMain, fontSize = 12.sp, fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(0.64f))
    }
}

@Composable
private fun GroupCircleAction(label: String, icon: String, color: Color, onClick: () -> Unit) {
    Column(
        horizontalAlignment = Alignment.CenterHorizontally,
        modifier = Modifier.width(156.dp)
    ) {
        Box(
            modifier = Modifier.size(124.dp).clickable(onClick = onClick),
            contentAlignment = Alignment.Center
        ) {
            Canvas(Modifier.fillMaxSize()) {
                drawCircle(
                    color = color,
                    style = Stroke(
                        width = 2.7.dp.toPx(),
                        pathEffect = PathEffect.dashPathEffect(
                            floatArrayOf(2.2.dp.toPx(), 4.1.dp.toPx())
                        )
                    )
                )
            }
            Box(
                modifier = Modifier
                    .size(108.dp)
                    .background(color, CircleShape)
                    .shadow(2.dp, CircleShape),
                contentAlignment = Alignment.Center
            ) {
                RafagaIcon(icon, color = Color.White, modifier = Modifier.size(53.dp), stroke = 2.6f)
            }
        }
        Spacer(Modifier.height(8.dp))
        Text(label, color = Color(0xFFE4E4E4), fontSize = 14.sp, textAlign = TextAlign.Center, maxLines = 1)
    }
}

@Composable
private fun ModeToggle(icon: String, selected: Boolean, onClick: () -> Unit) {
    Box(
        modifier = Modifier
            .size(width = 55.dp, height = 42.dp)
            .clip(CircleShape)
            .background(if (selected) Color.White else Color.Transparent)
            .clickable(onClick = onClick),
        contentAlignment = Alignment.Center
    ) {
        RafagaIcon(icon, color = if (selected) Color(0xFF222222) else Color(0xFFBEBEBE), modifier = Modifier.size(27.dp))
    }
}

@Composable
private fun SectionCard(content: @Composable ColumnScope.() -> Unit) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(12.dp))
            .background(CardColor)
            .padding(horizontal = 15.dp, vertical = 15.dp),
        content = content
    )
}

@Composable
private fun OutlinedPillButton(text: String, onClick: () -> Unit) {
    Box(
        modifier = Modifier
            .clip(CircleShape)
            .background(Color.Transparent)
            .padding(1.dp)
            .clip(CircleShape)
            .background(CardColor)
            .clickable(onClick = onClick)
            .padding(horizontal = 18.dp, vertical = 12.dp)
    ) {
        Text(text, color = Color(0xFF42A5F5), fontSize = 14.sp, textAlign = TextAlign.Center)
    }
}

@Composable
private fun SearchField(value: String, onValueChange: (String) -> Unit) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .height(43.dp)
            .clip(CircleShape)
            .background(Color(0xFF173B48))
            .padding(horizontal = 15.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        RafagaIcon("search", color = Color(0xFF8FAAB4), modifier = Modifier.size(21.dp))
        Spacer(Modifier.width(10.dp))
        Box(modifier = Modifier.weight(1f)) {
            if (value.isEmpty()) {
                Text("Buscar archivos locales", color = Color(0xFFACB6BB), fontSize = 14.sp)
            }
            BasicTextField(
                value = value,
                onValueChange = onValueChange,
                singleLine = true,
                textStyle = androidx.compose.ui.text.TextStyle(color = TextMain, fontSize = 14.sp),
                modifier = Modifier.fillMaxWidth()
            )
        }
    }
}

@Composable
private fun FileCategory(label: String, icon: String, color: Color, onClick: () -> Unit) {
    Column(
        modifier = Modifier.width(70.dp).clip(RoundedCornerShape(10.dp)).clickable(onClick = onClick).padding(vertical = 2.dp),
        horizontalAlignment = Alignment.CenterHorizontally
    ) {
        Box(modifier = Modifier.size(52.dp).background(color, CircleShape), contentAlignment = Alignment.Center) {
            RafagaIcon(icon, color = Color.White, modifier = Modifier.size(28.dp), stroke = 2.3f)
        }
        Spacer(Modifier.height(7.dp))
        Text(label, color = TextMain, fontSize = 12.sp)
    }
}

@Composable
private fun StorageLine(
    title: String,
    icon: String,
    snapshot: StorageSnapshot?,
    emptyLabel: String,
    onClick: () -> Unit
) {
    Row(
        modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(8.dp)).clickable(onClick = onClick).padding(vertical = 7.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        RafagaIcon(icon, color = Cyan, modifier = Modifier.size(31.dp), stroke = 1.8f)
        Spacer(Modifier.width(18.dp))
        Column(modifier = Modifier.weight(1f)) {
            Text(title, color = TextMain, fontSize = 14.sp)
            Spacer(Modifier.height(5.dp))
            Box(modifier = Modifier.fillMaxWidth().height(4.dp).background(Color(0xFF555555), RoundedCornerShape(3.dp))) {
                Box(
                    modifier = Modifier
                        .fillMaxWidth(snapshot?.usedRatio ?: 0f)
                        .height(4.dp)
                        .background(Cyan, RoundedCornerShape(3.dp))
                )
            }
            Spacer(Modifier.height(5.dp))
            Text(
                snapshot?.let { formatBytes(it.used) + "/" + formatBytes(it.total) } ?: emptyLabel,
                color = TextMuted,
                fontSize = 11.sp
            )
        }
        Spacer(Modifier.width(12.dp))
        RafagaIcon("chevron", color = Color(0xFF777777), modifier = Modifier.size(20.dp))
    }
}

@Composable
private fun StorageGauge(percent: Int) {
    Column(horizontalAlignment = Alignment.CenterHorizontally) {
        Box(modifier = Modifier.size(width = 142.dp, height = 112.dp), contentAlignment = Alignment.Center) {
            Canvas(Modifier.fillMaxSize()) {
                val thickness = 7.dp.toPx()
                val arcSize = Size(size.width - thickness * 2, size.height * 1.55f - thickness)
                drawArc(
                    color = Color(0xFF5655C7),
                    startAngle = 180f,
                    sweepAngle = -180f,
                    useCenter = false,
                    topLeft = Offset(thickness, thickness),
                    size = arcSize,
                    style = Stroke(width = thickness, cap = StrokeCap.Round)
                )
                drawArc(
                    color = Color(0xFFF0F0F0),
                    startAngle = 180f - (180f * percent.coerceIn(0, 100) / 100f),
                    sweepAngle = -(180f * (100 - percent.coerceIn(0, 100)) / 100f),
                    useCenter = false,
                    topLeft = Offset(thickness, thickness),
                    size = arcSize,
                    style = Stroke(width = thickness, cap = StrokeCap.Round)
                )
            }
            Column(
                modifier = Modifier.padding(top = 20.dp),
                horizontalAlignment = Alignment.CenterHorizontally
            ) {
                Text(percent.toString() + "%", color = Color(0xFF9B91FF), fontSize = 31.sp, fontWeight = FontWeight.Light)
                Text("Usado", color = TextMuted, fontSize = 12.sp)
            }
        }
    }
}

@Composable
private fun TransferredCategory(label: String, icon: String, color: Color, count: Int) {
    Column(
        modifier = Modifier.width(70.dp),
        horizontalAlignment = Alignment.CenterHorizontally
    ) {
        Box(modifier = Modifier.size(48.dp).background(color, CircleShape), contentAlignment = Alignment.Center) {
            RafagaIcon(icon, color = Color.White, modifier = Modifier.size(26.dp), stroke = 2.2f)
        }
        Spacer(Modifier.height(6.dp))
        Text(label, color = TextMain, fontSize = 11.sp, textAlign = TextAlign.Center, maxLines = 1)
        Text("$count elementos", color = TextMuted, fontSize = 9.sp, textAlign = TextAlign.Center)
    }
}

@Composable
private fun HistoryContent(
    selectedCount: Int,
    records: List<TransferRecord>,
    onInstallApk: (TransferRecord) -> Unit,
    onOpenFile: (TransferRecord) -> Unit,
    onShareFile: (TransferRecord) -> Unit,
    onPause: (TransferRecord) -> Unit,
    onResume: (TransferRecord) -> Unit,
    onDialog: (String, String) -> Unit,
    onSelectFiles: () -> Unit
) {
    var filter by remember { mutableStateOf("Todos") }
    val filtered = records.filter { record ->
        when (filter) {
            "Enviados" -> record.direction == "SENT"
            "Recibidos" -> record.direction == "RECEIVED"
            else -> true
        }
    }
    val active = filtered.filter {
        it.status in setOf("WAITING", "NEGOTIATING", "SENDING", "RECEIVING", "VERIFYING")
    }

    Column(modifier = Modifier.fillMaxSize()) {
        Column(
            modifier = Modifier
                .weight(1f)
                .fillMaxWidth()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 10.dp, vertical = 14.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Text("Transferir Archivos", color = TextMain, fontSize = 21.sp, fontWeight = FontWeight.Bold)
            Text(
                "Envía y recibe archivos entre teléfonos conectados a la red local RÁFAGA.",
                color = TextMuted,
                fontSize = 12.sp,
                lineHeight = 17.sp
            )

            if (active.isNotEmpty()) {
                val total = active.sumOf { it.totalBytes.coerceAtLeast(0L) }
                val transferred = active.sumOf { it.transferredBytes.coerceAtLeast(0L) }.coerceAtMost(total)
                val remaining = (total - transferred).coerceAtLeast(0L)
                val speed = active.sumOf { it.bytesPerSecond.coerceAtLeast(0L) }
                val seconds = if (speed > 0L) (remaining / speed).coerceAtLeast(0L) else -1L
                val remainingLabel = when {
                    seconds < 0L -> "Calculando"
                    seconds < 1L -> "< 1 seg"
                    seconds < 60L -> "$seconds seg"
                    else -> "${seconds / 60L} min"
                }
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(3.dp))
                        .background(Cyan)
                        .padding(horizontal = 11.dp, vertical = 9.dp),
                    verticalArrangement = Arrangement.spacedBy(7.dp)
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Text(
                            if (speed > 0L) "${formatBytes(speed)}/s" else "Conectando…",
                            color = Color.White,
                            fontSize = 13.sp,
                            fontWeight = FontWeight.SemiBold
                        )
                        Text("Restante: $remainingLabel", color = Color.White, fontSize = 12.sp)
                        Text(formatBytes(total), color = Color.White, fontSize = 12.sp)
                    }
                    Box(
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(4.dp)
                            .clip(CircleShape)
                            .background(Color.White.copy(alpha = 0.32f))
                    ) {
                        Box(
                            modifier = Modifier
                                .fillMaxWidth(if (total > 0L) transferred.toFloat() / total.toFloat() else 0f)
                                .height(4.dp)
                                .clip(CircleShape)
                                .background(Color.White)
                        )
                    }
                }
            }

            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .background(CardSoft, CircleShape)
                    .padding(3.dp),
                horizontalArrangement = Arrangement.spacedBy(4.dp)
            ) {
                listOf("Todos", "Enviados", "Recibidos").forEach { item ->
                    Box(
                        modifier = Modifier
                            .weight(1f)
                            .clip(CircleShape)
                            .background(if (filter == item) Color(0xFF4A4A4A) else Color.Transparent)
                            .clickable { filter = item }
                            .padding(vertical = 10.dp),
                        contentAlignment = Alignment.Center
                    ) {
                        Text(item, color = if (filter == item) TextMain else TextMuted, fontSize = 12.sp)
                    }
                }
            }

            if (filtered.isEmpty()) {
                SectionCard {
                    Box(
                        modifier = Modifier.fillMaxWidth().padding(vertical = 28.dp),
                        contentAlignment = Alignment.Center
                    ) {
                        Column(horizontalAlignment = Alignment.CenterHorizontally) {
                            Box(
                                modifier = Modifier.size(78.dp).background(Color(0xFF282A38), CircleShape),
                                contentAlignment = Alignment.Center
                            ) {
                                RafagaIcon("history", color = Color(0xFF8E88F7), modifier = Modifier.size(42.dp), stroke = 1.8f)
                            }
                            Spacer(Modifier.height(13.dp))
                            Text("Todavía no hay transferencias", color = TextMain, fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
                            Spacer(Modifier.height(5.dp))
                            Text(
                                "Los archivos enviados y recibidos aparecerán aquí.",
                                color = TextMuted,
                                fontSize = 12.sp,
                                textAlign = TextAlign.Center
                            )
                            if (selectedCount > 0) {
                                Spacer(Modifier.height(9.dp))
                                Text("$selectedCount archivo(s) seleccionados, aún sin enviar.", color = Cyan, fontSize = 11.sp)
                            }
                        }
                    }
                }
            } else {
                filtered.groupBy { it.direction to it.peerName }.values.forEach { peerRecords ->
                    val first = peerRecords.first()
                    val isReceived = first.direction == "RECEIVED"
                    val totalBytes = peerRecords.sumOf { it.totalBytes.coerceAtLeast(0L) }
                    SectionCard {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Text(
                                (if (isReceived) "Recibido de " else "Enviado a ") + first.peerName,
                                color = TextMain,
                                fontSize = 14.sp,
                                fontWeight = FontWeight.SemiBold,
                                modifier = Modifier.weight(1f)
                            )
                            Text("${peerRecords.size} tarea(s)", color = TextMuted, fontSize = 10.sp)
                        }
                        Spacer(Modifier.height(4.dp))
                        Text("Total ${formatBytes(totalBytes)}", color = TextMuted, fontSize = 11.sp)
                        Spacer(Modifier.height(8.dp))
                        peerRecords.forEach { record ->
                            TransferRecordCard(
                                record = record,
                                compact = false,
                                onInstall = { onInstallApk(record) },
                                onOpen = { onOpenFile(record) },
                                onShare = { onShareFile(record) },
                                onPause = { onPause(record) },
                                onResume = { onResume(record) }
                            )
                        }
                    }
                }
            }

            SectionCard {
                Text("Continuidad de transferencias", color = TextMain, fontWeight = FontWeight.SemiBold, fontSize = 14.sp)
                Spacer(Modifier.height(7.dp))
                Text(
                    "Los bloques confirmados se conservan. Si la conexión se interrumpe, vuelve a conectar el teléfono y reanuda el envío desde aquí.",
                    color = TextMuted,
                    fontSize = 11.sp,
                    lineHeight = 16.sp
                )
                Spacer(Modifier.height(9.dp))
                Text(
                    "Cómo se reanuda",
                    color = Cyan,
                    fontSize = 12.sp,
                    modifier = Modifier.clickable {
                        onDialog(
                            "Reanudar transferencias",
                            "El teléfono receptor conserva el archivo parcial y su tamaño real. Al reanudar, RÁFAGA consulta cuántos bytes ya están guardados y envía solo los que faltan. Android debe permitir que la app vuelva a ejecutarse y leer el archivo original."
                        )
                    }
                )
            }
        }

        Box(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 14.dp, vertical = 9.dp)
                .height(52.dp)
                .clip(CircleShape)
                .background(Pink)
                .clickable(onClick = onSelectFiles),
            contentAlignment = Alignment.Center
        ) {
            Text(
                "SELECCIONAR ARCHIVOS...",
                color = Color.White,
                fontSize = 14.sp,
                fontWeight = FontWeight.SemiBold
            )
        }
    }
}

@Composable
private fun TransferRecordCard(
    record: TransferRecord,
    compact: Boolean,
    onInstall: () -> Unit,
    onPause: () -> Unit = {},
    onResume: () -> Unit = {},
    onOpen: () -> Unit = {},
    onShare: () -> Unit = {}
) {
    val isApk = record.mimeType == "application/vnd.android.package-archive" ||
        record.name.endsWith(".apk", ignoreCase = true) ||
        record.name.endsWith(".apks", ignoreCase = true) ||
        record.name.endsWith(".xapk", ignoreCase = true)
    val statusLabel = when (record.status) {
        "COMPLETED" -> "Completado"
        "WAITING" -> "En cola"
        "NEGOTIATING" -> "Preparando conexión"
        "SENDING" -> "Enviando"
        "RECEIVING" -> "Recibiendo"
        "VERIFYING" -> "Verificando archivo"
        "PAUSED" -> "En pausa"
        "INTERRUPTED" -> "Interrumpido"
        else -> record.status
    }

    Row(
        modifier = Modifier.fillMaxWidth().padding(vertical = if (compact) 8.dp else 12.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        FileThumbnail(record = record, modifier = Modifier.size(if (compact) 54.dp else 66.dp))
        Spacer(Modifier.width(12.dp))
        Column(modifier = Modifier.weight(1f)) {
            Text(
                record.name,
                color = TextMain,
                fontSize = if (compact) 13.sp else 14.sp,
                fontWeight = FontWeight.Medium,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis
            )
            Spacer(Modifier.height(3.dp))
            Text(
                (if (record.direction == "RECEIVED") "Recibido" else "Enviado") +
                    " · " + formatBytes(record.transferredBytes) + "/" + formatBytes(record.totalBytes),
                color = TextMuted,
                fontSize = 10.sp
            )
            Spacer(Modifier.height(5.dp))
            Box(
                modifier = Modifier.fillMaxWidth().height(4.dp)
                    .background(Color(0xFF444444), RoundedCornerShape(4.dp))
            ) {
                Box(
                    modifier = Modifier.fillMaxWidth(record.progress).height(4.dp)
                        .background(if (record.status == "COMPLETED") Green else Cyan, RoundedCornerShape(4.dp))
                )
            }
            Spacer(Modifier.height(4.dp))
            Text(
                statusLabel + if (record.bytesPerSecond > 0L) " · " + formatBytes(record.bytesPerSecond) + "/s" else "",
                color = if (record.status == "COMPLETED") Green else TextMuted,
                fontSize = 10.sp
            )
            if (!compact && record.direction == "SENT" &&
                record.status in setOf("WAITING", "NEGOTIATING", "SENDING")
            ) {
                Spacer(Modifier.height(5.dp))
                Text(
                    "Pausar transferencia",
                    color = Pink,
                    fontWeight = FontWeight.SemiBold,
                    fontSize = 11.sp,
                    modifier = Modifier.clickable(onClick = onPause)
                )
            } else if (!compact && record.direction == "SENT" &&
                record.status in setOf("PAUSED", "INTERRUPTED")
            ) {
                Spacer(Modifier.height(5.dp))
                Text(
                    "Reanudar transferencia  →",
                    color = Cyan,
                    fontWeight = FontWeight.SemiBold,
                    fontSize = 11.sp,
                    modifier = Modifier.clickable(onClick = onResume)
                )
            }
            if (record.direction == "RECEIVED" && record.status == "COMPLETED" && record.localUri.isNotBlank()) {
                Spacer(Modifier.height(7.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(16.dp)) {
                    Text(
                        "Abrir",
                        color = Cyan,
                        fontWeight = FontWeight.SemiBold,
                        fontSize = 11.sp,
                        modifier = Modifier.clickable(onClick = onOpen)
                    )
                    Text(
                        "Compartir",
                        color = Color(0xFFB6B0FF),
                        fontWeight = FontWeight.SemiBold,
                        fontSize = 11.sp,
                        modifier = Modifier.clickable(onClick = onShare)
                    )
                    if (isApk) {
                        Text(
                            "Instalar",
                            color = Green,
                            fontWeight = FontWeight.SemiBold,
                            fontSize = 11.sp,
                            modifier = Modifier.clickable(onClick = onInstall)
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun FileThumbnail(record: TransferRecord, modifier: Modifier = Modifier) {
    val context = LocalContext.current
    val isPreviewable = record.mimeType.startsWith("image/") || record.mimeType.startsWith("video/")
    val bitmapState = produceState<Bitmap?>(initialValue = null, key1 = record.localUri, key2 = record.mimeType) {
        if (isPreviewable && record.localUri.isNotBlank()) {
            value = withContext(Dispatchers.IO) {
                runCatching {
                    val uri = Uri.parse(record.localUri)
                    if (uri.scheme == "file") {
                        val file = File(uri.path ?: return@runCatching null)
                        if (Build.VERSION.SDK_INT >= 29) {
                            if (record.mimeType.startsWith("video/")) {
                                ThumbnailUtils.createVideoThumbnail(file, AndroidSize(160, 160), null)
                            } else {
                                ThumbnailUtils.createImageThumbnail(file, AndroidSize(160, 160), null)
                            }
                        } else null
                    } else if (Build.VERSION.SDK_INT >= 29) {
                        context.contentResolver.loadThumbnail(uri, AndroidSize(160, 160), null)
                    } else null
                }.getOrNull()
            }
        }
    }

    val bitmap = bitmapState.value
    if (bitmap != null) {
        Image(
            bitmap = bitmap.asImageBitmap(),
            contentDescription = record.name,
            modifier = modifier.clip(RoundedCornerShape(9.dp))
        )
    } else {
        val tint = when {
            record.mimeType.startsWith("image/") -> Green
            record.mimeType.startsWith("video/") -> Purple
            record.mimeType.startsWith("audio/") -> Pink
            record.name.endsWith(".apk", ignoreCase = true) -> Color(0xFF25C9DE)
            else -> Color(0xFF6C7B91)
        }
        Box(
            modifier = modifier.background(tint.copy(alpha = 0.18f), RoundedCornerShape(9.dp)),
            contentAlignment = Alignment.Center
        ) {
            RafagaIcon(
                when {
                    record.mimeType.startsWith("image/") -> "image"
                    record.mimeType.startsWith("video/") -> "video"
                    record.mimeType.startsWith("audio/") -> "music"
                    record.name.endsWith(".apk", ignoreCase = true) -> "apps"
                    else -> "file"
                },
                color = tint,
                modifier = Modifier.size(29.dp),
                stroke = 1.9f
            )
        }
    }
}

@Composable
private fun ProfileContent(
    deviceName: String,
    onShareApp: () -> Unit,
    onEditName: () -> Unit,
    onHistory: () -> Unit,
    onInstallLocalApk: () -> Unit,
    onDialog: (String, String) -> Unit
) {
    Column(
        modifier = Modifier.fillMaxSize().verticalScroll(rememberScrollState())
    ) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 22.dp, vertical = 24.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Box(
                modifier = Modifier.size(90.dp).background(Pink, CircleShape),
                contentAlignment = Alignment.Center
            ) {
                RafagaIcon("person", color = Color.White, modifier = Modifier.size(52.dp), stroke = 1.9f)
            }
            Spacer(Modifier.width(20.dp))
            Column(modifier = Modifier.weight(1f)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(deviceName, color = TextMain, fontSize = 20.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Spacer(Modifier.width(8.dp))
                    Box(modifier = Modifier.clip(CircleShape).clickable(onClick = onEditName).padding(4.dp)) {
                        RafagaIcon("edit", color = TextMuted, modifier = Modifier.size(20.dp))
                    }
                }
                Spacer(Modifier.height(9.dp))
                Text("RÁFAGA · Compartir cerca", color = Color(0xFFFFB52E), fontSize = 14.sp)
            }
        }

        ProfileMenuItem(
            icon = "history",
            title = "Historial de transferencias",
            onClick = onHistory,
            divider = true
        )

        Column(modifier = Modifier.padding(horizontal = 18.dp)) {
            ProfileMenuItem(
                icon = "apps",
                title = "Instalador inteligente de APK",
                subtitle = "APK, APKS y XAPK · valida firma y componentes",
                onClick = onInstallLocalApk
            )
            ProfileMenuItem(
                icon = "storage",
                title = "Almacenamiento y ubicación",
                subtitle = "Espacio disponible y carpeta de recepción",
                onClick = { onDialog("Almacenamiento y ubicación", "Configura dónde guardar los archivos recibidos y revisa el espacio disponible.") }
            )
            ProfileMenuItem(
                icon = "qr",
                title = "Compartir mediante código QR",
                subtitle = "Conecta teléfonos de forma sencilla",
                onClick = { onDialog("Conexión por QR", "Cada sesión podrá generar un código para que los demás dispositivos se unan de forma rápida y segura.") }
            )
            ProfileMenuItem(
                icon = "devices",
                title = "Migrar a otro teléfono",
                subtitle = "Transfiere tus archivos a un nuevo dispositivo",
                onClick = { onDialog("Migrar a otro teléfono", "Un asistente te ayudará a conectar ambos teléfonos y transferir los archivos seleccionados.") }
            )
            ProfileMenuItem(
                icon = "share",
                title = "Compartir RÁFAGA",
                subtitle = "Enviar el APK instalado a otro teléfono",
                onClick = onShareApp
            )
            ProfileMenuItem(
                icon = "help",
                title = "Ayuda y comentarios",
                subtitle = "Preguntas frecuentes y reportes",
                onClick = { onDialog("Ayuda y comentarios", "Aquí podrás informar errores, enviar sugerencias y consultar cómo utilizar RÁFAGA.") }
            )
            ProfileMenuItem(
                icon = "info",
                title = "Acerca de RÁFAGA",
                subtitle = "Versión 0.8.0 · CS Studios",
                onClick = { onDialog("Acerca de RÁFAGA", "RÁFAGA es una aplicación para compartir archivos entre dispositivos cercanos. Desarrollada como proyecto independiente.") }
            )
        }
    }
}

@Composable
private fun ProfileMenuItem(
    icon: String,
    title: String,
    subtitle: String? = null,
    divider: Boolean = true,
    onClick: () -> Unit
) {
    Column {
        Row(
            modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(8.dp)).clickable(onClick = onClick).padding(vertical = 16.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            RafagaIcon(icon, color = Color(0xFFBBBBBB), modifier = Modifier.size(29.dp), stroke = 1.8f)
            Spacer(Modifier.width(24.dp))
            Column(modifier = Modifier.weight(1f)) {
                Text(title, color = TextMain, fontSize = 15.sp)
                if (subtitle != null) {
                    Spacer(Modifier.height(5.dp))
                    Text(subtitle, color = TextMuted, fontSize = 12.sp, lineHeight = 16.sp)
                }
            }
            RafagaIcon("chevron", color = Color(0xFF777777), modifier = Modifier.size(19.dp))
        }
        if (divider) {
            Box(modifier = Modifier.fillMaxWidth().height(1.dp).background(Color(0xFF111111)))
        }
    }
}

/**
 * Small vector icon set drawn locally to keep the APK independent from a large icon pack.
 * Coordinates use a 24x24 design grid.
 */
@Composable
private fun RafagaIcon(
    name: String,
    color: Color,
    modifier: Modifier = Modifier,
    stroke: Float = 2.0f
) {
    Canvas(modifier = modifier) {
        val unit = size.minDimension / 24f
        drawContext.transform.scale(unit, unit, pivot = Offset.Zero)
        val line = Stroke(width = stroke, cap = StrokeCap.Round, join = StrokeJoin.Round)
        val thin = Stroke(width = stroke * 0.82f, cap = StrokeCap.Round, join = StrokeJoin.Round)
        val p = Path()
        when (name) {
            "home", "home_filled" -> {
                if (name == "home_filled") {
                    p.moveTo(3f, 10f); p.lineTo(12f, 3f); p.lineTo(21f, 10f); p.lineTo(19f, 10f)
                    p.lineTo(19f, 21f); p.lineTo(14f, 21f); p.lineTo(14f, 14f); p.lineTo(10f, 14f)
                    p.lineTo(10f, 21f); p.lineTo(5f, 21f); p.lineTo(5f, 10f); p.close()
                    drawPath(p, color)
                } else {
                    p.moveTo(3f, 10f); p.lineTo(12f, 3f); p.lineTo(21f, 10f)
                    p.moveTo(5f, 9.5f); p.lineTo(5f, 21f); p.lineTo(10f, 21f)
                    p.moveTo(14f, 21f); p.lineTo(19f, 21f); p.lineTo(19f, 9.5f)
                    p.moveTo(10f, 21f); p.lineTo(10f, 14f); p.lineTo(14f, 14f); p.lineTo(14f, 21f)
                    drawPath(p, color, style = line)
                }
            }
            "history" -> {
                drawCircle(color, 9.2f, Offset(12f, 12f), style = thin)
                p.moveTo(12f, 6.5f); p.lineTo(12f, 12f); p.lineTo(16f, 14.5f)
                p.moveTo(4.5f, 7f); p.lineTo(4.5f, 3.5f); p.lineTo(8f, 3.5f)
                drawPath(p, color, style = line)
            }
            "plus" -> {
                drawLine(color, Offset(12f, 4f), Offset(12f, 20f), stroke, StrokeCap.Round)
                drawLine(color, Offset(4f, 12f), Offset(20f, 12f), stroke, StrokeCap.Round)
                drawCircle(color, 10f, Offset(12f, 12f), style = thin)
            }
            "groups" -> {
                drawCircle(color, 3.7f, Offset(12f, 8f), style = thin)
                drawCircle(color, 3f, Offset(5.5f, 10f), style = thin)
                drawCircle(color, 3f, Offset(18.5f, 10f), style = thin)
                p.moveTo(4f, 19f); p.cubicTo(4f, 14.5f, 7f, 13f, 10f, 13f)
                p.moveTo(14f, 13f); p.cubicTo(17f, 13f, 20f, 14.5f, 20f, 19f)
                p.moveTo(7f, 20f); p.cubicTo(7f, 15.5f, 9f, 14f, 12f, 14f); p.cubicTo(15f, 14f, 17f, 15.5f, 17f, 20f)
                drawPath(p, color, style = line)
            }
            "person", "person_add" -> {
                drawCircle(color, 4.2f, Offset(10f, 7f), style = line)
                p.moveTo(3f, 20f); p.cubicTo(3f, 15f, 6f, 12.5f, 10f, 12.5f); p.cubicTo(14f, 12.5f, 17f, 15f, 17f, 20f)
                drawPath(p, color, style = line)
                if (name == "person_add") {
                    drawLine(color, Offset(19f, 10f), Offset(19f, 19f), stroke, StrokeCap.Round)
                    drawLine(color, Offset(14.5f, 14.5f), Offset(23f, 14.5f), stroke, StrokeCap.Round)
                }
            }
            "devices" -> {
                drawRoundRect(color, Offset(2.5f, 4f), Size(13.5f, 11f), androidx.compose.ui.geometry.CornerRadius(1.5f), style = line)
                drawLine(color, Offset(7f, 18f), Offset(12f, 18f), stroke, StrokeCap.Round)
                drawLine(color, Offset(9.5f, 15f), Offset(9.5f, 18f), stroke, StrokeCap.Round)
                drawRoundRect(color, Offset(16f, 8f), Size(6f, 12f), androidx.compose.ui.geometry.CornerRadius(1.3f), style = line)
                drawCircle(color, 0.55f, Offset(19f, 17.7f))
            }
            "search" -> {
                drawCircle(color, 7f, Offset(10f, 10f), style = line)
                drawLine(color, Offset(15f, 15f), Offset(21f, 21f), stroke, StrokeCap.Round)
            }
            "image" -> {
                drawRoundRect(color, Offset(2.5f, 3.5f), Size(19f, 17f), androidx.compose.ui.geometry.CornerRadius(2f), style = line)
                drawCircle(color, 2f, Offset(16.8f, 8f), style = thin)
                p.moveTo(4.5f, 18f); p.lineTo(9.5f, 12f); p.lineTo(13f, 15f); p.lineTo(16f, 12f); p.lineTo(20f, 17f)
                drawPath(p, color, style = line)
            }
            "video" -> {
                drawRoundRect(color, Offset(2.5f, 5f), Size(13f, 14f), androidx.compose.ui.geometry.CornerRadius(2f), style = line)
                p.moveTo(16f, 9f); p.lineTo(22f, 6f); p.lineTo(22f, 18f); p.lineTo(16f, 15f); p.close()
                drawPath(p, color, style = line)
            }
            "music" -> {
                p.moveTo(10f, 17f); p.lineTo(10f, 5f); p.lineTo(20f, 3f); p.lineTo(20f, 15f)
                drawPath(p, color, style = line)
                drawCircle(color, 2.5f, Offset(7.5f, 18f))
                drawCircle(color, 2.5f, Offset(17.5f, 16f))
            }
            "apps" -> {
                val r = androidx.compose.ui.geometry.CornerRadius(2f)
                drawRoundRect(color, Offset(3f, 3f), Size(7f, 7f), r)
                drawRoundRect(color, Offset(14f, 3f), Size(7f, 7f), r)
                drawRoundRect(color, Offset(3f, 14f), Size(7f, 7f), r)
                drawRoundRect(color, Offset(14f, 14f), Size(7f, 7f), r)
            }
            "phone" -> {
                drawRoundRect(color, Offset(5f, 2f), Size(14f, 20f), androidx.compose.ui.geometry.CornerRadius(2.5f), style = line)
                drawLine(color, Offset(9f, 5f), Offset(15f, 5f), stroke * 0.75f, StrokeCap.Round)
                drawCircle(color, 0.9f, Offset(12f, 19f), style = thin)
            }
            "sd" -> {
                p.moveTo(7f, 2.5f); p.lineTo(17f, 2.5f); p.lineTo(21f, 7f); p.lineTo(21f, 21f); p.lineTo(3f, 21f); p.lineTo(3f, 6f); p.close()
                drawPath(p, color, style = line)
                for (x in listOf(8f, 12f, 16f)) {
                    drawLine(color, Offset(x, 3f), Offset(x, 7f), stroke * 0.7f, StrokeCap.Round)
                }
            }
            "mail" -> {
                drawRoundRect(color, Offset(2.5f, 4f), Size(19f, 16f), androidx.compose.ui.geometry.CornerRadius(2f), style = line)
                p.moveTo(3.5f, 6f); p.lineTo(12f, 13f); p.lineTo(20.5f, 6f)
                drawPath(p, color, style = line)
            }
            "settings" -> {
                drawCircle(color, 6.4f, Offset(12f, 12f), style = line)
                drawCircle(color, 2.2f, Offset(12f, 12f), style = thin)
                for (a in 0..7) {
                    val angle = Math.toRadians((a * 45).toDouble())
                    val x1 = 12f + kotlin.math.cos(angle).toFloat() * 8f
                    val y1 = 12f + kotlin.math.sin(angle).toFloat() * 8f
                    val x2 = 12f + kotlin.math.cos(angle).toFloat() * 10f
                    val y2 = 12f + kotlin.math.sin(angle).toFloat() * 10f
                    drawLine(color, Offset(x1, y1), Offset(x2, y2), stroke, StrokeCap.Round)
                }
            }
            "check" -> {
                p.moveTo(4f, 12.5f); p.lineTo(9.5f, 18f); p.lineTo(20f, 6f)
                drawPath(p, color, style = line)
            }
            "wifi" -> {
                p.moveTo(3f, 8f); p.cubicTo(8f, 3f, 16f, 3f, 21f, 8f)
                p.moveTo(6.5f, 12f); p.cubicTo(10f, 8.5f, 14f, 8.5f, 17.5f, 12f)
                p.moveTo(10f, 16f); p.cubicTo(11.2f, 14.8f, 12.8f, 14.8f, 14f, 16f)
                drawPath(p, color, style = line)
                drawCircle(color, 1.1f, Offset(12f, 20f))
            }
            "storage" -> {
                drawRoundRect(color, Offset(3f, 4f), Size(18f, 16f), androidx.compose.ui.geometry.CornerRadius(2f), style = line)
                drawLine(color, Offset(3f, 9f), Offset(21f, 9f), stroke, StrokeCap.Round)
                drawCircle(color, 0.8f, Offset(17.5f, 15f))
                drawCircle(color, 0.8f, Offset(14f, 15f))
            }
            "folder" -> {
                p.moveTo(2.5f, 6f); p.lineTo(9.5f, 6f); p.lineTo(12f, 9f); p.lineTo(21.5f, 9f)
                p.lineTo(20f, 19.5f); p.lineTo(4f, 19.5f); p.close()
                drawPath(p, color, style = line)
            }
            "share" -> {
                drawLine(color, Offset(7f, 12f), Offset(17f, 6f), stroke, StrokeCap.Round)
                drawLine(color, Offset(7f, 12f), Offset(17f, 18f), stroke, StrokeCap.Round)
                drawCircle(color, 3f, Offset(5f, 12f), style = line)
                drawCircle(color, 3f, Offset(19f, 5f), style = line)
                drawCircle(color, 3f, Offset(19f, 19f), style = line)
            }
            "help" -> {
                drawCircle(color, 9.5f, Offset(12f, 12f), style = line)
                p.moveTo(9.5f, 9f); p.cubicTo(9.5f, 5.8f, 15f, 5.8f, 15f, 9f); p.cubicTo(15f, 11f, 12f, 11.5f, 12f, 14f)
                drawPath(p, color, style = line)
                drawCircle(color, 0.8f, Offset(12f, 18f))
            }
            "info" -> {
                drawCircle(color, 9.5f, Offset(12f, 12f), style = line)
                drawLine(color, Offset(12f, 11f), Offset(12f, 17f), stroke, StrokeCap.Round)
                drawCircle(color, 0.85f, Offset(12f, 7.5f))
            }
            "edit" -> {
                p.moveTo(4f, 17.5f); p.lineTo(3f, 21f); p.lineTo(6.5f, 20f); p.lineTo(19.5f, 7f); p.lineTo(17f, 4.5f); p.close()
                drawPath(p, color, style = line)
                drawLine(color, Offset(15.5f, 6f), Offset(18f, 8.5f), stroke, StrokeCap.Round)
            }
            "qr" -> {
                drawRect(color, Offset(3f, 3f), Size(7f, 7f), style = line)
                drawRect(color, Offset(14f, 3f), Size(7f, 7f), style = line)
                drawRect(color, Offset(3f, 14f), Size(7f, 7f), style = line)
                drawRect(color, Offset(5f, 5f), Size(3f, 3f))
                drawRect(color, Offset(16f, 5f), Size(3f, 3f))
                drawRect(color, Offset(5f, 16f), Size(3f, 3f))
                drawRect(color, Offset(14f, 14f), Size(3f, 3f))
                drawRect(color, Offset(19f, 18f), Size(2f, 2f))
            }
            "file" -> {
                p.moveTo(6f, 2.5f); p.lineTo(15f, 2.5f); p.lineTo(20f, 7.5f); p.lineTo(20f, 21.5f); p.lineTo(6f, 21.5f); p.close()
                p.moveTo(15f, 3f); p.lineTo(15f, 8f); p.lineTo(20f, 8f)
                drawPath(p, color, style = line)
            }
            "chevron" -> {
                p.moveTo(9f, 5f); p.lineTo(16f, 12f); p.lineTo(9f, 19f)
                drawPath(p, color, style = line)
            }
        }
    }
}
