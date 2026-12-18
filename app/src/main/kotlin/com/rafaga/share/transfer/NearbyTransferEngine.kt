package com.rafaga.share.transfer

import android.content.Context
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.Looper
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
import java.io.FileOutputStream
import java.util.UUID
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.Executors

data class NearbyPeer(val endpointId: String, val name: String)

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
    fun onError(message: String) {}
}

/**
 * Nearby Connections provides an encrypted offline peer link using the radios available
 * on each device. The app still authenticates the user-visible digits before accepting.
 *
 * Keep the manager replaceable: phones without compatible Google Play services need
 * the native Wi-Fi Direct / local-network adapter as a fallback.
 */
class NearbyTransferEngine(
    context: Context,
    private val history: TransferHistoryStore,
    private val listener: NearbyTransferListener
) {
    private val appContext = context.applicationContext
    private val client: ConnectionsClient = Nearby.getConnectionsClient(appContext)
    private val mainHandler = Handler(Looper.getMainLooper())
    private val io = Executors.newFixedThreadPool(2)

    private val peers = ConcurrentHashMap<String, String>()
    private val connected = ConcurrentHashMap.newKeySet<String>()
    private val outgoingByPayload = ConcurrentHashMap<Long, TransferRecord>()
    private val incomingByPayload = ConcurrentHashMap<Long, Payload>()
    private val incomingMetadata = ConcurrentHashMap<Long, IncomingMeta>()
    private val completedIncoming = ConcurrentHashMap.newKeySet<Long>()
    private val openDescriptors = ConcurrentHashMap<Long, android.os.ParcelFileDescriptor>()
    private val lastProgress = ConcurrentHashMap<Long, Pair<Long, Long>>()

    private data class IncomingMeta(
        val transferId: String,
        val name: String,
        val mimeType: String,
        val totalBytes: Long,
        val peerName: String,
        val resumeOffset: Long
    )

    private val payloadCallback = object : PayloadCallback() {
        override fun onPayloadReceived(endpointId: String, payload: Payload) {
            when (payload.type) {
                Payload.Type.BYTES -> receiveMetadata(endpointId, payload)
                Payload.Type.FILE -> {
                    incomingByPayload[payload.id] = payload
                    maybeFinishIncoming(payload.id)
                }
                else -> {
                    payload.close()
                    postError("Se recibió un tipo de transferencia no compatible.")
                }
            }
        }

        override fun onPayloadTransferUpdate(endpointId: String, update: PayloadTransferUpdate) {
            val payloadId = update.payloadId
            val outgoing = outgoingByPayload[payloadId]
            if (outgoing != null) {
                val now = System.currentTimeMillis()
                val previous = lastProgress[payloadId]
                val currentBytes = update.bytesTransferred
                val speed = if (previous != null && now > previous.second) {
                    ((currentBytes - previous.first).coerceAtLeast(0L) * 1000L) / (now - previous.second)
                } else 0L
                lastProgress[payloadId] = currentBytes to now

                val status = when (update.status) {
                    PayloadTransferUpdate.Status.SUCCESS -> "COMPLETED"
                    PayloadTransferUpdate.Status.FAILURE,
                    PayloadTransferUpdate.Status.CANCELED -> "PAUSED"
                    else -> "SENDING"
                }
                val changed = outgoing.copy(
                    transferredBytes = (outgoing.transferredBytes + currentBytes).coerceAtMost(outgoing.totalBytes),
                    status = status,
                    updatedAt = now,
                    bytesPerSecond = speed
                )
                history.upsert(changed)
                post { listener.onTransferChanged(changed) }

                if (update.status != PayloadTransferUpdate.Status.IN_PROGRESS) {
                    outgoingByPayload.remove(payloadId)
                    lastProgress.remove(payloadId)
                    openDescriptors.remove(payloadId)?.close()
                }
            }

            val incomingMeta = incomingMetadata[payloadId]
            if (incomingMeta != null) {
                val status = when (update.status) {
                    PayloadTransferUpdate.Status.SUCCESS -> "COMPLETED"
                    PayloadTransferUpdate.Status.FAILURE,
                    PayloadTransferUpdate.Status.CANCELED -> "PAUSED"
                    else -> "RECEIVING"
                }
                val now = System.currentTimeMillis()
                val previous = lastProgress[payloadId]
                val currentBytes = update.bytesTransferred
                val speed = if (previous != null && now > previous.second) {
                    ((currentBytes - previous.first).coerceAtLeast(0L) * 1000L) / (now - previous.second)
                } else 0L
                lastProgress[payloadId] = currentBytes to now
                val changed = TransferRecord(
                    id = incomingMeta.transferId,
                    name = incomingMeta.name,
                    mimeType = incomingMeta.mimeType,
                    direction = "RECEIVED",
                    peerName = incomingMeta.peerName,
                    totalBytes = incomingMeta.totalBytes,
                    transferredBytes = (incomingMeta.resumeOffset + currentBytes).coerceAtMost(incomingMeta.totalBytes),
                    status = status,
                    localUri = "",
                    sourceUri = "",
                    updatedAt = now,
                    bytesPerSecond = speed
                )
                history.upsert(changed)
                post { listener.onTransferChanged(changed) }

                if (update.status == PayloadTransferUpdate.Status.SUCCESS) {
                    completedIncoming.add(payloadId)
                    maybeFinishIncoming(payloadId)
                } else if (update.status == PayloadTransferUpdate.Status.FAILURE ||
                    update.status == PayloadTransferUpdate.Status.CANCELED
                ) {
                    incomingByPayload.remove(payloadId)?.close()
                    incomingMetadata.remove(payloadId)
                    completedIncoming.remove(payloadId)
                    lastProgress.remove(payloadId)
                }
            }
        }
    }

    private val lifecycleCallback = object : ConnectionLifecycleCallback() {
        override fun onConnectionInitiated(endpointId: String, info: ConnectionInfo) {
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
            if (success) connected.add(endpointId) else connected.remove(endpointId)
            val name = peers[endpointId] ?: "Dispositivo cercano"
            post { listener.onConnectionChanged(endpointId, name, success) }
        }

        override fun onDisconnected(endpointId: String) {
            connected.remove(endpointId)
            val name = peers[endpointId] ?: "Dispositivo cercano"
            history.recent().filter {
                it.peerName == name && (it.status == "SENDING" || it.status == "RECEIVING")
            }.forEach { active ->
                val paused = active.copy(
                    status = "PAUSED",
                    updatedAt = System.currentTimeMillis()
                )
                history.upsert(paused)
                post { listener.onTransferChanged(paused) }
            }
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
        client.stopDiscovery()
        client.stopAdvertising()
        client.stopAllEndpoints()
        connected.clear()
    }

    fun requestConnection(endpointId: String) {
        val localName = Build.MODEL.take(28).ifBlank { "Android" }
        client.requestConnection(localName, endpointId, lifecycleCallback)
            .addOnFailureListener { error ->
                postError("No se pudo solicitar la conexión: " + (error.message ?: "error"))
            }
    }

    fun connectedEndpointIds(): Set<String> = connected.toSet()

    fun sendUris(endpointId: String, uris: List<Uri>) {
        if (!connected.contains(endpointId)) {
            postError("Primero conecta con el dispositivo.")
            return
        }
        if (uris.isEmpty()) return

        io.execute {
            uris.forEach { uri ->
                try {
                    val details = queryDetails(uri)
                    val descriptor = appContext.contentResolver.openFileDescriptor(uri, "r")
                        ?: throw IllegalArgumentException("No se pudo abrir " + details.first)

                    val peerName = peers[endpointId] ?: "Dispositivo cercano"
                    val previous = history.recent().firstOrNull {
                        it.direction == "SENT" &&
                            it.sourceUri == uri.toString() &&
                            it.peerName == peerName &&
                            (it.status == "PAUSED" || it.status == "INTERRUPTED") &&
                            it.totalBytes == details.third
                    }
                    val transferId = previous?.id ?: UUID.randomUUID().toString()
                    val resumeOffset = previous?.transferredBytes?.coerceIn(0L, details.third) ?: 0L
                    val filePayload = Payload.fromFile(descriptor).apply {
                        setFileName(details.first)
                        if (resumeOffset > 0L) setOffset(resumeOffset)
                    }
                    val payloadId = filePayload.id
                    val record = if (previous != null) {
                        previous.copy(
                            status = "SENDING",
                            updatedAt = System.currentTimeMillis(),
                            bytesPerSecond = 0L
                        )
                    } else {
                        TransferRecord(
                            id = transferId,
                            name = details.first,
                            mimeType = details.second,
                            direction = "SENT",
                            peerName = peerName,
                            totalBytes = details.third,
                            transferredBytes = 0L,
                            status = "SENDING",
                            localUri = "",
                            sourceUri = uri.toString(),
                            updatedAt = System.currentTimeMillis()
                        )
                    }
                    history.upsert(record)
                    outgoingByPayload[payloadId] = record
                    openDescriptors[payloadId] = descriptor
                    post { listener.onTransferChanged(record) }

                    val metadata = JSONObject()
                        .put("kind", "file")
                        .put("payloadId", payloadId)
                        .put("transferId", transferId)
                        .put("name", details.first)
                        .put("mimeType", details.second)
                        .put("totalBytes", details.third)
                        .put("resumeOffset", resumeOffset)
                        .put("peerName", Build.MODEL)
                        .toString()
                        .toByteArray(Charsets.UTF_8)

                    client.sendPayload(endpointId, Payload.fromBytes(metadata))
                        .addOnFailureListener { error ->
                            history.updateProgress(
                                transferId,
                                0L,
                                "PAUSED",
                                0L
                            )
                            postError("No se pudo enviar la información de " + details.first + ": " + (error.message ?: "error"))
                        }

                    client.sendPayload(endpointId, filePayload)
                        .addOnFailureListener { error ->
                            history.updateProgress(
                                transferId,
                                0L,
                                "PAUSED",
                                0L
                            )
                            outgoingByPayload.remove(payloadId)
                            openDescriptors.remove(payloadId)?.close()
                            postError("No se pudo iniciar " + details.first + ": " + (error.message ?: "error"))
                        }
                } catch (error: Exception) {
                    postError(error.message ?: "No se pudo preparar un archivo.")
                }
            }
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
            appContext.contentResolver.openAssetFileDescriptor(uri, "r")?.use {
                size = it.length
            }
        }
        val mime = appContext.contentResolver.getType(uri) ?: "application/octet-stream"
        return Triple(name, mime, size.coerceAtLeast(0L))
    }

    private fun receiveMetadata(endpointId: String, payload: Payload) {
        try {
            val bytes = payload.asBytes() ?: throw IllegalArgumentException("Metadatos vacíos.")
            val json = JSONObject(String(bytes, Charsets.UTF_8))
            if (json.optString("kind") != "file") return
            val payloadId = json.getLong("payloadId")
            val meta = IncomingMeta(
                transferId = json.getString("transferId"),
                name = json.getString("name"),
                mimeType = json.optString("mimeType", "application/octet-stream"),
                totalBytes = json.optLong("totalBytes", 0L),
                peerName = json.optString("peerName", peers[endpointId] ?: "Dispositivo cercano"),
                resumeOffset = json.optLong("resumeOffset", 0L)
            )
            incomingMetadata[payloadId] = meta
            maybeFinishIncoming(payloadId)
        } catch (error: Exception) {
            postError("No se pudo leer la información del archivo recibido.")
        } finally {
            payload.close()
        }
    }

    private fun maybeFinishIncoming(payloadId: Long) {
        if (!completedIncoming.contains(payloadId)) return
        val payload = incomingByPayload[payloadId] ?: return
        val meta = incomingMetadata[payloadId] ?: return

        if (!completedIncoming.remove(payloadId)) return
        io.execute {
            try {
                val receivedDir = File(appContext.getExternalFilesDir(null), "Rafaga/Received")
                    .apply { if (!exists()) mkdirs() }
                val safeName = meta.name.substringAfterLast('/').substringAfterLast('\\')
                    .replace(Regex("[^A-Za-z0-9._ -]"), "_")
                    .ifBlank { "archivo_recibido" }
                var destination = File(receivedDir, safeName)
                if (destination.exists()) {
                    val base = destination.nameWithoutExtension
                    val extension = destination.extension
                    val suffix = System.currentTimeMillis()
                    destination = File(
                        receivedDir,
                        if (extension.isBlank()) base + "_" + suffix else base + "_" + suffix + "." + extension
                    )
                }

                val sourceUri = payload.asFile()?.asUri()
                    ?: throw IllegalStateException("No se pudo localizar el archivo recibido.")
                val inputStream = appContext.contentResolver.openInputStream(sourceUri)
                    ?: throw IllegalStateException("No se pudo abrir el archivo recibido.")
                inputStream.use { input ->
                    FileOutputStream(destination).use { output ->
                        input.copyTo(output, 512 * 1024)
                        output.fd.sync()
                    }
                }

                val record = TransferRecord(
                    id = meta.transferId,
                    name = meta.name,
                    mimeType = meta.mimeType,
                    direction = "RECEIVED",
                    peerName = meta.peerName,
                    totalBytes = meta.totalBytes,
                    transferredBytes = destination.length(),
                    status = "COMPLETED",
                    localUri = Uri.fromFile(destination).toString(),
                    sourceUri = "",
                    updatedAt = System.currentTimeMillis()
                )
                history.upsert(record)
                post { listener.onFileReceived(record) }
                post { listener.onTransferChanged(record) }
                payload.close()
                appContext.contentResolver.delete(sourceUri, null, null)
            } catch (error: Exception) {
                history.updateProgress(meta.transferId, 0L, "INTERRUPTED", 0L)
                postError(error.message ?: "El archivo se recibió, pero no se pudo guardar.")
            } finally {
                incomingByPayload.remove(payloadId)
                incomingMetadata.remove(payloadId)
                lastProgress.remove(payloadId)
            }
        }
    }

    private fun postError(message: String) {
        post { listener.onError(message) }
    }

    private fun post(action: () -> Unit) {
        mainHandler.post(action)
    }
}
