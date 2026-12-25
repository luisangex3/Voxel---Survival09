from pathlib import Path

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
        raise SystemExit(
            f"Expected one patch point for {label} in {relative_path}, found {count}."
        )
    write(relative_path, source.replace(old, new, 1))


def add_import(relative_path: str, package_line: str, import_line: str) -> None:
    source = read(relative_path)
    if import_line in source:
        return
    if package_line not in source:
        raise SystemExit(f"Could not add {import_line.strip()} to {relative_path}.")
    write(relative_path, source.replace(package_line, package_line + "\n" + import_line, 1))


# Add safe DataStore key enumeration and prefix deletion for Duper's message cache.
kv_file = "core/api/src/commonMain/kotlin/chat/stoat/persistence/KVStorage.kt"
replace_once(
    kv_file,
    """    suspend fun remove(key: String) {
        dataStore.edit { preferences ->
            preferences.remove(stringPreferencesKey(key))
        }
    }
""",
    """    suspend fun remove(key: String) {
        dataStore.edit { preferences ->
            preferences.remove(stringPreferencesKey(key))
        }
    }

    suspend fun keysWithPrefix(prefix: String): List<String> {
        return dataStore.data.firstOrNull()
            ?.asMap()
            ?.keys
            ?.map { it.name }
            ?.filter { it.startsWith(prefix) }
            .orEmpty()
    }

    suspend fun removeByPrefix(prefix: String) {
        dataStore.edit { preferences ->
            val keys = preferences.asMap().keys.filter { it.name.startsWith(prefix) }
            keys.forEach { key ->
                @Suppress("UNCHECKED_CAST")
                preferences.remove(key as Preferences.Key<Any>)
            }
        }
    }
""",
    "add bounded DataStore cache cleanup helpers",
)


# Keep only the 20 most recently used channel caches. Each channel holds at most
# 50 messages; the in-memory cache is independently bounded by the other overlays.
channel_file = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/channel/ChannelScreenViewModel.kt"
replace_once(
    channel_file,
    """        private const val PERSISTENT_MESSAGE_CACHE_SIZE = 50
        private const val PERSISTENT_MESSAGE_CACHE_TTL_MS = 180_000L
""",
    """        private const val PERSISTENT_MESSAGE_CACHE_SIZE = 50
        private const val PERSISTENT_MESSAGE_CACHE_MAX_CHANNELS = 20
        private const val PERSISTENT_MESSAGE_CACHE_TTL_MS = 180_000L
""",
    "cap persistent message cache channel count",
)

old_persist_tail = """            kvStorage.set(
                key,
                StoatJson.encodeToString(ListSerializer(Message.serializer()), merged),
            )
"""
new_persist_tail = """            kvStorage.set(
                key,
                StoatJson.encodeToString(ListSerializer(Message.serializer()), merged),
            )

            val indexKey = "messageCache/_channels"
            val indexedChannels = kvStorage.get(indexKey)
                ?.split(',')
                ?.filter(String::isNotBlank)
                ?: kvStorage.keysWithPrefix("messageCache/")
                    .map { it.removePrefix("messageCache/") }
                    .filter { it.isNotBlank() && it != "_channels" }

            val orderedChannels = (listOf(targetChannelId) + indexedChannels.filterNot {
                it == targetChannelId
            }).distinct()
            val retainedChannels = orderedChannels.take(PERSISTENT_MESSAGE_CACHE_MAX_CHANNELS)
            orderedChannels.drop(PERSISTENT_MESSAGE_CACHE_MAX_CHANNELS).forEach { staleChannelId ->
                kvStorage.remove("messageCache/$staleChannelId")
                kvStorage.remove("messageCacheUpdated/$staleChannelId")
            }
            kvStorage.set(indexKey, retainedChannels.joinToString(","))
"""
replace_once(
    channel_file,
    old_persist_tail,
    new_persist_tail,
    "evict old channel caches after saving recent messages",
)


# Revoke this device's session before local logout when possible. A slow/offline
# network never traps the user on the logout screen; cleanup always continues.
settings = "shared/src/commonMain/kotlin/chat/stoat/screens/settings/SettingsScreen.kt"
add_import(settings, "package chat.stoat.screens.settings\n", "import androidx.lifecycle.viewModelScope")
add_import(settings, "package chat.stoat.screens.settings\n", "import chat.stoat.api.routes.auth.logoutSessionById")
replace_once(
    settings,
    "import kotlinx.coroutines.runBlocking\n",
    "import kotlinx.coroutines.launch\n"
    "import kotlinx.coroutines.withTimeoutOrNull\n",
    "make Settings logout asynchronous and bounded",
)
replace_once(
    settings,
    """internal suspend fun clearCurrentSession(kvStorage: KVStorage) {
    kvStorage.remove("sessionToken")
    kvStorage.remove("selfId")
    kvStorage.remove("selfName")
    kvStorage.remove("selfAvatarUrl")
    LoadedSettings.reset()
    StoatAPI.logout()
}

class SettingsScreenViewModel(
    private val kvStorage: KVStorage
) : ViewModel() {
    fun logout() {
        runBlocking { clearCurrentSession(kvStorage) }
    }
}
""",
    """internal suspend fun clearCurrentSession(kvStorage: KVStorage) {
    val currentSessionId = kvStorage.get("sessionId")
    if (!currentSessionId.isNullOrBlank()) {
        withTimeoutOrNull(1_200L) {
            runCatching { logoutSessionById(currentSessionId) }
        }
    }

    // This is a device-local cache, not the shared server conversation history.
    kvStorage.removeByPrefix("messageCache")
    kvStorage.remove("sessionToken")
    kvStorage.remove("sessionId")
    kvStorage.remove("selfId")
    kvStorage.remove("selfName")
    kvStorage.remove("selfAvatarUrl")
    LoadedSettings.reset()
    StoatAPI.logout()
}

class SettingsScreenViewModel(
    private val kvStorage: KVStorage
) : ViewModel() {
    fun logout(onComplete: () -> Unit) {
        viewModelScope.launch {
            clearCurrentSession(kvStorage)
            onComplete()
        }
    }
}
""",
    "revoke current session and clear local message cache on Settings logout",
)
replace_once(
    settings,
    """                            .clickable {
                                viewModel.logout()
                                navigator.resetTo(Route.Login.Greeting)
                            }
""",
    """                            .clickable {
                                viewModel.logout {
                                    navigator.resetTo(Route.Login.Greeting)
                                }
                            }
""",
    "navigate after asynchronous logout cleanup",
)


# Also harden the fallback logout used by the app entrypoint/login recovery flow.
entrypoint = "shared/src/commonMain/kotlin/chat/stoat/AppEntrypointViewModel.kt"
add_import(entrypoint, "package chat.stoat\n", "import chat.stoat.api.routes.auth.logoutSessionById")
add_import(entrypoint, "package chat.stoat\n", "import kotlinx.coroutines.withTimeoutOrNull")
replace_once(
    entrypoint,
    """    fun logOut() {
        viewModelScope.launch {
            kvStorage.remove("sessionToken")
            kvStorage.remove("sessionId")
            kvStorage.remove("selfId")
            kvStorage.remove("selfName")
            kvStorage.remove("selfAvatarUrl")
            startWithDestination(Route.Login.Greeting)
        }
    }
""",
    """    fun logOut() {
        viewModelScope.launch {
            val currentSessionId = kvStorage.get("sessionId")
            if (!currentSessionId.isNullOrBlank()) {
                withTimeoutOrNull(1_200L) {
                    runCatching { logoutSessionById(currentSessionId) }
                }
            }

            kvStorage.removeByPrefix("messageCache")
            kvStorage.remove("sessionToken")
            kvStorage.remove("sessionId")
            kvStorage.remove("selfId")
            kvStorage.remove("selfName")
            kvStorage.remove("selfAvatarUrl")
            StoatAPI.logout()
            startWithDestination(Route.Login.Greeting)
        }
    }
""",
    "revoke session and purge device-local message cache in fallback logout",
)

print("Duper logout now revokes the current session, clears local message caches, and caps persistent channel history.")
