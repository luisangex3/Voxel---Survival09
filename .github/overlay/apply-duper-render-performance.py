from __future__ import annotations

from pathlib import Path

ROOT = Path("for-android")


def read(relative_path: str) -> str:
    return (ROOT / relative_path).read_text(encoding="utf-8")


def write(relative_path: str, content: str) -> None:
    path = ROOT / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def replace_once(relative_path: str, old: str, new: str, label: str) -> None:
    source = read(relative_path)
    if new in source:
        return
    count = source.count(old)
    if count != 1:
        raise SystemExit(
            f"Expected exactly one patch point for {label} in {relative_path}, found {count}."
        )
    write(relative_path, source.replace(old, new, 1))


def add_import(relative_path: str, import_line: str) -> None:
    source = read(relative_path)
    if import_line in source:
        return
    package_end = source.find("\n\n")
    if package_end < 0 or not source.startswith("package "):
        raise SystemExit(f"Could not locate package header in {relative_path}.")
    source = source[:package_end] + "\n" + import_line + source[package_end:]
    write(relative_path, source)


# Use a linear normalization fast path when the current message window is
# already in descending ULID order. Only sort after an actually out-of-order
# page (for example, a jump query); realtime inserts and older-page appends
# retain the existing order and avoid a repeated O(n log n) sort.
window_file = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/channel/MessageWindow.kt"
replace_once(
    window_file,
    """internal fun <T> normalizeByUlid(
    values: Iterable<T>,
    idOf: (T) -> String?,
): List<T> = values
    .mapNotNull { value -> idOf(value)?.let { id -> id to value } }
    .distinctBy { (id) -> id }
    .sortedByDescending { (id) -> id }
    .map { (_, value) -> value }
""",
    """internal fun <T> normalizeByUlid(
    values: Iterable<T>,
    idOf: (T) -> String?,
): List<T> {
    val seen = HashSet<String>()
    val normalized = ArrayList<Pair<String, T>>()
    var previousId: String? = null
    var alreadyDescending = true

    for (value in values) {
        val id = idOf(value) ?: continue
        if (!seen.add(id)) continue

        val previous = previousId
        if (previous != null && id > previous) {
            alreadyDescending = false
        }
        normalized.add(id to value)
        previousId = id
    }

    if (!alreadyDescending) {
        normalized.sortByDescending { it.first }
    }
    return normalized.map { it.second }
}
""",
    "skip ULID sorting for already ordered history pages",
)

# ---------------------------------------------------------------------------
# 1. Compute the smallest contiguous edit needed to turn the existing message
#    list into its updated version. Typical realtime sends change only the first
#    one or two rows; older-page loads append rows; edits/reactions replace one
#    row. This avoids clearing and repopulating hundreds of visible message
#    entries for every socket event.
# ---------------------------------------------------------------------------
window_file = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/channel/MessageWindow.kt"
window_source = read(window_file)
helper = """
internal data class MinimalListPatch(
    val prefixLength: Int,
    val oldEndExclusive: Int,
    val newEndExclusive: Int,
) {
    val isEmpty: Boolean
        get() = prefixLength == oldEndExclusive && prefixLength == newEndExclusive
}

internal fun <T> calculateMinimalListPatch(
    oldItems: List<T>,
    newItems: List<T>,
): MinimalListPatch {
    val sharedLimit = minOf(oldItems.size, newItems.size)
    var prefix = 0
    while (prefix < sharedLimit && oldItems[prefix] == newItems[prefix]) {
        prefix++
    }

    var suffix = 0
    while (
        suffix < oldItems.size - prefix &&
        suffix < newItems.size - prefix &&
        oldItems[oldItems.lastIndex - suffix] == newItems[newItems.lastIndex - suffix]
    ) {
        suffix++
    }

    return MinimalListPatch(
        prefixLength = prefix,
        oldEndExclusive = oldItems.size - suffix,
        newEndExclusive = newItems.size - suffix,
    )
}
"""
if "internal data class MinimalListPatch(" not in window_source:
    window_source = window_source.rstrip() + "\n\n" + helper.strip() + "\n"
    write(window_file, window_source)

test_file = "app/src/test/java/chat/stoat/screens/chat/views/channel/MessageWindowTest.kt"
test_source = read(test_file)
tests = """
    @Test
    fun minimalPatchAppendsOlderHistoryWithoutReplacingExistingRows() {
        val oldItems = listOf("newest", "middle", "oldest")
        val newItems = oldItems + listOf("older-1", "older-2")

        assertEquals(
            MinimalListPatch(prefixLength = 3, oldEndExclusive = 3, newEndExclusive = 5),
            calculateMinimalListPatch(oldItems, newItems),
        )
    }

    @Test
    fun minimalPatchPrependsRealtimeMessagesAndPreservesTheExistingTail() {
        val oldItems = listOf("newest", "middle", "oldest")
        val newItems = listOf("live-2", "live-1") + oldItems

        assertEquals(
            MinimalListPatch(prefixLength = 0, oldEndExclusive = 0, newEndExclusive = 2),
            calculateMinimalListPatch(oldItems, newItems),
        )
    }

    @Test
    fun minimalPatchReplacesOnlyAnEditedMessage() {
        val oldItems = listOf("newest", "middle", "oldest")
        val newItems = listOf("newest", "middle-edited", "oldest")

        assertEquals(
            MinimalListPatch(prefixLength = 1, oldEndExclusive = 2, newEndExclusive = 2),
            calculateMinimalListPatch(oldItems, newItems),
        )
    }

    @Test
    fun minimalPatchDoesNothingWhenTheMessageWindowIsUnchanged() {
        val items = listOf("newest", "middle", "oldest")

        assertEquals(
            MinimalListPatch(prefixLength = 3, oldEndExclusive = 3, newEndExclusive = 3),
            calculateMinimalListPatch(items, items),
        )
    }
"""
if "minimalPatchAppendsOlderHistoryWithoutReplacingExistingRows" not in test_source:
    marker = "\n    private fun id(value: Int): String"
    if test_source.count(marker) != 1:
        raise SystemExit("Could not find the MessageWindowTest insertion point.")
    test_source = test_source.replace(marker, "\n" + tests + marker, 1)
    write(test_file, test_source)

# The app module's JVM unit tests consume these pure helpers from the
# shared module. Kotlin internal visibility is module-scoped, so expose only
# this small deterministic helper API to let the regression tests compile.
visibility_targets = [
    ("internal data class NearbyBoundaries(", "public data class NearbyBoundaries("),
    ("internal fun <T> normalizeByUlid(", "public fun <T> normalizeByUlid("),
    ("internal fun calculateNearbyBoundaries(", "public fun calculateNearbyBoundaries("),
    ("internal data class MinimalListPatch(", "public data class MinimalListPatch("),
    ("internal fun <T> calculateMinimalListPatch(", "public fun <T> calculateMinimalListPatch("),
]
visibility_source = read(window_file)
for internal_decl, public_decl in visibility_targets:
    if public_decl in visibility_source:
        continue
    if visibility_source.count(internal_decl) != 1:
        raise SystemExit(f"Could not expose shared test helper: {internal_decl}")
    visibility_source = visibility_source.replace(internal_decl, public_decl, 1)
write(window_file, visibility_source)

# Parse the optimistic outgoing message and edited-message Markdown off the
# main thread too. The page loader and new-message path already do this; leaving
# these two paths synchronous made long edits/sends cause a visible frame hitch.
vm_file = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/channel/ChannelScreenViewModel.kt"
vm_source = read(vm_file)
plain_optimistic_parse = "val ast = parseAst(content)"
background_optimistic_parse = "val ast = withContext(Dispatchers.Default) { parseAst(content) }"
if plain_optimistic_parse in vm_source:
    vm_source = vm_source.replace(plain_optimistic_parse, background_optimistic_parse, 1)
    write(vm_file, vm_source)
elif background_optimistic_parse not in vm_source:
    raise SystemExit("Could not find the optimistic-message Markdown parse site.")
replace_once(
    vm_file,
    """                        val updatedAst = if (messageFrame.content != null) {
                            parseAst(currentMessage.message.mergeWithPartial(messageFrame).content)
                        } else {
                            null
                        }
""",
    """                        val updatedAst = if (messageFrame.content != null) {
                            withContext(Dispatchers.Default) {
                                parseAst(currentMessage.message.mergeWithPartial(messageFrame).content)
                            }
                        } else {
                            null
                        }
""",
    "parse edited message Markdown away from the UI thread",
)

# ---------------------------------------------------------------------------
# 2. Make updateItems a no-op for unchanged results, remove an unnecessary
#    SnapshotStateList allocation, calculate time-zone/message-date data once
#    per update, and commit only the changed list range in one Compose snapshot.
# ---------------------------------------------------------------------------
vm_file = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/channel/ChannelScreenViewModel.kt"
add_import(vm_file, "import androidx.compose.runtime.snapshots.Snapshot")

replace_once(
    vm_file,
    """        val newItems = transform(items.toList())
        // Spec https://wiki.rvlt.gg/index.php/Text_Channel_(UI)#Message_Grouping_Algorithm
        val innerItems = normalizeByUlid(newItems) { it.messageIdOrNull() }.toMutableStateList()
""",
    """        val currentItems = items.toList()
        val newItems = transform(currentItems)
        if (newItems == currentItems) return

        // Spec https://wiki.rvlt.gg/index.php/Text_Channel_(UI)#Message_Grouping_Algorithm
        // Keep this as a normal list: a second SnapshotStateList here adds state
        // tracking without providing any benefit to the grouping pass.
        val innerItems = normalizeByUlid(newItems) { it.messageIdOrNull() }
""",
    "short-circuit no-op list updates and avoid a temporary snapshot list",
)

replace_once(
    vm_file,
    """        // Let L be the list of messages ordered from newest to oldest
        val allItemsThatAreMessages =
            innerItems.filterIsInstance<ChannelScreenItem.RegularMessage>()
        // Let E be the list of elements to be rendered
        val allItems = innerItems

        val groupedItems = mutableListOf<ChannelScreenItem>()
""",
    """        // The list is ordered from newest to oldest. Resolve the local time
        // zone and ULID timestamps once per update rather than repeatedly doing
        // that work for both sides of every adjacent-message comparison.
        val allItems = innerItems
        val localTimeZone = TimeZone.currentSystemDefault()
        val messageTimestamps = allItems.map { item ->
            when (item) {
                is ChannelScreenItem.RegularMessage -> item.message.id
                is ChannelScreenItem.SystemMessage -> item.message.id
                else -> null
            }?.let(ULID::asTimestamp)
        }
        val messageLocalDates = messageTimestamps.map { timestamp ->
            timestamp?.let { Instant.fromEpochMilliseconds(it).toLocalDateTime(localTimeZone).date }
        }

        val groupedItems = ArrayList<ChannelScreenItem>(allItems.size + 8)
""",
    "precompute adjacent-message grouping metadata",
)

replace_once(
    vm_file,
    """                val adate = message?.id?.let { ULID.asTimestamp(it) }?.let {
                    Instant.fromEpochMilliseconds(it)
                }
                val bdate = (next as? ChannelScreenItem.RegularMessage)?.message?.id?.let {
                    ULID.asTimestamp(it)
                }?.let {
                    Instant.fromEpochMilliseconds(it)
                }
""",
    """                val adate = messageTimestamps[index]?.let {
                    Instant.fromEpochMilliseconds(it)
                }
                val bdate = if (next is ChannelScreenItem.RegularMessage) {
                    messageTimestamps.getOrNull(index + 1)?.let {
                        Instant.fromEpochMilliseconds(it)
                    }
                } else {
                    null
                }
""",
    "reuse precomputed message timestamps",
)

replace_once(
    vm_file,
    """                if (adate != null && bdate != null) {
                    // If adate and bdate are not the same day:
                    val zone = TimeZone.currentSystemDefault()
                    val adateLocal = adate.toLocalDateTime(zone).date
                    val bdateLocal = bdate.toLocalDateTime(zone).date
                    if (adateLocal != bdateLocal) {
                        // Let date be adate
                        date = adate
                    }
                }
""",
    """                if (
                    adate != null &&
                    bdate != null &&
                    messageLocalDates[index] != messageLocalDates.getOrNull(index + 1)
                ) {
                    // Let date be adate.
                    date = adate
                }
""",
    "reuse precomputed local calendar dates",
)

replace_once(
    vm_file,
    """        items.clear()
        items.addAll(groupedItems.fastDistinctBy {
            when (it) {
                is ChannelScreenItem.RegularMessage -> it.message.id
                is ChannelScreenItem.SystemMessage -> it.message.id
                is ChannelScreenItem.DateDivider -> it.instant.toString()
                else -> it.toString() // Fallback for other item types
            }
        })
""",
    """        val nextItems = groupedItems.fastDistinctBy {
            when (it) {
                is ChannelScreenItem.RegularMessage -> it.message.id
                is ChannelScreenItem.SystemMessage -> it.message.id
                is ChannelScreenItem.DateDivider -> it.instant.toString()
                else -> it.toString() // Fallback for other item types
            }
        }

        val patch = calculateMinimalListPatch(currentItems, nextItems)
        if (patch.isEmpty) return

        // One atomic snapshot keeps scroll observers from seeing a transient
        // empty list. Only the changed middle range is replaced; the shared
        // prefix and suffix retain their existing Compose item identities.
        Snapshot.withMutableSnapshot {
            for (index in patch.oldEndExclusive - 1 downTo patch.prefixLength) {
                items.removeAt(index)
            }
            if (patch.newEndExclusive > patch.prefixLength) {
                items.addAll(
                    patch.prefixLength,
                    nextItems.subList(patch.prefixLength, patch.newEndExclusive),
                )
            }
        }
""",
    "apply only the changed message-list range atomically",
)


# Start fetching the next history page earlier than the last few visible rows.
# This gives the network and background Markdown parser time to prepare the
# next chunk before a fast upward fling reaches the edge of the list.
channel_screen = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/channel/ChannelScreen.kt"
replace_once(
    channel_screen,
    "            val buffer = 6\n",
    "            val buffer = if (DuperPerformanceSettings.isLowEndDevice) 18 else 12\n",
    "prefetch older messages before the viewport reaches the history edge",
)

print(
    "Duper render performance applied: no-op updates short-circuit, grouping metadata is "
    "precomputed, and Compose message rows receive minimal atomic list patches."
)
