package com.rafaga.share.transfer

import android.content.ContentValues
import android.content.Context
import android.net.Uri
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import android.net.wifi.WifiManager
import android.net.wifi.WifiNetworkSpecifier
import java.net.NetworkInterface
import java.net.Inet4Address
import java.util.Collections
import android.os.Build
import android.os.Environment
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.provider.MediaStore
import android.provider.OpenableColumns
import org.json.JSONObject
import java.io.BufferedInputStream
import java.io.BufferedOutputStream
import java.io.DataInputStream
import java.io.DataOutputStream
import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream
import java.io.InputStream
import java.net.InetSocketAddress
import java.net.ServerSocket
import java.net.Socket
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.UUID
import java.util.concurrent.BlockingQueue
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.Executors
import java.util.concurrent.ExecutorService
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicLong
import java.util.concurrent.TimeUnit
import java.util.zip.ZipEntry
import kotlin.math.min

/**
 * Local-only hotspot + TCP transfer engine.
 *
 * One phone creates an Android LocalOnlyHotspot; another phone joins through
 * WifiNetworkSpecifier (Android 10+) or system Wi-Fi settings (older releases).
 * The app's authenticated TCP protocol transfers files inside that local network.
 * Internet access and mobile data are not required.
 *
 * The sender streams a bounded batch of verified chunks before waiting for an ACK.
 * The receiver fsyncs once per batch before acknowledging its durable offset, so
 * reconnects negotiate the last safely persisted batch boundary.
 */
class HotspotTransferEngine(
    context: Context,
    private val history: TransferHistoryStore,
    private val listener: NearbyTransferListener
) {
    private val appContext = context.applicationContext
    private val wifiManager = appContext.getSystemService(Context.WIFI_SERVICE) as? WifiManager
    private val connectivityManager = appContext.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
    private val nsdManager = appContext.getSystemService(Context.NSD_SERVICE) as? NsdManager
    private val multicastLock = runCatching { wifiManager?.createMulticastLock("rafaga-mdns") }.getOrNull()
    private val wifiLock = runCatching {
        val mode = if (Build.VERSION.SDK_INT >= 29) {
            WifiManager.WIFI_MODE_FULL_LOW_LATENCY
        } else {
            @Suppress("DEPRECATION")
            WifiManager.WIFI_MODE_FULL_HIGH_PERF
        }
        wifiManager?.createWifiLock(mode, "Rafaga:WifiTransfer")
    }.getOrNull()?.apply { setReferenceCounted(false) }
    private val powerManager = appContext.getSystemService(Context.POWER_SERVICE) as? PowerManager
    private val transferWakeLock = runCatching {
        powerManager?.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "Rafaga:Transfer")
    }.getOrNull()
    private val transferWakeLockUsers = AtomicInteger(0)
    private val devicePreferences = appContext.getSharedPreferences("rafaga-device", Context.MODE_PRIVATE)
    private val localDeviceId: String by lazy(LazyThreadSafetyMode.SYNCHRONIZED) {
        devicePreferences.getString("device_id", null)?.takeIf { it.length in 32..64 }
            ?: UUID.randomUUID().toString().replace("-", "").also { generated ->
                devicePreferences.edit().putString("device_id", generated).apply()
            }
    }

    private fun localDeviceName(): String =
        devicePreferences.getString("device_name", Build.MODEL)
            ?.trim()
            ?.takeIf { it.isNotBlank() }
            ?.take(28)
            ?: Build.MODEL.take(28)
    private val mainHandler = Handler(Looper.getMainLooper())
    private val io = Executors.newCachedThreadPool()
    private val sessions = ConcurrentHashMap<String, PeerSession>()
    private val peerSendQueues = ConcurrentHashMap<String, ExecutorService>()
    private val outgoingById = ConcurrentHashMap<String, OutgoingTransfer>()
    private val incomingById = ConcurrentHashMap<String, IncomingTransfer>()
    private val pausedTransferIds = ConcurrentHashMap.newKeySet<String>()
    private val closed = java.util.concurrent.atomic.AtomicBoolean(false)

    @Volatile private var hotspotReservation: WifiManager.LocalOnlyHotspotReservation? = null
    @Volatile private var networkCallback: ConnectivityManager.NetworkCallback? = null
    @Volatile private var outboundNetwork: Network? = null
    @Volatile private var activeInviteToken: String = ""
    @Volatile private var pendingInviteToken: String = ""
    @Volatile private var serverSocket: ServerSocket? = null
    private var serverThreadStarted = false
    private val serverReadyCallbacks = java.util.concurrent.CopyOnWriteArrayList<() -> Unit>()
    private val serverLock = Any()
    private var serverGeneration = 0L
    private val connectingAddresses = ConcurrentHashMap.newKeySet<String>()
    private val connectionGeneration = AtomicLong(0L)
    private val resolvingServices = ConcurrentHashMap.newKeySet<String>()
    private val discoveredEndpoints = ConcurrentHashMap.newKeySet<String>()
    private val resolvedEndpointsByName = ConcurrentHashMap<String, String>()
    @Volatile private var discoveryGeneration = 0L
    @Volatile private var nsdRegistrationListener: NsdManager.RegistrationListener? = null
    @Volatile private var registeredServiceName: String? = null
    @Volatile private var nsdDiscoveryListener: NsdManager.DiscoveryListener? = null

    private data class IncomingTransfer(
        val id: String,
        val name: String,
        val mimeType: String,
        val totalBytes: Long,
        val peerName: String,
        val partialFile: File?,
        var record: TransferRecord,
        val alreadyCompleted: Boolean = false,
        val endpointId: String = "",
        val peerId: String = "",
        var outputFile: java.io.RandomAccessFile? = null,
        var wakeLockHeld: Boolean = false,
        var durableOffset: Long = 0L
    )

    private data class OutgoingTransfer(
        val id: String,
        val endpointId: String,
        val peerName: String,
        val sourceUri: Uri,
        val name: String,
        val mimeType: String,
        val totalBytes: Long,
        var offset: Long,
        var chunkBytes: Int,
        var record: TransferRecord,
        val tuner: AdaptiveTransferTuner
    )

    private inner class PeerSession(
        val endpointId: String,
        val socket: Socket,
        val localIsGroupOwner: Boolean,
        private val invitationToken: String = ""
    ) {
        private val input = DataInputStream(BufferedInputStream(socket.getInputStream(), SOCKET_BUFFER_BYTES))
        private val output = DataOutputStream(BufferedOutputStream(socket.getOutputStream(), SOCKET_BUFFER_BYTES))
        private val writeLock = Any()
        val replies = ConcurrentHashMap<String, BlockingQueue<JSONObject>>()
        private val localDecision = java.util.concurrent.atomic.AtomicReference<Boolean?>(null)
        private val remoteDecision = java.util.concurrent.atomic.AtomicReference<Boolean?>(null)
        private val active = java.util.concurrent.atomic.AtomicBoolean(true)
        @Volatile var peerName: String = "Teléfono cercano"
        @Volatile var peerId: String = ""
        @Volatile var peerProtocolVersion: Int = 1
        @Volatile var authDigits: String = ""
        @Volatile var pendingChunkId: String? = null
        @Volatile var pendingChunkOffset: Long = 0L
        @Volatile var pendingChunkLength: Int = 0
        @Volatile var pendingChunkHash: String = ""
        @Volatile var pendingChunkBatchEnd: Boolean = true
        @Volatile var pendingBatchNackOffset: Long? = null

        fun start() {
            io.execute {
                try {
                    if (!localIsGroupOwner && invitationToken.isNotBlank()) localDecision.set(true)
                    sendJson(
                        JSONObject()
                            .put("kind", "HELLO")
                            .put("deviceName", localDeviceName())
                            .put("deviceId", localDeviceId)
                            .put("protocolVersion", PROTOCOL_VERSION)
                            .put("inviteToken", invitationToken)
                    )
                    readLoop()
                } catch (error: Exception) {
                    closeSession(error.message ?: "La conexión Wi-Fi se interrumpió.")
                }
            }
        }

        fun sendJson(json: JSONObject) {
            val bytes = json.toString().toByteArray(Charsets.UTF_8)
            require(bytes.size <= MAX_CONTROL_FRAME_BYTES) { "Mensaje de control demasiado grande." }
            synchronized(writeLock) {
                check(active.get()) { "El dispositivo ya no está conectado." }
                output.writeInt(bytes.size + 1)
                output.writeByte(FRAME_JSON)
                output.write(bytes)
                output.flush()
            }
        }

        fun sendChunk(id: String, offset: Long, bytes: ByteArray, digest: String, batchEnd: Boolean = true) {
            val hash = digest.chunked(2).map { it.toInt(16).toByte() }.toByteArray()
            synchronized(writeLock) {
                check(active.get()) { "El dispositivo ya no está conectado." }
                val idBytes = id.toByteArray(Charsets.UTF_8)
                val metadata = JSONObject()
                    .put("kind", "CHUNK_META")
                    .put("transferId", id)
                    .put("offset", offset)
                    .put("length", bytes.size)
                    .put("sha256", digest)
                    .put("batchEnd", batchEnd)
                val json = metadata.toString().toByteArray(Charsets.UTF_8)
                output.writeInt(json.size + 1)
                output.writeByte(FRAME_JSON)
                output.write(json)

                output.writeInt(1 + 2 + idBytes.size + 8 + 4 + hash.size + bytes.size)
                output.writeByte(FRAME_CHUNK)
                output.writeShort(idBytes.size)
                output.write(idBytes)
                output.writeLong(offset)
                output.writeInt(bytes.size)
                output.write(hash)
                output.write(bytes)
                if (batchEnd) output.flush()
            }
        }

        fun awaitReply(id: String, kind: String, timeoutMs: Long): JSONObject? {
            val queue = replies.getOrPut(id) { LinkedBlockingQueue() }
            val deadline = System.currentTimeMillis() + timeoutMs
            while (active.get() && System.currentTimeMillis() < deadline) {
                if (pausedTransferIds.contains(id)) return null
                val reply = queue.poll(250, TimeUnit.MILLISECONDS) ?: continue
                if (reply.optString("kind") == kind ||
                    reply.optString("kind") == "ERROR" ||
                    reply.optString("kind") == "NACK"
                ) return reply
            }
            return null
        }

        fun deliver(id: String, json: JSONObject) {
            replies.getOrPut(id) { LinkedBlockingQueue() }.offer(json)
        }

        fun acceptLocal(accepted: Boolean) {
            localDecision.set(accepted)
            runCatching {
                sendJson(JSONObject().put("kind", "AUTH_DECISION").put("accepted", accepted))
            }
            if (!accepted) {
                closeSession("Conexión rechazada.")
            } else {
                completeAuthenticationIfReady()
            }
        }

        private fun readLoop() {
            while (active.get()) {
                val frameSize = input.readInt()
                require(frameSize in 1..MAX_FRAME_BYTES) { "Se recibió un bloque de tamaño no válido." }
                val type = input.readUnsignedByte()
                when (type) {
                    FRAME_JSON -> {
                        val bytes = ByteArray(frameSize - 1)
                        input.readFully(bytes)
                        handleJson(JSONObject(String(bytes, Charsets.UTF_8)))
                    }
                    FRAME_CHUNK -> {
                        receiveChunkFrame(this, input, frameSize - 1)
                    }
                    else -> throw IllegalArgumentException("Tipo de paquete Wi-Fi no reconocido.")
                }
            }
        }

        private fun handleJson(json: JSONObject) {
            when (json.optString("kind")) {
                "HELLO" -> {
                    peerName = json.optString("deviceName", "Teléfono cercano").take(48)
                    peerId = json.optString("deviceId").take(64)
                    peerProtocolVersion = json.optInt("protocolVersion", 1).coerceIn(1, PROTOCOL_VERSION)
                    val receivedToken = json.optString("inviteToken")
                    val validInvite = localIsGroupOwner &&
                        activeInviteToken.isNotBlank() &&
                        MessageDigest.isEqual(
                            activeInviteToken.toByteArray(Charsets.UTF_8),
                            receivedToken.toByteArray(Charsets.UTF_8)
                        )
                    if (validInvite) {
                        // A valid QR is the invitation and the receiver's consent.
                        // Skip the extra six-digit confirmation only for this invited session.
                        localDecision.set(true)
                        remoteDecision.set(true)
                        sendJson(JSONObject().put("kind", "AUTH_DECISION").put("accepted", true))
                        completeAuthenticationIfReady()
                    } else if (localIsGroupOwner && authDigits.isBlank()) {
                        authDigits = newAuthDigits()
                        sendJson(
                            JSONObject()
                                .put("kind", "AUTH")
                                .put("digits", authDigits)
                                .put("deviceName", localDeviceName())
                        )
                        askUserToVerify(this, authDigits)
                    }
                }
                "AUTH" -> {
                    authDigits = json.optString("digits")
                    if (authDigits.length != 6) {
                        closeSession("El código de autenticación no es válido.")
                        return
                    }
                    peerName = json.optString("deviceName", peerName).take(48)
                    askUserToVerify(this, authDigits)
                }
                "AUTH_DECISION" -> {
                    if (!json.optBoolean("accepted", false)) {
                        closeSession("El otro teléfono rechazó la conexión.")
                    } else {
                        remoteDecision.set(true)
                        completeAuthenticationIfReady()
                    }
                }
                "OFFER" -> receiveOffer(this, json)
                "READY", "ACK", "NACK", "DONE", "ERROR" -> {
                    val id = json.optString("transferId")
                    if (id.isNotBlank()) deliver(id, json)
                }
                "CHUNK_META" -> {
                    pendingChunkId = json.getString("transferId")
                    pendingChunkOffset = json.getLong("offset")
                    pendingChunkLength = json.getInt("length")
                    pendingChunkHash = json.getString("sha256")
                    pendingChunkBatchEnd = json.optBoolean("batchEnd", true)
                }
                "FINISH" -> receiveFinish(this, json)
                "CANCEL" -> {
                    val id = json.optString("transferId")
                    val incoming = incomingById[id]
                    if (incoming != null && !incoming.alreadyCompleted) {
                        val length = incoming.durableOffset
                        runCatching {
                            incoming.outputFile?.fd?.sync()
                            incoming.outputFile?.close()
                        }
                        incoming.outputFile = null
                        if (incoming.wakeLockHeld) {
                            incoming.wakeLockHeld = false
                            releaseTransferWakeLock()
                        }
                        val paused = incoming.record.copy(
                            transferredBytes = length,
                            status = "PAUSED",
                            updatedAt = System.currentTimeMillis()
                        )
                        incoming.record = paused
                        history.upsert(paused)
                        post { listener.onTransferChanged(paused) }
                    }
                }
                else -> Unit
            }
        }

        private fun completeAuthenticationIfReady() {
            if (localDecision.get() == true && remoteDecision.get() == true) {
                if (sessions.putIfAbsent(endpointId, this) == null) {
                    post { listener.onConnectionChanged(endpointId, peerName, true, peerId) }
                    resumePendingForPeer(endpointId, peerName, peerId)
                }
            }
        }

        fun isActive(): Boolean = active.get()

        fun closeSession(reason: String) {
            if (!active.compareAndSet(true, false)) return
            runCatching { socket.close() }
            sessions.remove(endpointId, this)
            outgoingById.values.filter { it.endpointId == endpointId }.forEach { transfer ->
                updateOutgoing(transfer, "PAUSED")
                outgoingById.remove(transfer.id)
            }
            peerSendQueues.remove(endpointId)?.shutdownNow()
            incomingById.values.filter { it.endpointId == endpointId && !it.alreadyCompleted }.forEach { incoming ->
                val part = incoming.partialFile
                if (part != null) {
                    runCatching {
                        incoming.outputFile?.close()
                        incoming.outputFile = null
                        java.io.RandomAccessFile(part, "rw").use { output ->
                            output.setLength(incoming.durableOffset.coerceAtLeast(0L))
                            output.fd.sync()
                        }
                    }
                }
                runCatching { incoming.outputFile?.close() }
                incoming.outputFile = null
                if (incoming.wakeLockHeld) {
                    incoming.wakeLockHeld = false
                    releaseTransferWakeLock()
                }
                incoming.record = incoming.record.copy(
                    transferredBytes = incoming.durableOffset,
                    status = "PAUSED",
                    updatedAt = System.currentTimeMillis()
                )
                history.upsert(incoming.record)
                post { listener.onTransferChanged(incoming.record) }
            }
            post { listener.onConnectionChanged(endpointId, peerName, false, peerId) }
            if (reason.isNotBlank()) postError(reason)
        }
    }

    /**
     * Zapya-style transport: one phone creates an Android LocalOnlyHotspot and the
     * other joins it using WifiNetworkSpecifier. All payload bytes still travel
     * over the authenticated, resumable TCP protocol below; no Internet is used.
     */
    fun start() = startHostingGroup()

    fun startHostingGroup() {
        ensureOpen()
        val hostGeneration = connectionGeneration.incrementAndGet()
        runCatching { networkCallback?.let(connectivityManager::unregisterNetworkCallback) }
        networkCallback = null
        outboundNetwork = null
        pendingInviteToken = ""
        val wifi = wifiManager
        if (wifi == null) {
            postError("Este teléfono no ofrece Wi‑Fi. Activa el Wi‑Fi e inténtalo de nuevo.")
            return
        }
        if (hotspotReservation != null) {
            postStatus("El punto de acceso de RÁFAGA ya está activo.")
            return
        }
        acquireWifiLock()
        activeInviteToken = UUID.randomUUID().toString().replace("-", "")
        postStatus("Preparando una red local segura de RÁFAGA…")
        try {
            wifi.startLocalOnlyHotspot(object : WifiManager.LocalOnlyHotspotCallback() {
                override fun onStarted(reservation: WifiManager.LocalOnlyHotspotReservation) {
                    if (connectionGeneration.get() != hostGeneration) {
                        runCatching { reservation.close() }
                        return
                    }
                    hotspotReservation = reservation
                    io.execute {
                        if (connectionGeneration.get() != hostGeneration) {
                            runCatching { reservation.close() }
                            if (hotspotReservation === reservation) hotspotReservation = null
                            return@execute
                        }
                        try {
                            val credentials = readHotspotCredentials(reservation)
                            require(credentials.first.isNotBlank() && credentials.first.length <= 32) {
                                "Android no entregó un nombre de red válido para el punto de acceso."
                            }
                            require(credentials.second.length <= 63 && credentials.third in 0..5) {
                                "Android devolvió datos de seguridad Wi-Fi no compatibles."
                            }
                            when (credentials.third) {
                                0, 4, 5 -> require(credentials.second.isBlank()) {
                                    "La red abierta o OWE no debe incluir contraseña."
                                }
                                1, 2 -> require(credentials.second.length in 8..63) {
                                    "La contraseña WPA2 del punto de acceso no es válida."
                                }
                                3 -> require(credentials.second.isNotBlank()) {
                                    "La red WPA3 no incluye contraseña."
                                }
                            }
                            var hostAddress: String? = null
                            for (attempt in 0 until 8) {
                                hostAddress = findHotspotAddress()
                                if (!hostAddress.isNullOrBlank()) break
                                Thread.sleep(250)
                            }
                            // Interface/IP enumeration differs by manufacturer. Keep a valid
                            // hotspot alive even if it cannot be identified: Android 10+ exposes
                            // the joined network gateway to the receiving phone via LinkProperties.
                            val ip = hostAddress.orEmpty()
                            val inviteToken = activeInviteToken
                            if (connectionGeneration.get() != hostGeneration) {
                                runCatching { reservation.close() }
                                if (hotspotReservation === reservation) hotspotReservation = null
                                return@execute
                            }
                            startServer {
                                if (connectionGeneration.get() != hostGeneration) {
                                    runCatching { reservation.close() }
                                    if (hotspotReservation === reservation) hotspotReservation = null
                                    return@startServer
                                }
                                post {
                                    if (connectionGeneration.get() != hostGeneration) {
                                        runCatching { reservation.close() }
                                        if (hotspotReservation === reservation) hotspotReservation = null
                                        return@post
                                    }
                                    listener.onHotspotReady(
                                        HotspotInvite(
                                            ssid = credentials.first,
                                            password = credentials.second,
                                            hostAddress = ip,
                                            securityType = credentials.third,
                                            pairingToken = inviteToken
                                        )
                                    )
                                    listener.onStatus("Red RÁFAGA lista. Escanea el QR para conectar el otro teléfono.")
                                }
                            }
                        } catch (error: Exception) {
                            if (connectionGeneration.get() == hostGeneration) {
                                runCatching { reservation.close() }
                                if (hotspotReservation === reservation) hotspotReservation = null
                                activeInviteToken = ""
                                fallbackToCurrentWifi(error.message ?: "No se pudieron preparar los datos del punto de acceso.")
                            } else {
                                runCatching { reservation.close() }
                            }
                        }
                    }
                }

                override fun onStopped() {
                    if (connectionGeneration.get() != hostGeneration) return
                    hotspotReservation = null
                    activeInviteToken = ""
                    releaseWifiLock()
                    postStatus("El punto de acceso de RÁFAGA se ha detenido.")
                }

                override fun onFailed(reason: Int) {
                    if (connectionGeneration.get() != hostGeneration) return
                    activeInviteToken = ""
                    val detail = when (reason) {
                        WifiManager.LocalOnlyHotspotCallback.ERROR_NO_CHANNEL -> "No hay un canal Wi‑Fi disponible."
                        WifiManager.LocalOnlyHotspotCallback.ERROR_INCOMPATIBLE_MODE -> "El teléfono está usando un modo Wi‑Fi incompatible. Desconecta otros hotspots o desactiva el anclaje y vuelve a intentar."
                        WifiManager.LocalOnlyHotspotCallback.ERROR_TETHERING_DISALLOWED -> "El sistema o el fabricante no permite crear un hotspot local en este momento."
                        else -> "Android rechazó la creación del hotspot (código $reason). Comprueba que el Wi‑Fi esté encendido y que no haya otro punto de acceso activo."
                    }
                    fallbackToCurrentWifi(detail)
                }
            }, mainHandler)
        } catch (error: SecurityException) {
            fallbackToCurrentWifi("Android no concedió permiso para crear el punto de acceso local.")
        } catch (error: Exception) {
            fallbackToCurrentWifi(error.message ?: "No se pudo iniciar el punto de acceso local.")
        }
    }

    /** Host over the Wi-Fi network that is already connected on this phone. */
    fun startHostingOnCurrentWifi() {
        ensureOpen()
        val hostGeneration = connectionGeneration.incrementAndGet()
        val network = findConnectedWifiNetwork()
        if (network == null) {
            postError("Conéctate primero a una red Wi-Fi o crea un grupo con el punto de acceso RÁFAGA.")
            return
        }
        val localAddress = findNetworkLocalAddress(network)
        if (localAddress.isNullOrBlank()) {
            postError("Android no informó la dirección local de esta Wi-Fi. Prueba creando el punto de acceso RÁFAGA.")
            return
        }
        acquireWifiLock()
        activeInviteToken = UUID.randomUUID().toString().replace("-", "")
        val inviteToken = activeInviteToken
        startServer {
            if (connectionGeneration.get() != hostGeneration) return@startServer
            post {
                if (connectionGeneration.get() != hostGeneration) return@post
                listener.onHotspotReady(
                    HotspotInvite(
                        ssid = "Wi-Fi actual",
                        password = "",
                        hostAddress = localAddress,
                        securityType = 0,
                        pairingToken = inviteToken,
                        existingWifi = true
                    )
                )
                listener.onStatus("Grupo RÁFAGA listo en esta Wi-Fi. Escanea el QR o permite que el otro teléfono toque Buscar.")
            }
        }
    }

    fun startJoiningGroup() {
        postStatus("Escanea el QR del teléfono que creó el grupo o busca teléfonos en la misma Wi-Fi.")
    }

    /** Advertise and discover RÁFAGA senders on an already-connected local Wi-Fi network. */
    fun startDiscovery() {
        ensureOpen()
        val manager = nsdManager
        if (manager == null) {
            postError("La búsqueda local no está disponible en este teléfono.")
            return
        }
        if (findConnectedWifiNetwork() == null) {
            postError("Conecta ambos teléfonos a la misma Wi-Fi o escanea el QR para unirte al punto de acceso RÁFAGA.")
            return
        }
        if (nsdDiscoveryListener != null) {
            postStatus("Buscando teléfonos RÁFAGA en la red Wi-Fi…")
            return
        }
        val generation = ++discoveryGeneration
        runCatching {
            multicastLock?.setReferenceCounted(false)
            if (multicastLock?.isHeld == false) multicastLock?.acquire()
        }
        val discovery = object : NsdManager.DiscoveryListener {
            override fun onDiscoveryStarted(serviceType: String) {
                if (generation == discoveryGeneration) postStatus("Buscando teléfonos RÁFAGA en esta Wi-Fi…")
            }
            override fun onServiceFound(serviceInfo: NsdServiceInfo) {
                if (generation != discoveryGeneration) return
                if (!serviceInfo.serviceType.orEmpty().startsWith(SERVICE_TYPE)) return
                if (serviceInfo.serviceName == registeredServiceName) return
                if (!resolvingServices.add(serviceInfo.serviceName)) return
                manager.resolveService(serviceInfo, object : NsdManager.ResolveListener {
                    override fun onResolveFailed(info: NsdServiceInfo, errorCode: Int) {
                        resolvingServices.remove(info.serviceName)
                    }
                    override fun onServiceResolved(info: NsdServiceInfo) {
                        resolvingServices.remove(info.serviceName)
                        if (generation != discoveryGeneration) return
                        val resolvedAddress = info.host as? Inet4Address ?: return
                        val address = resolvedAddress.hostAddress.orEmpty()
                        if (address.isBlank() || address == "0.0.0.0" || resolvedAddress.isLoopbackAddress) return
                        val endpoint = "hotspot:$address"
                        if (discoveredEndpoints.add(endpoint)) {
                            resolvedEndpointsByName[info.serviceName] = endpoint
                            val advertisedName = info.attributes?.get("name")
                                ?.let { runCatching { String(it, Charsets.UTF_8) }.getOrNull() }
                                ?.takeIf { it.isNotBlank() }
                            val displayName = advertisedName
                                ?: info.serviceName.removePrefix("Rafaga-").substringBeforeLast("-")
                            post { listener.onPeerFound(NearbyPeer(endpoint, displayName)) }
                        }
                    }
                })
            }
            override fun onServiceLost(serviceInfo: NsdServiceInfo) {
                if (generation != discoveryGeneration) return
                resolvingServices.remove(serviceInfo.serviceName)
                resolvedEndpointsByName.remove(serviceInfo.serviceName)?.let { endpoint ->
                    discoveredEndpoints.remove(endpoint)
                    post { listener.onPeerLost(endpoint) }
                }
            }
            override fun onDiscoveryStopped(serviceType: String) {
                if (generation == discoveryGeneration) postStatus("Búsqueda de teléfonos detenida.")
            }
            override fun onStartDiscoveryFailed(serviceType: String, errorCode: Int) {
                runCatching { manager.stopServiceDiscovery(this) }
                if (generation == discoveryGeneration) {
                    nsdDiscoveryListener = null
                    runCatching { if (multicastLock?.isHeld == true) multicastLock?.release() }
                    postError("Android no pudo iniciar la búsqueda Wi-Fi (código $errorCode).")
                }
            }
            override fun onStopDiscoveryFailed(serviceType: String, errorCode: Int) {
                runCatching { manager.stopServiceDiscovery(this) }
                if (generation == discoveryGeneration) {
                    nsdDiscoveryListener = null
                    runCatching { if (multicastLock?.isHeld == true) multicastLock?.release() }
                    postError("No se pudo detener la búsqueda Wi-Fi.")
                }
            }
        }
        nsdDiscoveryListener = discovery
        runCatching {
            manager.discoverServices(SERVICE_TYPE, NsdManager.PROTOCOL_DNS_SD, discovery)
        }.onFailure {
            nsdDiscoveryListener = null
            runCatching { if (multicastLock?.isHeld == true) multicastLock?.release() }
            postError(it.message ?: "No se pudo buscar teléfonos en esta Wi-Fi.")
        }
    }

    fun stopDiscovery() {
        discoveryGeneration += 1
        val listenerToStop = nsdDiscoveryListener
        nsdDiscoveryListener = null
        if (listenerToStop != null) {
            runCatching { nsdManager?.stopServiceDiscovery(listenerToStop) }
        }
        val endpoints = discoveredEndpoints.toList()
        discoveredEndpoints.clear()
        endpoints.forEach { endpoint -> post { listener.onPeerLost(endpoint) } }
        resolvedEndpointsByName.clear()
        resolvingServices.clear()
        runCatching { if (multicastLock?.isHeld == true) multicastLock?.release() }
    }

    fun refreshDeviceIdentity() {
        ensureOpen()
        val server = serverSocket
        if (server?.isBound == true && !server.isClosed) {
            stopAdvertising()
            registerNsdService()
        }
    }

    /** Stop advertising this phone as a receiver/sender on the local Wi-Fi. */
    fun stopAdvertising() {
        val current = nsdRegistrationListener ?: return
        nsdRegistrationListener = null
        registeredServiceName = null
        runCatching { nsdManager?.unregisterService(current) }
    }

    /** Android 10+: asks Android to join the host's local-only Wi-Fi network. */
    fun joinHotspot(
        ssid: String,
        password: String,
        hostAddress: String,
        securityType: Int = 1,
        inviteToken: String = ""
    ) {
        ensureOpen()
        if (Build.VERSION.SDK_INT < 29) {
            postError("En Android 8 y 9 debes conectarte primero al Wi‑Fi RÁFAGA desde Ajustes y después volver a la aplicación.")
            return
        }
        if (ssid.isBlank()) {
            postError("Escribe el nombre de la red que creó el otro teléfono.")
            return
        }
        pendingInviteToken = inviteToken
        val joinGeneration = connectionGeneration.incrementAndGet()
        acquireWifiLock()
        runCatching { networkCallback?.let(connectivityManager::unregisterNetworkCallback) }
        outboundNetwork = null
        val specifier = try {
            WifiNetworkSpecifier.Builder().setSsid(ssid.trim()).apply {
                when (securityType) {
                    0 -> require(password.isBlank()) { "Una red abierta no debe incluir contraseña." }
                    1, 2 -> {
                        require(password.isNotBlank()) { "La red WPA2 necesita contraseña." }
                        setWpa2Passphrase(password)
                    }
                    3 -> {
                        require(password.isNotBlank()) { "La red WPA3 necesita contraseña." }
                        setWpa3Passphrase(password)
                    }
                    4, 5 -> {
                        require(password.isBlank()) { "Una red OWE no utiliza contraseña." }
                        setIsEnhancedOpen(true)
                    }
                    else -> throw IllegalArgumentException("El tipo de seguridad Wi‑Fi no es compatible.")
                }
            }.build()
        } catch (error: Exception) {
            pendingInviteToken = ""
            if (hotspotReservation == null && sessions.isEmpty()) releaseWifiLock()
            postError(error.message ?: "Los datos de la red Wi‑Fi no son válidos.")
            return
        }
        val request = NetworkRequest.Builder()
            .addTransportType(NetworkCapabilities.TRANSPORT_WIFI)
            .removeCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
            .setNetworkSpecifier(specifier)
            .build()
        val callback = object : ConnectivityManager.NetworkCallback() {
            override fun onAvailable(network: Network) {
                if (connectionGeneration.get() != joinGeneration) return
                outboundNetwork = network
                postStatus("Conectado a la red local. Buscando el teléfono que comparte…")
                io.execute {
                    if (connectionGeneration.get() != joinGeneration) return@execute
                    val gateway = hostAddress.trim().ifBlank { findNetworkGateway(network).orEmpty() }
                    if (gateway.isBlank()) {
                        if (connectionGeneration.get() == joinGeneration) {
                            pendingInviteToken = ""
                            runCatching { networkCallback?.let(connectivityManager::unregisterNetworkCallback) }
                            networkCallback = null
                            outboundNetwork = null
                            if (hotspotReservation == null && sessions.isEmpty()) releaseWifiLock()
                        }
                        postError("Android conectó el Wi‑Fi, pero no informó la dirección del teléfono que comparte. Comprueba que ambos estén en la misma red.")
                    } else {
                        connectToGroupOwner(gateway, network, inviteToken, joinGeneration)
                    }
                }
            }

            override fun onUnavailable() {
                if (connectionGeneration.get() != joinGeneration) return
                outboundNetwork = null
                pendingInviteToken = ""
                if (hotspotReservation == null && sessions.isEmpty()) releaseWifiLock()
                postError("Android no pudo unirse a esa red. Comprueba el nombre y la contraseña, y acepta la ventana de conexión.")
            }

            override fun onLost(network: Network) {
                if (connectionGeneration.get() == joinGeneration && outboundNetwork == network) {
                    connectionGeneration.incrementAndGet()
                    outboundNetwork = null
                    pendingInviteToken = ""
                    pauseDisconnectedSessions()
                    if (hotspotReservation == null) releaseWifiLock()
                    postStatus("Se perdió la red local. Los bloques ya confirmados se conservaron.")
                }
            }
        }
        networkCallback = callback
        try {
            connectivityManager.requestNetwork(request, callback, 45_000)
            postStatus("Acepta la conexión Wi‑Fi que mostrará Android.")
        } catch (error: SecurityException) {
            if (connectionGeneration.get() == joinGeneration) pendingInviteToken = ""
            if (connectionGeneration.get() == joinGeneration && hotspotReservation == null && sessions.isEmpty()) releaseWifiLock()
            postError("Android necesita el permiso Dispositivos cercanos para unirse a esta red.")
        } catch (error: Exception) {
            if (connectionGeneration.get() == joinGeneration) pendingInviteToken = ""
            if (connectionGeneration.get() == joinGeneration && hotspotReservation == null && sessions.isEmpty()) releaseWifiLock()
            postError(error.message ?: "No se pudo solicitar la conexión Wi‑Fi.")
        }
    }

    /** Android 8–9 fallback after the user has joined the host network in system Wi‑Fi settings. */
    private fun findNetworkGateway(network: Network): String? {
        return runCatching {
            connectivityManager.getLinkProperties(network)
                ?.routes
                ?.firstOrNull { it.isDefaultRoute }
                ?.gateway
                ?.hostAddress
        }.getOrNull()
    }

    fun connectToCurrentWifi(hostAddress: String, inviteToken: String = "") {
        ensureOpen()
        val wifiNetwork = findConnectedWifiNetwork()
        if (wifiNetwork == null) {
            pendingInviteToken = ""
            postError("Conecta este teléfono a la misma red Wi-Fi del anfitrión y vuelve a escanear su QR.")
            return
        }
        if (!isAddressOnNetwork(hostAddress, wifiNetwork)) {
            postError("El QR pertenece a otra red. Conecta ambos teléfonos a la misma Wi-Fi y vuelve a escanearlo.")
            return
        }
        pendingInviteToken = inviteToken
        val generation = connectionGeneration.incrementAndGet()
        acquireWifiLock()
        outboundNetwork = wifiNetwork
        connectToGroupOwner(hostAddress.trim(), wifiNetwork, inviteToken, generation)
    }

    fun requestConnection(endpointId: String) {
        val host = endpointId.removePrefix("hotspot:")
        val generation = connectionGeneration.incrementAndGet()
        acquireWifiLock()
        connectToGroupOwner(host, outboundNetwork ?: findConnectedWifiNetwork(), "", generation)
    }

    private fun findConnectedWifiNetwork(): Network? {
        return runCatching {
            val active = connectivityManager.activeNetwork
            if (active != null &&
                connectivityManager.getNetworkCapabilities(active)
                    ?.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) == true
            ) return@runCatching active

            connectivityManager.allNetworks.firstOrNull { network ->
                connectivityManager.getNetworkCapabilities(network)
                    ?.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) == true
            }
        }.getOrNull()
    }

    private fun isAddressOnNetwork(hostAddress: String, network: Network): Boolean {
        return runCatching {
            val target = java.net.InetAddress.getByName(hostAddress) as? Inet4Address ?: return false
            val links = connectivityManager.getLinkProperties(network)?.linkAddresses.orEmpty()
            links.any { link ->
                val local = link.address as? Inet4Address ?: return@any false
                val prefix = link.prefixLength.coerceIn(0, 32)
                val mask = if (prefix == 0) 0 else (-1 shl (32 - prefix))
                (ipv4ToInt(local.address) and mask) == (ipv4ToInt(target.address) and mask)
            }
        }.getOrDefault(false)
    }

    private fun ipv4ToInt(bytes: ByteArray): Int {
        require(bytes.size == 4)
        return ((bytes[0].toInt() and 0xff) shl 24) or
            ((bytes[1].toInt() and 0xff) shl 16) or
            ((bytes[2].toInt() and 0xff) shl 8) or
            (bytes[3].toInt() and 0xff)
    }

    private fun findNetworkLocalAddress(network: Network): String? {
        return runCatching {
            connectivityManager.getLinkProperties(network)
                ?.linkAddresses
                ?.firstOrNull { link ->
                    link.address is Inet4Address &&
                        !link.address.isLoopbackAddress &&
                        !link.address.isLinkLocalAddress &&
                        link.address.isSiteLocalAddress
                }
                ?.address
                ?.hostAddress
        }.getOrNull()
    }

    private fun readHotspotCredentials(
        reservation: WifiManager.LocalOnlyHotspotReservation
    ): Triple<String, String, Int> {
        return if (Build.VERSION.SDK_INT >= 30) {
            val config = reservation.softApConfiguration
            Triple(config.ssid.orEmpty().trim('"'), config.passphrase.orEmpty(), config.securityType)
        } else {
            @Suppress("DEPRECATION")
            val config = reservation.wifiConfiguration
            Triple(config?.SSID.orEmpty().trim('"'), config?.preSharedKey.orEmpty().trim('"'), 1)
        }
    }

    private fun findHotspotAddress(): String? {
        val interfaces = runCatching { Collections.list(NetworkInterface.getNetworkInterfaces()) }
            .getOrDefault(emptyList())
        val candidates = interfaces
            .filter { networkInterface -> runCatching { networkInterface.isUp && !networkInterface.isLoopback }.getOrDefault(false) }
            .flatMap { networkInterface ->
                runCatching { Collections.list(networkInterface.inetAddresses) }.getOrDefault(emptyList())
                    .filterIsInstance<Inet4Address>()
                    .filter { address ->
                        !address.isLoopbackAddress && address.isSiteLocalAddress &&
                            (address.hostAddress?.startsWith("192.168.") == true ||
                             address.hostAddress?.startsWith("10.") == true ||
                             address.hostAddress?.matches(Regex("172.(1[6-9]|2[0-9]|3[01]).*")) == true)
                    }
                    .map { address -> networkInterface.name to address.hostAddress }
            }
        // Never return an arbitrary Wi-Fi/cellular address: QR users would join the
        // hotspot successfully but RÁFAGA would then try to connect to the wrong phone IP.
        return candidates.firstOrNull { it.second == "192.168.49.1" }?.second
            ?: candidates.firstOrNull { it.second == "192.168.43.1" }?.second
            ?: candidates.firstOrNull { it.first.contains("ap", true) || it.first.contains("soft", true) }?.second
    }

    /**
     * Starts the TCP listener and invokes onReady only after the socket is bound.
     * This prevents displaying a QR invitation before the receiver can connect.
     */
    private fun startServer(onReady: (() -> Unit)? = null) {
        var startWorker = false
        var alreadyReady = false
        var workerGeneration = 0L
        synchronized(serverLock) {
            val current = serverSocket
            if (current?.isBound == true && !current.isClosed) {
                alreadyReady = true
            } else {
                if (onReady != null) serverReadyCallbacks.add(onReady)
                if (!serverThreadStarted) {
                    serverThreadStarted = true
                    workerGeneration = serverGeneration
                    startWorker = true
                }
            }
        }
        if (alreadyReady) {
            onReady?.invoke()
            return
        }
        if (!startWorker) return

        io.execute {
            var server: ServerSocket? = null
            try {
                val listeningSocket = ServerSocket()
                server = listeningSocket
                listeningSocket.reuseAddress = true
                val shouldBind = synchronized(serverLock) {
                    if (closed.get() || serverGeneration != workerGeneration) {
                        false
                    } else {
                        serverSocket = listeningSocket
                        true
                    }
                }
                if (!shouldBind) {
                    runCatching { listeningSocket.close() }
                    return@execute
                }

                listeningSocket.bind(InetSocketAddress(PORT))
                val callbacks = synchronized(serverLock) {
                    if (closed.get() || serverGeneration != workerGeneration) {
                        emptyList()
                    } else {
                        serverReadyCallbacks.toList().also {
                            serverReadyCallbacks.removeAll(serverReadyCallbacks.toList().toSet())
                        }
                    }
                }
                if (closed.get() || listeningSocket.isClosed) return@execute

                registerNsdService()
                postStatus("RÁFAGA activo. Esperando teléfonos…")
                callbacks.forEach { callback -> runCatching(callback) }
                while (!closed.get() && !listeningSocket.isClosed) {
                    val socket = listeningSocket.accept()
                    socket.tcpNoDelay = true
                    socket.keepAlive = true
                    socket.sendBufferSize = SOCKET_BUFFER_BYTES
                    socket.receiveBufferSize = SOCKET_BUFFER_BYTES
                    val endpointId = "hotspot:" + (socket.inetAddress.hostAddress ?: UUID.randomUUID().toString())
                    PeerSession(endpointId, socket, true).start()
                }
            } catch (error: Exception) {
                val intentionalStop = closed.get() ||
                    server?.isClosed == true ||
                    synchronized(serverLock) { serverGeneration != workerGeneration }
                synchronized(serverLock) {
                    if (serverSocket === server || serverSocket?.isClosed == true) serverSocket = null
                    if (!intentionalStop) {
                        serverReadyCallbacks.removeAll(serverReadyCallbacks.toList().toSet())
                    }
                }
                if (!intentionalStop) {
                    runCatching { hotspotReservation?.close() }
                    hotspotReservation = null
                    activeInviteToken = ""
                    postError(error.message ?: "El servidor local se detuvo.")
                }
                return@execute
            } finally {
                val restartForQueuedGroup = synchronized(serverLock) {
                    if (serverSocket === server || serverSocket?.isClosed == true) serverSocket = null
                    serverThreadStarted = false
                    !closed.get() && serverReadyCallbacks.isNotEmpty()
                }
                // A new group may have been queued while an old listener was stopping.
                if (restartForQueuedGroup) startServer()
            }
        }
    }

    private fun connectToGroupOwner(
        host: String,
        network: Network?,
        inviteToken: String,
        expectedGeneration: Long
    ) {
        val connectKey = "$host#$expectedGeneration"
        if (host.isBlank() || sessions.containsKey("hotspot:$host") || !connectingAddresses.add(connectKey)) return
        io.execute {
            try {
                var socket: Socket? = null
                var lastError: Exception? = null
                for (attempt in 0 until 12) {
                    if (closed.get() || connectionGeneration.get() != expectedGeneration ||
                        sessions.containsKey("hotspot:$host")) return@execute
                    var candidate: Socket? = null
                    try {
                        val attemptSocket = network?.socketFactory?.createSocket() ?: Socket()
                        candidate = attemptSocket
                        attemptSocket.tcpNoDelay = true
                        attemptSocket.keepAlive = true
                        attemptSocket.sendBufferSize = SOCKET_BUFFER_BYTES
                        attemptSocket.receiveBufferSize = SOCKET_BUFFER_BYTES
                        attemptSocket.connect(InetSocketAddress(host, PORT), 2500)
                        socket = attemptSocket
                        break
                    } catch (error: Exception) {
                        runCatching { candidate?.close() }
                        lastError = error
                        val retryDelay = (350L shl attempt.coerceAtMost(3)).coerceAtMost(2_800L)
                        Thread.sleep(retryDelay)
                    }
                }
                val connectedSocket = socket
                    ?: throw lastError ?: IllegalStateException("No se pudo conectar al teléfono que comparte.")
                if (connectionGeneration.get() != expectedGeneration) {
                    runCatching { connectedSocket.close() }
                    return@execute
                }
                val endpointId = "hotspot:$host"
                if (connectionGeneration.get() == expectedGeneration) pendingInviteToken = ""
                PeerSession(endpointId, connectedSocket, false, inviteToken).start()
                postStatus("Canal de RÁFAGA abierto. Verificando el otro dispositivo…")
            } catch (error: Exception) {
                postError(error.message ?: "No se pudo abrir el canal local. Comprueba que ambos teléfonos estén en la misma red RÁFAGA.")
            } finally {
                connectingAddresses.remove(connectKey)
                if (connectionGeneration.get() == expectedGeneration &&
                    !sessions.containsKey("hotspot:$host")) pendingInviteToken = ""
            }
        }
    }

    fun connectedEndpointIds(): Set<String> = sessions.keys.toSet()

    fun peerIdForEndpoint(endpointId: String): String = sessions[endpointId]?.peerId.orEmpty()

    fun sendUris(endpointId: String, uris: List<Uri>) {
        val session = sessions[endpointId]
        if (session == null || !session.isActive()) {
            postError("Primero conecta con el teléfono mediante la red local RÁFAGA.")
            return
        }
        // Queue files per receiver. Parallel files multiplied the 8–24 MiB windows
        // and competed for storage, causing lower real throughput on many phones.
        val queue = peerSendQueues.computeIfAbsent(endpointId) {
            Executors.newSingleThreadExecutor()
        }
        uris.forEach { uri ->
            runCatching {
                queue.execute {
                    runCatching { sendOne(session, uri) }
                        .onFailure { error ->
                            outgoingById.values.firstOrNull {
                                it.endpointId == endpointId && it.sourceUri == uri
                            }?.let { failed ->
                                updateOutgoing(failed, "PAUSED")
                                outgoingById.remove(failed.id)
                            }
                            postError(error.message ?: "No se pudo enviar el archivo.")
                        }
                }
            }.onFailure {
                postError("La conexión se cerró antes de poner el archivo en cola.")
            }
        }
    }

    private fun sendOne(session: PeerSession, uri: Uri) {
        acquireTransferWakeLock()
        val openStreams = mutableListOf<InputStream>()
        try {
            sendOneInternal(session, uri, openStreams)
        } finally {
            openStreams.forEach { stream -> runCatching { stream.close() } }
            releaseTransferWakeLock()
        }
    }

    private fun sendOneInternal(session: PeerSession, uri: Uri, openStreams: MutableList<InputStream>) {
        val detail = queryDetails(uri)
        val previous = history.recent().firstOrNull {
            it.direction == "SENT" &&
                it.sourceUri == uri.toString() &&
                it.peerId.isNotBlank() &&
                it.peerId == session.peerId &&
                (it.status == "PAUSED" || it.status == "INTERRUPTED" || it.status == "WAITING") &&
                it.totalBytes == detail.third
        }
        val id = previous?.id ?: UUID.randomUUID().toString()
        pausedTransferIds.remove(id)
        val tuner = createTuner()
        val record = (previous ?: TransferRecord(
            id = id,
            name = detail.first,
            mimeType = detail.second,
            direction = "SENT",
            peerName = session.peerName,
            peerId = session.peerId,
            totalBytes = detail.third,
            transferredBytes = 0L,
            status = "WAITING",
            localUri = "",
            sourceUri = uri.toString(),
            updatedAt = System.currentTimeMillis()
        )).copy(status = "NEGOTIATING", updatedAt = System.currentTimeMillis(), bytesPerSecond = 0L)
        history.upsert(record)
        val transfer = OutgoingTransfer(
            id = id,
            endpointId = session.endpointId,
            peerName = session.peerName,
            sourceUri = uri,
            name = detail.first,
            mimeType = detail.second,
            totalBytes = detail.third,
            offset = record.transferredBytes.coerceIn(0L, detail.third),
            chunkBytes = tuner.initial().chunkBytes.coerceAtMost(MAX_CHUNK_BYTES),
            record = record,
            tuner = tuner
        )
        outgoingById[id] = transfer
        post { listener.onTransferChanged(record) }

        val responseQueue = session.replies.getOrPut(id) { LinkedBlockingQueue() }
        responseQueue.clear()
        session.sendJson(
            JSONObject()
                .put("kind", "OFFER")
                .put("transferId", id)
                .put("name", detail.first)
                .put("mimeType", detail.second)
                .put("totalBytes", detail.third)
        )

        val ready = session.awaitReply(id, "READY", 60_000L)
            ?: throw IllegalStateException("No se recibió respuesta del teléfono. Puedes reanudar el envío.")
        if (ready.optString("kind") == "ERROR") {
            throw IllegalStateException(ready.optString("message", "El otro teléfono rechazó el archivo."))
        }
        var offset = ready.optLong("offset", 0L).coerceIn(0L, detail.third)
        transfer.offset = offset

        val input = appContext.contentResolver.openInputStream(uri)
            ?: throw IllegalArgumentException("Android ya no permite leer el archivo seleccionado.")
        openStreams += input
        var source = input
        skipFully(source, offset)
        updateOutgoing(transfer, "SENDING")

        val supportsBatchedAcks = session.peerProtocolVersion >= BATCH_ACK_PROTOCOL_VERSION
        var inFlightBytes = if (supportsBatchedAcks) {
            tuner.initial().inFlightBytes.coerceIn(256 * 1024, MAX_IN_FLIGHT_BYTES)
        } else {
            transfer.chunkBytes
        }
        while (offset < detail.third) {
            if (pausedTransferIds.contains(id)) {
                runCatching { session.sendJson(JSONObject().put("kind", "CANCEL").put("transferId", id)) }
                updateOutgoing(transfer, "PAUSED")
                outgoingById.remove(id)
                return
            }
            if (!session.isActive()) {
                updateOutgoing(transfer, "PAUSED")
                return
            }

            val batchStart = offset
            val batchStartedAt = System.nanoTime()
            var batchBytes = 0
            var batchEndOffset = offset
            while (batchBytes < inFlightBytes && batchEndOffset < detail.third) {
                val remainingWindow = inFlightBytes - batchBytes
                val remainingFile = (detail.third - batchEndOffset).coerceAtMost(Int.MAX_VALUE.toLong()).toInt()
                val requested = min(transfer.chunkBytes, min(remainingFile, remainingWindow)).coerceAtLeast(1)
                val chunk = ByteArray(requested)
                var count = 0
                while (count < chunk.size) {
                    val read = source.read(chunk, count, chunk.size - count)
                    if (read < 0) break
                    count += read
                }
                if (count <= 0) throw IllegalStateException("El archivo original terminó antes de lo esperado.")
                val actualChunk = if (count == chunk.size) chunk else chunk.copyOf(count)
                val hash = sha256(actualChunk)
                val nextChunkOffset = batchEndOffset + count
                batchBytes += count
                val batchEnd = !supportsBatchedAcks || batchBytes >= inFlightBytes || nextChunkOffset >= detail.third
                session.sendChunk(id, batchEndOffset, actualChunk, hash, batchEnd)
                batchEndOffset = nextChunkOffset
            }

            // The receiver writes a bounded batch, performs one durable sync, then ACKs the batch.
            val ackWaitStartedAt = System.nanoTime()
            val reply = session.awaitReply(id, "ACK", 60_000L)
            if (reply == null) {
                if (pausedTransferIds.contains(id)) {
                    runCatching { session.sendJson(JSONObject().put("kind", "CANCEL").put("transferId", id)) }
                    updateOutgoing(transfer, "PAUSED")
                    outgoingById.remove(id)
                    return
                }
                throw IllegalStateException("Se perdió la confirmación del lote. Puedes reanudar el envío.")
            }
            val ackRttMillis = ((System.nanoTime() - ackWaitStartedAt) / 1_000_000L).coerceAtLeast(1L)
            if (reply.optString("kind") == "ERROR") {
                throw IllegalStateException(reply.optString("message", "El receptor rechazó el lote."))
            }
            if (reply.optString("kind") == "NACK") {
                offset = reply.optLong("offset", transfer.offset).coerceIn(0L, detail.third)
                source.close()
                source = appContext.contentResolver.openInputStream(uri)
                    ?: throw IllegalArgumentException("No se puede volver a leer el archivo original.")
                openStreams += source
                skipFully(source, offset)
                continue
            }

            val nextOffset = reply.optLong("offset", batchEndOffset).coerceIn(batchStart, detail.third)
            if (nextOffset <= batchStart) throw IllegalStateException("El receptor no confirmó el avance del lote.")
            val elapsedMs = ((System.nanoTime() - batchStartedAt) / 1_000_000L).coerceAtLeast(1L)
            val confirmedBytes = nextOffset - batchStart
            val speed = (confirmedBytes * 1000L) / elapsedMs
            val tuning = transfer.tuner.observe(speed, ackRttMillis)
            transfer.chunkBytes = tuning.chunkBytes.coerceIn(256 * 1024, MAX_CHUNK_BYTES)
            inFlightBytes = if (supportsBatchedAcks) {
                tuning.inFlightBytes.coerceIn(transfer.chunkBytes, MAX_IN_FLIGHT_BYTES)
            } else {
                transfer.chunkBytes
            }
            offset = nextOffset
            transfer.offset = offset
            transfer.record = transfer.record.copy(
                transferredBytes = offset,
                status = "SENDING",
                updatedAt = System.currentTimeMillis(),
                bytesPerSecond = speed
            )
            history.upsert(transfer.record)
            post { listener.onTransferChanged(transfer.record) }

            if (pausedTransferIds.contains(id)) {
                runCatching { session.sendJson(JSONObject().put("kind", "CANCEL").put("transferId", id)) }
                updateOutgoing(transfer, "PAUSED")
                outgoingById.remove(id)
                return
            }
        }
        updateOutgoing(transfer, "VERIFYING")
        session.sendJson(JSONObject().put("kind", "FINISH").put("transferId", id))
        val done = session.awaitReply(id, "DONE", 60_000L)
            ?: throw IllegalStateException("El receptor no confirmó el guardado final.")
        if (done.optString("kind") != "DONE") {
            throw IllegalStateException(done.optString("message", "El archivo no terminó de guardarse."))
        }
        transfer.offset = detail.third
        transfer.record = transfer.record.copy(
            transferredBytes = detail.third,
            status = "COMPLETED",
            updatedAt = System.currentTimeMillis()
        )
        history.upsert(transfer.record)
        post { listener.onTransferChanged(transfer.record) }
        outgoingById.remove(id)
    }

    fun pauseTransfer(transferId: String) {
        pausedTransferIds.add(transferId)
        outgoingById[transferId]?.let { transfer ->
            updateOutgoing(transfer, "PAUSED")
        }
    }

    private fun updateOutgoing(transfer: OutgoingTransfer, status: String) {
        transfer.record = transfer.record.copy(
            transferredBytes = transfer.offset,
            status = status,
            updatedAt = System.currentTimeMillis()
        )
        history.upsert(transfer.record)
        post { listener.onTransferChanged(transfer.record) }
    }

    private fun receiveOffer(session: PeerSession, json: JSONObject) {
        val id = json.getString("transferId")
        incomingById.remove(id)?.let { stale ->
            runCatching { stale.outputFile?.close() }
            stale.outputFile = null
            if (stale.wakeLockHeld) {
                stale.wakeLockHeld = false
                releaseTransferWakeLock()
            }
        }
        val name = json.getString("name").take(255)
        val mime = json.optString("mimeType", "application/octet-stream")
        val total = json.getLong("totalBytes")
        require(total >= 0L) { "El tamaño recibido no es válido." }

        val previous = history.recent().firstOrNull { it.id == id && it.direction == "RECEIVED" }
        if (previous?.status == "COMPLETED" && previous.localUri.isNotBlank()) {
            incomingById[id] = IncomingTransfer(
                id, previous.name, previous.mimeType, previous.totalBytes, previous.peerName,
                null, previous, true,
                endpointId = session.endpointId,
                peerId = session.peerId,
                durableOffset = total
            )
            session.sendJson(JSONObject().put("kind", "READY").put("transferId", id).put("offset", total))
            return
        }

        val directory = partialDirectory()
        val part = File(directory, safeId(id) + ".part")
        if (part.exists() && part.length() > total) part.delete()
        if (!part.exists()) part.createNewFile()
        // Only resume from the last batch persisted in SQLite. Bytes written after
        // that ACK may have been in an uncommitted batch when the connection died.
        val fileLength = part.length().coerceIn(0L, total)
        val lastDurableOffset = previous?.transferredBytes?.coerceIn(0L, total) ?: 0L
        val offset = min(fileLength, lastDurableOffset)
        if (fileLength != offset) {
            java.io.RandomAccessFile(part, "rw").use { it.setLength(offset) }
        }
        val record = TransferRecord(
            id = id,
            name = name,
            mimeType = mime,
            direction = "RECEIVED",
            peerName = session.peerName,
            peerId = session.peerId,
            totalBytes = total,
            transferredBytes = offset,
            status = "RECEIVING",
            localUri = Uri.fromFile(part).toString(),
            sourceUri = "",
            updatedAt = System.currentTimeMillis()
        )
        val incoming = IncomingTransfer(
            id, name, mime, total, session.peerName, part, record,
            endpointId = session.endpointId,
            peerId = session.peerId,
            durableOffset = offset
        )
        acquireTransferWakeLock()
        incoming.wakeLockHeld = true
        incomingById[id] = incoming
        history.upsert(record)
        post { listener.onTransferChanged(record) }
        session.sendJson(JSONObject().put("kind", "READY").put("transferId", id).put("offset", offset))
    }

    private fun receiveChunkFrame(session: PeerSession, input: DataInputStream, bodySize: Int) {
        val idLength = input.readUnsignedShort()
        require(idLength in 1..128) { "El identificador de transferencia no es válido." }
        val idBytes = ByteArray(idLength)
        input.readFully(idBytes)
        val id = String(idBytes, Charsets.UTF_8)
        val offset = input.readLong()
        val length = input.readInt()
        require(length in 1..MAX_CHUNK_BYTES) { "El tamaño del bloque no es válido." }
        require(bodySize == 2 + idLength + 8 + 4 + 32 + length) { "El tamaño del paquete está corrupto." }
        val hashBytes = ByteArray(32)
        input.readFully(hashBytes)
        val expectedHash = hashBytes.joinToString("") { "%02x".format(it) }
        val chunk = ByteArray(length)
        input.readFully(chunk)

        val transfer = incomingById[id]
            ?: throw IllegalStateException("No existe una transferencia preparada para el bloque recibido.")
        if (transfer.alreadyCompleted) return
        val part = transfer.partialFile ?: throw IllegalStateException("No existe el archivo parcial.")

        // A previous bad frame invalidates the entire current batch. Keep draining
        // frames until batchEnd so the TCP protocol stays aligned, then rewind to
        // the last durable offset and NACK exactly that point.
        if (session.pendingBatchNackOffset != null) {
            if (session.pendingChunkBatchEnd) {
                rewindIncomingToDurable(transfer)
                val durable = transfer.durableOffset
                session.pendingBatchNackOffset = null
                session.sendJson(JSONObject().put("kind", "NACK").put("transferId", id).put("offset", durable))
            }
            return
        }

        val currentLength = part.length()
        val actualHash = sha256(chunk)
        val duplicateIsValid = offset < currentLength &&
            offset + length <= currentLength &&
            actualHash == expectedHash &&
            hashFileRange(part, offset, length) == expectedHash
        val invalid = offset > currentLength ||
            actualHash != expectedHash ||
            (offset < currentLength && !duplicateIsValid)

        if (invalid) {
            session.pendingBatchNackOffset = transfer.durableOffset
            if (session.pendingChunkBatchEnd) {
                rewindIncomingToDurable(transfer)
                val durable = transfer.durableOffset
                session.pendingBatchNackOffset = null
                session.sendJson(JSONObject().put("kind", "NACK").put("transferId", id).put("offset", durable))
            }
            return
        }

        if (!duplicateIsValid) {
            val output = transfer.outputFile ?: java.io.RandomAccessFile(part, "rw").also {
                transfer.outputFile = it
            }
            output.seek(offset)
            output.write(chunk)
        }

        if (session.pendingChunkBatchEnd) {
            val output = transfer.outputFile ?: java.io.RandomAccessFile(part, "rw").also {
                transfer.outputFile = it
            }
            output.fd.sync()
            val nextOffset = maxOf(transfer.durableOffset, offset + length, part.length())
                .coerceAtMost(transfer.totalBytes)
            transfer.durableOffset = nextOffset
            transfer.record = transfer.record.copy(
                transferredBytes = nextOffset,
                status = "RECEIVING",
                localUri = Uri.fromFile(part).toString(),
                updatedAt = System.currentTimeMillis()
            )
            history.upsert(transfer.record)
            post { listener.onTransferChanged(transfer.record) }
            session.sendJson(JSONObject().put("kind", "ACK").put("transferId", id).put("offset", nextOffset))
        }
    }

    private fun rewindIncomingToDurable(transfer: IncomingTransfer) {
        val part = transfer.partialFile ?: return
        runCatching {
            val output = transfer.outputFile ?: java.io.RandomAccessFile(part, "rw").also {
                transfer.outputFile = it
            }
            output.setLength(transfer.durableOffset.coerceIn(0L, transfer.totalBytes))
            output.fd.sync()
        }
    }

    private fun receiveFinish(session: PeerSession, json: JSONObject) {
        val id = json.getString("transferId")
        val transfer = incomingById[id]
            ?: throw IllegalStateException("No existe el archivo que se va a finalizar.")
        if (transfer.alreadyCompleted) {
            session.sendJson(JSONObject().put("kind", "DONE").put("transferId", id))
            return
        }
        val part = transfer.partialFile
            ?: throw IllegalStateException("No se encontró el archivo parcial.")
        if (part.length() != transfer.totalBytes) {
            session.sendJson(JSONObject().put("kind", "NACK").put("transferId", id).put("offset", part.length()))
            return
        }

        io.execute {
            try {
                runCatching { transfer.outputFile?.fd?.sync() }
                runCatching { transfer.outputFile?.close() }
                transfer.outputFile = null
                val finalUri = saveReceivedFile(part, transfer.name, transfer.mimeType)
                val completed = transfer.record.copy(
                    transferredBytes = transfer.totalBytes,
                    status = "COMPLETED",
                    localUri = finalUri.toString(),
                    updatedAt = System.currentTimeMillis()
                )
                transfer.record = completed
                history.upsert(completed)
                part.delete()
                post { listener.onFileReceived(completed) }
                post { listener.onTransferChanged(completed) }
                session.sendJson(JSONObject().put("kind", "DONE").put("transferId", id))
                incomingById.remove(id, transfer)
            } catch (error: Exception) {
                postError(error.message ?: "No se pudo guardar el archivo recibido.")
                session.sendJson(JSONObject().put("kind", "ERROR").put("transferId", id).put("message", error.message ?: "No se pudo guardar el archivo."))
            } finally {
                if (transfer.wakeLockHeld) {
                    transfer.wakeLockHeld = false
                    releaseTransferWakeLock()
                }
            }
        }
    }

    private fun resumePendingForPeer(endpointId: String, peerName: String, peerId: String) {
        io.execute {
            val pending = history.paused().filter {
                it.direction == "SENT" &&
                    peerId.isNotBlank() &&
                    it.peerId == peerId &&
                    it.sourceUri.isNotBlank()
            }
            if (pending.isNotEmpty() && sessions.containsKey(endpointId)) {
                pending.forEach { record ->
                    runCatching { sendUris(endpointId, listOf(Uri.parse(record.sourceUri))) }
                }
            }
        }
    }

    private fun queryDetails(uri: Uri): Triple<String, String, Long> {
        var name = uri.lastPathSegment?.substringAfterLast('/') ?: "archivo"
        var size = 0L
        appContext.contentResolver.query(
            uri,
            arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE),
            null, null, null
        )?.use { cursor ->
            if (cursor.moveToFirst()) {
                val nameIndex = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                val sizeIndex = cursor.getColumnIndex(OpenableColumns.SIZE)
                if (nameIndex >= 0) name = cursor.getString(nameIndex) ?: name
                if (sizeIndex >= 0 && !cursor.isNull(sizeIndex)) size = cursor.getLong(sizeIndex)
            }
        }
        if (size <= 0L) {
            appContext.contentResolver.openInputStream(uri)?.use { input ->
                val buffer = ByteArray(256 * 1024)
                var count = 0L
                while (true) {
                    val n = input.read(buffer)
                    if (n < 0) break
                    count += n
                }
                size = count
            }
        }
        return Triple(name, appContext.contentResolver.getType(uri) ?: "application/octet-stream", size.coerceAtLeast(0L))
    }

    private fun saveReceivedFile(part: File, originalName: String, mimeType: String): Uri {
        val safeName = sanitizeName(originalName)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            val collection: Uri
            val relative: String
            when {
                mimeType.startsWith("image/") -> {
                    collection = MediaStore.Images.Media.EXTERNAL_CONTENT_URI
                    relative = Environment.DIRECTORY_PICTURES + "/Rafaga"
                }
                mimeType.startsWith("video/") -> {
                    collection = MediaStore.Video.Media.EXTERNAL_CONTENT_URI
                    relative = Environment.DIRECTORY_MOVIES + "/Rafaga"
                }
                mimeType.startsWith("audio/") -> {
                    collection = MediaStore.Audio.Media.EXTERNAL_CONTENT_URI
                    relative = Environment.DIRECTORY_MUSIC + "/Rafaga"
                }
                else -> {
                    collection = MediaStore.Downloads.EXTERNAL_CONTENT_URI
                    relative = Environment.DIRECTORY_DOWNLOADS + "/Rafaga"
                }
            }
            val values = ContentValues().apply {
                put(MediaStore.MediaColumns.DISPLAY_NAME, uniqueName(safeName))
                put(MediaStore.MediaColumns.MIME_TYPE, mimeType)
                put(MediaStore.MediaColumns.RELATIVE_PATH, relative)
                put(MediaStore.MediaColumns.IS_PENDING, 1)
            }
            val uri = appContext.contentResolver.insert(collection, values)
                ?: throw IllegalStateException("No se pudo crear el archivo en el almacenamiento.")
            try {
                appContext.contentResolver.openOutputStream(uri, "w")?.use { output ->
                    FileInputStream(part).use { input -> input.copyTo(output, COPY_BUFFER_BYTES) }
                    output.flush()
                } ?: throw IllegalStateException("No se pudo escribir el archivo recibido.")
                val ready = ContentValues().apply { put(MediaStore.MediaColumns.IS_PENDING, 0) }
                appContext.contentResolver.update(uri, ready, null, null)
                return uri
            } catch (error: Exception) {
                appContext.contentResolver.delete(uri, null, null)
                throw error
            }
        }

        val directory = File(appContext.getExternalFilesDir(null) ?: appContext.filesDir, "Rafaga/Received")
            .apply { if (!exists()) mkdirs() }
        val destination = File(directory, uniqueName(safeName))
        FileInputStream(part).use { input ->
            FileOutputStream(destination).use { output ->
                input.copyTo(output, COPY_BUFFER_BYTES)
                output.fd.sync()
            }
        }
        return Uri.fromFile(destination)
    }

    private fun registerNsdService() {
        val manager = nsdManager ?: return
        if (nsdRegistrationListener != null) return
        val info = NsdServiceInfo().apply {
            serviceName = "Rafaga-" + localDeviceName().replace(Regex("[^A-Za-z0-9_-]"), "").take(18) + "-" + UUID.randomUUID().toString().take(4)
            serviceType = SERVICE_TYPE
            port = PORT
            setAttribute("protocol", PROTOCOL_VERSION.toString())
            setAttribute("name", localDeviceName().toByteArray(Charsets.UTF_8))
        }
        // Record the requested name before callbacks so the host never discovers itself.
        registeredServiceName = info.serviceName
        val registration = object : NsdManager.RegistrationListener {
            override fun onServiceRegistered(serviceInfo: NsdServiceInfo) {
                registeredServiceName = serviceInfo.serviceName
                postStatus("RÁFAGA visible en la Wi-Fi. Otros teléfonos pueden tocar Buscar.")
            }
            override fun onRegistrationFailed(serviceInfo: NsdServiceInfo, errorCode: Int) {
                nsdRegistrationListener = null
                registeredServiceName = null
                postStatus("El punto de acceso está listo; la búsqueda automática no está disponible en esta red.")
            }
            override fun onServiceUnregistered(serviceInfo: NsdServiceInfo) {
                Unit
            }
            override fun onUnregistrationFailed(serviceInfo: NsdServiceInfo, errorCode: Int) {
                postStatus("No se pudo retirar el anuncio de RÁFAGA.")
            }
        }
        nsdRegistrationListener = registration
        runCatching { manager.registerService(info, NsdManager.PROTOCOL_DNS_SD, registration) }
            .onFailure {
                nsdRegistrationListener = null
                postStatus("RÁFAGA está activo; no se pudo anunciar el nombre del dispositivo.")
            }
    }

    private fun pauseDisconnectedSessions() {
        sessions.values.toList().forEach { session ->
            session.closeSession("El enlace Wi-Fi se interrumpió. Los bloques confirmados se conservaron.")
        }
    }

    private fun closeOutgoingForEndpoint(endpointId: String) {
        outgoingById.values.filter { it.endpointId == endpointId }.forEach { transfer ->
            updateOutgoing(transfer, "PAUSED")
        }
    }

    /** Stop the active group and release radio resources without disposing the engine. */
    fun stopLocalConnection() {
        connectionGeneration.incrementAndGet()
        connectingAddresses.clear()
        sessions.values.toList().forEach { it.closeSession("") }
        sessions.clear()
        peerSendQueues.values.forEach { it.shutdownNow() }
        peerSendQueues.clear()
        stopDiscovery()
        stopAdvertising()
        synchronized(serverLock) {
            serverGeneration += 1
            runCatching { serverSocket?.close() }
            serverSocket = null
            serverReadyCallbacks.removeAll(serverReadyCallbacks.toList().toSet())
        }
        runCatching { hotspotReservation?.close() }
        hotspotReservation = null
        activeInviteToken = ""
        pendingInviteToken = ""
        runCatching { networkCallback?.let(connectivityManager::unregisterNetworkCallback) }
        networkCallback = null
        outboundNetwork = null
        releaseWifiLock()
        postStatus("Grupo detenido. El Wi-Fi del teléfono sigue encendido.")
    }

    fun stopAll() {
        if (!closed.compareAndSet(false, true)) return
        connectionGeneration.incrementAndGet()
        connectingAddresses.clear()
        sessions.values.toList().forEach { it.closeSession("") }
        sessions.clear()
        stopDiscovery()
        stopAdvertising()
        synchronized(serverLock) {
            serverGeneration += 1
            runCatching { serverSocket?.close() }
            serverSocket = null
            serverReadyCallbacks.removeAll(serverReadyCallbacks.toList().toSet())
        }
        runCatching { hotspotReservation?.close() }
        hotspotReservation = null
        activeInviteToken = ""
        pendingInviteToken = ""
        runCatching { networkCallback?.let(connectivityManager::unregisterNetworkCallback) }
        networkCallback = null
        outboundNetwork = null
        runCatching { if (multicastLock?.isHeld == true) multicastLock?.release() }
        peerSendQueues.values.forEach { it.shutdownNow() }
        peerSendQueues.clear()
        runCatching { if (wifiLock?.isHeld == true) wifiLock?.release() }
        transferWakeLockUsers.set(0)
        runCatching { if (transferWakeLock?.isHeld == true) transferWakeLock?.release() }
        io.shutdownNow()
    }

    private fun ensureOpen() {
        check(!closed.get()) { "El motor Wi-Fi ya se cerró." }
    }

    private fun acquireWifiLock() {
        runCatching {
            if (wifiLock?.isHeld == false) wifiLock?.acquire()
        }
    }

    private fun releaseWifiLock() {
        runCatching {
            if (wifiLock?.isHeld == true) wifiLock?.release()
        }
    }

    private fun acquireTransferWakeLock() {
        val users = transferWakeLockUsers.incrementAndGet()
        if (users == 1) runCatching { transferWakeLock?.acquire() }
    }

    private fun releaseTransferWakeLock() {
        val remaining = transferWakeLockUsers.updateAndGet { current -> (current - 1).coerceAtLeast(0) }
        if (remaining == 0) runCatching {
            if (transferWakeLock?.isHeld == true) transferWakeLock?.release()
        }
    }

    private fun fallbackToCurrentWifi(reason: String) {
        val connectedWifi = findConnectedWifiNetwork()
        if (connectedWifi != null) {
            postStatus("$reason Se intentará usar la Wi-Fi actual como alternativa.")
            startHostingOnCurrentWifi()
        } else {
            releaseWifiLock()
            postError("$reason Conéctate a una Wi-Fi o vuelve a intentar con el punto de acceso.")
        }
    }

    private fun partialDirectory(): File =
        File(appContext.getExternalFilesDir(null) ?: appContext.filesDir, "Rafaga/Partials")
            .apply { if (!exists()) mkdirs() }

    private fun createTuner(): AdaptiveTransferTuner {
        val manager = appContext.getSystemService(android.app.ActivityManager::class.java)
        return AdaptiveTransferTuner(
            memoryClassMb = manager?.memoryClass ?: 128,
            isLowRamDevice = manager?.isLowRamDevice ?: true
        )
    }

    private fun skipFully(input: InputStream, amount: Long) {
        var remaining = amount
        while (remaining > 0L) {
            val skipped = input.skip(remaining)
            if (skipped > 0L) remaining -= skipped
            else {
                if (input.read() < 0) throw IllegalStateException("El archivo original cambió o se truncó.")
                remaining--
            }
        }
    }

    private fun hashFileRange(file: File, offset: Long, length: Int): String {
        val digest = MessageDigest.getInstance("SHA-256")
        java.io.RandomAccessFile(file, "r").use { input ->
            input.seek(offset)
            val buffer = ByteArray(64 * 1024)
            var remaining = length
            while (remaining > 0) {
                val read = input.read(buffer, 0, min(buffer.size, remaining))
                if (read < 0) throw IllegalStateException("El archivo parcial está incompleto.")
                digest.update(buffer, 0, read)
                remaining -= read
            }
        }
        return digest.digest().joinToString("") { "%02x".format(it) }
    }

    private fun sha256(bytes: ByteArray): String =
        MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }

    private fun newAuthDigits(): String =
        (100000 + SecureRandom().nextInt(900000)).toString()

    private fun askUserToVerify(session: PeerSession, digits: String) {
        post {
            listener.onConnectionRequest(
                IncomingConnectionRequest(session.endpointId, session.peerName, digits)
            ) { accepted -> session.acceptLocal(accepted) }
        }
    }

    private fun safeId(id: String): String = id.replace(Regex("[^A-Za-z0-9_-]"), "_").take(80)
    private fun sanitizeName(name: String): String =
        name.substringAfterLast('/').substringAfterLast('\\')
            .replace(Regex("[^A-Za-z0-9._ -]"), "_").ifBlank { "archivo_recibido" }

    private fun uniqueName(name: String): String {
        val dot = name.lastIndexOf('.')
        return if (dot > 0) name.substring(0, dot) + "_" + System.currentTimeMillis() + name.substring(dot)
        else name + "_" + System.currentTimeMillis()
    }

    private fun postStatus(message: String) {
        post { listener.onStatus(message) }
    }

    private fun postError(message: String) {
        post { listener.onError(message) }
    }

    private fun post(action: () -> Unit) {
        mainHandler.post(action)
    }

    companion object {
        private const val PORT = 45872
        private const val SERVICE_TYPE = "_rafaga._tcp."
        private const val PROTOCOL_VERSION = 2
        private const val BATCH_ACK_PROTOCOL_VERSION = 2
        private const val MAX_IN_FLIGHT_BYTES = 24 * 1024 * 1024
        private const val SOCKET_BUFFER_BYTES = 1024 * 1024
        private const val COPY_BUFFER_BYTES = 512 * 1024
        private const val MAX_CHUNK_BYTES = 4 * 1024 * 1024
        private const val MAX_CONTROL_FRAME_BYTES = 64 * 1024
        private const val MAX_FRAME_BYTES = MAX_CHUNK_BYTES + 1024
        private const val FRAME_JSON = 1
        private const val FRAME_CHUNK = 2
    }
}
