from pathlib import Path

ROOT = Path("for-android")


def replace_once(relative_path: str, old: str, new: str, label: str) -> None:
    path = ROOT / relative_path
    source_text = path.read_text(encoding="utf-8")
    if new in source_text:
        return
    if source_text.count(old) != 1:
        raise SystemExit(f"Expected one patch point ({label}); found {source_text.count(old)}.")
    path.write_text(source_text.replace(old, new, 1), encoding="utf-8")


def remove_if_present(relative_path: str, value: str, label: str) -> None:
    path = ROOT / relative_path
    source_text = path.read_text(encoding="utf-8")
    if value in source_text:
        path.write_text(source_text.replace(value, "", 1), encoding="utf-8")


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
        if (hasLoaded.value) {
            channels[channelId]?.let {
                channels[channelId] = it.copy(last_id = messageId)
            }
        }
        if (sync) {
            ackMutex.withLock {
                // Acknowledge only after the scroll/read burst has settled.
                // Restarting the timer collapses dozens of adjacent message
                // callbacks into one write containing the newest message ID.
                pendingAcks[channelId] = maxOf(pendingAcks[channelId] ?: messageId, messageId)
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

# Route every channel read acknowledgement through the same debounce. The
# ViewModel's realtime-message path previously called ackChannel directly for
# every incoming event and bypassed the Unreads coalescer.
channel_vm = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/channel/ChannelScreenViewModel.kt"
remove_if_present(
    channel_vm,
    "import chat.stoat.api.routes.channel.ackChannel\n",
    "direct channel acknowledgement import",
)
replace_once(
    channel_vm,
    """    suspend fun ackMessage(messageId: String) {
        ackChannel(channel?.id ?: return, messageId)
    }
""",
    """    suspend fun ackMessage(messageId: String) {
        StoatAPI.unreads.markAsRead(channel?.id ?: return, messageId)
    }
""",
    "route scroll acknowledgements through coalescer",
)
replace_once(
    channel_vm,
    """                    ackChannel(expectedChannelId, messageId)
""",
    """                    StoatAPI.unreads.markAsRead(expectedChannelId, messageId)
""",
    "route realtime incoming acknowledgements through coalescer",
)

print("All Duper read acknowledgements now debounce per channel, preserving immediate local state.")

# A few earlier Duper feature overlays add message-send paths after the first
# read-receipt replacement. Route those paths through the same channel debounce
# before the direct ackChannel import is removed.
channel_path = ROOT / channel_vm
channel_source = channel_path.read_text(encoding="utf-8")
channel_source = channel_source.replace(
    "ackChannel(expectedChannelId, it)",
    "StoatAPI.unreads.markAsRead(expectedChannelId, it)",
)
channel_source = channel_source.replace(
    "ackChannel(targetChannelId, messageId)",
    "StoatAPI.unreads.markAsRead(targetChannelId, messageId)",
)
if "ackChannel(" in channel_source:
    raise SystemExit("A direct ackChannel call remains in ChannelScreenViewModel; refusing to remove its import.")
channel_path.write_text(channel_source, encoding="utf-8")
