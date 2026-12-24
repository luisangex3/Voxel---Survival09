from pathlib import Path


ROOT = Path("for-android")


def replace_once(relative_path: str, old: str, new: str, label: str) -> None:
    path = ROOT / relative_path
    source = path.read_text(encoding="utf-8")
    if new in source:
        return
    if old not in source:
        raise SystemExit(f"Expected source block not found ({label}); refusing to patch.")
    path.write_text(source.replace(old, new, 1), encoding="utf-8")


api = "core/api/src/commonMain/kotlin/chat/stoat/api/StoatAPI.kt"

replace_once(
    api,
    "import io.ktor.client.plugins.HttpRequestRetry\n",
    "import io.ktor.client.plugins.HttpRequestRetry\n"
    "import io.ktor.client.plugins.HttpTimeout\n",
    "HTTP request timeout import",
)
replace_once(
    api,
    "    install(WebSockets)\n",
    """    install(WebSockets)

    install(HttpTimeout) {
        connectTimeoutMillis = 12_000L
        requestTimeoutMillis = 35_000L
    }
""",
    "bound REST connect and request timeouts",
)

old_retry = """    install(HttpRequestRetry) {
        // Only safe reads may retry automatically. Never replay uploads or
        // relationship/message writes after an ambiguous network failure.
        retryIf(maxRetries = 1) { request, response ->
            request.method == HttpMethod.Get && response.status.value in 500..599
        }
        retryOnExceptionIf(maxRetries = 1) { request, _ ->
            request.method == HttpMethod.Get
        }

        modifyRequest { request ->
            request.headers.append("x-retry-count", retryCount.toString())
        }

        delayMillis { retry -> 300L * retry }
    }
"""
new_retry = """    install(HttpRequestRetry) {
        // Only idempotent reads retry. POST/PUT/PATCH/DELETE never replay,
        // avoiding duplicate messages, reactions, relationships or uploads.
        retryIf(maxRetries = 2) { request, response ->
            request.method == HttpMethod.Get &&
                (response.status.value == 408 || response.status.value in 500..599)
        }
        retryOnExceptionIf(maxRetries = 2) { request, _ ->
            request.method == HttpMethod.Get
        }

        modifyRequest { request ->
            request.headers.append("x-retry-count", retryCount.toString())
        }

        delayMillis { retry ->
            if (retry <= 1) 300L else 600L
        }
    }
"""
replace_once(api, old_retry, new_retry, "bounded retry policy for idempotent GET requests")

replace_once(
    api,
    "import kotlinx.coroutines.withTimeout\n",
    "import kotlinx.coroutines.withTimeout\n"
    "import kotlin.random.Random\n",
    "reconnect jitter import",
)
replace_once(
    api,
    "    private val MAX_RECONNECT_DELAY = 30.seconds\n",
    "    private val MAX_RECONNECT_DELAY = 20.seconds\n",
    "cap reconnect backoff at twenty seconds",
)
replace_once(
    api,
    """                        delay(reconnectDelay)
                        reconnectDelay =
                            (reconnectDelay * 2).coerceAtMost(MAX_RECONNECT_DELAY)
""",
    """                        // Small jitter prevents many clients reconnecting in lockstep.
                        val jitteredDelay = (
                            reconnectDelay.inWholeMilliseconds * Random.nextDouble(0.85, 1.15)
                        ).toLong().coerceAtLeast(250L)
                        delay(jitteredDelay)
                        reconnectDelay =
                            (reconnectDelay * 2).coerceAtMost(MAX_RECONNECT_DELAY)
""",
    "add jitter to websocket reconnect backoff",
)
replace_once(
    api,
    """    fun requestReconnect(reason: String) {
        if (sessionToken.isEmpty()) return

        // Started lazily so a request that loses the race to claim the slot never runs.
""",
    """    fun requestReconnect(reason: String) {
        if (sessionToken.isEmpty()) return

        // Update the state immediately so sends do not keep targeting a dead socket.
        RealtimeSocket.updateDisconnectionState(DisconnectionState.Reconnecting)

        // Started lazily so a request that loses the race to claim the slot never runs.
""",
    "mark realtime as reconnecting immediately",
)
replace_once(
    api,
    """                } catch (e: Exception) {
                    Logger.e(e) { "Failed to ping WebSocket" }
                }
""",
    """                } catch (e: Exception) {
                    Logger.e(e) { "Failed to ping WebSocket; requesting recovery" }
                    requestReconnect("websocket ping failed")
                }
""",
    "recover immediately after a failed websocket ping",
)

network_status = "app/src/main/java/chat/stoat/platform/AndroidNetworkStatus.kt"
replace_once(
    network_status,
    """        return when {
            capabilities.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) -> true
""",
    """        if (
            !capabilities.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET) ||
            !capabilities.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)
        ) {
            return false
        }

        return when {
            capabilities.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) -> true
""",
    "reject captive portals and unvalidated networks",
)

app_api_host = "app/src/main/java/chat/stoat/AppAPIHost.kt"
replace_once(
    app_api_host,
    "import io.ktor.client.engine.okhttp.OkHttp\n",
    "import io.ktor.client.engine.okhttp.OkHttp\n"
    "import okhttp3.ConnectionPool\n"
    "import java.util.concurrent.TimeUnit\n",
    "OkHttp pool imports",
)
replace_once(
    app_api_host,
    """        return OkHttp.create {
            addInterceptor(
""",
    """        return OkHttp.create {
            config {
                connectTimeout(12, TimeUnit.SECONDS)
                retryOnConnectionFailure(true)
                connectionPool(ConnectionPool(5, 5, TimeUnit.MINUTES))
            }
            addInterceptor(
""",
    "configure OkHttp connection reuse and connect timeout",
)
replace_once(
    app_api_host,
    "                    .alwaysReadResponseBody(true)\n",
    "                    .alwaysReadResponseBody(false)\n",
    "avoid buffering response bodies solely for Chucker inspection",
)

autumn = "core/api/src/commonMain/kotlin/chat/stoat/api/routes/microservices/autumn/Autumn.kt"
replace_once(
    autumn,
    "import io.ktor.client.plugins.onUpload\n",
    "import io.ktor.client.plugins.onUpload\n"
    "import io.ktor.client.plugins.timeout\n",
    "per-upload timeout import",
)
replace_once(
    autumn,
    """    val response = StoatHttp.post(uploadUrl) {
        setBody(
""",
    """    val response = StoatHttp.post(uploadUrl) {
        timeout {
            connectTimeoutMillis = 15_000L
            socketTimeoutMillis = 60_000L
            requestTimeoutMillis = 180_000L
        }
        setBody(
""",
    "give file uploads a safe bounded timeout",
)

old_response_parse = """    try {
        val autumnId = StoatJson.decodeFromString(AutumnId.serializer(), response.bodyAsText())
        return autumnId.id
    } catch (e: Exception) {
        try {
            val error = StoatJson.decodeFromString(AutumnError.serializer(), response.bodyAsText())
            throw Exception(error.type)
        } catch (e: Exception) {
            if (response.status == HttpStatusCode.TooManyRequests) {
                throw HitRateLimitException()
            }
            if (response.status == HttpStatusCode.PayloadTooLarge) {
                throw Exception("File too large")
            }
            throw Exception("Unknown error")
        }
    }
"""
new_response_parse = """    val responseBody = response.bodyAsText()
    val autumnId = runCatching {
        StoatJson.decodeFromString(AutumnId.serializer(), responseBody)
    }.getOrNull()

    if (response.status.value in 200..299 && autumnId?.id != null) {
        return autumnId.id
    }

    if (response.status == HttpStatusCode.TooManyRequests) {
        throw HitRateLimitException()
    }
    if (response.status == HttpStatusCode.PayloadTooLarge) {
        throw Exception("File too large")
    }

    val error = runCatching {
        StoatJson.decodeFromString(AutumnError.serializer(), responseBody)
    }.getOrNull()
    throw Exception(error?.type ?: "Upload failed (" + response.status.value + ")")
"""
replace_once(
    autumn,
    old_response_parse,
    new_response_parse,
    "read upload response once and retain server error details",
)

print("Duper network reliability and connection recovery optimizations applied.")
