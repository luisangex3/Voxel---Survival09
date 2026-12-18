package com.rafaga.share.transfer

import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.net.Uri
import android.net.wifi.WpsInfo
import android.net.wifi.p2p.WifiP2pConfig
import android.net.wifi.p2p.WifiP2pDevice
import android.net.wifi.p2p.WifiP2pDeviceList
import android.net.wifi.p2p.WifiP2pInfo
import android.net.wifi.p2p.WifiP2pManager
import android.os.Build
import android.os.Environment
import android.os.Handler
import android.os.Looper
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
import java.util.concurrent.TimeUnit
import java.util.zip.ZipEntry
import kotlin.math.min

/**
 * Native Wi-Fi Direct + TCP transfer engine.
 *
 * It creates a WPA2-protected Wi-Fi P2P group and moves file bytes over a local TCP
 * socket. The socket is local to the Wi-Fi Direct group; Internet access is not used.
 *
 * One verified chunk is in flight per transfer. The receiver fsyncs its partial file
 * before acknowledging the sender, so reconnects negotiate the actual durable offset.
 */
class WifiDirectTransferEngine(
    context: Context,
    private val history: TransferHistoryStore,
    private val listener: NearbyTransferListener
) {
    private val appContext = context.applicationContext
    private val manager = appContext.getSystemService(Context.WIFI_P2P_SERVICE) as WifiP2pManager
    private val channel = manager.initialize(appContext, Looper.getMainLooper(), null)
    private val mainHandler = Handler(Looper.getMainLooper())
    private val io = Executors.newCachedThreadPool()
    private val discoveredDevices = ConcurrentHashMap<String, WifiP2pDevice>()
    private val sessions = ConcurrentHashMap<String, PeerSession>()
    private val outgoingById = ConcurrentHashMap<String, OutgoingTransfer>()
    private val incomingById = ConcurrentHashMap<String, IncomingTransfer>()
    private val pausedTransferIds = ConcurrentHashMap.newKeySet<String>()
    private val closed = java.util.concurrent.atomic.AtomicBoolean(false)

    private var receiverRegistered = false
    private var serverSocket: ServerSocket? = null
    private var serverThreadStarted = false
    @Volatile private var requestedPeerId: String? = null
    private val serverLock = Any()

    private data class IncomingTransfer(
        val id: String,
        val name: String,
        val mimeType: String,
        val totalBytes: Long,
        val peerName: String,
        val partialFile: File?,
        var record: TransferRecord,
        val alreadyCompleted: Boolean = false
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
        val localIsGroupOwner: Boolean
    ) {
        private val input = DataInputStream(BufferedInputStream(socket.getInputStream(), SOCKET_BUFFER_BYTES))
        private val output = DataOutputStream(BufferedOutputStream(socket.getOutputStream(), SOCKET_BUFFER_BYTES))
        private val writeLock = Any()
        val replies = ConcurrentHashMap<String, BlockingQueue<JSONObject>>()
        private val localDecision = java.util.concurrent.atomic.AtomicReference<Boolean?>(null)
        private val remoteDecision = java.util.concurrent.atomic.AtomicReference<Boolean?>(null)
        private val active = java.util.concurrent.atomic.AtomicBoolean(true)
        @Volatile var peerName: String = "Teléfono cercano"
        @Volatile var authDigits: String = ""
        @Volatile var pendingChunkId: String? = null
        @Volatile var pendingChunkOffset: Long = 0L
        @Volatile var pendingChunkLength: Int = 0
        @Volatile var pendingChunkHash: String = ""

        fun start() {
            io.execute {
                try {
                    sendJson(JSONObject().put("kind", "HELLO").put("deviceName", Build.MODEL.take(28)))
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

        fun sendChunk(id: String, offset: Long, bytes: ByteArray, digest: String) {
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
                output.flush()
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
                    if (localIsGroupOwner && authDigits.isBlank()) {
                        authDigits = newAuthDigits()
                        sendJson(
                            JSONObject()
                                .put("kind", "AUTH")
                                .put("digits", authDigits)
                                .put("deviceName", Build.MODEL.take(28))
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
                }
                "FINISH" -> receiveFinish(this, json)
                "CANCEL" -> {
                    val id = json.optString("transferId")
                    val incoming = incomingById[id]
                    if (incoming != null && !incoming.alreadyCompleted) {
                        val length = incoming.partialFile?.length() ?: incoming.record.transferredBytes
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
                    post { listener.onConnectionChanged(endpointId, peerName, true) }
                    resumePendingForPeer(endpointId, peerName)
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
            post { listener.onConnectionChanged(endpointId, peerName, false) }
            if (reason.isNotBlank()) postError(reason)
        }
    }

    private val p2pReceiver = object : android.content.BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            when (intent.action) {
                WifiP2pManager.WIFI_P2P_STATE_CHANGED_ACTION -> {
                    val state = intent.getIntExtra(WifiP2pManager.EXTRA_WIFI_STATE, -1)
                    if (state != WifiP2pManager.WIFI_P2P_STATE_ENABLED) {
                        postError("Activa el Wi-Fi para usar las transferencias directas.")
                    }
                }
                WifiP2pManager.WIFI_P2P_PEERS_CHANGED_ACTION -> refreshPeers()
                WifiP2pManager.WIFI_P2P_CONNECTION_CHANGED_ACTION -> requestConnectionInfo()
            }
        }
    }

    init {
        val filter = IntentFilter().apply {
            addAction(WifiP2pManager.WIFI_P2P_STATE_CHANGED_ACTION)
            addAction(WifiP2pManager.WIFI_P2P_PEERS_CHANGED_ACTION)
            addAction(WifiP2pManager.WIFI_P2P_CONNECTION_CHANGED_ACTION)
            addAction(WifiP2pManager.WIFI_P2P_THIS_DEVICE_CHANGED_ACTION)
        }
        if (Build.VERSION.SDK_INT >= 33) {
            appContext.registerReceiver(p2pReceiver, filter, Context.RECEIVER_EXPORTED)
        } else {
            @Suppress("DEPRECATION")
            appContext.registerReceiver(p2pReceiver, filter)
        }
        receiverRegistered = true
    }

    fun start() {
        ensureOpen()
        try {
            manager.discoverPeers(channel, actionListener(
                onSuccess = { postStatus("Buscando teléfonos por Wi-Fi Direct…") },
                onFailure = { postError("Wi-Fi Direct no pudo iniciar la búsqueda: " + it) }
            ))
        } catch (error: Exception) {
            postError(error.message ?: "No se pudo activar Wi-Fi Direct.")
        }
    }

    fun startHostingGroup() {
        ensureOpen()
        try {
            manager.createGroup(channel, actionListener(
                onSuccess = { postStatus("Grupo Wi-Fi creado. Esperando teléfonos…") },
                onFailure = { postError("No se pudo crear el grupo Wi-Fi: " + it) }
            ))
        } catch (error: Exception) {
            postError(error.message ?: "No se pudo crear el grupo Wi-Fi.")
        }
    }

    fun startJoiningGroup() {
        start()
    }

    fun stopDiscovery() {
        runCatching {
            manager.stopPeerDiscovery(channel, actionListener())
        }
    }

    fun stopAdvertising() = Unit

    fun requestConnection(endpointId: String) {
        val device = discoveredDevices[endpointId]
        if (device == null) {
            postError("El teléfono ya no aparece en la búsqueda. Vuelve a buscarlo.")
            return
        }
        requestedPeerId = endpointId
        val config = WifiP2pConfig().apply {
            deviceAddress = device.deviceAddress
            wps.setup = WpsInfo.PBC
            groupOwnerIntent = 0
        }
        try {
            manager.connect(channel, config, actionListener(
                onSuccess = { postStatus("Negociando enlace Wi-Fi seguro con " + (device.deviceName ?: "el teléfono") + "…") },
                onFailure = { postError("No se pudo conectar por Wi-Fi Direct: " + it) }
            ))
        } catch (error: Exception) {
            postError(error.message ?: "No se pudo iniciar la conexión Wi-Fi.")
        }
    }

    private fun refreshPeers() {
        try {
            manager.requestPeers(channel) { list: WifiP2pDeviceList ->
                discoveredDevices.clear()
                list.deviceList.forEach { device ->
                    discoveredDevices[device.deviceAddress] = device
                    post { listener.onPeerFound(NearbyPeer(device.deviceAddress, device.deviceName ?: "Android")) }
                }
            }
        } catch (error: Exception) {
            postError(error.message ?: "No se pudo leer la lista de teléfonos cercanos.")
        }
    }

    private fun requestConnectionInfo() {
        try {
            manager.requestConnectionInfo(channel) { info: WifiP2pInfo ->
                if (!info.groupFormed) {
                    pauseDisconnectedSessions()
                    return@requestConnectionInfo
                }
                if (info.isGroupOwner) {
                    startServer()
                } else {
                    connectToGroupOwner(info.groupOwnerAddress?.hostAddress.orEmpty())
                }
            }
        } catch (error: Exception) {
            postError(error.message ?: "No se pudo obtener la información del grupo Wi-Fi.")
        }
    }

    private fun startServer() {
        synchronized(serverLock) {
            if (serverThreadStarted) return
            serverThreadStarted = true
        }
        io.execute {
            try {
                val server = ServerSocket()
                server.reuseAddress = true
                server.bind(InetSocketAddress(PORT))
                serverSocket = server
                postStatus("Wi-Fi Direct activo. Esperando conexiones…")
                while (!closed.get() && !server.isClosed) {
                    val socket = server.accept()
                    socket.tcpNoDelay = true
                    socket.keepAlive = true
                    socket.sendBufferSize = SOCKET_BUFFER_BYTES
                    socket.receiveBufferSize = SOCKET_BUFFER_BYTES
                    val endpointId = findPeerAddressBySocket(socket)
                    PeerSession(endpointId, socket, true).start()
                }
            } catch (error: Exception) {
                if (!closed.get()) postError(error.message ?: "El servidor Wi-Fi se detuvo.")
            } finally {
                synchronized(serverLock) { serverThreadStarted = false }
            }
        }
    }

    private fun findPeerAddressBySocket(socket: Socket): String {
        val ip = socket.inetAddress.hostAddress ?: UUID.randomUUID().toString()
        val device = discoveredDevices.values.firstOrNull {
            it.deviceName?.equals(ip, ignoreCase = true) == true
        }
        return device?.deviceAddress ?: "wifi-$ip"
    }

    private val connectingAddresses = ConcurrentHashMap.newKeySet<String>()

    private fun connectToGroupOwner(host: String) {
        if (host.isBlank() || sessions.containsKey(host) || !connectingAddresses.add(host)) return
        io.execute {
            try {
                var socket: Socket? = null
                var lastError: Exception? = null
                for (attempt in 0 until 12) {
                    if (closed.get() || sessions.containsKey(host)) return@execute
                    try {
                        socket = Socket().apply {
                            tcpNoDelay = true
                            keepAlive = true
                            sendBufferSize = SOCKET_BUFFER_BYTES
                            receiveBufferSize = SOCKET_BUFFER_BYTES
                            connect(InetSocketAddress(host, PORT), 2500)
                        }
                        break
                    } catch (error: Exception) {
                        lastError = error
                        Thread.sleep(600)
                    }
                }
                val connectedSocket = socket
                    ?: throw lastError ?: IllegalStateException("No se pudo conectar al servidor Wi-Fi.")
                val endpointId = requestedPeerId
                    ?: discoveredDevices.values.firstOrNull()?.deviceAddress
                    ?: host
                requestedPeerId = null
                PeerSession(endpointId, connectedSocket, false).start()
            } catch (error: Exception) {
                postError(error.message ?: "No se pudo abrir el enlace TCP sobre Wi-Fi Direct.")
            } finally {
                connectingAddresses.remove(host)
            }
        }
    }

    fun connectedEndpointIds(): Set<String> = sessions.keys.toSet()

    fun sendUris(endpointId: String, uris: List<Uri>) {
        val session = sessions[endpointId]
        if (session == null || !session.isActive()) {
            postError("Primero conecta con el teléfono por Wi-Fi Direct.")
            return
        }
        uris.forEach { uri ->
            io.execute {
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
        }
    }

    private fun sendOne(session: PeerSession, uri: Uri) {
        val detail = queryDetails(uri)
        val previous = history.recent().firstOrNull {
            it.direction == "SENT" &&
                it.sourceUri == uri.toString() &&
                it.peerName == session.peerName &&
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
        var source = input
        skipFully(source, offset)
        updateOutgoing(transfer, "SENDING")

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

            val chunk = ByteArray(min(transfer.chunkBytes, (detail.third - offset).coerceAtMost(Int.MAX_VALUE.toLong()).toInt()))
            var count = 0
            while (count < chunk.size) {
                val read = source.read(chunk, count, chunk.size - count)
                if (read < 0) break
                count += read
            }
            if (count <= 0) throw IllegalStateException("El archivo original terminó antes de lo esperado.")
            val actualChunk = if (count == chunk.size) chunk else chunk.copyOf(count)
            val hash = sha256(actualChunk)
            val startedAt = System.currentTimeMillis()
            session.sendChunk(id, offset, actualChunk, hash)

            var reply = session.awaitReply(id, "ACK", 60_000L)
            if (reply == null) {
                if (pausedTransferIds.contains(id)) {
                    updateOutgoing(transfer, "PAUSED")
                    outgoingById.remove(id)
                    return
                }
                reply = session.awaitReply(id, "NACK", 1_000L)
            }
            if (reply == null) throw IllegalStateException("Se perdió la confirmación del bloque.")
            if (reply.optString("kind") == "ERROR") {
                throw IllegalStateException(reply.optString("message", "El receptor rechazó el bloque."))
            }
            if (reply.optString("kind") == "NACK") {
                offset = reply.optLong("offset", transfer.offset).coerceIn(0L, detail.third)
                source.close()
                source = appContext.contentResolver.openInputStream(uri)
                    ?: throw IllegalArgumentException("No se puede volver a leer el archivo original.")
                skipFully(source, offset)
                continue
            }

            val nextOffset = reply.optLong("offset", offset + count).coerceIn(offset, detail.third)
            if (nextOffset <= offset) throw IllegalStateException("El receptor no confirmó el avance del archivo.")
            val elapsed = (System.currentTimeMillis() - startedAt).coerceAtLeast(1L)
            val speed = ((nextOffset - offset) * 1000L) / elapsed
            val tuning = transfer.tuner.observe(speed, elapsed)
            transfer.chunkBytes = tuning.chunkBytes.coerceAtMost(MAX_CHUNK_BYTES)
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
        }
        source.close()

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
        val name = json.getString("name").take(255)
        val mime = json.optString("mimeType", "application/octet-stream")
        val total = json.getLong("totalBytes")
        require(total >= 0L) { "El tamaño recibido no es válido." }

        val previous = history.recent().firstOrNull { it.id == id && it.direction == "RECEIVED" }
        if (previous?.status == "COMPLETED" && previous.localUri.isNotBlank()) {
            incomingById[id] = IncomingTransfer(
                id, previous.name, previous.mimeType, previous.totalBytes, previous.peerName,
                null, previous, true
            )
            session.sendJson(JSONObject().put("kind", "READY").put("transferId", id).put("offset", total))
            return
        }

        val directory = partialDirectory()
        val part = File(directory, safeId(id) + ".part")
        if (part.exists() && part.length() > total) part.delete()
        if (!part.exists()) part.createNewFile()
        val offset = part.length().coerceIn(0L, total)
        val record = TransferRecord(
            id = id,
            name = name,
            mimeType = mime,
            direction = "RECEIVED",
            peerName = session.peerName,
            totalBytes = total,
            transferredBytes = offset,
            status = "RECEIVING",
            localUri = Uri.fromFile(part).toString(),
            sourceUri = "",
            updatedAt = System.currentTimeMillis()
        )
        val incoming = IncomingTransfer(id, name, mime, total, session.peerName, part, record)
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
        if (transfer.alreadyCompleted) {
            session.sendJson(JSONObject().put("kind", "ACK").put("transferId", id).put("offset", transfer.totalBytes))
            return
        }
        val part = transfer.partialFile ?: throw IllegalStateException("No existe el archivo parcial.")
        if (offset > part.length()) {
            session.sendJson(JSONObject().put("kind", "NACK").put("transferId", id).put("offset", part.length()))
            return
        }

        val actualHash = sha256(chunk)
        if (actualHash != expectedHash) {
            session.sendJson(JSONObject().put("kind", "NACK").put("transferId", id).put("offset", part.length()))
            return
        }

        val currentLength = part.length()
        if (offset < currentLength) {
            if (offset + length <= currentLength && hashFileRange(part, offset, length) == expectedHash) {
                session.sendJson(JSONObject().put("kind", "ACK").put("transferId", id).put("offset", currentLength))
                return
            }
            session.sendJson(JSONObject().put("kind", "NACK").put("transferId", id).put("offset", currentLength))
            return
        }

        java.io.RandomAccessFile(part, "rw").use { output ->
            output.seek(offset)
            output.write(chunk)
            output.fd.sync()
        }
        val nextOffset = offset + length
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
            } catch (error: Exception) {
                postError(error.message ?: "No se pudo guardar el archivo recibido.")
                session.sendJson(JSONObject().put("kind", "ERROR").put("transferId", id).put("message", error.message ?: "No se pudo guardar el archivo."))
            }
        }
    }

    private fun resumePendingForPeer(endpointId: String, peerName: String) {
        io.execute {
            val pending = history.paused().filter {
                it.direction == "SENT" && it.peerName == peerName && it.sourceUri.isNotBlank()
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

    private fun actionListener(
        onSuccess: () -> Unit = {},
        onFailure: (String) -> Unit = {}
    ) = object : WifiP2pManager.ActionListener {
        override fun onSuccess() = onSuccess()
        override fun onFailure(reason: Int) = onFailure(wifiReason(reason))
    }

    fun stopAll() {
        if (!closed.compareAndSet(false, true)) return
        runCatching { manager.stopPeerDiscovery(channel, actionListener()) }
        sessions.values.toList().forEach { it.closeSession("") }
        sessions.clear()
        runCatching { serverSocket?.close() }
        runCatching { manager.removeGroup(channel, actionListener()) }
        if (receiverRegistered) {
            runCatching { appContext.unregisterReceiver(p2pReceiver) }
            receiverRegistered = false
        }
        io.shutdownNow()
    }

    private fun ensureOpen() {
        check(!closed.get()) { "El motor Wi-Fi ya se cerró." }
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

    private fun wifiReason(reason: Int): String = when (reason) {
        WifiP2pManager.ERROR -> "error interno"
        WifiP2pManager.P2P_UNSUPPORTED -> "el teléfono no admite Wi-Fi Direct"
        WifiP2pManager.BUSY -> "el Wi-Fi está ocupado; inténtalo de nuevo"
        WifiP2pManager.NO_SERVICE_REQUESTS -> "no hay solicitudes de conexión disponibles"
        else -> "código " + reason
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
        private const val SOCKET_BUFFER_BYTES = 512 * 1024
        private const val COPY_BUFFER_BYTES = 512 * 1024
        private const val MAX_CHUNK_BYTES = 4 * 1024 * 1024
        private const val MAX_CONTROL_FRAME_BYTES = 64 * 1024
        private const val MAX_FRAME_BYTES = MAX_CHUNK_BYTES + 1024
        private const val FRAME_JSON = 1
        private const val FRAME_CHUNK = 2
    }
}
