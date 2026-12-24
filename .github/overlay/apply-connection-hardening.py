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
    "import kotlin.time.TimeSource\n",
    "reconnect stability clock import",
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
    """                        // Small jitter prevents many clients reconnecting in lockstep.
                        val jitteredDelay = (
                            reconnectDelay.inWholeMilliseconds * Random.nextDouble(0.85, 1.15)
                        ).toLong().coerceAtLeast(250L)
                        delay(jitteredDelay)
                        reconnectDelay =
                            (reconnectDelay * 2).coerceAtMost(MAX_RECONNECT_DELAY)
""",
    """                        if (connectionWasStable) reconnectDelay = INITIAL_RECONNECT_DELAY
                        // Keep the jitter from the network patch while retaining the
                        // longer backoff for connections that flap before becoming stable.
                        val jitteredDelay = (
                            reconnectDelay.inWholeMilliseconds * Random.nextDouble(0.85, 1.15)
                        ).toLong().coerceAtLeast(250L)
                        delay(jitteredDelay)
                        reconnectDelay =
                            (reconnectDelay * 2).coerceAtMost(MAX_RECONNECT_DELAY)
""",
    "preserve stable-connection-aware jittered backoff",
)

replace_once(
    api,
    "import kotlinx.coroutines.coroutineScope\n",
    "import kotlinx.coroutines.coroutineScope\n"
    "import kotlinx.coroutines.supervisorScope\n",
    "supervise websocket connection job failures",
)

replace_once(
    api,
    """    @OptIn(ExperimentalCoroutinesApi::class)
    private suspend fun connectOnce(token: String) = coroutineScope {
""",
    """    @OptIn(ExperimentalCoroutinesApi::class)
    private suspend fun connectOnce(token: String): Boolean = supervisorScope {
""",
    "return connection stability",
)
replace_once(
    api,
    """        val connection = async(realtimeContext) {
            RealtimeSocket.connect(token) {
                connectionReady.complete(Unit)
            }
        }

        try {
""",
    """        val connection = async(realtimeContext) {
            RealtimeSocket.connect(token) {
                connectionReady.complete(Unit)
            }
        }
        connection.invokeOnCompletion { cause ->
            if (!connectionReady.isCompleted) {
                connectionReady.completeExceptionally(
                    cause ?: IllegalStateException("WebSocket ended before authentication.")
                )
            }
        }

        try {
""",
    "fail quickly when websocket ends before authentication",
)

replace_once(
    api,
    """            connection.await()
        } finally {
            connection.cancelAndJoin()
        }
""",
    """            val connectedAt = TimeSource.Monotonic.markNow()
            try {
                connection.await()
                connectedAt.elapsedNow() >= 30.seconds
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                val wasStable = connectedAt.elapsedNow() >= 30.seconds
                if (wasStable) {
                    Logger.d { "WebSocket disconnected after stable uptime: ${e.message}" }
                }
                if (wasStable) true else throw e
            }
        } finally {
            connection.cancelAndJoin()
        }
""",
    "measure websocket uptime before reset",
)

print("Duper connection hardening applied.")
