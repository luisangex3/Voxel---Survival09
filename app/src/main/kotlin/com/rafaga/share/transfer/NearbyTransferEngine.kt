package com.rafaga.share.transfer

data class NearbyPeer(val endpointId: String, val name: String, val peerId: String = "")

data class IncomingConnectionRequest(
    val endpointId: String,
    val deviceName: String,
    val authenticationDigits: String
)

data class HotspotInvite(
    val ssid: String,
    val password: String,
    val hostAddress: String,
    val securityType: Int = 1,
    val pairingToken: String = "",
    val existingWifi: Boolean = false
)

interface NearbyTransferListener {
    fun onPeerFound(peer: NearbyPeer) {}
    fun onPeerLost(endpointId: String) {}
    fun onConnectionRequest(request: IncomingConnectionRequest, respond: (Boolean) -> Unit) {}
    fun onConnectionChanged(endpointId: String, deviceName: String, connected: Boolean, peerId: String = "") {}
    fun onTransferChanged(record: TransferRecord) {}
    fun onFileReceived(record: TransferRecord) {}
    fun onStatus(message: String) {}
    fun onHotspotReady(invite: HotspotInvite) {}
    fun onError(message: String) {}
}
