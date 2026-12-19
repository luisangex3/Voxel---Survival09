package com.rafaga.share.transfer

import android.app.ActivityManager
import android.content.ContentValues
import android.content.Context
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.os.Handler
import android.os.Looper
import android.os.ParcelFileDescriptor
import android.provider.MediaStore
import android.provider.OpenableColumns
import com.google.android.gms.nearby.Nearby
import com.google.android.gms.nearby.connection.AdvertisingOptions
import com.google.android.gms.nearby.connection.ConnectionInfo
import com.google.android.gms.nearby.connection.ConnectionLifecycleCallback
import com.google.android.gms.nearby.connection.ConnectionResolution
import com.google.android.gms.nearby.connection.ConnectionsClient
import com.google.android.gms.nearby.connection.DiscoveredEndpointInfo
import com.google.android.gms.nearby.connection.DiscoveryOptions
import com.google.android.gms.nearby.connection.EndpointDiscoveryCallback
import com.google.android.gms.nearby.connection.Payload
import com.google.android.gms.nearby.connection.PayloadCallback
import com.google.android.gms.nearby.connection.PayloadTransferUpdate
import com.google.android.gms.nearby.connection.Strategy
import org.json.JSONObject
import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream
import java.io.InputStream
import java.io.RandomAccessFile
import java.security.MessageDigest
import java.util.UUID
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.Executors
import kotlin.math.min

data class NearbyPeer(val endpointId: String, val name: String)

data class HotspotInvite(
    val ssid: String,
    val password: String,
    val hostAddress: String,
    val securityType: Int = 1
)

data class IncomingConnectionRequest(
    val endpointId: String,
    val deviceName: String,
    val authenticationDigits: String
)

interface NearbyTransferListener {
    fun onPeerFound(peer: NearbyPeer) {}
    fun onPeerLost(endpointId: String) {}
    fun onConnectionRequest(request: IncomingConnectionRequest, respond: (Boolean) -> Unit) {}
    fun onConnectionChanged(endpointId: String, deviceName: String, connected: Boolean) {}
    fun onTransferChanged(record: TransferRecord) {}
    fun onFileReceived(record: TransferRecord) {}
    fun onStatus(message: String) {}
    fun onHotspotReady(invite: HotspotInvite) {}
    fun onError(message: String) {}
}

/**
 * Nearby Connections transport with receiver-acknowledged chunks.
 *
 * A byte offset is advanced only after the receiver:
 * 1. validates the chunk SHA-256,
 * 2. writes it at the expected offset,
 * 3. fsyncs the partial file,
 * 4. persists the new offset in SQLite,
 * 5. sends an ACK to the sender.
 *
 * This makes the partial file—not a transient UI percentage—the recovery source of truth.
 * A native Wi-Fi Direct transport is still needed for Android devices without Google Play
 * Services; the public API is kept behind this class so another transport can be added.
 */
class NearbyTransferEngine(
    context: Context,
    private val history: TransferHistoryStore,
    private val listener: NearbyTransferListener
) {
    private val appContext = context.applicationContext
    private val client: ConnectionsClient = Nearby.getConnectionsClient(appContext)
    private val mainHandler = Handler(Looper.getMainLooper())
    private val io = Executors.newFixedThreadPool(3)

    private val peers = ConcurrentHashMap<String, String>()
    private val connected = ConcurrentHashMap.newKeySet<String>()

    private data class OutgoingTransfer(
        val endpointId: String,
        val id: String,
        val sourceUri: Uri,
        val name: String,
        val mimeType: String,
        val totalBytes: Long,
        var offset: Long,
        var chunkBytes: Int,
        var lastChunkLength: Int = 0,
        var lastChunkStartedAt: Long = 0L,
        var bytesPerSecond: Long = 0L,
        var sourceStream: InputStream? = null,
        var streamOffset: Long = 0L,
        var waitingForAck: Boolean = false,
        var chunkRetryCount: Int = 0,
        var record: TransferRecord,
        val tuner: AdaptiveTransferTuner
    )

    private data class OutgoingChunk(
        val transferId: String,
        val temporaryFile: File,
        val descriptor: ParcelFileDescriptor
    )

    private data class IncomingTransfer(
        val endpointId: String,
        val id: String,
        val name: String,
        val mimeType: String,
        val totalBytes: Long,
        val peerName: String,
        val partialFile: File?,
        var record: TransferRecord,
        val alreadyCompleted: Boolean = false
    )

    private data class IncomingChunkMeta(
        val endpointId: String,
        val transferId: String,
        val offset: Long,
        val length: Int,
        val sha256: String
    )

    private val outgoingQueues = ConcurrentHashMap<String, ConcurrentLinkedQueue<OutgoingTransfer>>()
    private val activeOutgoing = ConcurrentHashMap<String, OutgoingTransfer>()
    private val outgoingById = ConcurrentHashMap<String, OutgoingTransfer>()
    private val outgoingPayloads = ConcurrentHashMap<Long, OutgoingChunk>()

    private val incomingTransfers = ConcurrentHashMap<String, IncomingTransfer>()
    private val incomingChunkMetaByPayload = ConcurrentHashMap<Long, IncomingChunkMeta>()
    private val incomingFileByPayload = ConcurrentHashMap<Long, Payload>()
    private val completedIncomingPayloads = ConcurrentHashMap.newKeySet<Long>()
    private val committingIncomingPayloads = ConcurrentHashMap.newKeySet<Long>()

    private val queueLock = Any()

    private val payloadCallback = object : PayloadCallback() {
        override fun onPayloadReceived(endpointId: String, payload: Payload) {
            when (payload.type) {
                Payload.Type.BYTES -> receiveControl(endpointId, payload)
                Payload.Type.FILE -> {
                    incomingFileByPayload[payload.id] = payload
                    maybeCommitChunk(payload.id)
                }
                else -> {
                    payload.close()
                    postError("Se recibió un tipo de transferencia no compatible.")
                }
            }
        }

        override fun onPayloadTransferUpdate(endpointId: String, update: PayloadTransferUpdate) {
            val outgoingChunk = outgoingPayloads[update.payloadId]
            if (outgoingChunk != null) {
                val transfer = outgoingById[outgoingChunk.transferId]
                when (update.status) {
                    PayloadTransferUpdate.Status.IN_PROGRESS -> {
                        if (transfer != null) {
                            val transient = transfer.record.copy(
                                transferredBytes = (transfer.offset + update.bytesTransferred)
                                    .coerceAtMost(transfer.totalBytes),
                                status = "SENDING",
                                updatedAt = System.currentTimeMillis()
                            )
                            post { listener.onTransferChanged(transient) }
                        }
                    }
                    PayloadTransferUpdate.Status.SUCCESS -> {
                        outgoingPayloads.remove(update.payloadId)
                        closeOutgoingChunk(outgoingChunk)
                        // Do not advance durable progress here. Wait for the receiver's ACK.
                    }
                    PayloadTransferUpdate.Status.FAILURE,
                    PayloadTransferUpdate.Status.CANCELED -> {
                        outgoingPayloads.remove(update.payloadId)
                        closeOutgoingChunk(outgoingChunk)
                        if (transfer != null) pauseOutgoing(transfer, "La conexión se interrumpió durante un bloque.")
                    }
                }
            }

            if (completedIncomingPayloads.contains(update.payloadId)) {
                return
            }

            when (update.status) {
                PayloadTransferUpdate.Status.SUCCESS -> {
                    completedIncomingPayloads.add(update.payloadId)
                    maybeCommitChunk(update.payloadId)
                }
                PayloadTransferUpdate.Status.FAILURE,
                PayloadTransferUpdate.Status.CANCELED -> {
                    incomingFileByPayload.remove(update.payloadId)?.close()
                    incomingChunkMetaByPayload.remove(update.payloadId)
                    completedIncomingPayloads.remove(update.payloadId)
                    committingIncomingPayloads.remove(update.payloadId)
                }
                else -> Unit
            }
        }
    }

    private val lifecycleCallback = object : ConnectionLifecycleCallback() {
        override fun onConnectionInitiated(endpointId: String, info: ConnectionInfo) {
            peers[endpointId] = info.endpointName
            val request = IncomingConnectionRequest(
                endpointId = endpointId,
                deviceName = info.endpointName,
                authenticationDigits = info.authenticationDigits
            )
            post {
                listener.onConnectionRequest(request) { accepted ->
                    if (accepted) {
                        client.acceptConnection(endpointId, payloadCallback)
                    } else {
                        client.rejectConnection(endpointId)
                    }
                }
            }
        }

        override fun onConnectionResult(endpointId: String, result: ConnectionResolution) {
            val success = result.status.isSuccess
            if (success) {
                connected.add(endpointId)
                val name = peers[endpointId] ?: "Dispositivo cercano"
                post { listener.onConnectionChanged(endpointId, name, true) }
                resumePendingForPeer(endpointId, name)
            } else {
                connected.remove(endpointId)
                val name = peers[endpointId] ?: "Dispositivo cercano"
                post { listener.onConnectionChanged(endpointId, name, false) }
            }
        }

        override fun onDisconnected(endpointId: String) {
            connected.remove(endpointId)
            val name = peers[endpointId] ?: "Dispositivo cercano"
            pauseEndpoint(endpointId)
            post { listener.onConnectionChanged(endpointId, name, false) }
        }
    }

    private val discoveryCallback = object : EndpointDiscoveryCallback() {
        override fun onEndpointFound(endpointId: String, info: DiscoveredEndpointInfo) {
            peers[endpointId] = info.endpointName
            post { listener.onPeerFound(NearbyPeer(endpointId, info.endpointName)) }
        }

        override fun onEndpointLost(endpointId: String) {
            peers.remove(endpointId)
            post { listener.onPeerLost(endpointId) }
        }
    }

    /** Peer-to-peer mode: both phones advertise and discover each other. */
    fun start(strategy: Strategy = Strategy.P2P_POINT_TO_POINT) {
        startAdvertising(strategy)
        startDiscovery(strategy)
    }

    /** Group host mode: this device advertises a P2P_STAR service. */
    fun startHostingGroup() {
        startAdvertising(Strategy.P2P_STAR)
        client.stopDiscovery()
    }

    /** Group participant mode: discover the host's P2P_STAR service. */
    fun startJoiningGroup() {
        client.stopAdvertising()
        startDiscovery(Strategy.P2P_STAR)
    }

    private fun startAdvertising(strategy: Strategy) {
        val localName = Build.MODEL.take(28).ifBlank { "Android" }
        client.startAdvertising(
            localName,
            appContext.packageName,
            lifecycleCallback,
            AdvertisingOptions.Builder().setStrategy(strategy).build()
        ).addOnFailureListener { error ->
            postError("No se pudo activar la recepción cercana: " + (error.message ?: "error de conexión"))
        }
    }

    private fun startDiscovery(strategy: Strategy) {
        client.startDiscovery(
            appContext.packageName,
            discoveryCallback,
            DiscoveryOptions.Builder().setStrategy(strategy).build()
        ).addOnFailureListener { error ->
            postError("No se pudo buscar dispositivos: " + (error.message ?: "error de conexión"))
        }
    }

    fun stopDiscovery() {
        client.stopDiscovery()
    }

    fun stopAdvertising() {
        client.stopAdvertising()
    }

    fun stopAll() {
        val endpoints = connected.toList()
        // Remove availability before pausing queues, otherwise pauseOutgoing may start
        // the next queued file while the Activity is being destroyed.
        connected.clear()
        client.stopDiscovery()
        client.stopAdvertising()
        client.stopAllEndpoints()
        endpoints.forEach { pauseEndpoint(it) }
    }

    fun requestConnection(endpointId: String) {
        val localName = Build.MODEL.take(28).ifBlank { "Android" }
        client.requestConnection(localName, endpointId, lifecycleCallback)
            .addOnFailureListener { error ->
                postError("No se pudo solicitar la conexión: " + (error.message ?: "error"))
            }
    }

    fun connectedEndpointIds(): Set<String> = connected.toSet()

    /** Manually pause one outgoing transfer without discarding the receiver-acknowledged offset. */
    fun pauseTransfer(transferId: String) {
        val active = outgoingById[transferId]
        if (active != null) {
            pauseOutgoing(active, "")
            return
        }

        synchronized(queueLock) {
            outgoingQueues.forEach { (_, queue) ->
                val queued = queue.firstOrNull { it.id == transferId }
                if (queued != null && queue.remove(queued)) {
                    runCatching { queued.sourceStream?.close() }
                    queued.sourceStream = null
                    val paused = queued.record.copy(
                        transferredBytes = queued.offset,
                        status = "PAUSED",
                        updatedAt = System.currentTimeMillis()
                    )
                    queued.record = paused
                    history.upsert(paused)
                    post { listener.onTransferChanged(paused) }
                    return
                }
            }
        }
    }

    fun sendUris(endpointId: String, uris: List<Uri>) {
        if (!connected.contains(endpointId)) {
            postError("Primero conecta con el dispositivo.")
            return
        }
        if (uris.isEmpty()) return

        io.execute {
            val peerName = peers[endpointId] ?: "Dispositivo cercano"
            uris.forEach { uri ->
                try {
                    val details = queryDetails(uri)
                    val previous = history.recent().firstOrNull {
                        it.direction == "SENT" &&
                            it.sourceUri == uri.toString() &&
                            it.peerName == peerName &&
                            (it.status == "PAUSED" || it.status == "INTERRUPTED" || it.status == "WAITING") &&
                            it.totalBytes == details.third
                    }

                    val tuner = createTuner()
                    val initialChunk = tuner.initial().chunkBytes
                    val id = previous?.id ?: UUID.randomUUID().toString()
                    val offset = previous?.transferredBytes?.coerceIn(0L, details.third) ?: 0L
                    val record = (previous ?: TransferRecord(
                        id = id,
                        name = details.first,
                        mimeType = details.second,
                        direction = "SENT",
                        peerName = peerName,
                        totalBytes = details.third,
                        transferredBytes = 0L,
                        status = "WAITING",
                        localUri = "",
                        sourceUri = uri.toString(),
                        updatedAt = System.currentTimeMillis()
                    )).copy(
                        transferredBytes = offset,
                        status = "WAITING",
                        updatedAt = System.currentTimeMillis(),
                        bytesPerSecond = 0L
                    )
                    history.upsert(record)
                    val outgoing = OutgoingTransfer(
                        endpointId = endpointId,
                        id = id,
                        sourceUri = uri,
                        name = details.first,
                        mimeType = details.second,
                        totalBytes = details.third,
                        offset = offset,
                        chunkBytes = initialChunk,
                        record = record,
                        tuner = tuner
                    )
                    synchronized(queueLock) {
                        val queue = outgoingQueues.getOrPut(endpointId) { ConcurrentLinkedQueue() }
                        queue.add(outgoing)
                        startNextOutgoingLocked(endpointId)
                    }
                } catch (error: Exception) {
                    postError(error.message ?: "No se pudo preparar un archivo.")
                }
            }
        }
    }

    private fun startNextOutgoingLocked(endpointId: String) {
        if (!connected.contains(endpointId) || activeOutgoing.containsKey(endpointId)) return
        val next = outgoingQueues[endpointId]?.poll() ?: return
        activeOutgoing[endpointId] = next
        outgoingById[next.id] = next
        updateOutgoingRecord(next, "NEGOTIATING")
        sendControl(
            endpointId,
            JSONObject()
                .put("kind", "offer")
                .put("transferId", next.id)
                .put("name", next.name)
                .put("mimeType", next.mimeType)
                .put("totalBytes", next.totalBytes)
        )
    }

    private fun onReady(endpointId: String, json: JSONObject) {
        val id = json.optString("transferId")
        val outgoing = outgoingById[id] ?: return
        if (outgoing.endpointId != endpointId) return
        val offset = json.optLong("resumeOffset", 0L).coerceIn(0L, outgoing.totalBytes)
        outgoing.offset = offset
        outgoing.waitingForAck = false
        updateOutgoingRecord(outgoing, "SENDING")
        sendNextChunk(outgoing)
    }

    private fun sendNextChunk(outgoing: OutgoingTransfer) {
        if (!connected.contains(outgoing.endpointId)) {
            pauseOutgoing(outgoing, "El teléfono se desconectó.")
            return
        }
        if (outgoing.waitingForAck) return

        if (outgoing.offset >= outgoing.totalBytes) {
            updateOutgoingRecord(outgoing, "VERIFYING")
            sendControl(
                outgoing.endpointId,
                JSONObject()
                    .put("kind", "finish")
                    .put("transferId", outgoing.id)
                    .put("totalBytes", outgoing.totalBytes)
            )
            return
        }

        io.execute {
            try {
                val temporary = File(
                    appContext.cacheDir,
                    "rafaga_" + outgoing.id + "_" + outgoing.offset + ".chunk"
                )
                val built = copySourceRange(
                    outgoing,
                    outgoing.offset,
                    outgoing.chunkBytes,
                    temporary
                )
                if (built.first <= 0) {
                    throw IllegalStateException("No se pudieron leer más datos del archivo.")
                }

                val descriptor = ParcelFileDescriptor.open(
                    temporary,
                    ParcelFileDescriptor.MODE_READ_ONLY
                )
                val filePayload = Payload.fromFile(descriptor).apply {
                    setFileName(outgoing.name)
                }
                val payloadId = filePayload.id
                outgoing.lastChunkLength = built.first
                outgoing.lastChunkStartedAt = System.currentTimeMillis()
                outgoing.waitingForAck = true
                outgoingPayloads[payloadId] = OutgoingChunk(
                    transferId = outgoing.id,
                    temporaryFile = temporary,
                    descriptor = descriptor
                )

                val chunkMetadata = JSONObject()
                    .put("kind", "chunk")
                    .put("transferId", outgoing.id)
                    .put("payloadId", payloadId)
                    .put("offset", outgoing.offset)
                    .put("length", built.first)
                    .put("sha256", built.second)

                sendControl(outgoing.endpointId, chunkMetadata)
                client.sendPayload(outgoing.endpointId, filePayload)
                    .addOnFailureListener { error ->
                        val stored = outgoingPayloads.remove(payloadId)
                        if (stored != null) closeOutgoingChunk(stored)
                        pauseOutgoing(
                            outgoing,
                            "No se pudo transmitir el bloque: " + (error.message ?: "error")
                        )
                    }
            } catch (error: Exception) {
                pauseOutgoing(
                    outgoing,
                    error.message ?: "No se pudo preparar el siguiente bloque."
                )
            }
        }
    }

    private fun receiveControl(endpointId: String, payload: Payload) {
        try {
            val bytes = payload.asBytes()
                ?: throw IllegalArgumentException("El mensaje de control llegó vacío.")
            val json = JSONObject(String(bytes, Charsets.UTF_8))
            when (json.optString("kind")) {
                "offer" -> receiveOffer(endpointId, json)
                "ready" -> onReady(endpointId, json)
                "chunk" -> {
                    val payloadId = json.getLong("payloadId")
                    incomingChunkMetaByPayload[payloadId] = IncomingChunkMeta(
                        endpointId = endpointId,
                        transferId = json.getString("transferId"),
                        offset = json.getLong("offset"),
                        length = json.getInt("length"),
                        sha256 = json.getString("sha256")
                    )
                    maybeCommitChunk(payloadId)
                }
                "ack" -> receiveAck(endpointId, json)
                "finish" -> receiveFinish(endpointId, json)
                "done" -> receiveDone(endpointId, json)
                "nack" -> receiveNack(endpointId, json)
                "error" -> postError(json.optString("message", "El otro dispositivo rechazó la transferencia."))
                else -> postError("Se recibió un mensaje de transferencia desconocido.")
            }
        } catch (error: Exception) {
            postError(error.message ?: "No se pudo interpretar el mensaje recibido.")
        } finally {
            payload.close()
        }
    }

    private fun receiveOffer(endpointId: String, json: JSONObject) {
        val id = json.getString("transferId")
        val name = json.getString("name")
        val mimeType = json.optString("mimeType", "application/octet-stream")
        val totalBytes = json.getLong("totalBytes")
        require(totalBytes >= 0L) { "El tamaño anunciado no es válido." }

        val previous = history.recent().firstOrNull { it.id == id && it.direction == "RECEIVED" }
        if (previous?.status == "COMPLETED" && previous.localUri.isNotBlank()) {
            incomingTransfers[id] = IncomingTransfer(
                endpointId = endpointId,
                id = id,
                name = previous.name,
                mimeType = previous.mimeType,
                totalBytes = previous.totalBytes,
                peerName = previous.peerName,
                partialFile = null,
                record = previous,
                alreadyCompleted = true
            )
            sendControl(
                endpointId,
                JSONObject().put("kind", "ready").put("transferId", id).put("resumeOffset", totalBytes)
            )
            return
        }

        val partialDirectory = partialDirectory()
        val partFile = File(partialDirectory, safeId(id) + ".part")
        if (partFile.exists() && partFile.length() > totalBytes) {
            partFile.delete()
        }
        if (!partFile.exists()) partFile.createNewFile()

        val durableOffset = partFile.length().coerceIn(0L, totalBytes)
        val peerName = peers[endpointId] ?: "Dispositivo cercano"
        val record = TransferRecord(
            id = id,
            name = name,
            mimeType = mimeType,
            direction = "RECEIVED",
            peerName = peerName,
            totalBytes = totalBytes,
            transferredBytes = durableOffset,
            status = "RECEIVING",
            localUri = Uri.fromFile(partFile).toString(),
            sourceUri = "",
            updatedAt = System.currentTimeMillis()
        )
        history.upsert(record)
        incomingTransfers[id] = IncomingTransfer(
            endpointId = endpointId,
            id = id,
            name = name,
            mimeType = mimeType,
            totalBytes = totalBytes,
            peerName = peerName,
            partialFile = partFile,
            record = record
        )
        post { listener.onTransferChanged(record) }
        sendControl(
            endpointId,
            JSONObject().put("kind", "ready").put("transferId", id).put("resumeOffset", durableOffset)
        )
    }

    private fun maybeCommitChunk(payloadId: Long) {
        if (!completedIncomingPayloads.contains(payloadId)) return
        val meta = incomingChunkMetaByPayload[payloadId] ?: return
        val payload = incomingFileByPayload[payloadId] ?: return
        if (!committingIncomingPayloads.add(payloadId)) return

        io.execute {
            try {
                val transfer = incomingTransfers[meta.transferId]
                    ?: throw IllegalStateException("No existe la sesión parcial para este bloque.")
                if (transfer.endpointId != meta.endpointId) {
                    throw IllegalArgumentException("El bloque pertenece a otra conexión.")
                }
                if (transfer.alreadyCompleted) {
                    sendControl(
                        meta.endpointId,
                        JSONObject().put("kind", "ack").put("transferId", meta.transferId)
                            .put("nextOffset", transfer.totalBytes)
                    )
                    return@execute
                }

                val partFile = transfer.partialFile
                    ?: throw IllegalStateException("No se encontró el archivo parcial.")
                require(meta.length in 1..MAX_CHUNK_BYTES) { "El tamaño del bloque no es válido." }
                require(meta.offset >= 0L && meta.offset + meta.length <= transfer.totalBytes) {
                    "El bloque está fuera del tamaño anunciado."
                }

                val sourceUri = payload.asFile()?.asUri()
                    ?: throw IllegalStateException("Nearby no entregó el archivo temporal del bloque.")
                val source = appContext.contentResolver.openInputStream(sourceUri)
                    ?: throw IllegalStateException("No se pudo abrir el bloque recibido.")

                val currentLength = partFile.length()
                if (meta.offset > currentLength) {
                    source.close()
                    sendControl(
                        meta.endpointId,
                        JSONObject().put("kind", "nack").put("transferId", meta.transferId)
                            .put("resumeOffset", currentLength)
                    )
                    return@execute
                }

                // If an ACK was lost, accept a byte-identical already-written chunk and ACK it again.
                if (meta.offset + meta.length <= currentLength &&
                    hashFileRange(partFile, meta.offset, meta.length) == meta.sha256
                ) {
                    source.close()
                    val saved = transfer.record.copy(
                        transferredBytes = currentLength,
                        status = "RECEIVING",
                        updatedAt = System.currentTimeMillis()
                    )
                    transfer.record = saved
                    history.upsert(saved)
                    sendControl(
                        meta.endpointId,
                        JSONObject().put("kind", "ack").put("transferId", meta.transferId)
                            .put("nextOffset", currentLength)
                    )
                    return@execute
                }

                val digest = MessageDigest.getInstance("SHA-256")
                var copied = 0
                RandomAccessFile(partFile, "rw").use { random ->
                    random.setLength(meta.offset)
                    random.seek(meta.offset)
                    source.use { input ->
                        val buffer = ByteArray(128 * 1024)
                        while (copied < meta.length) {
                            val read = input.read(buffer, 0, min(buffer.size, meta.length - copied))
                            if (read < 0) break
                            digest.update(buffer, 0, read)
                            random.write(buffer, 0, read)
                            copied += read
                        }
                    }
                    random.setLength(meta.offset + copied)
                    random.fd.sync()
                }

                val actualHash = digest.digest().joinToString("") { "%02x".format(it) }
                if (copied != meta.length || actualHash != meta.sha256) {
                    RandomAccessFile(partFile, "rw").use {
                        it.setLength(meta.offset)
                        it.fd.sync()
                    }
                    throw IllegalStateException("El bloque no superó la comprobación de integridad.")
                }

                val nextOffset = meta.offset + meta.length
                val now = System.currentTimeMillis()
                val changed = transfer.record.copy(
                    transferredBytes = nextOffset,
                    status = "RECEIVING",
                    localUri = Uri.fromFile(partFile).toString(),
                    updatedAt = now
                )
                transfer.record = changed
                history.upsert(changed)
                post { listener.onTransferChanged(changed) }

                sendControl(
                    meta.endpointId,
                    JSONObject().put("kind", "ack").put("transferId", meta.transferId)
                        .put("nextOffset", nextOffset)
                )

                runCatching { appContext.contentResolver.delete(sourceUri, null, null) }
            } catch (error: Exception) {
                val transfer = incomingTransfers[meta.transferId]
                if (transfer != null) {
                    val currentLength = transfer.partialFile?.length() ?: transfer.record.transferredBytes
                    sendControl(
                        meta.endpointId,
                        JSONObject().put("kind", "nack").put("transferId", meta.transferId)
                            .put("resumeOffset", currentLength.coerceAtLeast(0L))
                    )
                }
                postError(error.message ?: "No se pudo guardar un bloque recibido.")
            } finally {
                incomingFileByPayload.remove(payloadId)?.close()
                incomingChunkMetaByPayload.remove(payloadId)
                completedIncomingPayloads.remove(payloadId)
                committingIncomingPayloads.remove(payloadId)
            }
        }
    }

    private fun receiveAck(endpointId: String, json: JSONObject) {
        val transferId = json.getString("transferId")
        val outgoing = outgoingById[transferId] ?: return
        if (outgoing.endpointId != endpointId) return

        val nextOffset = json.getLong("nextOffset").coerceIn(0L, outgoing.totalBytes)
        // A delayed duplicate ACK must never start a second copy of the current chunk.
        if (nextOffset <= outgoing.offset) return

        val now = System.currentTimeMillis()
        val elapsed = (now - outgoing.lastChunkStartedAt).coerceAtLeast(1L)
        val rate = if (nextOffset > outgoing.offset) {
            ((nextOffset - outgoing.offset) * 1000L) / elapsed
        } else 0L
        outgoing.bytesPerSecond = rate
        val tuning = outgoing.tuner.observe(rate, elapsed)
        outgoing.chunkBytes = tuning.chunkBytes
        outgoing.offset = nextOffset
        outgoing.waitingForAck = false
        outgoing.chunkRetryCount = 0
        outgoing.record = outgoing.record.copy(
            transferredBytes = nextOffset,
            status = "SENDING",
            updatedAt = now,
            bytesPerSecond = rate
        )
        history.upsert(outgoing.record)
        post { listener.onTransferChanged(outgoing.record) }

        if (nextOffset >= outgoing.totalBytes) {
            outgoing.record = outgoing.record.copy(status = "VERIFYING", updatedAt = now)
            history.upsert(outgoing.record)
            post { listener.onTransferChanged(outgoing.record) }
            sendControl(
                endpointId,
                JSONObject().put("kind", "finish").put("transferId", transferId)
                    .put("totalBytes", outgoing.totalBytes)
            )
        } else {
            sendNextChunk(outgoing)
        }
    }

    private fun receiveNack(endpointId: String, json: JSONObject) {
        val transferId = json.getString("transferId")
        val outgoing = outgoingById[transferId] ?: return
        if (outgoing.endpointId != endpointId) return
        val offset = json.optLong("resumeOffset", outgoing.offset).coerceIn(0L, outgoing.totalBytes)
        outgoing.chunkRetryCount += 1
        if (outgoing.chunkRetryCount > MAX_CHUNK_RETRIES) {
            pauseOutgoing(outgoing, "El bloque no pudo verificarse después de varios intentos. Puedes reanudar la transferencia.")
            return
        }
        outgoing.offset = offset
        outgoing.waitingForAck = false
        runCatching { outgoing.sourceStream?.close() }
        outgoing.sourceStream = null
        outgoing.streamOffset = -1L
        updateOutgoingRecord(outgoing, "SENDING")
        sendNextChunk(outgoing)
    }

    private fun receiveFinish(endpointId: String, json: JSONObject) {
        val id = json.getString("transferId")
        val transfer = incomingTransfers[id]
        if (transfer == null) {
            sendControl(
                endpointId,
                JSONObject().put("kind", "error").put("message", "No se encuentra la transferencia recibida.")
            )
            return
        }
        if (transfer.alreadyCompleted) {
            sendControl(endpointId, JSONObject().put("kind", "done").put("transferId", id))
            return
        }

        val part = transfer.partialFile
        if (part == null || part.length() != transfer.totalBytes) {
            val current = part?.length() ?: 0L
            sendControl(
                endpointId,
                JSONObject().put("kind", "nack").put("transferId", id).put("resumeOffset", current)
            )
            return
        }

        io.execute {
            try {
                val finalUri = saveReceivedFile(part, transfer.name, transfer.mimeType)
                val record = transfer.record.copy(
                    transferredBytes = transfer.totalBytes,
                    status = "COMPLETED",
                    localUri = finalUri.toString(),
                    updatedAt = System.currentTimeMillis(),
                    bytesPerSecond = 0L
                )
                transfer.record = record
                history.upsert(record)
                transfer.partialFile.delete()
                post { listener.onFileReceived(record) }
                post { listener.onTransferChanged(record) }
                sendControl(endpointId, JSONObject().put("kind", "done").put("transferId", id))
            } catch (error: Exception) {
                history.updateProgress(
                    id,
                    part.length(),
                    "INTERRUPTED",
                    transfer.record.bytesPerSecond
                )
                postError(error.message ?: "El archivo llegó, pero no se pudo guardar en el almacenamiento.")
            }
        }
    }

    private fun receiveDone(endpointId: String, json: JSONObject) {
        val id = json.getString("transferId")
        val outgoing = outgoingById[id] ?: return
        if (outgoing.endpointId != endpointId) return

        outgoing.offset = outgoing.totalBytes
        outgoing.waitingForAck = false
        outgoing.record = outgoing.record.copy(
            transferredBytes = outgoing.totalBytes,
            status = "COMPLETED",
            updatedAt = System.currentTimeMillis(),
            bytesPerSecond = outgoing.bytesPerSecond
        )
        history.upsert(outgoing.record)
        post { listener.onTransferChanged(outgoing.record) }
        releaseOutgoing(outgoing)
    }

    private fun releaseOutgoing(outgoing: OutgoingTransfer) {
        runCatching { outgoing.sourceStream?.close() }
        outgoing.sourceStream = null
        synchronized(queueLock) {
            activeOutgoing.remove(outgoing.endpointId, outgoing)
            outgoingById.remove(outgoing.id)
            startNextOutgoingLocked(outgoing.endpointId)
        }
    }

    private fun pauseOutgoing(outgoing: OutgoingTransfer, reason: String) {
        val changed = outgoing.record.copy(
            transferredBytes = outgoing.offset,
            status = "PAUSED",
            updatedAt = System.currentTimeMillis(),
            bytesPerSecond = outgoing.bytesPerSecond
        )
        outgoing.record = changed
        runCatching { outgoing.sourceStream?.close() }
        outgoing.sourceStream = null
        history.upsert(changed)
        post { listener.onTransferChanged(changed) }
        if (reason.isNotBlank()) postError(reason)

        synchronized(queueLock) {
            activeOutgoing.remove(outgoing.endpointId, outgoing)
            outgoingById.remove(outgoing.id)
            startNextOutgoingLocked(outgoing.endpointId)
        }
    }

    private fun pauseEndpoint(endpointId: String) {
        activeOutgoing[endpointId]?.let {
            pauseOutgoing(it, "Transferencia pausada: el otro teléfono se desconectó.")
        }

        synchronized(queueLock) {
            val queued = outgoingQueues[endpointId]
            while (queued != null && queued.isNotEmpty()) {
                val transfer = queued.poll() ?: break
                val paused = transfer.record.copy(
                    transferredBytes = transfer.offset,
                    status = "PAUSED",
                    updatedAt = System.currentTimeMillis()
                )
                transfer.record = paused
                history.upsert(paused)
                post { listener.onTransferChanged(paused) }
            }
        }

        incomingTransfers.values
            .filter { it.endpointId == endpointId && !it.alreadyCompleted }
            .forEach { incoming ->
                val partLength = incoming.partialFile?.length() ?: incoming.record.transferredBytes
                val paused = incoming.record.copy(
                    transferredBytes = partLength,
                    status = "PAUSED",
                    updatedAt = System.currentTimeMillis()
                )
                incoming.record = paused
                history.upsert(paused)
                post { listener.onTransferChanged(paused) }
            }

        val abandonedPayloadIds = incomingChunkMetaByPayload.entries
            .filter { it.value.endpointId == endpointId }
            .map { it.key }
            .toSet()
        abandonedPayloadIds.forEach { payloadId ->
            incomingChunkMetaByPayload.remove(payloadId)
            incomingFileByPayload.remove(payloadId)?.close()
            completedIncomingPayloads.remove(payloadId)
            committingIncomingPayloads.remove(payloadId)
        }
    }

    private fun resumePendingForPeer(endpointId: String, peerName: String) {
        io.execute {
            val resumable = history.paused().filter {
                it.direction == "SENT" &&
                    it.peerName == peerName &&
                    it.sourceUri.isNotBlank()
            }
            val uris = resumable.mapNotNull { runCatching { Uri.parse(it.sourceUri) }.getOrNull() }
            if (uris.isNotEmpty() && connected.contains(endpointId)) {
                sendUris(endpointId, uris)
            }
        }
    }

    private fun updateOutgoingRecord(outgoing: OutgoingTransfer, status: String) {
        outgoing.record = outgoing.record.copy(
            transferredBytes = outgoing.offset,
            status = status,
            updatedAt = System.currentTimeMillis(),
            bytesPerSecond = outgoing.bytesPerSecond
        )
        history.upsert(outgoing.record)
        post { listener.onTransferChanged(outgoing.record) }
    }

    private fun sendControl(endpointId: String, message: JSONObject) {
        if (!connected.contains(endpointId)) return
        val payload = Payload.fromBytes(message.toString().toByteArray(Charsets.UTF_8))
        client.sendPayload(endpointId, payload)
            .addOnFailureListener { error ->
                postError("No se pudo enviar el mensaje de control: " + (error.message ?: "error"))
            }
    }

    private fun queryDetails(uri: Uri): Triple<String, String, Long> {
        var name = "archivo"
        var size = 0L
        appContext.contentResolver.query(
            uri,
            arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE),
            null,
            null,
            null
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
                var total = 0L
                while (true) {
                    val count = input.read(buffer)
                    if (count < 0) break
                    total += count
                }
                size = total
            }
        }
        val mime = appContext.contentResolver.getType(uri) ?: "application/octet-stream"
        return Triple(name, mime, size.coerceAtLeast(0L))
    }

    private fun copySourceRange(
        outgoing: OutgoingTransfer,
        offset: Long,
        maxBytes: Int,
        destination: File
    ): Pair<Int, String> {
        if (outgoing.sourceStream == null || outgoing.streamOffset != offset) {
            runCatching { outgoing.sourceStream?.close() }
            outgoing.sourceStream = appContext.contentResolver.openInputStream(outgoing.sourceUri)
                ?: throw IllegalArgumentException("Android ya no permite leer el archivo elegido. Selecciónalo otra vez.")
            skipFully(outgoing.sourceStream!!, offset)
            outgoing.streamOffset = offset
        }

        val input = outgoing.sourceStream
            ?: throw IllegalStateException("No se pudo mantener abierto el archivo de origen.")
        val digest = MessageDigest.getInstance("SHA-256")
        var copied = 0
        FileOutputStream(destination).use { output ->
            val buffer = ByteArray(128 * 1024)
            while (copied < maxBytes) {
                val count = input.read(buffer, 0, min(buffer.size, maxBytes - copied))
                if (count < 0) break
                digest.update(buffer, 0, count)
                output.write(buffer, 0, count)
                copied += count
            }
            output.fd.sync()
        }
        outgoing.streamOffset += copied
        return copied to digest.digest().joinToString("") { "%02x".format(it) }
    }

    private fun skipFully(input: InputStream, amount: Long) {
        var remaining = amount
        while (remaining > 0L) {
            val skipped = input.skip(remaining)
            if (skipped > 0L) {
                remaining -= skipped
            } else {
                if (input.read() < 0) throw IllegalStateException("El archivo cambió o se truncó.")
                remaining -= 1L
            }
        }
    }

    private fun hashFileRange(file: File, offset: Long, length: Int): String {
        val digest = MessageDigest.getInstance("SHA-256")
        RandomAccessFile(file, "r").use { random ->
            random.seek(offset)
            val buffer = ByteArray(64 * 1024)
            var remaining = length
            while (remaining > 0) {
                val read = random.read(buffer, 0, min(buffer.size, remaining))
                if (read < 0) throw IllegalStateException("El archivo parcial está incompleto.")
                digest.update(buffer, 0, read)
                remaining -= read
            }
        }
        return digest.digest().joinToString("") { "%02x".format(it) }
    }

    private fun saveReceivedFile(part: File, originalName: String, mimeType: String): Uri {
        val safeName = originalName.substringAfterLast('/').substringAfterLast('\\')
            .replace(Regex("[^A-Za-z0-9._ -]"), "_")
            .ifBlank { "archivo_recibido" }

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            val collection: Uri
            val relativePath: String
            when {
                mimeType.startsWith("image/") -> {
                    collection = MediaStore.Images.Media.EXTERNAL_CONTENT_URI
                    relativePath = Environment.DIRECTORY_PICTURES + "/Rafaga"
                }
                mimeType.startsWith("video/") -> {
                    collection = MediaStore.Video.Media.EXTERNAL_CONTENT_URI
                    relativePath = Environment.DIRECTORY_MOVIES + "/Rafaga"
                }
                mimeType.startsWith("audio/") -> {
                    collection = MediaStore.Audio.Media.EXTERNAL_CONTENT_URI
                    relativePath = Environment.DIRECTORY_MUSIC + "/Rafaga"
                }
                else -> {
                    collection = MediaStore.Downloads.EXTERNAL_CONTENT_URI
                    relativePath = Environment.DIRECTORY_DOWNLOADS + "/Rafaga"
                }
            }

            val values = ContentValues().apply {
                put(MediaStore.MediaColumns.DISPLAY_NAME, uniqueDisplayName(safeName))
                put(MediaStore.MediaColumns.MIME_TYPE, mimeType)
                put(MediaStore.MediaColumns.RELATIVE_PATH, relativePath)
                put(MediaStore.MediaColumns.IS_PENDING, 1)
            }
            val uri = appContext.contentResolver.insert(collection, values)
                ?: throw IllegalStateException("No se pudo crear el archivo en el almacenamiento compartido.")
            try {
                appContext.contentResolver.openOutputStream(uri, "w")?.use { output ->
                    FileInputStream(part).use { input ->
                        input.copyTo(output, 512 * 1024)
                        output.flush()
                    }
                } ?: throw IllegalStateException("No se pudo escribir el archivo recibido.")
                val ready = ContentValues().apply {
                    put(MediaStore.MediaColumns.IS_PENDING, 0)
                }
                appContext.contentResolver.update(uri, ready, null, null)
                return uri
            } catch (error: Exception) {
                appContext.contentResolver.delete(uri, null, null)
                throw error
            }
        }

        val directory = File(appContext.getExternalFilesDir(null) ?: appContext.filesDir, "Rafaga/Received")
            .apply { if (!exists()) mkdirs() }
        val destination = File(directory, uniqueDisplayName(safeName))
        FileInputStream(part).use { input ->
            FileOutputStream(destination).use { output ->
                input.copyTo(output, 512 * 1024)
                output.fd.sync()
            }
        }
        return Uri.fromFile(destination)
    }

    private fun uniqueDisplayName(name: String): String {
        val dot = name.lastIndexOf('.')
        val base = if (dot > 0) name.substring(0, dot) else name
        val extension = if (dot > 0) name.substring(dot) else ""
        return base + "_" + System.currentTimeMillis() + extension
    }

    private fun partialDirectory(): File {
        return File(appContext.getExternalFilesDir(null) ?: appContext.filesDir, "Rafaga/Partials")
            .apply { if (!exists()) mkdirs() }
    }

    private fun safeId(id: String): String =
        id.replace(Regex("[^A-Za-z0-9_-]"), "_").take(80)

    private fun createTuner(): AdaptiveTransferTuner {
        val manager = appContext.getSystemService(ActivityManager::class.java)
        return AdaptiveTransferTuner(
            memoryClassMb = manager?.memoryClass ?: 128,
            isLowRamDevice = manager?.isLowRamDevice ?: true
        )
    }

    private fun closeOutgoingChunk(chunk: OutgoingChunk) {
        runCatching { chunk.descriptor.close() }
        runCatching { chunk.temporaryFile.delete() }
    }

    private fun postError(message: String) {
        post { listener.onError(message) }
    }

    private fun post(action: () -> Unit) {
        mainHandler.post(action)
    }

    companion object {
        private const val MAX_CHUNK_BYTES = 4 * 1024 * 1024
        private const val MAX_CHUNK_RETRIES = 4
    }
}
