from __future__ import annotations

from pathlib import Path
import re
import shutil
import subprocess
import textwrap

ROOT = Path(".")
ANDROID = ROOT / "for-android"

def read(path: str) -> str:
    p = ANDROID / path
    return p.read_text(encoding="utf-8")

def write(path: str, content: str) -> None:
    p = ANDROID / path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")

def replace_once(path: str, old: str, new: str, label: str) -> None:
    source = read(path)
    if new in source:
        return
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected one match in {path}, found {count}")
    write(path, source.replace(old, new, 1))

def add_import(path: str, import_line: str) -> None:
    source = read(path)
    if import_line in source:
        return
    package_end = source.find("\n\n")
    if package_end < 0:
        raise SystemExit(f"Could not locate package header in {path}")
    source = source[:package_end] + "\n" + import_line + source[package_end:]
    write(path, source)

# 1) Old synced accounts often arrive with "None", which disables swipe reply.
#    Keep double-tap as the explicit alternative; migrate every other value to swipe.
loaded = "core/api/src/commonMain/kotlin/chat/stoat/api/settings/LoadedSettings.kt"
replace_once(
    loaded,
    """        this.messageReplyStyle =
            settings.android.messageReplyStyle?.let { MessageReplyStyle.valueOf(it) }
                ?: MessageReplyStyle.SwipeFromEnd
""",
    """        this.messageReplyStyle = when (settings.android.messageReplyStyle) {
            MessageReplyStyle.DoubleTap.name -> MessageReplyStyle.DoubleTap
            else -> MessageReplyStyle.SwipeFromEnd
        }
""",
    "migrate old reply-style settings to swipe-to-reply",
)

synced = "core/api/src/commonMain/kotlin/chat/stoat/api/settings/SyncedSettings.kt"
synced_source = read(synced)
if 'messageReplyStyle = "SwipeFromEnd"' not in synced_source:
    count = synced_source.count('messageReplyStyle = "None"')
    if count != 2:
        raise SystemExit(f"Expected two default reply-style values in {synced}, found {count}")
    synced_source = synced_source.replace('messageReplyStyle = "None"', 'messageReplyStyle = "SwipeFromEnd"')
    write(synced, synced_source)

chat_settings = "shared/src/commonMain/kotlin/chat/stoat/screens/settings/ChatSettingsScreen.kt"
chat_source = read(chat_settings)
none_option = """                RadioItem(
                    selected = LoadedSettings.messageReplyStyle == MessageReplyStyle.None,
                    onClick = { viewModel.updateMessageReplyStyle(MessageReplyStyle.None) },
                    label = { Text(text = stringResource(Res.string.settings_chat_quick_reply_none)) },
                    description = {
                        Text(text = stringResource(Res.string.settings_chat_quick_reply_none_description))
                    }
                )
"""
if none_option in chat_source:
    write(chat_settings, chat_source.replace(none_option, "", 1))

# 2) Build message grouping/deduplication off the UI thread. Serialize updates
#    so realtime edits, reactions, pagination, and optimistic sends cannot race.
vm = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/channel/ChannelScreenViewModel.kt"
add_import(vm, "import kotlinx.coroutines.sync.Mutex")
add_import(vm, "import kotlinx.coroutines.sync.withLock")
vm_source = read(vm)
if "private val itemsUpdateMutex = Mutex()" not in vm_source:
    needle = "    private val typingExpiryJobs = mutableMapOf<String, Job>()\n"
    if vm_source.count(needle) != 1:
        raise SystemExit("Could not locate ChannelScreenViewModel state fields for update mutex")
    vm_source = vm_source.replace(
        needle,
        needle + "    private val itemsUpdateMutex = Mutex()\n",
        1,
    )

if "private suspend fun updateItems(" not in vm_source:
    vm_source = vm_source.replace("    private fun updateItems(\n", "    private suspend fun updateItems(\n", 1)
    method_start = vm_source.index("    private suspend fun updateItems(")
    prep_start = vm_source.index(
        "        val innerItems = normalizeByUlid(newItems) { it.messageIdOrNull() }",
        method_start,
    )
    early_return = vm_source.index("        if (patch.isEmpty) return", prep_start)
    block = vm_source[prep_start:early_return]
    block = block.replace(
        '                Logger.withTag("ChannelScreenViewModel").d("Non-regular message: $m. Skipping grouping.")\n',
        "",
    )
    block = textwrap.indent(block, "        ")
    prelude_start = vm_source.index("    ) {\n", method_start) + len("    ) {\n")
    prelude_end = prep_start
    new_prelude = """        itemsUpdateMutex.withLock {
            if (expectedChannelId == null || expectedChannelId != channelId) return@withLock
            val currentItems = items.toList()
            val newItems = transform(currentItems)
            if (newItems == currentItems) return@withLock

            val prepared = withContext(Dispatchers.Default) {
"""
    new_block = new_prelude + block + """                nextItems to patch
            }
            val nextItems = prepared.first
            val patch = prepared.second
            if (patch.isEmpty) return@withLock
            if (expectedChannelId != channelId) return@withLock
"""
    vm_source = vm_source[:prelude_start] + new_block + vm_source[early_return + len("        if (patch.isEmpty) return\n"):]
    end_marker = "\n    }\n\n    var showPhysicalKeyboardSpark"
    if vm_source.count(end_marker) != 1:
        raise SystemExit("Could not safely close the serialized updateItems block")
    vm_source = vm_source.replace(
        end_marker,
        "\n        }\n    }\n\n    var showPhysicalKeyboardSpark",
        1,
    )
    write(vm, vm_source)

# Load smaller chunks on constrained devices. The list remains unlimited; only
# the number of messages decoded/grouped per older-history request is reduced.
add_import(vm, "import chat.stoat.internals.DuperPerformanceSettings")
vm_source = read(vm)
page_default = "if (DuperPerformanceSettings.isLowEndDevice) 28 else 40"
if page_default not in vm_source:
    signature = re.compile(r"(?m)^(\s*fun loadOlder\(amount: Int = )[^\n]*(\) \{)$")
    vm_source, changed = signature.subn(r"\g<1>" + page_default + r"\g<2>", vm_source, count=1)
    if changed != 1:
        raise SystemExit("Could not locate the current loadOlder default argument to tune history batch size.")
    write(vm, vm_source)

# 3) Give role icons a real touch target. Keep the popup anchored to the icon,
#    and display the full role name without another network lookup.
message = "shared/src/commonMain/kotlin/chat/stoat/composables/chat/Message.kt"
message_source = read(message)
role_marker = "                                val roleIcon = roleForMessage?.icon"
if role_marker in message_source:
    role_start = message_source.index(role_marker)
    badges_start = message_source.find("                                InlineBadges(", role_start)
    if badges_start < 0:
        raise SystemExit("Could not locate message badges after the author role icon")
    role_block = """                                val roleIcon = roleForMessage?.icon
                                val roleName = roleForMessage?.name?.takeIf { it.isNotBlank() }
                                var showRoleName by remember(roleIcon?.id, roleName) {
                                    mutableStateOf(false)
                                }
                                if (!roleName.isNullOrBlank()) {
                                    Spacer(modifier = Modifier.width(2.dp))
                                    Box(
                                        modifier = Modifier
                                            .size(36.dp)
                                            .clip(MaterialTheme.shapes.small)
                                            .clickable { showRoleName = !showRoleName },
                                        contentAlignment = Alignment.Center,
                                    ) {
                                        if (roleIcon != null) {
                                            RemoteImage(
                                                url = "$STOAT_FILES/icons/" + roleIcon.id,
                                                contentScale = ContentScale.Fit,
                                                description = roleName,
                                                modifier = Modifier.size(18.dp),
                                            )
                                        } else {
                                            Text(
                                                text = roleName.take(1).uppercase(),
                                                style = MaterialTheme.typography.labelSmall,
                                            )
                                        }
                                        DropdownMenu(
                                            expanded = showRoleName,
                                            onDismissRequest = { showRoleName = false },
                                        ) {
                                            DropdownMenuItem(
                                                text = { Text(roleName) },
                                                onClick = { showRoleName = false },
                                            )
                                        }
                                    }
                                }
"""
    if ".size(36.dp)" not in message_source[role_start:badges_start]:
        message_source = message_source[:role_start] + role_block + message_source[badges_start:]
        write(message, message_source)

# 4) Reduce background game detection and presence traffic. 120s is below the
#    server's 3-minute stale window, while halving the local UsageEvents scans.
service = "app/src/main/java/chat/stoat/platform/GameActivityService.kt"
service_source = read(service)
service_source = service_source.replace(
    "private const val POLL_INTERVAL_MS = 15_000L",
    "private const val POLL_INTERVAL_MS = 30_000L",
)
service_source = service_source.replace(
    "private const val HEARTBEAT_INTERVAL_MS = 60_000L",
    "private const val HEARTBEAT_INTERVAL_MS = 120_000L",
)
write(service, service_source)

# 5) Make the actual app label and translated UI copy say Duper. Internal
#    Kotlin package names, API paths, database identifiers, and protocol values
#    remain unchanged for compatibility.
string_roots = [
    ANDROID / "app/src/main/res",
    ANDROID / "shared/src/commonMain/composeResources",
]
string_tag = re.compile(r"(<string\b[^>]*>)(.*?)(</string>)", re.DOTALL)
brand_word = re.compile(r"\b(?:Stoat|Revolt)\b", re.IGNORECASE)
for base in string_roots:
    if not base.exists():
        continue
    for xml in base.rglob("strings.xml"):
        raw = xml.read_text(encoding="utf-8")
        updated = string_tag.sub(
            lambda m: m.group(1) + brand_word.sub("Duper", m.group(2)) + m.group(3),
            raw,
        )
        if updated != raw:
            xml.write_text(updated, encoding="utf-8")

# Replace the hard-coded desktop title and rename Gradle's visible project
# display. Preserve the old roaming-data directory to avoid losing local chats.
desktop_main = "desktop/src/main/kotlin/chat/stoat/desktop/Main.kt"
replace_once(
    desktop_main,
    'title = "Stoat"',
    'title = "Duper"',
    "desktop window title",
)
settings_gradle = ROOT / "for-android/settings.gradle.kts"
settings_source = settings_gradle.read_text(encoding="utf-8")
settings_source = settings_source.replace('rootProject.name = "Stoat"', 'rootProject.name = "Duper"')
settings_gradle.write_text(settings_source, encoding="utf-8")

# Desktop builds use the shared AppEntrypointViewModel, which now depends on
# GameActivityController. Register a safe no-op implementation on desktop.
desktop_services = "desktop/src/main/kotlin/chat/stoat/desktop/DesktopServices.kt"
desktop_source = read(desktop_services)
if "class DesktopGameActivityController" not in desktop_source:
    add_import(desktop_services, "import chat.stoat.platform.GameActivityController")
    add_import(desktop_services, "import chat.stoat.platform.GameApplication")
    add_import(desktop_services, "import kotlinx.coroutines.flow.MutableStateFlow")
    add_import(desktop_services, "import kotlinx.coroutines.flow.StateFlow")
    desktop_source = read(desktop_services) + """

class DesktopGameActivityController : GameActivityController {
    override val isSupported: Boolean = false
    private val sharing = MutableStateFlow(false)
    private val usageAccess = MutableStateFlow(false)
    private val selected = MutableStateFlow<Set<String>>(emptySet())

    override val isSharing: StateFlow<Boolean> = sharing
    override val hasUsageAccess: StateFlow<Boolean> = usageAccess
    override val selectedPackages: StateFlow<Set<String>> = selected

    override fun enableSharing() = Unit
    override fun disableSharing() = Unit
    override fun refresh() = Unit
    override suspend fun installedApplications(): List<GameApplication> = emptyList()
    override fun setApplicationTracked(packageName: String, tracked: Boolean) = Unit
}
"""
    write(desktop_services, desktop_source)

desktop_main_source = read(desktop_main)
if "single<GameActivityController>" not in desktop_main_source:
    add_import(desktop_main, "import chat.stoat.platform.GameActivityController")
    replace_once(
        desktop_main,
        "    single { kvStorage }\n",
        "    single { kvStorage }\n    single<GameActivityController> { DesktopGameActivityController() }\n",
        "register desktop game activity fallback",
    )

# 6) The login background is an oversized 3355px PNG. Convert it to a
#    1920px alpha-preserving WebP if ImageMagick is available. The Compose
#    resource symbol remains login_bg because the base filename is unchanged.
png = ANDROID / "shared/src/commonMain/composeResources/drawable/login_bg.png"
webp = png.with_suffix(".webp")
if png.exists() and not webp.exists():
    magick = shutil.which("magick") or shutil.which("convert")
    if magick:
        if Path(magick).name == "magick":
            cmd = [magick, str(png), "-resize", "1920x1340>", "-define", "webp:method=4", "-quality", "88", str(webp)]
        else:
            cmd = [magick, str(png), "-resize", "1920x1340>", "-define", "webp:method=4", "-quality", "88", str(webp)]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode == 0 and webp.is_file() and webp.stat().st_size < png.stat().st_size:
            png.unlink()
            print(f"Optimized login background: {webp.stat().st_size} bytes")
        else:
            if webp.exists():
                webp.unlink()
            print("ImageMagick WebP conversion was not usable; keeping the original PNG.")
    else:
        print("ImageMagick unavailable; keeping the original login background PNG.")

print("Duper quality overlays applied: swipe reply migration, background chat grouping, role hit target, lower idle polling, complete text branding, desktop DI, and image optimization.")
