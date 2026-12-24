from pathlib import Path

ROOT = Path("for-android")


def replace_once(path: str, old: str, new: str, label: str) -> None:
    file = ROOT / path
    source = file.read_text(encoding="utf-8")
    if new in source:
        return
    if old not in source:
        raise SystemExit(f"Missing patch point: {label}")
    file.write_text(source.replace(old, new, 1), encoding="utf-8")


api = "core/api/src/commonMain/kotlin/chat/stoat/api/StoatAPI.kt"
replace_once(
    api,
    "import kotlin.time.Duration.Companion.seconds\n",
    "import kotlin.time.Duration.Companion.seconds\n"
    "import kotlin.time.TimeSource\n"
    "import kotlin.random.Random\n",
    "reconnect imports",
)

replace_once(
    api,
    """                while (isActive && sessionToken == token) {
                    try {
                        connectOnce(token)
                        reconnectDelay = INITIAL_RECONNECT_DELAY
""",
    """                while (isActive && sessionToken == token) {
                    var connectionWasStable = false
                    try {
                        connectionWasStable = connectOnce(token)
""",
    "only reset reconnect delay after stable session",
)
replace_once(
    api,
    """                        RealtimeSocket.updateDisconnectionState(DisconnectionState.Reconnecting)
                        delay(reconnectDelay)
                        reconnectDelay =
                            (reconnectDelay * 2).coerceAtMost(MAX_RECONNECT_DELAY)
""",
    """                        RealtimeSocket.updateDisconnectionState(DisconnectionState.Reconnecting)
                        if (connectionWasStable) reconnectDelay = INITIAL_RECONNECT_DELAY
                        val jitteredDelay = (
                            reconnectDelay.inWholeMilliseconds * Random.nextDouble(0.85, 1.15)
                        ).toLong()
                        delay(jitteredDelay.coerceAtLeast(250L))
                        reconnectDelay =
                            (reconnectDelay * 2).coerceAtMost(MAX_RECONNECT_DELAY)
""",
    "exponential reconnect backoff with jitter",
)

replace_once(
    api,
    """    @OptIn(ExperimentalCoroutinesApi::class)
    private suspend fun connectOnce(token: String) = coroutineScope {
""",
    """    @OptIn(ExperimentalCoroutinesApi::class)
    private suspend fun connectOnce(token: String): Boolean = coroutineScope {
""",
    "return connection stability",
)
replace_once(
    api,
    """            connection.await()
        } finally {
            connection.cancelAndJoin()
""",
    """            val connectedAt = TimeSource.Monotonic.markNow()
            connection.await()
            connectedAt.elapsedNow() >= 30.seconds
        } finally {
            connection.cancelAndJoin()
""",
    "measure websocket uptime before reset",
)

network = "app/src/main/java/chat/stoat/platform/AndroidNetworkStatus.kt"
replace_once(
    network,
    """        val capabilities =
            connectivityManager.getNetworkCapabilities(network) ?: return false

        return when {
""",
    """        val capabilities =
            connectivityManager.getNetworkCapabilities(network) ?: return false

        if (!capabilities.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)) {
            return false
        }

        return when {
""",
    "only report internet when Android validates connectivity",
)

print("Duper connection hardening applied.")
