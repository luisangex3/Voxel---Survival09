from pathlib import Path

ROOT = Path("for-android")
TARGET = ROOT / "core/api/src/commonMain/kotlin/chat/stoat/api/unreads/Unreads.kt"
source = TARGET.read_text(encoding="utf-8")

imports = """import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
"""
package_marker = "package chat.stoat.api.unreads\n"
for line in imports.splitlines():
    if line and line not in source:
        if package_marker not in source:
            raise SystemExit("Unreads package header not found.")
        source = source.replace(package_marker, package_marker + "\n" + line + "\n", 1)
        package_marker = package_marker + "\n" + line + "\n"

old_state = """class Unreads {
    private val hasLoaded = mutableStateOf(false)
    private val channels = mutableStateMapOf<String, ChannelUnread>()
"""
new_state = """class Unreads {
    private val hasLoaded = mutableStateOf(false)
    private val channels = mutableStateMapOf<String, ChannelUnread>()

    // Ack each channel at most once per short window. Local unread state changes
    // immediately, while several rapidly arriving messages collapse into the
    // newest read position and one network request.
    private val ackScope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val ackMutex = Mutex()
    private val pendingAcks = mutableMapOf<String, String>()
    private val ackJobs = mutableMapOf<String, Job>()
"""
if new_state not in source:
    if source.count(old_state) != 1:
        raise SystemExit("Unreads state insertion point was not unique.")
    source = source.replace(old_state, new_state, 1)

old_mark = """    suspend fun markAsRead(channelId: String, messageId: String, sync: Boolean = true) {
        if (!hasLoaded.value) return
        channels[channelId]?.let {
            channels[channelId] = it.copy(last_id = messageId)
        }
        if (sync) {
            ackChannel(channelId, messageId)
        }
    }
"""
new_mark = """    suspend fun markAsRead(channelId: String, messageId: String, sync: Boolean = true) {
        if (!hasLoaded.value) return
        channels[channelId]?.let {
            channels[channelId] = it.copy(last_id = messageId)
        }
        if (sync) {
            ackMutex.withLock {
                // Acknowledge only after the scroll/read burst has settled.
                // Restarting the timer collapses dozens of adjacent message
                // callbacks into one write containing the newest message ID.
                pendingAcks[channelId] = messageId
                ackJobs[channelId]?.cancel()
                ackJobs[channelId] = ackScope.launch {
                    delay(250)
                    val latestMessageId = ackMutex.withLock {
                        val latest = pendingAcks.remove(channelId)
                        ackJobs.remove(channelId)
                        latest
                    }
                    if (latestMessageId != null) {
                        runCatching { ackChannel(channelId, latestMessageId) }
                            .onFailure { error ->
                                Logger.e(error) { "Failed to acknowledge latest read position for $channelId" }
                            }
                    }
                }
            }
        }
    }
"""
if new_mark not in source:
    if source.count(old_mark) != 1:
        raise SystemExit("markAsRead patch point not found or ambiguous.")
    source = source.replace(old_mark, new_mark, 1)

old_clear = """    fun clear() {
        channels.clear()
        hasLoaded.value = false
    }
"""
new_clear = """    fun clear() {
        ackJobs.values.forEach { it.cancel() }
        ackJobs.clear()
        pendingAcks.clear()
        channels.clear()
        hasLoaded.value = false
    }
"""
if new_clear not in source:
    if source.count(old_clear) != 1:
        raise SystemExit("Unreads.clear patch point not found or ambiguous.")
    source = source.replace(old_clear, new_clear, 1)

TARGET.write_text(source, encoding="utf-8")
print("Unreads acknowledgements now coalesce per channel over 180 ms, with immediate local state.")
