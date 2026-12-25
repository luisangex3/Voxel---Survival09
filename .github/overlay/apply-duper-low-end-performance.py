from pathlib import Path
import re

ROOT = Path("for-android")


def read(relative_path: str) -> str:
    return (ROOT / relative_path).read_text(encoding="utf-8")


def write(relative_path: str, source: str) -> None:
    (ROOT / relative_path).write_text(source, encoding="utf-8")


def replace_once(relative_path: str, old: str, new: str, label: str) -> None:
    source = read(relative_path)
    if new and new in source:
        return
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"Expected one patch point for {label} in {relative_path}, found {count}.")
    write(relative_path, source.replace(old, new, 1))


def remove_if_present(relative_path: str, old: str, label: str) -> None:
    source = read(relative_path)
    count = source.count(old)
    if count == 0:
        return
    if count != 1:
        raise SystemExit(f"Expected one removal point for {label} in {relative_path}, found {count}.")
    write(relative_path, source.replace(old, "", 1))


def add_import(relative_path: str, package_line: str, import_line: str) -> None:
    source = read(relative_path)
    if import_line in source:
        return
    if package_line not in source:
        raise SystemExit(f"Could not add import {import_line.strip()} to {relative_path}.")
    write(relative_path, source.replace(package_line, package_line + "\n" + import_line, 1))


# A. Stop fetching thousands of members whenever a user enters or switches channels.
# Fetch the complete list only after the user starts a real @-mention query.
channel_vm = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/channel/ChannelScreenViewModel.kt"
remove_if_present(
    channel_vm,
    "import chat.stoat.api.routes.server.fetchMembers\n",
    "eager full member-list import",
)
remove_if_present(
    channel_vm,
    """        val memberServerId = this.channelServerId
        if (memberServerId != null && !StoatAPI.members.hasCompleteMemberList(memberServerId)) {
            viewModelScope.launch {
                try {
                    fetchMembers(memberServerId, includeOffline = true)
                } catch (e: CancellationException) {
                    throw e
                } catch (e: Exception) {
                    Logger.withTag("ChannelScreenViewModel").w(e) {
                        "Could not preload the full member list for $memberServerId"
                    }
                }
            }
        }
""",
    "full member-list preload on every channel switch",
)

field = "shared/src/commonMain/kotlin/chat/stoat/composables/chat/MessageField.kt"
add_import(field, "package chat.stoat.composables.chat\n", "import chat.stoat.api.StoatAPI\n")
add_import(field, "package chat.stoat.composables.chat\n", "import chat.stoat.api.routes.server.fetchMembers\n")
add_import(field, "package chat.stoat.composables.chat\n", "import chat.stoat.internals.DuperPerformanceSettings\n")
add_import(field, "package chat.stoat.composables.chat\n", "import kotlin.coroutines.cancellation.CancellationException\n")

replace_once(
    field,
    """    val autocompleteSuggestions = remember { mutableStateListOf<AutocompleteSuggestion>() }
    val autocompleteSuggestionState = rememberLazyListState()
""",
    """    val autocompleteSuggestions = remember { mutableStateListOf<AutocompleteSuggestion>() }
    val autocompleteSuggestionState = rememberLazyListState()
    var memberFetchInProgress by remember(serverId) { mutableStateOf(false) }
    val latestChannelId by rememberUpdatedState(channelId)
    val latestServerId by rememberUpdatedState(serverId)
""",
    "remember lazy member lookup state",
)

# Locate the @ branch by stable Kotlin branch labels. Earlier overlays can
# adjust formatting inside this branch; replacing by markers avoids brittle
# full-block matching which otherwise stops the APK build.
source = read(field)
at_marker = "lastWord.startsWith('@') -> {"
channel_marker = "lastWord.startsWith('#') -> {"
at_count = source.count(at_marker)
channel_count = source.count(channel_marker)
if at_count != 1 or channel_count != 1:
    raise SystemExit(
        f"Expected one @ and one # autocomplete branch in {field}; "
        f"found @={at_count}, #={channel_count}."
    )
at_pos = source.index(at_marker)
channel_pos = source.index(channel_marker, at_pos)
branch_start = source.rfind("\n", 0, at_pos) + 1
branch_end = source.rfind("\n", 0, channel_pos) + 1
indent = source[branch_start:at_pos]
new_mention_branch = """lastWord.startsWith('@') -> {
    if (channelId != null && serverId != null) {
        val query = lastWord.substring(1)
        autocompleteSuggestions.addAll(
            Autocomplete.userOrRole(channelId, serverId, query)
        )

        // Do not download a full server member list during channel entry.
        // Load it only when the user actively searches for @ mentions.
        if (
            query.length >= 2 &&
            !StoatAPI.members.hasCompleteMemberList(serverId) &&
            !memberFetchInProgress
        ) {
            memberFetchInProgress = true
            val requestedChannel = channelId
            val requestedServer = serverId
            scope.launch {
                try {
                    fetchMembers(requestedServer, includeOffline = true)
                } catch (e: CancellationException) {
                    throw e
                } catch (_: Exception) {
                    // Keep cached suggestions if the network is unavailable.
                } finally {
                    memberFetchInProgress = false
                }

                val currentWord = textFieldState.lastWord()
                if (
                    latestChannelId == requestedChannel &&
                    latestServerId == requestedServer &&
                    currentWord?.startsWith('@') == true &&
                    textFieldState.selection.min == textFieldState.selection.max
                ) {
                    autocompleteSuggestions.clear()
                    autocompleteSuggestions.addAll(
                        Autocomplete.userOrRole(
                            requestedChannel,
                            requestedServer,
                            currentWord.substring(1),
                        )
                    )
                }
            }
        }
    }
}
"""
replacement_block = "\n".join(
    indent + line if line else ""
    for line in new_mention_branch.splitlines()
) + "\n\n"
write(field, source[:branch_start] + replacement_block + source[branch_end:])


# B. Detect constrained Android phones once at startup and let chat surfaces
# disable expensive blur/item transitions only on those devices.
performance_settings = ROOT / "shared/src/commonMain/kotlin/chat/stoat/internals/DuperPerformanceSettings.kt"
performance_source = """package chat.stoat.internals

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue

object DuperPerformanceSettings {
    var isLowEndDevice by mutableStateOf(false)
        private set

    fun updateLowEndDevice(value: Boolean) {
        isLowEndDevice = value
    }
}
"""
if performance_settings.exists():
    if performance_settings.read_text(encoding="utf-8") != performance_source:
        raise SystemExit("DuperPerformanceSettings already exists with unexpected content.")
else:
    performance_settings.parent.mkdir(parents=True, exist_ok=True)
    performance_settings.write_text(performance_source, encoding="utf-8")

activity = "app/src/main/java/chat/stoat/activities/MainActivity.kt"
add_import(activity, "package chat.stoat.activities\n", "import android.app.ActivityManager")
add_import(activity, "package chat.stoat.activities\n", "import chat.stoat.internals.DuperPerformanceSettings")
activity_source = read(activity)
if "DuperPerformanceSettings.updateLowEndDevice(" not in activity_source:
    method_start = activity_source.find("override fun onCreate(")
    if method_start < 0:
        raise SystemExit("Could not find MainActivity.onCreate for low-memory device detection.")
    method_end = activity_source.find("\\n    override fun ", method_start + 1)
    if method_end < 0:
        method_end = len(activity_source)
    method_source = activity_source[method_start:method_end]
    super_match = re.search(r"(?m)^(\\s*)super\\.onCreate\\([^)]*\\)\\s*$", method_source)
    if super_match is None:
        raise SystemExit("Could not find the super.onCreate call in MainActivity.")
    insertion_at = method_start + super_match.end()
    indent = super_match.group(1)
    detection = (
        "\\n\\n"
        + indent + "val activityManager = getSystemService(android.content.Context.ACTIVITY_SERVICE) as? ActivityManager\\n"
        + indent + "DuperPerformanceSettings.updateLowEndDevice(\\n"
        + indent + "    activityManager?.isLowRamDevice == true ||\\n"
        + indent + "        (activityManager?.memoryClass ?: Int.MAX_VALUE) <= 192\\n"
        + indent + ")"
    )
    write(activity, activity_source[:insertion_at] + detection + activity_source[insertion_at:])


screen = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/channel/ChannelScreen.kt"
add_import(screen, "package chat.stoat.screens.chat.views.channel\n", "import chat.stoat.internals.DuperPerformanceSettings")
replace_once(
    screen,
    "    val messageComposerBlurEnabled = LoadedSettings.messageComposerBlurEnabled\n",
    "    val messageComposerBlurEnabled = LoadedSettings.messageComposerBlurEnabled && !DuperPerformanceSettings.isLowEndDevice\n",
    "disable expensive composer blur on constrained devices",
)
replace_once(
    screen,
    "    val liquidGlassMessageField = Experiments.liquidGlassMessageField.isEnabled\n",
    "    val liquidGlassMessageField = Experiments.liquidGlassMessageField.isEnabled && !DuperPerformanceSettings.isLowEndDevice\n",
    "disable liquid glass blur on constrained devices",
)
replace_once(
    screen,
    "            tween(durationMillis = 400, easing = EaseOutExpo)\n",
    "            tween(durationMillis = if (DuperPerformanceSettings.isLowEndDevice) 170 else 400, easing = EaseOutExpo)\n",
    "shorten scroll control animation on constrained devices",
)
replace_once(
    screen,
    "                                            animationSpec = tween(durationMillis = 500),\n",
    "                                            animationSpec = tween(durationMillis = if (DuperPerformanceSettings.isLowEndDevice) 180 else 500),\n",
    "shorten message highlight animation on constrained devices",
)

# C. Shorter transitions and no per-chip item animation on low-memory phones.
add_import(field, "package chat.stoat.composables.chat\n", "import chat.stoat.internals.DuperPerformanceSettings")
replace_once(
    field,
    "            enter = expandIn(initialSize = { full ->\n",
    """            enter = if (DuperPerformanceSettings.isLowEndDevice) {
                fadeIn(animationSpec = tween(durationMillis = 90))
            } else expandIn(initialSize = { full ->
""",
    "use lightweight autocomplete entrance on constrained devices",
)
replace_once(
    field,
    """            exit = shrinkOut(targetSize = { full ->
                IntSize(
                    full.width,
                    0
                )
            })
""",
    """            exit = if (DuperPerformanceSettings.isLowEndDevice) {
                fadeOut(animationSpec = tween(durationMillis = 90))
            } else shrinkOut(targetSize = { full ->
                IntSize(
                    full.width,
                    0
                )
            })
""",
    "use lightweight autocomplete exit on constrained devices",
)
replace_once(
    field,
    ".shadow(4.dp, messageFieldShape, clip = false)",
    ".shadow(if (DuperPerformanceSettings.isLowEndDevice) 1.dp else 4.dp, messageFieldShape, clip = false)",
    "reduce composer shadow cost on constrained devices",
)

field_source = read(field)
animate_item_pattern = re.compile(r"Modifier(?P<space>\s*)\.animateItem\(\)")
field_source, animate_item_count = animate_item_pattern.subn(
    lambda match: "if (DuperPerformanceSettings.isLowEndDevice) Modifier else Modifier"
    + match.group("space") + ".animateItem()",
    field_source,
)
if animate_item_count < 4:
    raise SystemExit(f"Expected several autocomplete item animations, found {animate_item_count}.")
write(field, field_source)

field_source = read(field)
field_source, transition_count = re.subn(
    r"transitionSpec = \{ StoatTweenDp \}",
    "transitionSpec = { if (DuperPerformanceSettings.isLowEndDevice) tween(durationMillis = 150) else StoatTweenDp }",
    field_source,
)
if transition_count != 2:
    raise SystemExit(f"Expected two send-button transitions, found {transition_count}.")
write(field, field_source)

print(
    "Duper low-end mode applied: no eager member preload, lazy @ lookup, reduced blur "
    "and lighter chat/composer animations."
)
