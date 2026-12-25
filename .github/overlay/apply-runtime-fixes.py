from pathlib import Path

ROOT = Path("for-android")

def replace_once(relative_path: str, old: str, new: str) -> None:
    path = ROOT / relative_path
    source = path.read_text(encoding="utf-8")
    if new in source:
        return
    count = source.count(old)
    if count != 1:
        raise SystemExit(
            f"Expected one patch point in {relative_path}, found {count}. "
            "The Android source changed; refusing a partial patch."
        )
    path.write_text(source.replace(old, new, 1), encoding="utf-8")


def replace_all(relative_path: str, old: str, new: str, expected_count: int) -> None:
    path = ROOT / relative_path
    source = path.read_text(encoding="utf-8")
    if new in source and old not in source:
        return
    count = source.count(old)
    if count != expected_count:
        raise SystemExit(
            f"Expected {expected_count} patch points in {relative_path}, found {count}. "
            "The Android source changed; refusing a partial patch."
        )
    path.write_text(source.replace(old, new), encoding="utf-8")


def replace_block(relative_path: str, start_marker: str, end_marker: str, replacement: str) -> None:
    path = ROOT / relative_path
    source = path.read_text(encoding="utf-8")
    if replacement.rstrip() in source:
        return
    start = source.find(start_marker)
    if start < 0:
        raise SystemExit(f"Could not find block start in {relative_path}: {start_marker!r}")
    if source.find(start_marker, start + len(start_marker)) >= 0:
        raise SystemExit(f"Found multiple block starts in {relative_path}: {start_marker!r}")
    end = source.find(end_marker, start + len(start_marker))
    if end < 0:
        raise SystemExit(f"Could not find block end in {relative_path}: {end_marker!r}")
    source = source[:start] + replacement.rstrip() + source[end:]
    path.write_text(source, encoding="utf-8")


# Accept Autumn image references in both the normal object form and the
# string-ID form returned by the Duper API.
serializer_path = ROOT / "core/model/src/commonMain/kotlin/chat/stoat/core/model/schemas/FlexibleAutumnResourceSerializer.kt"
serializer_source = """package chat.stoat.core.model.schemas

import kotlinx.serialization.KSerializer
import kotlinx.serialization.SerializationException
import kotlinx.serialization.builtins.nullable
import kotlinx.serialization.descriptors.SerialDescriptor
import kotlinx.serialization.encoding.Decoder
import kotlinx.serialization.encoding.Encoder
import kotlinx.serialization.json.JsonDecoder
import kotlinx.serialization.json.JsonEncoder
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.decodeFromJsonElement
import kotlinx.serialization.json.encodeToJsonElement

/**
 * The public API normally returns Autumn resources as objects, while some
 * compatible API responses return only the resource ID string.
 * Accept both forms so a successful upload does not fail during decoding.
 */
internal object FlexibleAutumnResourceSerializer : KSerializer<AutumnResource?> {
    override val descriptor: SerialDescriptor =
        AutumnResource.serializer().nullable.descriptor

    override fun deserialize(decoder: Decoder): AutumnResource? {
        val jsonDecoder = decoder as? JsonDecoder
            ?: throw SerializationException("Autumn resources must be decoded from JSON.")

        return when (val element = jsonDecoder.decodeJsonElement()) {
            JsonNull -> null
            is JsonPrimitive -> {
                if (!element.isString) {
                    throw SerializationException("An Autumn resource ID must be a string.")
                }
                element.toString().drop(1).dropLast(1).takeIf(String::isNotBlank)?.let { AutumnResource(id = it) }
            }
            is JsonObject -> jsonDecoder.json.decodeFromJsonElement(
                AutumnResource.serializer(),
                element,
            )
            else -> throw SerializationException("Unsupported Autumn resource value.")
        }
    }

    override fun serialize(encoder: Encoder, value: AutumnResource?) {
        val jsonEncoder = encoder as? JsonEncoder
            ?: throw SerializationException("Autumn resources must be encoded as JSON.")
        val element = value?.let {
            jsonEncoder.json.encodeToJsonElement(AutumnResource.serializer(), it)
        } ?: JsonNull
        jsonEncoder.encodeJsonElement(element)
    }
}
"""
if serializer_path.exists():
    if serializer_path.read_text(encoding="utf-8") != serializer_source:
        raise SystemExit("Flexible Autumn serializer already exists with different content.")
else:
    serializer_path.write_text(serializer_source, encoding="utf-8")

server_file = "core/model/src/commonMain/kotlin/chat/stoat/core/model/schemas/Server.kt"
replace_all(
    server_file,
    "    val icon: AutumnResource? = null,\n    val banner: AutumnResource? = null,",
    "    @Serializable(with = FlexibleAutumnResourceSerializer::class)\n"
    "    val icon: AutumnResource? = null,\n"
    "    @Serializable(with = FlexibleAutumnResourceSerializer::class)\n"
    "    val banner: AutumnResource? = null,",
    expected_count=2,
)
replace_once(
    server_file,
    "    val rank: Double? = null,\n    val icon: AutumnResource? = null",
    "    val rank: Double? = null,\n"
    "    @Serializable(with = FlexibleAutumnResourceSerializer::class)\n"
    "    val icon: AutumnResource? = null",
)

channel_file = "core/model/src/commonMain/kotlin/chat/stoat/core/model/schemas/Channel.kt"
replace_once(
    channel_file,
    "    val avatar: AutumnResource? = null,",
    "    @Serializable(with = FlexibleAutumnResourceSerializer::class)\n"
    "    val avatar: AutumnResource? = null,",
)
replace_once(
    channel_file,
    "    val icon: AutumnResource? = null,",
    "    @Serializable(with = FlexibleAutumnResourceSerializer::class)\n"
    "    val icon: AutumnResource? = null,",
)

# Keep asynchronous group-creation failures inside the screen state so they
# are shown to the user instead of escaping the ViewModel coroutine.
group_file = "shared/src/commonMain/kotlin/chat/stoat/screens/create/CreateGroupScreen.kt"
replace_once(
    group_file,
    "import kotlinx.coroutines.launch\n",
    "import kotlinx.coroutines.launch\n"
    "import kotlin.coroutines.cancellation.CancellationException\n",
)
old_create_group = """    fun createGroup(popBackStack: () -> Unit) {
        if (groupMembers.size > MAX_ADDABLE_PEOPLE_IN_GROUP) {
            error = "Too many members, maximum is $MAX_ADDABLE_PEOPLE_IN_GROUP"
            return
        }

        try {
            error = null
            viewModelScope.launch {
                val channel = createGroupDM(groupName, groupMembers)
                popBackStack()
                channel.id?.let { ActionChannel.send(Action.SwitchChannel(it)) }
            }
        } catch (e: Exception) {
            error = e.message
        }
    }
"""
new_create_group = """    fun createGroup(popBackStack: () -> Unit) {
        if (groupMembers.size > MAX_ADDABLE_PEOPLE_IN_GROUP) {
            error = "Too many members, maximum is $MAX_ADDABLE_PEOPLE_IN_GROUP"
            return
        }

        error = null
        viewModelScope.launch {
            try {
                val channel = createGroupDM(groupName, groupMembers)
                popBackStack()
                channel.id?.let { ActionChannel.send(Action.SwitchChannel(it)) }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                error = e.message ?: "No se pudo crear el grupo. Inténtalo de nuevo."
            }
        }
    }
"""
replace_block(
    group_file,
    "    fun createGroup(popBackStack: () -> Unit) {",
    "\n}\n\n@OptIn",
    new_create_group,
)

user_file = "core/model/src/commonMain/kotlin/chat/stoat/core/model/schemas/User.kt"
replace_once(
    user_file,
    "    val pronouns: String? = null,\n    val avatar: AutumnResource? = null,",
    "    val pronouns: String? = null,\n"
    "    @Serializable(with = FlexibleAutumnResourceSerializer::class)\n"
    "    val avatar: AutumnResource? = null,",
)
replace_once(
    user_file,
    "data class Profile(\n    val content: String? = null,\n    val background: AutumnResource? = null",
    "data class Profile(\n"
    "    val content: String? = null,\n"
    "    @Serializable(with = FlexibleAutumnResourceSerializer::class)\n"
    "    val background: AutumnResource? = null",
)

# Do not let a temporary profile/network failure crash the settings screen.
profile_file = "shared/src/commonMain/kotlin/chat/stoat/screens/settings/ProfileSettingsScreen.kt"
replace_once(
    profile_file,
    "import io.github.vinceglb.filekit.PlatformFile\n",
    "import io.github.vinceglb.filekit.PlatformFile\n"
    "import kotlin.coroutines.cancellation.CancellationException\n",
)
replace_once(
    profile_file,
    "    var uploadError by mutableStateOf<String?>(null)\n",
    "    var uploadError by mutableStateOf<String?>(null)\n"
    "    var profileLoadError by mutableStateOf<String?>(null)\n",
)
old_init = """    init {
        StoatAPI.selfId?.let { self ->
            StoatAPI.userCache[self]?.let { user ->
                user.avatar?.id?.let {
                    pfpModel = "$STOAT_FILES/avatars/${it}"
                }
                currentDisplayName = user.displayName
                pendingDisplayName = user.displayName.orEmpty()
                currentPronouns = user.pronouns
                pendingPronouns = user.pronouns.orEmpty()
            }
            viewModelScope.launch {
                currentProfile = fetchUserProfile(self)
                currentProfile!!.background?.id?.let {
                    backgroundModel = "$STOAT_FILES/backgrounds/${it}"
                }

                pendingProfile = currentProfile!!.copy()

                isLoading = false
            }
        }

    }
"""
new_init = """    init {
        val self = StoatAPI.selfId
        if (self == null) {
            profileLoadError = "No se pudo identificar la cuenta."
            isLoading = false
        } else {
            StoatAPI.userCache[self]?.let { user ->
                user.avatar?.id?.let {
                    pfpModel = "$STOAT_FILES/avatars/${it}"
                }
                currentDisplayName = user.displayName
                pendingDisplayName = user.displayName.orEmpty()
                currentPronouns = user.pronouns
                pendingPronouns = user.pronouns.orEmpty()
            }
            loadProfile(self)
        }
    }

    fun retryLoadProfile() {
        val self = StoatAPI.selfId ?: return
        loadProfile(self)
    }

    private fun loadProfile(self: String) {
        isLoading = true
        profileLoadError = null
        viewModelScope.launch {
            try {
                val profile = fetchUserProfile(self)
                currentProfile = profile
                pendingProfile = profile.copy()
                backgroundModel = profile.background?.id?.let {
                    "$STOAT_FILES/backgrounds/${it}"
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                profileLoadError = e.message ?: "No se pudo cargar el perfil."
            } finally {
                isLoading = false
            }
        }
    }
"""
replace_block(profile_file, "    init {\n", "\n    fun saveNewPfp()", new_init)

replace_once(
    profile_file,
    "                patchSelf(avatar = id)\n",
    "                patchSelf(avatar = id)\n"
    "                pfpModel = \"$STOAT_FILES/avatars/$id\"\n",
)
replace_once(
    profile_file,
    """            pfpModel = StoatAPI.userCache[StoatAPI.selfId]?.avatar?.id?.let {
                "$STOAT_FILES/avatars/${it}"
            }

""",
    "",
)
replace_once(
    profile_file,
    "                patchSelf(background = id)\n",
    "                patchSelf(background = id)\n"
    "                backgroundModel = \"$STOAT_FILES/backgrounds/$id\"\n",
)
replace_once(
    profile_file,
    """            backgroundModel = StoatAPI.selfId?.let {
                val profile = fetchUserProfile(it)
                currentProfile = profile
                pendingProfile = profile

                profile.background?.id?.let {
                    "$STOAT_FILES/backgrounds/${it}"
                }
            }

""",
    "",
)

profile_upload_error_ui = """                    AnimatedVisibility(visible = viewModel.uploadError != null) {
                        Text(
                            text = viewModel.uploadError ?: "",
                            style = MaterialTheme.typography.labelLarge.copy(
                                color = MaterialTheme.colorScheme.error
                            ),
                            modifier = Modifier
                                .padding(start = 20.dp, end = 20.dp, top = 20.dp, bottom = 0.dp)
                        )
                    }
"""
profile_with_load_error_ui = profile_upload_error_ui + """                    AnimatedVisibility(visible = viewModel.profileLoadError != null) {
                        Column(
                            modifier = Modifier.padding(horizontal = 20.dp, vertical = 12.dp)
                        ) {
                            Text(
                                text = viewModel.profileLoadError ?: "",
                                color = MaterialTheme.colorScheme.error,
                            )
                            TextButton(onClick = viewModel::retryLoadProfile) {
                                Text("Reintentar")
                            }
                        }
                    }
"""
replace_once(profile_file, profile_upload_error_ui, profile_with_load_error_ui)

# Show real notification subscription failures instead of silently leaving the
# switch off. A denied Android permission is handled by the platform launcher.
notifications_file = "shared/src/commonMain/kotlin/chat/stoat/screens/settings/NotificationsSettingsScreen.kt"
replace_once(
    notifications_file,
    "import kotlinx.coroutines.launch\n",
    "import kotlinx.coroutines.launch\n"
    "import kotlin.coroutines.cancellation.CancellationException\n",
)
replace_once(
    notifications_file,
    "import androidx.compose.material3.Icon\n",
    "import androidx.compose.material3.CircularProgressIndicator\n"
    "import androidx.compose.material3.Icon\n"
    "import androidx.compose.material3.MaterialTheme\n",
)
replace_once(
    notifications_file,
    "    var isUpdating by mutableStateOf(false)\n        private set\n",
    "    var isUpdating by mutableStateOf(false)\n        private set\n"
    "    var notificationError by mutableStateOf<String?>(null)\n        private set\n",
)
old_subscribe = """    fun subscribeIfNeeded() {
        if (isUpdating) return
        isUpdating = true
        viewModelScope.launch {
            val newToken = pushNotifications.fetchToken()
            if (newToken == null) {
                isUpdating = false
                return@launch
            }
            try {
                val existingToken = kvStorage.get("fcmToken")
                if (existingToken != newToken) {
                    subscribePush(auth = newToken)
                    kvStorage.set("fcmToken", newToken)
                }
                kvStorage.remove("pushNotificationsRejected")
                isPushEnabled = checkPushEnabled()
            } catch (e: Exception) {
                // subscribe failed, leave state unchanged
            } finally {
                isUpdating = false
            }
        }
    }
"""
new_subscribe = """    fun onPermissionResult(granted: Boolean) {
        if (granted) {
            notificationError = null
            subscribeIfNeeded()
        } else {
            notificationError = "No se concedió el permiso de notificaciones. Puedes volver a intentarlo o activarlo desde los ajustes del sistema."
        }
    }

    fun subscribeIfNeeded() {
        if (isUpdating) return
        isUpdating = true
        notificationError = null
        viewModelScope.launch {
            try {
                val newToken = pushNotifications.fetchToken()
                if (newToken == null) {
                    notificationError = "Firebase no pudo obtener el token de este dispositivo. Comprueba Google Play Services e inténtalo otra vez."
                    return@launch
                }

                val existingToken = kvStorage.get("fcmToken")
                if (existingToken != newToken) {
                    subscribePush(auth = newToken)
                    kvStorage.set("fcmToken", newToken)
                }
                kvStorage.remove("pushNotificationsRejected")
                isPushEnabled = checkPushEnabled()
                if (!isPushEnabled) {
                    notificationError = "El dispositivo todavía tiene bloqueadas las notificaciones para esta aplicación."
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                notificationError = e.message ?: "No se pudieron activar las notificaciones. Inténtalo de nuevo."
            } finally {
                isUpdating = false
            }
        }
    }
"""
replace_once(notifications_file, old_subscribe, new_subscribe)
replace_once(
    notifications_file,
    """    val askNotificationsPermission = rememberNotificationPermissionRequest { isGranted ->
        if (isGranted) viewModel.subscribeIfNeeded()
    }
""",
    """    val askNotificationsPermission = rememberNotificationPermissionRequest { isGranted ->
        viewModel.onPermissionResult(isGranted)
    }
""",
)
replace_once(
    notifications_file,
    """            trailingContent = {
                Switch(
                    checked = viewModel.isPushEnabled,
                    onCheckedChange = null,
                    enabled = !viewModel.isUpdating
                )
            },
""",
    """            trailingContent = {
                if (viewModel.isUpdating) {
                    CircularProgressIndicator(
                        modifier = Modifier.padding(horizontal = 16.dp),
                        strokeWidth = 2.dp,
                    )
                } else {
                    Switch(
                        checked = viewModel.isPushEnabled,
                        onCheckedChange = null,
                    )
                }
            },
""",
)
replace_once(
    notifications_file,
    """        )
        CenteredListItem(
            headlineContent = { Text(stringResource(Res.string.settings_notifications_system)) },
""",
    """        )
        viewModel.notificationError?.let { error ->
            Text(
                text = error,
                color = MaterialTheme.colorScheme.error,
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp),
            )
        }
        CenteredListItem(
            headlineContent = { Text(stringResource(Res.string.settings_notifications_system)) },
""",
)

# Keep permission requests in the app and return a clear denied state to the UI.
# Check the HTTP result of FCM registration so a failed backend write never
# appears as an enabled notification switch.
push_api_file = "core/api/src/commonMain/kotlin/chat/stoat/api/routes/push/Push.kt"
replace_once(
    push_api_file,
    "import chat.stoat.api.StoatHttp\n",
    "import chat.stoat.api.StoatAPIError\n"
    "import chat.stoat.api.StoatHttp\n"
    "import chat.stoat.api.StoatJson\n",
)
replace_once(
    push_api_file,
    "import io.ktor.client.request.setBody\n",
    "import io.ktor.client.request.setBody\n"
    "import io.ktor.client.statement.HttpResponse\n"
    "import io.ktor.client.statement.bodyAsText\n",
)
replace_once(
    push_api_file,
    "import io.ktor.http.contentType\n",
    "import io.ktor.http.contentType\n"
    "import io.ktor.http.isSuccess\n",
)
replace_once(
    push_api_file,
    "import io.ktor.http.isSuccess\n",
    """import io.ktor.http.isSuccess

private suspend fun HttpResponse.ensurePushSuccess(action: String) {
    if (status.isSuccess()) return
    val body = bodyAsText()
    val apiError = runCatching {
        StoatJson.decodeFromString(StoatAPIError.serializer(), body)
    }.getOrNull()
    throw Exception(
        apiError?.type ?: ("No se pudo " + action + " (HTTP " + status.value + ").")
    )
}
""",
)
old_push_subscribe = """    StoatHttp.post("/push/subscribe".api()) {
        setBody(data)
        contentType(ContentType.Application.Json)
    }
"""
new_push_subscribe = """    val response = StoatHttp.post("/push/subscribe".api()) {
        setBody(data)
        contentType(ContentType.Application.Json)
    }
    response.ensurePushSuccess("registrar las notificaciones")
"""
replace_once(push_api_file, old_push_subscribe, new_push_subscribe)
replace_once(
    push_api_file,
    """    StoatHttp.post("/push/unsubscribe".api())
""",
    """    StoatHttp.post("/push/unsubscribe".api())
        .ensurePushSuccess("quitar la suscripción de notificaciones")
""",
)

# Keep the local notification state unchanged if server-side unsubscription fails.
old_disable_push = """    fun disablePush() {
        if (isUpdating) return
        isUpdating = true
        viewModelScope.launch {
            try {
                val token = kvStorage.get("fcmToken")
                if (token != null) {
                    runCatching { unsubscribePush() }
                    kvStorage.remove("fcmToken")
                }
                kvStorage.set("pushNotificationsRejected", true)
                isPushEnabled = false
            } finally {
                isUpdating = false
            }
        }
    }
"""
new_disable_push = """    fun disablePush() {
        if (isUpdating) return
        isUpdating = true
        notificationError = null
        viewModelScope.launch {
            try {
                val token = kvStorage.get("fcmToken")
                if (token != null) {
                    unsubscribePush()
                    kvStorage.remove("fcmToken")
                }
                kvStorage.set("pushNotificationsRejected", true)
                isPushEnabled = false
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                notificationError = e.message
                    ?: "No se pudo desactivar el registro de notificaciones."
            } finally {
                isUpdating = false
            }
        }
    }
"""
replace_once(notifications_file, old_disable_push, new_disable_push)

push_file = "shared/src/androidMain/kotlin/chat/stoat/platform/PushNotifications.android.kt"
replace_once(
    push_file,
    "import android.content.Context\n",
    "import android.content.Context\n"
    "import android.content.pm.PackageManager\n",
)
replace_once(
    push_file,
    "import androidx.activity.result.contract.ActivityResultContracts\n",
    "import androidx.activity.result.contract.ActivityResultContracts\n"
    "import androidx.core.app.NotificationManagerCompat\n",
)
old_permission = """@Composable
actual fun rememberNotificationPermissionRequest(onResult: (granted: Boolean) -> Unit): () -> Unit {
    val launcher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission(),
        onResult
    )
    return remember(launcher) {
        {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                launcher.launch(Manifest.permission.POST_NOTIFICATIONS)
            } else {
                onResult(true)
            }
        }
    }
}
"""
new_permission = """@Composable
actual fun rememberNotificationPermissionRequest(onResult: (granted: Boolean) -> Unit): () -> Unit {
    val context = LocalContext.current
    val launcher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { granted ->
        onResult(
            granted && NotificationManagerCompat.from(context).areNotificationsEnabled()
        )
    }

    return remember(context, launcher) {
        {
            val runtimePermissionGranted =
                Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU ||
                    ContextCompat.checkSelfPermission(
                        context,
                        Manifest.permission.POST_NOTIFICATIONS,
                    ) == PackageManager.PERMISSION_GRANTED

            if (runtimePermissionGranted) {
                onResult(NotificationManagerCompat.from(context).areNotificationsEnabled())
            } else {
                launcher.launch(Manifest.permission.POST_NOTIFICATIONS)
            }
        }
    }
}"""
replace_block(push_file, "@Composable\nactual fun rememberNotificationPermissionRequest(", "\n@Composable\nactual fun isTouchExplorationEnabled()", new_permission)

# Hide the Chucker notification visible in the status shade and reduce its
# response-body overhead in debug APKs.
app_api_file = "app/src/main/java/chat/stoat/AppAPIHost.kt"
replace_once(
    app_api_file,
    "            showNotification = true,\n            retentionPeriod = RetentionManager.Period.ONE_DAY",
    "            showNotification = false,\n            retentionPeriod = RetentionManager.Period.ONE_DAY",
)
replace_once(
    app_api_file,
    "                    .maxContentLength(250_000L)\n",
    "                    .maxContentLength(64_000L)\n",
)
replace_once(
    app_api_file,
    "                    .alwaysReadResponseBody(true)\n",
    "                    .alwaysReadResponseBody(false)\n",
)

# Remove the red debug-only explanation from the notification prompt.
dialog_file = "shared/src/commonMain/kotlin/chat/stoat/dialogs/NotificationRationaleDialog.kt"
replace_once(
    dialog_file,
    "import androidx.compose.material3.MaterialTheme\n",
    "",
)
replace_once(
    dialog_file,
    "import androidx.compose.ui.text.SpanStyle\n"
    "import androidx.compose.ui.text.buildAnnotatedString\n"
    "import androidx.compose.ui.text.font.FontWeight\n",
    "",
)
replace_once(
    dialog_file,
    "import chat.stoat.api.StoatAPIHost\n",
    "",
)
debug_notice = """                if (StoatAPIHost.config.isDebug) {
                    Text(
                        text = buildAnnotatedString {
                            pushStyle(SpanStyle(fontWeight = FontWeight.Bold))
                            append("Debug build:")
                            pop()
                            append(" Required to open Chucker for network debugging. ")
                            append("You can show this dialogue again from Settings -> Debug.")
                        },
                        color = MaterialTheme.colorScheme.error
                    )
                }
"""
replace_once(dialog_file, debug_notice, "")

# Leave the Duper-specific upload transport untouched; its 502 comes from the remote API.


# Make network requests responsive on weak connections. Retrying write requests
# (POST/PUT/PATCH/DELETE) can repeat uploads/actions and add long exponential waits.
api_client_file = "core/api/src/commonMain/kotlin/chat/stoat/api/StoatAPI.kt"
replace_once(
    api_client_file,
    "import io.ktor.serialization.kotlinx.json.json\n",
    "import io.ktor.serialization.kotlinx.json.json\n"
    "import io.ktor.http.HttpMethod\n",
)
old_retry_policy = """    install(HttpRequestRetry) {
        retryOnServerErrors(maxRetries = 5)
        retryOnException(maxRetries = 5)

        modifyRequest { request ->
            request.headers.append("x-retry-count", retryCount.toString())
        }

        exponentialDelay()
    }
"""
new_retry_policy = """    install(HttpRequestRetry) {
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
replace_once(api_client_file, old_retry_policy, new_retry_policy)

# Keep verbose HTTP logging out of release builds.
replace_once(
    api_client_file,
    "    install(Logging) { level = LogLevel.INFO }",
    "    install(Logging) { level = if (StoatAPIHost.config.isDebug) LogLevel.INFO else LogLevel.NONE }",
)

# Add Firebase device diagnostics and network performance instrumentation.
catalog_file = "gradle/libs.versions.toml"
replace_once(
    catalog_file,
    'google-services = "4.4.4"',
    'google-services = "4.6.0"',
)
replace_once(
    catalog_file,
    'coil = "3.4.0"',
    'coil = "3.4.0"\n'
    'firebase-crashlytics-plugin = "3.0.8"\n'
    'firebase-perf-plugin = "2.0.2"',
)
replace_once(
    catalog_file,
    'firebase-bom = { module = "com.google.firebase:firebase-bom", version = "33.15.0" }\n'
    'firebase-messaging = { module = "com.google.firebase:firebase-messaging" }',
    'firebase-bom = { module = "com.google.firebase:firebase-bom", version = "35.3.0" }\n'
    'firebase-messaging = { module = "com.google.firebase:firebase-messaging" }\n'
    'firebase-crashlytics = { module = "com.google.firebase:firebase-crashlytics" }\n'
    'firebase-perf = { module = "com.google.firebase:firebase-perf" }',
)
replace_once(
    catalog_file,
    'google-services = { id = "com.google.gms.google-services", version.ref = "google-services" }',
    'google-services = { id = "com.google.gms.google-services", version.ref = "google-services" }\n'
    'firebase-crashlytics = { id = "com.google.firebase.crashlytics", version.ref = "firebase-crashlytics-plugin" }\n'
    'firebase-perf = { id = "com.google.firebase.firebase-perf", version.ref = "firebase-perf-plugin" }',
)

root_gradle_file = "build.gradle.kts"
replace_once(
    root_gradle_file,
    "    alias(libs.plugins.google.services) apply false\n",
    "    alias(libs.plugins.google.services) apply false\n"
    "    alias(libs.plugins.firebase.crashlytics) apply false\n"
    "    alias(libs.plugins.firebase.perf) apply false\n",
)

app_gradle_file = "app/build.gradle.kts"
replace_once(
    app_gradle_file,
    "plugins {\n",
    "plugins {\n"
    "    alias(libs.plugins.firebase.crashlytics)\n"
    "    alias(libs.plugins.firebase.perf)\n",
)
replace_once(
    app_gradle_file,
    "dependencies {\n",
    "dependencies {\n"
    "    implementation(libs.firebase.crashlytics)\n"
    "    implementation(libs.firebase.perf)\n",
)


# Upload up to two message attachments in parallel instead of serially waiting
# for every file. The bound avoids saturating weaker mobile connections.
channel_file = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/channel/ChannelScreenViewModel.kt"
replace_once(
    channel_file,
    "import kotlinx.coroutines.async\n",
    "import kotlinx.coroutines.async\n"
    "import kotlinx.coroutines.coroutineScope\n"
    "import kotlinx.coroutines.sync.Semaphore\n"
    "import kotlinx.coroutines.sync.withPermit\n",
)
old_attachment_upload = """            val attachmentIds = arrayListOf<String>()
            val takenAttachments = attachmentsOverride
                ?: this@ChannelScreenViewModel.draftAttachments.take(MAX_ATTACHMENTS_PER_MESSAGE)
            val totalTaken = takenAttachments.size

            takenAttachments.forEachIndexed { index, it ->
                try {
                    val id = uploadToAutumn(
                        it.file.readBytes(),
                        if (it.spoiler) "SPOILER_${it.filename}" else it.filename,
                        "attachments",
                        ContentType.parse(it.contentType),
                        onProgress = { current, total ->
                            attachmentUploadProgress =
                                ((current.toFloat() / total.toFloat()) / totalTaken.toFloat()) + (index.toFloat() / totalTaken.toFloat())
                        }
                    )
                    attachmentIds.add(id)
                } catch (e: Exception) {
                    Logger.withTag("ChannelScreenViewModel").e("Failed to upload attachment", e)
                    attachmentUploadProgress = 0f
                    isSending = false
                    // TODO show error message
                    return@launch
                }
            }
"""
new_attachment_upload = """            val attachmentIds = arrayListOf<String>()
            val takenAttachments = attachmentsOverride
                ?: this@ChannelScreenViewModel.draftAttachments.take(MAX_ATTACHMENTS_PER_MESSAGE)
            val totalTaken = takenAttachments.size
            val uploadProgress = FloatArray(totalTaken)
            val uploadSemaphore = Semaphore(2)

            try {
                val uploadedIds = coroutineScope {
                    takenAttachments.mapIndexed { index, attachment ->
                        async {
                            uploadSemaphore.withPermit {
                                uploadToAutumn(
                                    attachment.file.readBytes(),
                                    if (attachment.spoiler) "SPOILER_" + attachment.filename else attachment.filename,
                                    "attachments",
                                    ContentType.parse(attachment.contentType),
                                    onProgress = { current, total ->
                                        uploadProgress[index] = if (total > 0L) {
                                            (current.toFloat() / total.toFloat()).coerceIn(0f, 1f)
                                        } else 0f
                                        attachmentUploadProgress =
                                            uploadProgress.sum() / totalTaken.coerceAtLeast(1).toFloat()
                                    }
                                )
                            }
                        }
                    }.awaitAll()
                }
                attachmentIds.addAll(uploadedIds)
                attachmentUploadProgress = 1f
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                Logger.withTag("ChannelScreenViewModel").e("Failed to upload attachment", e)
                attachmentUploadProgress = 0f
                isSending = false
                // TODO show error message
                return@launch
            }
"""
replace_once(channel_file, old_attachment_upload, new_attachment_upload)


print("Runtime fixes applied successfully.")


# Duper Performance 2.0: local history, immediate optimistic sends and incremental sync.
channel_file = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/channel/ChannelScreenViewModel.kt"

replace_once(channel_file, "import kotlinx.coroutines.sync.withPermit\n",
    "import kotlinx.coroutines.sync.withPermit\n"
    "import kotlinx.coroutines.sync.Mutex\n"
    "import kotlinx.coroutines.sync.withLock\n"
    "import kotlinx.serialization.builtins.ListSerializer\n"
    "import kotlinx.serialization.decodeFromString\n"
    "import kotlinx.serialization.encodeToString\n")

replace_once(channel_file,
    "        private const val PICKER_SHOWS_GIFS_KEY = \"composerPickerShowsGifs\"\n",
    "        private const val PICKER_SHOWS_GIFS_KEY = \"composerPickerShowsGifs\"\n"
    "        private const val PERSISTENT_MESSAGE_CACHE_SIZE = 50\n"
    "        private const val PERSISTENT_MESSAGE_CACHE_TTL_MS = 180_000L\n")

replace_once(channel_file,
    "    private val typingExpiryJobs = mutableMapOf<String, Job>()\n",
    """    private val typingExpiryJobs = mutableMapOf<String, Job>()
    private val persistentMessageCacheMutex = Mutex()

    private suspend fun loadPersistentMessages(targetChannelId: String): List<Message> =
        persistentMessageCacheMutex.withLock {
            val raw = kvStorage.get("messageCache/$targetChannelId") ?: return@withLock emptyList()
            runCatching {
                StoatJson.decodeFromString(ListSerializer(Message.serializer()), raw)
            }.getOrElse { error ->
                Logger.withTag("ChannelScreenViewModel").w(error) {
                    "Discarding an unreadable local message cache for $targetChannelId"
                }
                emptyList()
            }
        }

    private suspend fun persistMessages(targetChannelId: String, messages: List<Message>) {
        if (messages.isEmpty()) return
        persistentMessageCacheMutex.withLock {
            val key = "messageCache/$targetChannelId"
            val previous = kvStorage.get(key)?.let { raw ->
                runCatching {
                    StoatJson.decodeFromString(ListSerializer(Message.serializer()), raw)
                }.getOrDefault(emptyList())
            }.orEmpty()

            val merged = (previous + messages)
                .filter { it.id != null }
                .distinctBy { it.id }
                .sortedBy { it.id }
                .takeLast(PERSISTENT_MESSAGE_CACHE_SIZE)

            kvStorage.set(
                key,
                StoatJson.encodeToString(ListSerializer(Message.serializer()), merged),
            )
        }
    }

    private suspend fun isPersistentMessageCacheFresh(targetChannelId: String): Boolean {
        val updatedAt = kvStorage.get("messageCacheUpdated/$targetChannelId")?.toLongOrNull()
            ?: return false
        val now = Clock.System.now().toEpochMilliseconds()
        return updatedAt > 0L && now >= updatedAt &&
            now - updatedAt <= PERSISTENT_MESSAGE_CACHE_TTL_MS
    }
""")

replace_once(channel_file, "        this.loadLatest(markLastAsRead = true)\n",
    """        viewModelScope.launch {
            val cached = loadPersistentMessages(id)
            if (channelId != id) return@launch

            if (cached.isNotEmpty()) {
                val cachedItems = withContext(Dispatchers.Default) {
                    messagesToItems(cached)
                }
                if (channelId != id) return@launch
                updateItems(id) { cachedItems }
                canLoadOlder = cached.size >= PERSISTENT_MESSAGE_CACHE_SIZE
                didInitialChannelFetch = true
                isInitialLoading = false
            }

            if (cached.isNotEmpty() && isPersistentMessageCacheFresh(id)) {
                syncNewMessages(id, markAsRead = true)
            } else {
                loadLatest(markLastAsRead = true)
            }
        }
""")

replace_once(channel_file,
    "        resolveMentionedUsers(messages)\n        return messages\n",
    "        resolveMentionedUsers(messages)\n"
    "        persistMessages(channelId, messages)\n"
    "        return messages\n")

replace_once(channel_file, "        updateItems(expectedChannelId) { latest }\n",
    """        val pendingMessages = items.filterIsInstance<ChannelScreenItem.ProspectiveMessage>()
        updateItems(expectedChannelId) { latest + pendingMessages }
        kvStorage.set(
            "messageCacheUpdated/$expectedChannelId",
            Clock.System.now().toEpochMilliseconds().toString(),
        )
""")

replace_once(channel_file, "    fun loadLatest(\n",
    """    private fun syncNewMessages(expectedChannelId: String, markAsRead: Boolean) {
        if (channelId != expectedChannelId || isLoadingNewer) return
        if (canLoadNewer) {
            hasUnseenNewMessages = true
            return
        }
        val newestId = loadedMessageIds().maxOrNull() ?: run {
            loadLatest(markLastAsRead = markAsRead)
            return
        }

        isLoadingNewer = true
        viewModelScope.launch {
            try {
                val messages = fetchMessagePage(
                    channelId = expectedChannelId,
                    amount = 100,
                    after = newestId,
                    sort = "Oldest",
                )
                if (channelId != expectedChannelId) return@launch

                if (messages.isNotEmpty()) {
                    val newerItems = messagesToItems(messages)
                    if (channelId != expectedChannelId) return@launch
                    updateItems(expectedChannelId) { current -> current + newerItems }
                    if (markAsRead) {
                        messages.mapNotNull { it.id }.maxOrNull()?.let {
                            runCatching { ackChannel(expectedChannelId, it) }
                        }
                    }
                }

                kvStorage.set(
                    "messageCacheUpdated/$expectedChannelId",
                    Clock.System.now().toEpochMilliseconds().toString(),
                )
                hasUnseenNewMessages = false
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                Logger.withTag("ChannelScreenViewModel").w(e) {
                    "Incremental message sync failed for $expectedChannelId"
                }
            } finally {
                isLoadingNewer = false
            }
        }
    }

    fun loadLatest(
""")

replace_once(channel_file,
    """                    is RealtimeSocketFrames.Reconnected -> {
                        Logger.withTag("ChannelScreen").d("Reconnected to WS.")
                        if (canLoadNewer) {
                            hasUnseenNewMessages = true
                        } else {
                            loadLatest(markLastAsRead = true)
                        }
                        clearAllTypingUsers()
                    }
""",
    """                    is RealtimeSocketFrames.Reconnected -> {
                        Logger.withTag("ChannelScreen").d("Reconnected to WS.")
                        if (didInitialChannelFetch) {
                            syncNewMessages(channelId ?: return@onEach, markAsRead = !canLoadNewer)
                        } else {
                            loadLatest(markLastAsRead = true)
                        }
                        clearAllTypingUsers()
                    }
""")

replace_once(channel_file,
    """        val returnToLatestBeforeRenderingSend = canLoadNewer

        // First we upload (the next 5) attachments...
        viewModelScope.launch {
            isSending = true
""",
    """        val returnToLatestBeforeRenderingSend = canLoadNewer
        val targetChannelId = channel?.id ?: return
        val nonce = ULID.makeNext()
        val prospectiveMessage = Message(
            id = nonce,
            channel = targetChannelId,
            author = StoatAPI.selfId,
            content = content,
            nonce = nonce,
            attachments = listOf(),
            replies = listOf(),
            tail = items.firstOrNull()?.let {
                if (it is ChannelScreenItem.RegularMessage) {
                    it.message.author == StoatAPI.selfId
                } else if (it is ChannelScreenItem.ProspectiveMessage) {
                    it.message.author == StoatAPI.selfId
                } else {
                    false
                }
            } ?: false
        )

        // First show the message locally, then prepare media and send it.
        viewModelScope.launch {
            isSending = true
            updateItems(targetChannelId) { current ->
                listOf(ChannelScreenItem.ProspectiveMessage(prospectiveMessage, null)) + current
            }
            val ast = parseAst(content)
            updateItems(targetChannelId) { current ->
                current.map { item ->
                    if (item is ChannelScreenItem.ProspectiveMessage &&
                        item.message.id == nonce
                    ) item.copy(mdAst = ast) else item
                }
            }
""")

replace_once(channel_file,
    """            val nonce = ULID.makeNext()
            val prospectiveMessage = Message(
                id = nonce,
                channel = channel?.id,
                author = StoatAPI.selfId,
                content = content,
                nonce = nonce,
                attachments = listOf(),
                replies = listOf(),
                tail = items.firstOrNull()?.let {
                    if (it is ChannelScreenItem.RegularMessage) {
                        it.message.author == StoatAPI.selfId
                    } else if (it is ChannelScreenItem.ProspectiveMessage) {
                        it.message.author == StoatAPI.selfId
                    } else {
                        false
                    }
                } ?: false
            )

            val ast = parseAst(content)
            updateItems(prospectiveMessage.channel) { current ->
                listOf(ChannelScreenItem.ProspectiveMessage(prospectiveMessage, ast)) + current
            }

""",
    """            updateItems(targetChannelId) { current ->
                current.map { item ->
                    if (item is ChannelScreenItem.ProspectiveMessage &&
                        item.message.id == nonce
                    ) item.copy(mdAst = ast) else item
                }
            }

""")

replace_once(channel_file,
    """                attachmentUploadProgress = 0f
                isSending = false
                // TODO show error message
                return@launch
""",
    """                attachmentUploadProgress = 0f
                updateItems(targetChannelId) { current ->
                    current.map { item ->
                        if (item is ChannelScreenItem.ProspectiveMessage &&
                            item.message.id == nonce
                        ) ChannelScreenItem.FailedMessage(prospectiveMessage, ast) else item
                    }
                }
                isSending = false
                return@launch
""")

replace_once(channel_file,
    "                    channelId = channel?.id ?: return@launch,\n                    content = content,\n",
    "                    channelId = targetChannelId,\n                    content = content,\n")

replace_once(channel_file,
    """                            prospectiveMessage,
                            ast
                        )
                    ) + current.filter { it !is ChannelScreenItem.ProspectiveMessage }
""",
    """                            prospectiveMessage,
                            ast
                        )
                    ) + current.filterNot {
                        it is ChannelScreenItem.ProspectiveMessage &&
                            it.message.id == nonce
                    }
""")

# Serve reduced-size media previews; the media viewer keeps the full-size URL.
attachment_file = "shared/src/commonMain/kotlin/chat/stoat/composables/chat/MessageAttachment.kt"
replace_once(attachment_file,
    """    val url = "$STOAT_FILES/attachments/${attachment.id}/${attachment.filename}"
    var spoilerShown by remember { mutableStateOf(false) }
""",
    """    val thumbWidth = (attachment.metadata?.width?.toInt() ?: 1280).coerceIn(1, 1280)
    val thumbHeight = (attachment.metadata?.height?.toInt() ?: 1280).coerceIn(1, 1280)
    val url = "$STOAT_FILES/attachments/${attachment.id}/${attachment.filename}?width=$thumbWidth&height=$thumbHeight&quality=78&resize=contain"
    var spoilerShown by remember { mutableStateOf(false) }
""")

avatar_file = "shared/src/commonMain/kotlin/chat/stoat/composables/generic/UserAvatar.kt"
replace_once(avatar_file,
    'url = rawUrl ?: "$STOAT_FILES/avatars/${avatar.id}",',
    'url = rawUrl ?: "$STOAT_FILES/avatars/${avatar.id}?width=144&height=144&quality=76&resize=cover",')
replace_once(avatar_file,
    'url = rawUrl ?: "$STOAT_FILES/icons/${icon.id}",',
    'url = rawUrl ?: "$STOAT_FILES/icons/${icon.id}?width=144&height=144&quality=76&resize=cover",')

print("Duper Performance 2.0 local cache, optimistic messaging, thumbnails and incremental sync applied.")


# Duper branding: change user-visible app label only; keep package, code symbols,
# server identifiers, logos and original protocol compatibility untouched.
branding_file = "app/src/main/res/values/strings.xml"
replace_once(
    branding_file,
    '<string name="app_name" translatable="false">Stoat</string>',
    '<string name="app_name" translatable="false">Duper</string>',
)

# Notification permission compatibility: Android 12 and below have no runtime
# POST_NOTIFICATIONS dialog. Check the real app-level notification toggle rather
# than reporting success unconditionally; Android 13+ uses the system launcher.
android_push_file = "shared/src/androidMain/kotlin/chat/stoat/platform/PushNotifications.android.kt"
push_path = ROOT / android_push_file
push_source = push_path.read_text(encoding="utf-8")
notification_manager_import = "import androidx.core.app.NotificationManagerCompat\n"
if notification_manager_import not in push_source:
    settings_import = "import android.provider.Settings\n"
    if settings_import in push_source:
        push_source = push_source.replace(
            settings_import, settings_import + notification_manager_import, 1
        )
    else:
        raise SystemExit("Could not locate Android Settings imports in notification source.")

old_permission_branch = """            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                launcher.launch(Manifest.permission.POST_NOTIFICATIONS)
            } else {
                onResult(true)
            }
"""
new_permission_branch = """            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                launcher.launch(Manifest.permission.POST_NOTIFICATIONS)
            } else {
                onResult(NotificationManagerCompat.from(context).areNotificationsEnabled())
            }
"""
if old_permission_branch in push_source:
    push_source = push_source.replace(old_permission_branch, new_permission_branch, 1)
elif "NotificationManagerCompat.from(context).areNotificationsEnabled()" not in push_source:
    print("Notification compatibility already handled by the base overlay; keeping its implementation.")
push_path.write_text(push_source, encoding="utf-8")


# Low-latency reconnect tuning with a bounded retry window. Keep a moderate
# heartbeat interval to avoid wasting mobile data and battery.
api_file = "core/api/src/commonMain/kotlin/chat/stoat/api/StoatAPI.kt"
replace_once(
    api_file,
    "    private val INITIAL_RECONNECT_DELAY = 1.seconds\n"
    "    private val MAX_RECONNECT_DELAY = 30.seconds\n"
    "    private val PING_INTERVAL = 30.seconds // Same interval as the web clients (/revolt.js)\n",
    "    private val INITIAL_RECONNECT_DELAY = 500.milliseconds\n"
    "    private val MAX_RECONNECT_DELAY = 10.seconds\n"
    "    private val PING_INTERVAL = 25.seconds\n",
)
replace_once(
    api_file,
    "import kotlin.time.Duration.Companion.seconds\n",
    "import kotlin.time.Duration.Companion.seconds\n"
    "import kotlin.time.Duration.Companion.milliseconds\n",
)


# Add a small, on-demand game-activity client and a profile card. The Android
# app never runs a background polling service; it reads activity only when a
# profile is opened. Games can use the same authenticated API contract later.
game_activity_api_file = ROOT / "core/api/src/commonMain/kotlin/chat/stoat/api/routes/user/GameActivity.kt"
game_activity_api_source = """package chat.stoat.api.routes.user

import chat.stoat.api.StoatAPIError
import chat.stoat.api.StoatHttp
import chat.stoat.api.StoatJson
import chat.stoat.api.api
import io.ktor.client.request.delete
import io.ktor.client.request.get
import io.ktor.client.request.post
import io.ktor.client.request.setBody
import io.ktor.client.statement.bodyAsText
import io.ktor.http.ContentType
import io.ktor.http.contentType
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class GameActivity(
    @SerialName("user_id") val userId: String,
    @SerialName("game_name") val gameName: String,
    @SerialName("package_name") val packageName: String,
    @SerialName("started_at") val startedAt: String,
    @SerialName("last_seen_at") val lastSeenAt: String,
)

@Serializable
private data class GameActivityResponse(
    val activity: GameActivity? = null,
)

@Serializable
private data class PublishGameActivityRequest(
    @SerialName("game_name") val gameName: String,
    @SerialName("package_name") val packageName: String,
    @SerialName("started_at") val startedAtEpochMillis: Long,
)

private fun gameActivityRequestError(body: String, status: Int): Nothing {
    val apiError = runCatching {
        StoatJson.decodeFromString(StoatAPIError.serializer(), body)
    }.getOrNull()
    throw IllegalStateException(
        apiError?.type ?: ("Game activity request failed (HTTP " + status + ").")
    )
}

/** Reads one user's currently-valid activity. The API returns null for stale or hidden activity. */
suspend fun fetchGameActivity(userId: String): GameActivity? {
    if (userId.isBlank()) return null
    val response = StoatHttp.get(("/game-activity/" + userId).api())
    if (response.status.value == 404) return null
    val body = response.bodyAsText()
    if (response.status.value !in 200..299) {
        gameActivityRequestError(body, response.status.value)
    }
    return StoatJson.decodeFromString(GameActivityResponse.serializer(), body).activity
}

/**
 * Publishes or refreshes the signed-in user's activity.
 * Reuse the original startedAtEpochMillis for every heartbeat so the timer remains stable.
 */
suspend fun publishGameActivity(
    gameName: String,
    packageName: String,
    startedAtEpochMillis: Long,
) {
    val response = StoatHttp.post("/game-activity".api()) {
        contentType(ContentType.Application.Json)
        setBody(
            PublishGameActivityRequest(
                gameName = gameName,
                packageName = packageName,
                startedAtEpochMillis = startedAtEpochMillis,
            )
        )
    }
    val body = response.bodyAsText()
    if (response.status.value !in 200..299) {
        gameActivityRequestError(body, response.status.value)
    }
}

/** Clears the signed-in user's activity when the game session ends cleanly. */
suspend fun clearGameActivity() {
    val response = StoatHttp.delete("/game-activity".api())
    val body = response.bodyAsText()
    if (response.status.value !in 200..299) {
        gameActivityRequestError(body, response.status.value)
    }
}
"""
if game_activity_api_file.exists():
    if game_activity_api_file.read_text(encoding="utf-8") != game_activity_api_source:
        raise SystemExit("Game activity API file already exists with different content.")
else:
    game_activity_api_file.write_text(game_activity_api_source, encoding="utf-8")

game_activity_card_file = ROOT / "shared/src/commonMain/kotlin/chat/stoat/sheets/GameActivityCard.kt"
game_activity_card_source = """package chat.stoat.sheets

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import chat.stoat.api.routes.user.GameActivity
import chat.stoat.core.designsystem.icons.StoatIcons
import chat.stoat.core.designsystem.icons.painter
import kotlin.time.Clock
import kotlin.time.Instant

@Composable
internal fun GameActivityCard(activity: GameActivity) {
    val elapsed = remember(activity.startedAt) {
        val startedAt = runCatching {
            Instant.parse(activity.startedAt).epochSeconds
        }.getOrNull()
        if (startedAt == null) {
            "En curso"
        } else {
            val minutes = ((Clock.System.now().epochSeconds - startedAt).coerceAtLeast(0L)) / 60L
            when {
                minutes < 1L -> "Menos de 1 min"
                minutes < 60L -> minutes.toString() + " min"
                else -> (minutes / 60L).toString() + " h " +
                    (minutes % 60L).toString().padStart(2, '0') + " min"
            }
        }
    }

    Surface(
        shape = MaterialTheme.shapes.extraLarge,
        color = MaterialTheme.colorScheme.surfaceBright,
        modifier = Modifier
            .padding(top = 12.dp)
            .fillMaxWidth(),
    ) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            modifier = Modifier.padding(16.dp),
        ) {
            Box(
                contentAlignment = Alignment.Center,
                modifier = Modifier
                    .size(52.dp)
                    .clip(RoundedCornerShape(16.dp))
                    .background(MaterialTheme.colorScheme.primaryContainer),
            ) {
                Icon(
                    painter = StoatIcons.Play.painter(),
                    contentDescription = null,
                    tint = MaterialTheme.colorScheme.onPrimaryContainer,
                    modifier = Modifier.size(26.dp),
                )
            }
            Spacer(Modifier.width(12.dp))
            Column(
                verticalArrangement = Arrangement.spacedBy(2.dp),
                modifier = Modifier.weight(1f),
            ) {
                Text(
                    text = "JUGANDO A",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Text(
                    text = activity.gameName,
                    style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.SemiBold),
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                Text(
                    text = "Jugando durante " + elapsed,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}
"""
if game_activity_card_file.exists():
    if game_activity_card_file.read_text(encoding="utf-8") != game_activity_card_source:
        raise SystemExit("Game activity card file already exists with different content.")
else:
    game_activity_card_file.write_text(game_activity_card_source, encoding="utf-8")

# Load activity only while the profile is open. There is deliberately no
# foreground service, repeating worker, or background heartbeat in Voxel.
user_file = "shared/src/commonMain/kotlin/chat/stoat/sheets/UserInfoSheet.kt"
replace_once(
    user_file,
    "import chat.stoat.api.routes.user.fetchUser\n",
    "import chat.stoat.api.routes.user.fetchUser\n"
    "import chat.stoat.api.routes.user.GameActivity\n"
    "import chat.stoat.api.routes.user.fetchGameActivity\n",
)
replace_once(
    user_file,
    "    val member = serverId?.let { StoatAPI.members.getMember(it, userId) }\n",
    "    val member = serverId?.let { StoatAPI.members.getMember(it, userId) }\n"
    "    var gameActivity by remember(userId) { mutableStateOf<GameActivity?>(null) }\n\n"
    "    LaunchedEffect(userId) {\n"
    "        try {\n"
    "            gameActivity = fetchGameActivity(userId)\n"
    "        } catch (error: CancellationException) {\n"
    "            throw error\n"
    "        } catch (_: Exception) {\n"
    "            gameActivity = null\n"
    "        }\n"
    "    }\n",
)
replace_once(
    user_file,
    "        item(key = \"actions\") {\n",
    "        gameActivity?.let { activity ->\n"
    "            item(key = \"game-activity\") {\n"
    "                GameActivityCard(activity = activity)\n"
    "            }\n"
    "        }\n\n"
    "        item(key = \"actions\") {\n",
)


# Duper branding: replace only user-visible occurrences of the old product name.
# Keep protocol hosts (e.g. stoat.chat), package names, API classes and identifiers
# unchanged so existing links, storage and backend compatibility are not broken.
import re as _brand_re_module

_visible_brand_pattern = _brand_re_module.compile(
    r"(?<![A-Za-z0-9_.-])stoat(?![A-Za-z0-9_.-])",
    _brand_re_module.IGNORECASE,
)
_visible_revolt_pattern = _brand_re_module.compile(
    r"(?<![A-Za-z0-9_.-])revolt(?![A-Za-z0-9_.-])",
    _brand_re_module.IGNORECASE,
)
_brand_xml_roots = [
    ROOT / "shared/src/commonMain/composeResources",
    ROOT / "app/src/main/res",
]
_brand_replacements = 0
for _brand_root in _brand_xml_roots:
    if not _brand_root.exists():
        continue
    for _brand_file in _brand_root.rglob("*.xml"):
        _brand_source = _brand_file.read_text(encoding="utf-8")
        # This is an illustrative invite-link sample, not a live service URL.
        _brand_source = _brand_source.replace(
            "stoat.chat/invite/Testers", "duper.example/invite/Testers"
        )
        _brand_updated, _brand_count = _visible_brand_pattern.subn("Duper", _brand_source)
        _brand_updated, _revolt_count = _visible_revolt_pattern.subn("Duper", _brand_updated)
        _brand_count += _revolt_count
        if _brand_count:
            _brand_file.write_text(_brand_updated, encoding="utf-8")
            _brand_replacements += _brand_count

# A copied user ID can appear in the Android clipboard preview; use the new brand.
_user_actions_file = "shared/src/commonMain/kotlin/chat/stoat/sheets/UserInfoSheetActions.kt"
replace_once(
    _user_actions_file,
    'plainTextClipEntry("Stoat user ID", id)',
    'plainTextClipEntry("Duper user ID", id)',
)

# Use Duper for folders created when users save media from the app.
replace_once(
    "app/src/main/java/chat/stoat/composables/media/ImageViewer.kt",
    'put(MediaStore.Images.Media.RELATIVE_PATH, "Pictures/Revolt")',
    'put(MediaStore.Images.Media.RELATIVE_PATH, "Pictures/Duper")',
)
replace_once(
    "app/src/main/java/chat/stoat/composables/media/VideoViewer.kt",
    'put(MediaStore.Video.Media.RELATIVE_PATH, "Movies/Revolt")',
    'put(MediaStore.Video.Media.RELATIVE_PATH, "Movies/Duper")',
)

# Keep the optional desktop window branded consistently as well.
_desktop_main_file = "desktop/src/main/kotlin/chat/stoat/desktop/Main.kt"
_desktop_main_path = ROOT / _desktop_main_file
if _desktop_main_path.exists():
    _desktop_source = _desktop_main_path.read_text(encoding="utf-8")
    _desktop_updated = _desktop_source.replace('title = "Stoat"', 'title = "Duper"')
    if _desktop_updated != _desktop_source:
        _desktop_main_path.write_text(_desktop_updated, encoding="utf-8")

# Fail the build if visible XML strings still contain the old brand. The
# protocol domain stoat.chat is intentionally not matched or rewritten.
_brand_remaining = []
for _brand_root in _brand_xml_roots:
    if not _brand_root.exists():
        continue
    for _brand_file in _brand_root.rglob("*.xml"):
        _brand_text = _brand_file.read_text(encoding="utf-8")
        if (
            _visible_brand_pattern.search(_brand_text)
            or _visible_revolt_pattern.search(_brand_text)
        ):
            _brand_remaining.append(str(_brand_file.relative_to(ROOT)))
if _brand_remaining:
    raise SystemExit(
        "Old visible Stoat branding remains in XML resources: "
        + ", ".join(_brand_remaining[:20])
    )
print("Duper visible branding updated in XML resources.")


# Make the Duper changelog usable even when the public Gazette service is unavailable.
# Replace the entire API file because the earlier overlay patch can update this file
# before this script runs. Keeping the write independent of upstream function names
# prevents patch-order changes from breaking the Android build.
gazette_file = "core/api/src/commonMain/kotlin/chat/stoat/api/routes/microservices/gazette/Gazette.kt"
gazette_path = ROOT / gazette_file

gazette_source = r'''package chat.stoat.api.routes.microservices.gazette

import chat.stoat.api.StoatAPI
import chat.stoat.api.StoatHttp
import chat.stoat.api.StoatJson
import chat.stoat.api.buildUserAgent
import chat.stoat.core.model.data.STOAT_CHANGELOG
import io.ktor.client.request.get
import io.ktor.client.request.header
import io.ktor.client.statement.bodyAsText
import io.ktor.http.HttpStatusCode
import kotlinx.coroutines.CancellationException
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class GazetteChangelog(
    val id: String,
    val title: String,
    @SerialName("markdown_content") val markdownContent: String,
    @SerialName("ios_version") val iosVersion: String,
    @SerialName("android_version") val androidVersion: String,
    @SerialName("web_version") val webVersion: String,
    @SerialName("published_at") val publishedAt: String,
    @SerialName("created_at") val createdAt: String,
    @SerialName("updated_at") val updatedAt: String
)

private val DUPER_OFFLINE_CHANGELOG = GazetteChangelog(
    id = "duper-local-2026-12",
    title = "Novedades de Duper",
    markdownContent = listOf(
        "# Novedades de Duper",
        "",
        "Este resumen está guardado en la aplicación para que esta sección siga funcionando aunque el servicio externo no esté disponible.",
        "",
        "## Cambios incluidos",
        "",
        "- **Marca Duper:** se actualizan los textos visibles de la aplicación.",
        "- **Actividad de juego:** los perfiles pueden mostrar el juego activo cuando el propio juego publica su actividad.",
        "- **Estabilidad y conexión:** se incluyen ajustes de compatibilidad y mejoras internas del cliente Android.",
        "",
        "Cuando el servicio de publicaciones vuelva a estar disponible, la aplicación cargará las novedades remotas más recientes."
    ).joinToString("\n"),
    iosVersion = "",
    androidVersion = "",
    webVersion = "",
    publishedAt = "2026-12-25T00:00:00Z",
    createdAt = "2026-12-25T00:00:00Z",
    updatedAt = "2026-12-25T00:00:00Z",
)

/**
 * Changelogs are public. Suppress the session header so no private session token
 * is sent to the separate Gazette service.
 */
private suspend fun fetchGazetteChangelog(id: String): GazetteChangelog? {
    return try {
        val response = StoatHttp.get("$STOAT_CHANGELOG/v1/changelogs/$id") {
            header("User-Agent", buildUserAgent())
            header(StoatAPI.TOKEN_HEADER_NAME, "")
        }
        when (response.status) {
            HttpStatusCode.OK -> StoatJson.decodeFromString(response.bodyAsText())
            HttpStatusCode.NotFound -> null
            else -> null
        }
    } catch (error: CancellationException) {
        throw error
    } catch (_: Exception) {
        null
    }
}

suspend fun getLatestChangelog(): GazetteChangelog {
    return fetchGazetteChangelog("latest") ?: DUPER_OFFLINE_CHANGELOG
}

suspend fun getChangelogById(id: String): GazetteChangelog {
    val requestedId = if (id == DUPER_OFFLINE_CHANGELOG.id) "latest" else id
    return fetchGazetteChangelog(requestedId) ?: DUPER_OFFLINE_CHANGELOG
}
'''
gazette_path.write_text(gazette_source, encoding="utf-8")


# Discord-style chat formatting and rich embed rendering.
# The base renderer already supports CommonMark/GFM (bold, italic, strike-through,
# code, lists, headings, block quotes and masked links) plus custom spoilers,
# mentions, timestamps and emotes. Add Discord's underline and multiline quote
# syntax, and make angle-bracket links suppress their generated preview.

messages_schema_file = "core/model/src/commonMain/kotlin/chat/stoat/core/model/schemas/Messages.kt"
replace_once(
    messages_schema_file,
    """    val colour: String? = null,
    val width: Long? = null,
    val height: Long? = null,
    val size: String? = null
)

@Serializable
data class Image(""",
    """    val colour: String? = null,
    val width: Long? = null,
    val height: Long? = null,
    val size: String? = null,
    @SerialName("author") val author: EmbedAuthor? = null,
    val fields: List<EmbedField>? = null,
    val footer: EmbedFooter? = null,
    val timestamp: String? = null,
    val thumbnail: Image? = null,
    @SerialName("color") val discordColor: Long? = null
)

@Serializable
data class EmbedAuthor(
    val name: String? = null,
    val url: String? = null,
    @SerialName("icon_url") val iconURL: String? = null,
)

@Serializable
data class EmbedField(
    val name: String = "",
    val value: String = "",
    val inline: Boolean = false,
)

@Serializable
data class EmbedFooter(
    val text: String? = null,
    @SerialName("icon_url") val iconURL: String? = null,
)

@Serializable
data class Image(""",
)

# Render Discord-like author, thumbnails, fields, footer and timestamp when
# these are supplied by the embed provider. Older API payloads remain valid.
embed_file = "shared/src/commonMain/kotlin/chat/stoat/composables/chat/Embed.kt"
replace_once(
    embed_file,
    "import androidx.compose.foundation.layout.height\n",
    "import androidx.compose.foundation.layout.height\n"
    "import androidx.compose.foundation.layout.heightIn\n",
)
replace_once(
    embed_file,
    "import chat.stoat.core.model.schemas.Embed\n",
    "import chat.stoat.core.model.schemas.Embed\n"
    "import chat.stoat.core.model.schemas.EmbedField\n",
)
replace_once(
    embed_file,
    """    val stripeBrush = embed.colour?.let { BrushCompat.parseColour(it) }
        ?: defaultSpecialAccentColour(embed.special)?.let { Brush.solidColor(it) }
        ?: Brush.solidColor(MaterialTheme.colorScheme.primary)""",
    """    val stripeBrush = embed.colour?.let { BrushCompat.parseColour(it) }
        ?: embed.discordColor?.let {
            BrushCompat.parseColour("#" + it.toString(16).padStart(6, '0').takeLast(6))
        }
        ?: defaultSpecialAccentColour(embed.special)?.let { Brush.solidColor(it) }
        ?: Brush.solidColor(MaterialTheme.colorScheme.primary)""",
)
replace_once(
    embed_file,
    """        val hasSiteRow = siteLabel != null || creatorName != null

        // Site / creator row""",
    """        val hasSiteRow = siteLabel != null || creatorName != null

        // Discord-style author row.
        embed.author?.takeIf { !it.name.isNullOrBlank() || !it.iconURL.isNullOrBlank() }?.let { author ->
            Row(
                verticalAlignment = Alignment.CenterVertically,
                modifier = Modifier.padding(bottom = 7.dp),
            ) {
                author.iconURL?.takeIf {
                    it.isNotBlank() && !it.endsWith(".svg", ignoreCase = true)
                }?.let { icon ->
                    RemoteImage(
                        url = asJanuaryProxyUrl(icon),
                        modifier = Modifier.size(22.dp).clip(RoundedCornerShape(50)),
                        contentScale = ContentScale.Crop,
                        description = null,
                    )
                    Spacer(Modifier.width(7.dp))
                }
                author.name?.takeIf { it.isNotBlank() }?.let { name ->
                    Text(
                        text = name,
                        style = MaterialTheme.typography.labelMedium,
                        color = if (author.url.isNullOrBlank()) {
                            MaterialTheme.colorScheme.onSurface
                        } else {
                            MaterialTheme.colorScheme.primary
                        },
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        modifier = if (author.url.isNullOrBlank()) Modifier
                        else Modifier.clickable { author.url?.let(onLinkClick) },
                    )
                }
            }
        }

        // Site / creator row""",
)
replace_once(
    embed_file,
    """                    Text(
                        text = it,
                        fontWeight = FontWeight.Bold
                    )""",
    """                    Text(
                        text = it,
                        fontWeight = FontWeight.Bold,
                        color = if (embedLink != null) {
                            MaterialTheme.colorScheme.primary
                        } else {
                            MaterialTheme.colorScheme.onSurface
                        },
                    )""",
)
replace_once(
    embed_file,
    """        // Description
        val hasDescription = !embed.description.isNullOrBlank()
        if (hasDescription) {
            ChatMarkdown(
                content = embed.description!!,
                serverId = serverId,
                modifier = Modifier.padding(top = if (hasTitleRow || hasSiteRow) 6.dp else 0.dp)
            )
        }

        // Image""",
    """        // Description and Discord-style thumbnail.
        val hasDescription = !embed.description.isNullOrBlank()
        val thumbnailUrl = embed.thumbnail?.url?.takeIf {
            it.isNotBlank() && !it.endsWith(".svg", ignoreCase = true)
        }
        if (hasDescription && thumbnailUrl != null) {
            Row(
                horizontalArrangement = Arrangement.spacedBy(10.dp),
                verticalAlignment = Alignment.Top,
                modifier = Modifier.padding(top = if (hasTitleRow || hasSiteRow) 6.dp else 0.dp),
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    ChatMarkdown(
                        content = embed.description!!,
                        serverId = serverId,
                    )
                }
                RemoteImage(
                    url = asJanuaryProxyUrl(thumbnailUrl),
                    modifier = Modifier
                        .size(84.dp)
                        .clip(MaterialTheme.shapes.small)
                        .clickable { embedLink?.let(onLinkClick) },
                    contentScale = ContentScale.Crop,
                    description = null,
                )
            }
        } else {
            if (hasDescription) {
                ChatMarkdown(
                    content = embed.description!!,
                    serverId = serverId,
                    modifier = Modifier.padding(top = if (hasTitleRow || hasSiteRow) 6.dp else 0.dp)
                )
            }
            if (thumbnailUrl != null) {
                RemoteImage(
                    url = asJanuaryProxyUrl(thumbnailUrl),
                    modifier = Modifier
                        .padding(top = 8.dp)
                        .size(84.dp)
                        .clip(MaterialTheme.shapes.small)
                        .clickable { embedLink?.let(onLinkClick) },
                    contentScale = ContentScale.Crop,
                    description = null,
                )
            }
        }

        // Discord-style fields. Consecutive inline fields share a row.
        val embedFields = embed.fields.orEmpty().take(25)
        var fieldIndex = 0
        while (fieldIndex < embedFields.size) {
            val field = embedFields[fieldIndex]
            if (field.inline) {
                val rowFields = embedFields.drop(fieldIndex)
                    .takeWhile { it.inline }
                    .take(3)
                Row(
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                    modifier = Modifier.fillMaxWidth().padding(top = 8.dp),
                ) {
                    rowFields.forEach { rowField ->
                        EmbedFieldContent(
                            field = rowField,
                            serverId = serverId,
                            modifier = Modifier.weight(1f),
                        )
                    }
                    repeat(3 - rowFields.size) {
                        Spacer(Modifier.weight(1f))
                    }
                }
                fieldIndex += rowFields.size
            } else {
                EmbedFieldContent(
                    field = field,
                    serverId = serverId,
                    modifier = Modifier.fillMaxWidth().padding(top = 8.dp),
                )
                fieldIndex++
            }
        }

        // Image""",
)
replace_once(
    embed_file,
    """                    .aspectRatio(ratio),""",
    """                    .aspectRatio(ratio)
                    .heightIn(max = 360.dp),""",
)
replace_once(
    embed_file,
    """            SpecialEmbedSwitch(
                embed = embed,
                onLinkClick = onLinkClick,
            )
        }
    }
}

@Composable
fun Embed(""",
    """            SpecialEmbedSwitch(
                embed = embed,
                onLinkClick = onLinkClick,
            )
        }

        // Discord-style footer with optional icon and publication date.
        val footerText = embed.footer?.text?.takeIf { it.isNotBlank() }
        val footerDate = embed.timestamp?.takeIf { it.isNotBlank() }?.substringBefore('T')
        val footerIcon = embed.footer?.iconURL?.takeIf {
            it.isNotBlank() && !it.endsWith(".svg", ignoreCase = true)
        }
        if (footerText != null || footerDate != null || footerIcon != null) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                modifier = Modifier.padding(top = 10.dp),
            ) {
                footerIcon?.let { icon ->
                    RemoteImage(
                        url = asJanuaryProxyUrl(icon),
                        modifier = Modifier.size(18.dp).clip(RoundedCornerShape(50)),
                        contentScale = ContentScale.Crop,
                        description = null,
                    )
                    Spacer(Modifier.width(6.dp))
                }
                val footerLine = listOfNotNull(footerText, footerDate).joinToString(" · ")
                Text(
                    text = footerLine,
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
            }
        }
    }
}

@Composable
private fun EmbedFieldContent(
    field: EmbedField,
    serverId: String?,
    modifier: Modifier = Modifier,
) {
    Column(modifier = modifier) {
        if (field.name.isNotBlank()) {
            Text(
                text = field.name,
                style = MaterialTheme.typography.labelLarge,
                fontWeight = FontWeight.SemiBold,
                color = MaterialTheme.colorScheme.onSurface,
            )
        }
        if (field.value.isNotBlank()) {
            ChatMarkdown(
                content = field.value,
                serverId = serverId,
            )
        }
    }
}

@Composable
fun Embed(""",
)

# Support Discord's <https://example.com> syntax: keep the link clickable,
# but omit its automatically-generated card when the URL is wrapped in <>.
message_file = "shared/src/commonMain/kotlin/chat/stoat/composables/chat/Message.kt"
replace_once(
    message_file,
    """@OptIn(ExperimentalFoundationApi::class, ExperimentalLayoutApi::class)
@Composable
fun Message(""",
    """internal fun discordSuppressesEmbedPreview(content: String?, url: String): Boolean {
    if (content.isNullOrEmpty() || url.isBlank()) return false
    var searchFrom = 0
    while (searchFrom < content.length) {
        val urlStart = content.indexOf(url, startIndex = searchFrom)
        if (urlStart < 0) return false

        var left = urlStart - 1
        while (left >= 0 && content[left].isWhitespace()) left--
        var right = urlStart + url.length
        while (right < content.length && content[right].isWhitespace()) right++

        if (left >= 0 && right < content.length && content[left] == '<' && content[right] == '>') {
            return true
        }
        searchFrom = urlStart + url.length
    }
    return false
}

@OptIn(ExperimentalFoundationApi::class, ExperimentalLayoutApi::class)
@Composable
fun Message(""",
)
replace_once(
    message_file,
    """                        message.embeds?.let {
                            it.forEach { embed ->
                                if (GifboxEmbeds.isGifbox(embed)) {""",
    """                        message.embeds?.let {
                            it.forEach { embed ->
                                val embedUrl = embed.originalURL ?: embed.url
                                if (embedUrl != null && discordSuppressesEmbedPreview(message.content, embedUrl)) {
                                    return@forEach
                                }

                                if (GifboxEmbeds.isGifbox(embed)) {""",
)
replace_once(
    message_file,
    """                                                embed.special == null &&
                                                embed.video == null""",
    """                                                embed.special == null &&
                                                embed.video == null &&
                                                embed.author == null &&
                                                embed.fields.isNullOrEmpty() &&
                                                embed.footer == null &&
                                                embed.thumbnail == null &&
                                                embed.timestamp == null &&
                                                embed.discordColor == null""",
)
replace_once(
    message_file,
    """                                    "Website", "Text" -> {""",
    """                                    "Website", "Text", "Rich" -> {""",
)

# Discord underline syntax uses __text__; ordinary **text** remains bold.
markdown_file = "shared/src/commonMain/kotlin/chat/stoat/composables/markdown/prose/ChatMarkdown.kt"
replace_once(
    markdown_file,
    """    val processed = remember(content) { easyLineBreaks(content) }""",
    """    val processed = remember(content) {
        easyLineBreaks(expandDiscordMultilineQuotes(content))
    }""",
)
replace_once(
    markdown_file,
    """private const val CONCEALED_INLINE_PREFIX = "concealed:"
""",
    """private const val CONCEALED_INLINE_PREFIX = "concealed:"

/**
 * Discord's >>> prefix quotes this line and every remaining line in the message.
 * Convert it to standard Markdown blockquote lines before parsing.
 */
private fun expandDiscordMultilineQuotes(content: String): String {
    var quoteRestOfMessage = false
    return content.split('\\n').joinToString("\\n") { line ->
        when {
            line.startsWith(">>> ") -> {
                quoteRestOfMessage = true
                "> " + line.removePrefix(">>> ")
            }
            line == ">>>" -> {
                quoteRestOfMessage = true
                ">"
            }
            quoteRestOfMessage -> if (line.isEmpty()) ">" else "> " + line
            else -> line
        }
    }
}
""",
)
replace_once(
    markdown_file,
    """            when (child.type) {
                SPOILER_ELEMENT_TYPE -> {""",
    """            when (child.type.toString()) {
                "STRONG" -> {
                    val raw = child.getTextInNode(content).toString()
                    if (raw.startsWith("__") && raw.endsWith("__") && raw.length >= 4) {
                        val underlineContent = buildAnnotatedString {
                            withStyle(SpanStyle(textDecoration = TextDecoration.Underline)) {
                                buildMarkdownAnnotatedString(
                                    content = content,
                                    children = child.children.drop(1).dropLast(1),
                                    annotatorSettings = DefaultAnnotatorSettings(
                                        linkTextSpanStyle = textLinkStyle,
                                        codeSpanStyle = codeSpanStyle,
                                        annotator = spoilerAwareAnnotator,
                                    ),
                                )
                            }
                        }
                        append(underlineContent)
                        true
                    } else {
                        false
                    }
                }
                else -> when (child.type) {
                SPOILER_ELEMENT_TYPE -> {""",
)
replace_once(
    markdown_file,
    """                else -> false
            }
        }
        spoilerAwareAnnotator""",
    """                else -> false
                }
            }
        }
        spoilerAwareAnnotator""",
)

