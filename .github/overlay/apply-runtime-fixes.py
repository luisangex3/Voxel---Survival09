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
# Later performance patches refine the failure branch inside this block, so
# validate its durable marker rather than matching the original full block.
channel_source = (ROOT / channel_file).read_text(encoding="utf-8")
if "val uploadSemaphore = Semaphore(2)" not in channel_source:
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

replace_once(
    avatar_file,
    """        } else {
            RemoteImage(
                url = "$STOAT_BASE/users/${userId.ifBlank { "0".repeat(26) }}/default_avatar",
                description = stringResource(Res.string.avatar_alt, username),
                allowAnimation = allowAnimation,
                modifier = Modifier
                    .clip(shape)
                    .size(size)
                    .then(
                        if (presence != null) {
                            Modifier.bottomEndCircleCutout(presenceSize)
                        } else {
                            Modifier
                        }
                    )
                    .then(
                        if (onLongClick != null || onClick != null) {
                            Modifier
                                .combinedClickable(
                                    onClick = { onClick?.invoke() },
                                    onLongClick = { onLongClick?.invoke() }
                                )
                        } else {
                            Modifier
                        }
                    )
            )
        }
""",
    """        } else {
            val avatarBackground = when ((userId.hashCode() and 0x7fffffff) % 6) {
                0 -> Color(0xFF6558D3)
                1 -> Color(0xFF386C9E)
                2 -> Color(0xFF23856F)
                3 -> Color(0xFFB26A3C)
                4 -> Color(0xFF9A548B)
                else -> Color(0xFF596F95)
            }
            Box(
                modifier = Modifier
                    .clip(shape)
                    .size(size)
                    .background(avatarBackground)
                    .then(
                        if (presence != null) {
                            Modifier.bottomEndCircleCutout(presenceSize)
                        } else {
                            Modifier
                        }
                    )
                    .then(
                        if (onLongClick != null || onClick != null) {
                            Modifier
                                .combinedClickable(
                                    onClick = { onClick?.invoke() },
                                    onLongClick = { onLongClick?.invoke() }
                                )
                        } else {
                            Modifier
                        }
                    ),
                contentAlignment = Alignment.Center
            ) {
                Text(
                    text = username.firstOrNull()?.uppercase() ?: "?",
                    color = Color.White,
                    style = MaterialTheme.typography.labelLarge
                )
            }
        }
""",
    "generate local fallback avatars instead of unauthenticated default avatar requests",
)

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


# Make the mention picker usable in DMs and group chats, and make token
# detection work across spaces, tabs and line breaks. The base autocomplete
# already knows how to resolve DM recipients and group members; the composer
# previously blocked those paths by requiring a server ID.
message_field = "shared/src/commonMain/kotlin/chat/stoat/composables/chat/MessageField.kt"
replace_once(
    message_field,
    """import androidx.compose.foundation.lazy.LazyRow
""",
    """import androidx.compose.foundation.lazy.LazyColumn
""",
)
replace_once(
    message_field,
    """private fun TextFieldState.lastWord(): String? {
    return this.text.substring(0, this.selection.min)
        .split(" ").lastOrNull()
}

private fun CharSequence.lastWordStartsAt(): Int {
    return this.lastIndexOf(" ")
}
""",
    """private fun TextFieldState.lastWord(): String? {
    val text = this.text
    val cursor = this.selection.min.coerceIn(0, text.length)
    val start = text.substring(0, cursor).indexOfLast { it.isWhitespace() } + 1
    return text.substring(start, cursor).takeIf { it.isNotEmpty() }
}

private fun CharSequence.lastWordStartsAt(): Int {
    return this.indexOfLast { it.isWhitespace() }
}
""",
)
replace_block(
    message_field,
    "                    lastWord.startsWith('@') -> {",
    "\n                    lastWord.startsWith('#') -> {",
    """                    lastWord.startsWith('@') -> {
                        if (channelId != null) {
                            autocompleteSuggestions.addAll(
                                Autocomplete.userOrRole(
                                    channelId,
                                    serverId,
                                    lastWord.substring(1)
                                )
                            )
                        }
                    }""",
)
replace_once(
    message_field,
    """            LazyRow(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 8.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                state = autocompleteSuggestionState
            ) {""",
    """            LazyColumn(
                modifier = Modifier
                    .fillMaxWidth()
                    .heightIn(max = 232.dp)
                    .padding(horizontal = 8.dp),
                horizontalAlignment = Alignment.Start,
                verticalArrangement = Arrangement.spacedBy(4.dp),
                state = autocompleteSuggestionState
            ) {""",
)

message_field_source = (ROOT / message_field).read_text(encoding="utf-8")
expected_dm_mention_branch = """                    lastWord.startsWith('@') -> {
                        if (channelId != null) {
                            autocompleteSuggestions.addAll(
                                Autocomplete.userOrRole(
                                    channelId,
                                    serverId,
                                    lastWord.substring(1)
                                )
                            )
                        }
                    }"""
if expected_dm_mention_branch not in message_field_source:
    raise SystemExit("DM/group mention autocomplete patch did not apply exactly.")
if "if (channelId != null && serverId != null)" in message_field_source:
    raise SystemExit("The old server-only mention guard is still present.")

print("Duper mention picker: DM/group resolution, newline-safe token parsing and vertical suggestions applied.")


# Duper custom embeds and polls: the existing message model already carries
# embeds; extend it with a backward-compatible schema and expose authenticated
# Supabase API routes through the Android channel client.
messages_file = "core/model/src/commonMain/kotlin/chat/stoat/core/model/schemas/Messages.kt"
old_embed_model = """@Serializable
data class Embed(
    val type: String? = null,
    val url: String? = null,

    @SerialName("original_url")
    val originalURL: String? = null,

    val special: Special? = null,
    val title: String? = null,
    val description: String? = null,
    val image: Image? = null,
    val video: Image? = null,

    @SerialName("icon_url")
    val iconURL: String? = null,

    @SerialName("site_name")
    val siteName: String? = null,

    val colour: String? = null,
    val width: Long? = null,
    val height: Long? = null,
    val size: String? = null
)
"""
new_embed_model = """@Serializable
data class Embed(
    val type: String? = null,
    val url: String? = null,

    @SerialName("original_url")
    val originalURL: String? = null,

    val special: Special? = null,
    val title: String? = null,
    val description: String? = null,
    val image: Image? = null,
    val video: Image? = null,
    val thumbnail: Image? = null,
    val author: EmbedAuthor? = null,
    val footer: EmbedFooter? = null,
    val fields: List<EmbedField>? = null,
    val timestamp: String? = null,
    val poll: MessagePoll? = null,

    @SerialName("icon_url")
    val iconURL: String? = null,

    @SerialName("site_name")
    val siteName: String? = null,

    val colour: String? = null,
    val width: Long? = null,
    val height: Long? = null,
    val size: String? = null
)

@Serializable
data class EmbedAuthor(
    val name: String? = null,
    val url: String? = null,
    @SerialName("icon_url") val iconURL: String? = null,
)

@Serializable
data class EmbedFooter(
    val text: String? = null,
    @SerialName("icon_url") val iconURL: String? = null,
)

@Serializable
data class EmbedField(
    val name: String,
    val value: String,
    val inline: Boolean = false,
)

@Serializable
data class MessagePoll(
    val id: String,
    val question: String,
    @SerialName("allow_multiselect") val allowMultiselect: Boolean = false,
    @SerialName("expires_at") val expiresAt: String? = null,
    @SerialName("closed_at") val closedAt: String? = null,
    @SerialName("is_closed") val isClosed: Boolean = false,
    @SerialName("total_votes") val totalVotes: Int = 0,
    @SerialName("my_votes") val myVotes: List<String> = emptyList(),
    @SerialName("created_by") val createdBy: String? = null,
    val options: List<MessagePollOption> = emptyList(),
)

@Serializable
data class MessagePollOption(
    val id: String,
    val text: String,
    val position: Int = 0,
    val votes: Int = 0,
    @SerialName("me_voted") val meVoted: Boolean = false,
)
"""
replace_once(messages_file, old_embed_model, new_embed_model)

channel_file = "core/api/src/commonMain/kotlin/chat/stoat/api/routes/channel/Channel.kt"
replace_once(
    channel_file,
    """import chat.stoat.core.model.schemas.Message
""",
    """import chat.stoat.core.model.schemas.Message
import chat.stoat.core.model.schemas.Embed
import chat.stoat.core.model.schemas.MessagePoll
""",
)
replace_once(
    channel_file,
    """data class SendMessageBody(
    val content: String,
    val nonce: String = ULID.makeNext(),
    val replies: List<SendMessageReply> = emptyList(),
    val attachments: List<String>?
)""",
    """data class SendMessageBody(
    val content: String,
    val nonce: String = ULID.makeNext(),
    val replies: List<SendMessageReply> = emptyList(),
    val attachments: List<String>?,
    val embeds: List<Embed>? = null,
)""",
)
replace_once(
    channel_file,
    """    replies: List<SendMessageReply>? = null,
    attachments: List<String>? = null,
    idempotencyKey: String = ULID.makeNext()
): String {""",
    """    replies: List<SendMessageReply>? = null,
    attachments: List<String>? = null,
    idempotencyKey: String = ULID.makeNext(),
    embeds: List<Embed>? = null,
): String {""",
)
replace_once(
    channel_file,
    """                replies = replies ?: emptyList(),
                attachments = attachments
            )""",
    """                replies = replies ?: emptyList(),
                attachments = attachments,
                embeds = embeds,
            )""",
)

poll_api = """
@Serializable
private data class CreatePollBody(
    val question: String,
    val options: List<String>,
    @SerialName("allow_multiselect") val allowMultiselect: Boolean = false,
    @SerialName("duration_hours") val durationHours: Int = 24,
    val nonce: String = ULID.makeNext(),
)

@Serializable
private data class CastPollVoteBody(
    @SerialName("option_id") val optionId: String,
)

suspend fun createPoll(
    channelId: String,
    question: String,
    options: List<String>,
    allowMultiselect: Boolean = false,
    durationHours: Int = 24,
    nonce: String = ULID.makeNext(),
): Message {
    val response = StoatHttp.post("/channels/$channelId/polls".api()) {
        contentType(ContentType.Application.Json)
        setBody(CreatePollBody(question, options, allowMultiselect, durationHours, nonce))
    }
    val responseContent = response.bodyAsText()
    if (!response.status.isSuccess()) {
        throw Exception(apiError(responseContent, response.status.value))
    }
    return StoatJson.decodeFromString(Message.serializer(), responseContent)
}

suspend fun castPollVote(channelId: String, pollId: String, optionId: String): MessagePoll {
    val response = StoatHttp.put("/channels/$channelId/polls/$pollId/votes".api()) {
        contentType(ContentType.Application.Json)
        setBody(CastPollVoteBody(optionId))
    }
    val responseContent = response.bodyAsText()
    if (!response.status.isSuccess()) {
        throw Exception(apiError(responseContent, response.status.value))
    }
    return StoatJson.decodeFromString(MessagePoll.serializer(), responseContent)
}

suspend fun removePollVote(channelId: String, pollId: String, optionId: String): MessagePoll {
    val response = StoatHttp.delete("/channels/$channelId/polls/$pollId/votes/$optionId".api())
    val responseContent = response.bodyAsText()
    if (!response.status.isSuccess()) {
        throw Exception(apiError(responseContent, response.status.value))
    }
    return StoatJson.decodeFromString(MessagePoll.serializer(), responseContent)
}

suspend fun endPoll(channelId: String, pollId: String): MessagePoll {
    val response = StoatHttp.post("/channels/$channelId/polls/$pollId/end".api())
    val responseContent = response.bodyAsText()
    if (!response.status.isSuccess()) {
        throw Exception(apiError(responseContent, response.status.value))
    }
    return StoatJson.decodeFromString(MessagePoll.serializer(), responseContent)
}

"""
replace_once(
    channel_file,
    "suspend fun editMessage(channelId: String, messageId: String, newContent: String? = null) {",
    poll_api + "suspend fun editMessage(channelId: String, messageId: String, newContent: String? = null) {",
)

print("Duper custom embeds and polls Android data model applied.")


 
# Rich embed display and interactive poll cards.
embed_ui_file = "shared/src/commonMain/kotlin/chat/stoat/composables/chat/Embed.kt"
replace_once(
    embed_ui_file,
    """import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
""",
    """import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import kotlinx.coroutines.launch
""",
)
replace_once(
    embed_ui_file,
    """import chat.stoat.core.model.schemas.Embed
""",
    """import chat.stoat.core.model.schemas.Embed
import chat.stoat.core.model.schemas.MessagePoll
""",
)
replace_once(
    embed_ui_file,
    """        val hasSiteRow = siteLabel != null || creatorName != null

        // Site / creator row
""",
    """        val hasSiteRow = siteLabel != null || creatorName != null

        embed.author?.let { author ->
            val authorUrl = author.url
            author.name?.takeIf { it.isNotBlank() }?.let { authorName ->
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    modifier = Modifier.padding(bottom = 5.dp),
                ) {
                    Text(
                        text = authorName,
                        style = MaterialTheme.typography.labelMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        modifier = if (authorUrl != null) {
                            Modifier.clickable { onLinkClick(authorUrl) }
                        } else Modifier,
                    )
                }
            }
        }

        // Site / creator row
""",
)
replace_once(
    embed_ui_file,
    """        // Special embed
        if (embed.special != null) {
""",
    """        embed.fields?.takeIf { it.isNotEmpty() }?.let { fields ->
            Spacer(modifier = Modifier.height(6.dp))
            fields.forEach { field ->
                Column(modifier = Modifier.padding(bottom = 5.dp)) {
                    Text(
                        text = field.name,
                        style = MaterialTheme.typography.labelMedium,
                        fontWeight = FontWeight.Bold,
                    )
                    Text(
                        text = field.value,
                        style = MaterialTheme.typography.bodySmall,
                    )
                }
            }
        }

        embed.footer?.text?.takeIf { it.isNotBlank() }?.let { footerText ->
            Spacer(modifier = Modifier.height(6.dp))
            Text(
                text = listOfNotNull(footerText, embed.timestamp).joinToString(" · "),
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
        }

        // Special embed
        if (embed.special != null) {
""",
)
replace_once(
    embed_ui_file,
    """@Composable
fun Embed(""",
    """__POLL_CARD_INSERT_MARKER__
@Composable
fun Embed(""",
)
replace_once(
    embed_ui_file,
    "__POLL_CARD_INSERT_MARKER__",
    """@Composable
fun PollCard(
    poll: MessagePoll,
    canEnd: Boolean,
    onVote: suspend (String) -> MessagePoll,
    onRemoveVote: suspend (String) -> MessagePoll,
    onEnd: suspend () -> MessagePoll,
) {
    val scope = rememberCoroutineScope()
    var currentPoll by remember(poll.id) { mutableStateOf(poll) }
    var isBusy by remember { mutableStateOf(false) }
    var errorText by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(poll) {
        if (poll.id == currentPoll.id && poll.totalVotes >= currentPoll.totalVotes) {
            val selected = currentPoll.myVotes
            currentPoll = poll.copy(
                myVotes = selected,
                options = poll.options.map { option ->
                    option.copy(meVoted = option.id in selected)
                },
            )
        }
    }

    fun runAction(action: suspend () -> MessagePoll) {
        if (isBusy || currentPoll.isClosed) return
        scope.launch {
            isBusy = true
            errorText = null
            try {
                currentPoll = action()
            } catch (e: Exception) {
                errorText = e.message ?: "No se pudo actualizar la encuesta."
            } finally {
                isBusy = false
            }
        }
    }

    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(MaterialTheme.shapes.medium)
            .background(MaterialTheme.colorScheme.surfaceContainer)
            .padding(12.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        Text(currentPoll.question, fontWeight = FontWeight.Bold)
        currentPoll.options.forEach { option ->
            TextButton(
                enabled = !currentPoll.isClosed && !isBusy,
                onClick = {
                    runAction {
                        if (option.meVoted) onRemoveVote(option.id) else onVote(option.id)
                    }
                },
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text(
                    text = (if (option.meVoted) "✓ " else "") +
                        option.text + "  ·  " + option.votes.toString(),
                    modifier = Modifier.fillMaxWidth(),
                    color = if (option.meVoted) MaterialTheme.colorScheme.primary
                    else MaterialTheme.colorScheme.onSurface,
                )
            }
        }
        Text(
            text = currentPoll.totalVotes.toString() + " votos" +
                if (currentPoll.isClosed) " · Cerrada" else " · " + (currentPoll.expiresAt ?: ""),
            style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        if (canEnd && !currentPoll.isClosed) {
            TextButton(
                enabled = !isBusy,
                onClick = { runAction(onEnd) },
            ) { Text("Cerrar encuesta") }
        }
        errorText?.let {
            Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
        }
    }
}

""",
)

print("Duper poll card and rich embed rendering applied.")


# Render poll messages, allow authenticated voting, and fan out live count updates
# through the event stream already consumed by the Android channel ViewModel.
message_ui_file = "shared/src/commonMain/kotlin/chat/stoat/composables/chat/Message.kt"
replace_once(
    message_ui_file,
    """import chat.stoat.api.routes.channel.react
""",
    """import chat.stoat.api.routes.channel.react
import chat.stoat.api.routes.channel.castPollVote
import chat.stoat.api.routes.channel.removePollVote
import chat.stoat.api.routes.channel.endPoll
""",
)
replace_once(
    message_ui_file,
    """                                when (embed.type) {
                                    "Website", "Text" -> {""",
    """                                when (embed.type) {
                                    "poll" -> {
                                        val poll = embed.poll
                                        val channelId = message.channel
                                        if (poll != null && channelId != null) {
                                            Spacer(modifier = Modifier.height(8.dp))
                                            PollCard(
                                                poll = poll,
                                                canEnd = poll.createdBy == StoatAPI.selfId,
                                                onVote = { optionId ->
                                                    castPollVote(channelId, poll.id, optionId)
                                                },
                                                onRemoveVote = { optionId ->
                                                    removePollVote(channelId, poll.id, optionId)
                                                },
                                                onEnd = {
                                                    endPoll(channelId, poll.id)
                                                },
                                            )
                                            Spacer(modifier = Modifier.height(8.dp))
                                        }
                                    }

                                    "Website", "Text" -> {""",
)
replace_once(
    message_ui_file,
    """                                            embed.title == null &&
                                                embed.description == null &&
                                                embed.iconURL == null &&
                                                embed.image == null &&
                                                embed.special == null &&
                                                embed.video == null""",
    """                                            embed.title == null &&
                                                embed.description == null &&
                                                embed.iconURL == null &&
                                                embed.image == null &&
                                                embed.thumbnail == null &&
                                                embed.author == null &&
                                                embed.footer == null &&
                                                embed.fields.isNullOrEmpty() &&
                                                embed.poll == null &&
                                                embed.special == null &&
                                                embed.video == null""",
)

# The server sends a channel-scoped PollUpdate event with aggregate counts only.
# Per-user vote selections are retained locally and never broadcast.
receivable_file = "core/api/src/commonMain/kotlin/chat/stoat/api/realtime/frames/receivable/ReceivableFrames.kt"
replace_once(
    receivable_file,
    "import chat.stoat.core.model.schemas.Message\n",
    "import chat.stoat.core.model.schemas.Message\n"
    "import chat.stoat.core.model.schemas.MessagePoll\n",
)
replace_once(
    receivable_file,
    """@Serializable
data class MessageUpdateFrame(""",
    """@Serializable
data class PollUpdateFrame(
    val type: String = "PollUpdate",
    val channel: String,
    val id: String,
    val poll: MessagePoll,
)

@Serializable
data class MessageUpdateFrame(""",
)

socket_file = "core/api/src/commonMain/kotlin/chat/stoat/api/realtime/RealtimeSocket.kt"
replace_once(
    socket_file,
    "import chat.stoat.api.realtime.frames.receivable.MessageUpdateFrame\n",
    "import chat.stoat.api.realtime.frames.receivable.MessageUpdateFrame\n"
    "import chat.stoat.api.realtime.frames.receivable.PollUpdateFrame\n",
)
replace_once(
    socket_file,
    """            "MessageUpdate" -> {
                val messageUpdateFrame =""",
    """            "PollUpdate" -> {
                val pollUpdateFrame =
                    StoatJson.decodeFromString(PollUpdateFrame.serializer(), rawFrame)
                StoatAPI.wsFrameChannel.emit(pollUpdateFrame)
            }

            "MessageUpdate" -> {
                val messageUpdateFrame =""",
)

view_model_file = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/channel/ChannelScreenViewModel.kt"
replace_once(
    view_model_file,
    "import chat.stoat.api.realtime.frames.receivable.MessageUpdateFrame\n",
    "import chat.stoat.api.realtime.frames.receivable.MessageUpdateFrame\n"
    "import chat.stoat.api.realtime.frames.receivable.PollUpdateFrame\n",
)
replace_once(
    view_model_file,
    """                    is MessageUpdateFrame -> {
                        if (it.channel != channel?.id) return@onEach""",
    """                    is PollUpdateFrame -> {
                        if (it.channel != channel?.id) return@onEach
                        val currentMessage = items.find { item ->
                            item is ChannelScreenItem.RegularMessage && item.message.id == it.id
                        } as? ChannelScreenItem.RegularMessage ?: return@onEach
                        val currentPoll = currentMessage.message.embeds.orEmpty()
                            .firstNotNullOfOrNull { embed -> embed.poll?.takeIf { poll -> poll.id == it.poll.id } }
                        val preservedVotes = currentPoll?.myVotes.orEmpty()
                        val mergedPoll = it.poll.copy(
                            myVotes = preservedVotes,
                            options = it.poll.options.map { option ->
                                option.copy(meVoted = option.id in preservedVotes)
                            },
                        )
                        val updatedMessage = currentMessage.message.copy(
                            embeds = currentMessage.message.embeds.orEmpty().map { embed ->
                                if (embed.poll?.id == it.poll.id) embed.copy(poll = mergedPoll) else embed
                            },
                        )
                        StoatAPI.messageCache[it.id] = updatedMessage
                        updateItems(it.channel) { current ->
                            current.map { item ->
                                if (item is ChannelScreenItem.RegularMessage && item.message.id == it.id) {
                                    ChannelScreenItem.RegularMessage(updatedMessage, item.mdAst)
                                } else {
                                    item
                                }
                            }
                        }
                    }

                    is MessageUpdateFrame -> {
                        if (it.channel != channel?.id) return@onEach""",
)
print("Duper poll realtime integration applied.")


# Poll creation sheet in the message composer.
field_file = "shared/src/commonMain/kotlin/chat/stoat/composables/chat/MessageField.kt"
replace_once(
    field_file,
    "import androidx.compose.material3.AlertDialog\n",
    "import androidx.compose.material3.AlertDialog\n"
    "import androidx.compose.material3.Checkbox\n"
    "import androidx.compose.material3.OutlinedTextField\n",
)
replace_once(
    field_file,
    "    onSendMessage: () -> Unit,\n",
    "    onSendMessage: () -> Unit,\n"
    "    onCreatePoll: (String, List<String>, Boolean, Int) -> Unit = { _, _, _, _ -> },\n",
)
replace_once(
    field_file,
    "    var isVoiceRecordingCancelArmed by remember { mutableStateOf(false) }\n",
    "    var isVoiceRecordingCancelArmed by remember { mutableStateOf(false) }\n"
    "    var isPollDialogOpen by remember { mutableStateOf(false) }\n"
    "    var pollQuestion by remember { mutableStateOf(\"\") }\n"
    "    val pollOptions = remember { mutableStateListOf(\"\", \"\") }\n"
    "    var pollAllowMultiselect by remember { mutableStateOf(false) }\n"
    "    var pollDurationHours by remember { mutableStateOf(24) }\n",
)
replace_once(
    field_file,
    """    val messageFieldShape = RoundedCornerShape(28.dp)
""",
    """    if (isPollDialogOpen) {
        val validPoll = pollQuestion.trim().length in 1..300 &&
            pollOptions.size in 2..10 &&
            pollOptions.all { it.trim().length in 1..55 }

        AlertDialog(
            onDismissRequest = { isPollDialogOpen = false },
            title = { Text("Crear encuesta") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(
                        value = pollQuestion,
                        onValueChange = { pollQuestion = it.take(300) },
                        label = { Text("Pregunta") },
                        modifier = Modifier.fillMaxWidth(),
                        maxLines = 3,
                    )
                    pollOptions.forEachIndexed { index, option ->
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            OutlinedTextField(
                                value = option,
                                onValueChange = { value ->
                                    pollOptions[index] = value.take(55)
                                },
                                label = { Text("Opción " + (index + 1)) },
                                modifier = Modifier.weight(1f),
                                singleLine = true,
                            )
                            if (pollOptions.size > 2) {
                                TextButton(onClick = { pollOptions.removeAt(index) }) {
                                    Text("Quitar")
                                }
                            }
                        }
                    }
                    if (pollOptions.size < 10) {
                        TextButton(onClick = { pollOptions.add("") }) {
                            Text("Añadir opción")
                        }
                    }
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Checkbox(
                            checked = pollAllowMultiselect,
                            onCheckedChange = { pollAllowMultiselect = it },
                        )
                        Text("Permitir varias respuestas")
                    }
                    Text("Duración", style = MaterialTheme.typography.labelMedium)
                    Row(horizontalArrangement = Arrangement.spacedBy(2.dp)) {
                        listOf(24, 72, 168).forEach { hours ->
                            TextButton(onClick = { pollDurationHours = hours }) {
                                Text(
                                    when {
                                        hours == 24 -> if (pollDurationHours == hours) "✓ 24 h" else "24 h"
                                        hours == 72 -> if (pollDurationHours == hours) "✓ 3 días" else "3 días"
                                        else -> if (pollDurationHours == hours) "✓ 1 semana" else "1 semana"
                                    }
                                )
                            }
                        }
                    }
                }
            },
            confirmButton = {
                TextButton(
                    enabled = validPoll && !disabled,
                    onClick = {
                        onCreatePoll(
                            pollQuestion.trim(),
                            pollOptions.map(String::trim),
                            pollAllowMultiselect,
                            pollDurationHours,
                        )
                        isPollDialogOpen = false
                        pollQuestion = ""
                        pollOptions.clear()
                        pollOptions.addAll(listOf("", ""))
                        pollAllowMultiselect = false
                        pollDurationHours = 24
                        focusManager.clearFocus()
                    },
                ) { Text("Publicar") }
            },
            dismissButton = {
                TextButton(onClick = { isPollDialogOpen = false }) { Text("Cancelar") }
            },
        )
    }

    val messageFieldShape = RoundedCornerShape(28.dp)
""",
)
replace_once(
    field_file,
    """                    AnimatedVisibility(canAttach) {
                        Icon(
                            StoatIcons.Add.painter(),
""",
    """                    AnimatedVisibility(canAttach) {
                        Icon(
                            StoatIcons.Add.painter(),
""",
)
replace_once(
    field_file,
    """                    val colourScheme = MaterialTheme.colorScheme
                    val contentColour = LocalContentColor.current
""",
    """                    AnimatedVisibility(visible = !editMode && !disabled) {
                        Text(
                            text = "📊",
                            modifier = Modifier
                                .size(32.dp)
                                .clip(CircleShape)
                                .clickable(enabled = !isRecordingVoiceMessage) {
                                    focusManager.clearFocus()
                                    isPollDialogOpen = true
                                }
                                .padding(4.dp),
                            style = MaterialTheme.typography.bodyLarge,
                        )
                    }

                    val colourScheme = MaterialTheme.colorScheme
                    val contentColour = LocalContentColor.current
""",
)

# Send poll messages via the same authenticated channel API as regular messages.
screen_file = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/channel/ChannelScreen.kt"
replace_once(
    screen_file,
    """                                                        onSendMessage = {
                                                            viewModel.sendPendingMessage()
                                                        },
""",
    """                                                        onSendMessage = {
                                                            viewModel.sendPendingMessage()
                                                        },
                                                        onCreatePoll = { question, options, multiselect, duration ->
                                                            viewModel.sendPoll(question, options, multiselect, duration)
                                                        },
""",
)

view_model_file = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/channel/ChannelScreenViewModel.kt"
replace_once(
    view_model_file,
    "import chat.stoat.api.routes.channel.editMessage\n",
    "import chat.stoat.api.routes.channel.editMessage\n"
    "import chat.stoat.api.routes.channel.createPoll\n",
)
replace_once(
    view_model_file,
    """    fun sendPendingMessage() {
        sendMessageInternal(contentOverride = null, attachmentsOverride = null)
    }
""",
    """    fun sendPendingMessage() {
        sendMessageInternal(contentOverride = null, attachmentsOverride = null)
    }

    fun sendPoll(
        question: String,
        options: List<String>,
        allowMultiselect: Boolean,
        durationHours: Int,
    ) {
        if (isSending || editingMessage != null) return
        val targetChannelId = channel?.id ?: return
        isSending = true
        viewModelScope.launch {
            try {
                val message = createPoll(
                    channelId = targetChannelId,
                    question = question,
                    options = options,
                    allowMultiselect = allowMultiselect,
                    durationHours = durationHours,
                )
                if (channelId != targetChannelId) return@launch
                val newItem = messagesToItems(listOf(message)).firstOrNull() ?: return@launch
                updateItems(targetChannelId) { current ->
                    listOf(newItem) + current.filterNot {
                        it is ChannelScreenItem.RegularMessage && it.message.id == message.id
                    }
                }
                hasUnseenNewMessages = false
                canLoadNewer = false
                message.id?.let { messageId ->
                    runCatching { ackChannel(targetChannelId, messageId) }
                }
                scrollRequest = ChannelScrollRequest.Bottom(++requestSequence)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                Logger.withTag("ChannelScreenViewModel").e("Failed to create poll", e)
            } finally {
                isSending = false
            }
        }
    }
""",
)

print("Duper poll composer connected to channel sending.")


replace_once(
    channel_file,
    "import kotlinx.serialization.Serializable\n",
    "import kotlinx.serialization.Serializable\n"
    "import kotlinx.serialization.SerialName\n",
)


# Custom embed builder in the message composer and authenticated channel send.
field_file = "shared/src/commonMain/kotlin/chat/stoat/composables/chat/MessageField.kt"
replace_once(
    field_file,
    "import chat.stoat.core.model.schemas.Member\n",
    "import chat.stoat.core.model.schemas.Member\n"
    "import chat.stoat.core.model.schemas.Embed\n"
    "import chat.stoat.core.model.schemas.EmbedAuthor\n"
    "import chat.stoat.core.model.schemas.EmbedFooter\n"
    "import chat.stoat.core.model.schemas.EmbedField\n"
    "import chat.stoat.core.model.schemas.Image\n",
)
replace_once(
    field_file,
    "    onCreatePoll: (String, List<String>, Boolean, Int) -> Unit = { _, _, _, _ -> },\n",
    "    onCreatePoll: (String, List<String>, Boolean, Int) -> Unit = { _, _, _, _ -> },\n"
    "    onCreateEmbed: (Embed) -> Unit = {},\n",
)
replace_once(
    field_file,
    "    var pollDurationHours by remember { mutableStateOf(24) }\n",
    "    var pollDurationHours by remember { mutableStateOf(24) }\n"
    "    var isEmbedDialogOpen by remember { mutableStateOf(false) }\n"
    "    var embedAuthor by remember { mutableStateOf(\"\") }\n"
    "    var embedAuthorUrl by remember { mutableStateOf(\"\") }\n"
    "    var embedTitle by remember { mutableStateOf(\"\") }\n"
    "    var embedTitleUrl by remember { mutableStateOf(\"\") }\n"
    "    var embedDescription by remember { mutableStateOf(\"\") }\n"
    "    var embedColour by remember { mutableStateOf(\"#8B5CF6\") }\n"
    "    var embedThumbnailUrl by remember { mutableStateOf(\"\") }\n"
    "    var embedImageUrl by remember { mutableStateOf(\"\") }\n"
    "    var embedFooter by remember { mutableStateOf(\"\") }\n"
    "    var embedFieldName by remember { mutableStateOf(\"\") }\n"
    "    var embedFieldValue by remember { mutableStateOf(\"\") }\n",
)
replace_once(
    field_file,
    """    if (isPollDialogOpen) {
""",
    """    if (isEmbedDialogOpen) {
        val colourValid = embedColour.matches(Regex("^#?[0-9a-fA-F]{6}$"))
        val fieldValid = (embedFieldName.isBlank() && embedFieldValue.isBlank()) ||
            (embedFieldName.trim().length in 1..256 && embedFieldValue.trim().length in 1..1024)
        val embedValid = (embedTitle.isNotBlank() || embedDescription.isNotBlank() ||
            embedImageUrl.isNotBlank() || embedThumbnailUrl.isNotBlank() ||
            embedFieldName.isNotBlank()) && embedTitle.length <= 256 &&
            embedDescription.length <= 4096 && embedAuthor.length <= 256 &&
            embedFooter.length <= 2048 && colourValid && fieldValid &&
            !disabled

        AlertDialog(
            onDismissRequest = { isEmbedDialogOpen = false },
            title = { Text("Crear embed") },
            text = {
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .heightIn(max = 520.dp)
                        .verticalScroll(rememberScrollState()),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    OutlinedTextField(
                        value = embedAuthor,
                        onValueChange = { embedAuthor = it.take(256) },
                        label = { Text("Autor (opcional)") },
                        modifier = Modifier.fillMaxWidth(),
                        singleLine = true,
                    )
                    OutlinedTextField(
                        value = embedAuthorUrl,
                        onValueChange = { embedAuthorUrl = it.take(2048) },
                        label = { Text("Enlace del autor") },
                        modifier = Modifier.fillMaxWidth(),
                        singleLine = true,
                    )
                    OutlinedTextField(
                        value = embedTitle,
                        onValueChange = { embedTitle = it.take(256) },
                        label = { Text("Título") },
                        modifier = Modifier.fillMaxWidth(),
                        singleLine = true,
                    )
                    OutlinedTextField(
                        value = embedTitleUrl,
                        onValueChange = { embedTitleUrl = it.take(2048) },
                        label = { Text("Enlace del título") },
                        modifier = Modifier.fillMaxWidth(),
                        singleLine = true,
                    )
                    OutlinedTextField(
                        value = embedDescription,
                        onValueChange = { embedDescription = it.take(4096) },
                        label = { Text("Descripción (Markdown)") },
                        modifier = Modifier.fillMaxWidth(),
                        minLines = 3,
                        maxLines = 6,
                    )
                    OutlinedTextField(
                        value = embedColour,
                        onValueChange = { embedColour = it.take(7) },
                        label = { Text("Color hexadecimal") },
                        modifier = Modifier.fillMaxWidth(),
                        singleLine = true,
                    )
                    OutlinedTextField(
                        value = embedThumbnailUrl,
                        onValueChange = { embedThumbnailUrl = it.take(2048) },
                        label = { Text("URL de miniatura") },
                        modifier = Modifier.fillMaxWidth(),
                        singleLine = true,
                    )
                    OutlinedTextField(
                        value = embedImageUrl,
                        onValueChange = { embedImageUrl = it.take(2048) },
                        label = { Text("URL de imagen grande") },
                        modifier = Modifier.fillMaxWidth(),
                        singleLine = true,
                    )
                    OutlinedTextField(
                        value = embedFieldName,
                        onValueChange = { embedFieldName = it.take(256) },
                        label = { Text("Campo (nombre, opcional)") },
                        modifier = Modifier.fillMaxWidth(),
                        singleLine = true,
                    )
                    OutlinedTextField(
                        value = embedFieldValue,
                        onValueChange = { embedFieldValue = it.take(1024) },
                        label = { Text("Campo (valor)") },
                        modifier = Modifier.fillMaxWidth(),
                        minLines = 2,
                        maxLines = 4,
                    )
                    OutlinedTextField(
                        value = embedFooter,
                        onValueChange = { embedFooter = it.take(2048) },
                        label = { Text("Pie de página") },
                        modifier = Modifier.fillMaxWidth(),
                        singleLine = true,
                    )
                }
            },
            confirmButton = {
                TextButton(
                    enabled = embedValid,
                    onClick = {
                        val embed = Embed(
                            type = "Website",
                            url = embedTitleUrl.trim().takeIf { it.isNotBlank() },
                            title = embedTitle.trim().takeIf { it.isNotBlank() },
                            description = embedDescription.takeIf { it.isNotBlank() },
                            colour = embedColour.trim().takeIf { it.isNotBlank() },
                            image = embedImageUrl.trim().takeIf { it.isNotBlank() }?.let { Image(url = it) },
                            thumbnail = embedThumbnailUrl.trim().takeIf { it.isNotBlank() }?.let { Image(url = it) },
                            author = embedAuthor.trim().takeIf { it.isNotBlank() }?.let {
                                EmbedAuthor(
                                    name = it,
                                    url = embedAuthorUrl.trim().takeIf { value -> value.isNotBlank() },
                                )
                            },
                            footer = embedFooter.trim().takeIf { it.isNotBlank() }?.let {
                                EmbedFooter(text = it)
                            },
                            fields = if (embedFieldName.isNotBlank() && embedFieldValue.isNotBlank()) {
                                listOf(EmbedField(embedFieldName.trim(), embedFieldValue.trim()))
                            } else null,
                        )
                        onCreateEmbed(embed)
                        isEmbedDialogOpen = false
                        embedAuthor = ""
                        embedAuthorUrl = ""
                        embedTitle = ""
                        embedTitleUrl = ""
                        embedDescription = ""
                        embedColour = "#8B5CF6"
                        embedThumbnailUrl = ""
                        embedImageUrl = ""
                        embedFooter = ""
                        embedFieldName = ""
                        embedFieldValue = ""
                        focusManager.clearFocus()
                    },
                ) { Text("Publicar embed") }
            },
            dismissButton = {
                TextButton(onClick = { isEmbedDialogOpen = false }) { Text("Cancelar") }
            },
        )
    }

    if (isPollDialogOpen) {
""",
)
replace_once(
    field_file,
    """                    val colourScheme = MaterialTheme.colorScheme
                    val contentColour = LocalContentColor.current
""",
    """                    AnimatedVisibility(visible = !editMode && !disabled) {
                        Text(
                            text = "✦",
                            modifier = Modifier
                                .size(32.dp)
                                .clip(CircleShape)
                                .clickable(enabled = !isRecordingVoiceMessage) {
                                    focusManager.clearFocus()
                                    isEmbedDialogOpen = true
                                }
                                .padding(4.dp),
                            style = MaterialTheme.typography.bodyLarge,
                        )
                    }

                    val colourScheme = MaterialTheme.colorScheme
                    val contentColour = LocalContentColor.current
""",
)

screen_file = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/channel/ChannelScreen.kt"
replace_once(
    screen_file,
    """                                                        onCreatePoll = { question, options, multiselect, duration ->
                                                            viewModel.sendPoll(question, options, multiselect, duration)
                                                        },
""",
    """                                                        onCreatePoll = { question, options, multiselect, duration ->
                                                            viewModel.sendPoll(question, options, multiselect, duration)
                                                        },
                                                        onCreateEmbed = { embed ->
                                                            viewModel.sendEmbed(embed)
                                                        },
""",
)

view_model_file = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/channel/ChannelScreenViewModel.kt"
replace_once(
    view_model_file,
    "import chat.stoat.core.model.schemas.Message\n",
    "import chat.stoat.core.model.schemas.Message\n"
    "import chat.stoat.core.model.schemas.Embed\n",
)
replace_once(
    view_model_file,
    """    fun sendPendingMessage() {
        sendMessageInternal(contentOverride = null, attachmentsOverride = null)
    }
""",
    """    fun sendPendingMessage() {
        sendMessageInternal(contentOverride = null, attachmentsOverride = null)
    }

    fun sendEmbed(embed: Embed) {
        if (isSending || editingMessage != null) return
        val targetChannelId = channel?.id ?: return
        isSending = true
        viewModelScope.launch {
            try {
                val response = sendMessage(
                    channelId = targetChannelId,
                    content = "",
                    attachments = emptyList(),
                    embeds = listOf(embed),
                )
                val message = StoatJson.decodeFromString(Message.serializer(), response)
                if (channelId != targetChannelId) return@launch
                message.id?.let { StoatAPI.messageCache[it] = message }
                val newItem = messagesToItems(listOf(message)).firstOrNull() ?: return@launch
                updateItems(targetChannelId) { current ->
                    listOf(newItem) + current.filterNot {
                        it is ChannelScreenItem.RegularMessage && it.message.id == message.id
                    }
                }
                hasUnseenNewMessages = false
                canLoadNewer = false
                message.id?.let { messageId ->
                    runCatching { ackChannel(targetChannelId, messageId) }
                }
                scrollRequest = ChannelScrollRequest.Bottom(++requestSequence)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                Logger.withTag("ChannelScreenViewModel").e("Failed to create embed", e)
            } finally {
                isSending = false
            }
        }
    }
""",
)

print("Duper embed composer connected to channel sending.")


# Display custom embed thumbnails, including links created in the Duper composer.
replace_once(
    embed_ui_file,
    """        // Image
        if (!handlesSpecialMedia) {
""",
    """        embed.thumbnail?.url
            ?.takeIf { it.isNotBlank() && !it.endsWith(".svg", ignoreCase = true) }
            ?.let { thumbnailUrl ->
                Spacer(modifier = Modifier.height(6.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.End,
                ) {
                    RemoteImage(
                        url = asJanuaryProxyUrl(thumbnailUrl),
                        modifier = Modifier
                            .size(88.dp)
                            .clip(MaterialTheme.shapes.medium)
                            .then(
                                if (embedLink != null) {
                                    Modifier.clickable { onLinkClick(embedLink) }
                                } else Modifier
                            ),
                        contentScale = ContentScale.Crop,
                        description = null,
                    )
                }
            }

        // Image
        if (!handlesSpecialMedia) {
""",
)


# Moderation command picker and real server-side actions.
field_file = "shared/src/commonMain/kotlin/chat/stoat/composables/chat/MessageField.kt"
replace_once(
    field_file,
    "    onCreateEmbed: (Embed) -> Unit = {},\n",
    "    onCreateEmbed: (Embed) -> Unit = {},\n"
    "    onExecuteModerationCommand: (String, String, String, Int, Long) -> Unit = { _, _, _, _, _ -> },\n",
)
replace_once(
    field_file,
    "    var embedFieldValue by remember { mutableStateOf(\"\") }\n",
    "    var embedFieldValue by remember { mutableStateOf(\"\") }\n"
    "    var moderationDialogOpen by remember { mutableStateOf(false) }\n"
    "    var moderationCommand by remember { mutableStateOf(\"ban\") }\n"
    "    var moderationTarget by remember { mutableStateOf(\"\") }\n"
    "    var moderationReason by remember { mutableStateOf(\"\") }\n"
    "    var moderationDurationHours by remember { mutableStateOf(\"24\") }\n"
    "    var moderationDeleteSeconds by remember { mutableStateOf(\"0\") }\n",
)
replace_once(
    field_file,
    """    if (isEmbedDialogOpen) {
""",
    """    if (moderationDialogOpen) {
        val duration = moderationDurationHours.toIntOrNull()
        val deleteSeconds = moderationDeleteSeconds.toLongOrNull()
        val validModeration = moderationTarget.isNotBlank() &&
            (moderationCommand != "timeout" || (duration != null && duration in 1..168)) &&
            (moderationCommand != "ban" || (deleteSeconds != null && deleteSeconds in 0L..604800L))

        AlertDialog(
            onDismissRequest = { moderationDialogOpen = false },
            title = { Text("Comandos de moderación") },
            text = {
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .heightIn(max = 480.dp)
                        .verticalScroll(rememberScrollState()),
                    verticalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    listOf("ban", "unban", "kick", "timeout", "untimeout").forEach { command ->
                        TextButton(
                            onClick = {
                                moderationCommand = command
                                moderationReason = ""
                                moderationDurationHours = "24"
                                moderationDeleteSeconds = "0"
                            },
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Text(
                                text = (if (moderationCommand == command) "✓ " else "") + "/" + command,
                                modifier = Modifier.fillMaxWidth(),
                            )
                        }
                    }
                    OutlinedTextField(
                        value = moderationTarget,
                        onValueChange = { moderationTarget = it.take(128) },
                        label = { Text("Usuario: ID o @usuario#0000") },
                        modifier = Modifier.fillMaxWidth(),
                        singleLine = true,
                    )
                    if (moderationCommand in listOf("ban", "kick", "timeout")) {
                        OutlinedTextField(
                            value = moderationReason,
                            onValueChange = { moderationReason = it.take(500) },
                            label = { Text("Motivo (opcional)") },
                            modifier = Modifier.fillMaxWidth(),
                            maxLines = 3,
                        )
                    }
                    if (moderationCommand == "timeout") {
                        OutlinedTextField(
                            value = moderationDurationHours,
                            onValueChange = { moderationDurationHours = it.filter(Char::isDigit).take(3) },
                            label = { Text("Duración en horas (1–168)") },
                            modifier = Modifier.fillMaxWidth(),
                            singleLine = true,
                        )
                    }
                    if (moderationCommand == "ban") {
                        OutlinedTextField(
                            value = moderationDeleteSeconds,
                            onValueChange = { moderationDeleteSeconds = it.filter(Char::isDigit).take(6) },
                            label = { Text("Borrar mensajes en segundos (0–604800)") },
                            modifier = Modifier.fillMaxWidth(),
                            singleLine = true,
                        )
                    }
                    Text(
                        text = "La API comprobará tus permisos y la jerarquía de roles antes de ejecutar la acción.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            },
            confirmButton = {
                TextButton(
                    enabled = validModeration && !disabled,
                    onClick = {
                        onExecuteModerationCommand(
                            moderationCommand,
                            moderationTarget.trim(),
                            moderationReason.trim(),
                            duration ?: 24,
                            deleteSeconds ?: 0L,
                        )
                        moderationDialogOpen = false
                        moderationTarget = ""
                        moderationReason = ""
                    },
                ) { Text("Ejecutar") }
            },
            dismissButton = {
                TextButton(onClick = { moderationDialogOpen = false }) { Text("Cancelar") }
            },
        )
    }

    if (isEmbedDialogOpen) {
""",
)
replace_once(
    field_file,
    """                    val colourScheme = MaterialTheme.colorScheme
                    val contentColour = LocalContentColor.current
""",
    """                    AnimatedVisibility(visible = serverId != null && !editMode && !disabled) {
                        Text(
                            text = "/",
                            modifier = Modifier
                                .size(32.dp)
                                .clip(CircleShape)
                                .clickable(enabled = !isRecordingVoiceMessage) {
                                    focusManager.clearFocus()
                                    moderationDialogOpen = true
                                }
                                .padding(4.dp),
                            style = MaterialTheme.typography.bodyLarge,
                            color = MaterialTheme.colorScheme.primary,
                        )
                    }

                    val colourScheme = MaterialTheme.colorScheme
                    val contentColour = LocalContentColor.current
""",
)

screen_file = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/channel/ChannelScreen.kt"
replace_once(
    screen_file,
    """                                                        onCreateEmbed = { embed ->
                                                            viewModel.sendEmbed(embed)
                                                        },
""",
    """                                                        onCreateEmbed = { embed ->
                                                            viewModel.sendEmbed(embed)
                                                        },
                                                        onExecuteModerationCommand = { command, target, reason, hours, deleteSeconds ->
                                                            viewModel.executeModerationCommand(command, target, reason, hours, deleteSeconds)
                                                        },
""",
)

view_model_file = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/channel/ChannelScreenViewModel.kt"
replace_once(
    view_model_file,
    "import chat.stoat.api.routes.channel.sendMessage\n",
    "import chat.stoat.api.routes.channel.sendMessage\n"
    "import chat.stoat.api.routes.server.banMember\n"
    "import chat.stoat.api.routes.server.kickMember\n"
    "import chat.stoat.api.routes.server.unbanMember\n"
    "import chat.stoat.api.routes.server.setMemberTimeout\n",
)
replace_once(
    view_model_file,
    "import kotlin.time.Duration.Companion.seconds\n",
    "import kotlin.time.Duration.Companion.seconds\n"
    "import kotlin.time.Duration.Companion.hours\n",
)
replace_once(
    view_model_file,
    """    fun sendEmbed(embed: Embed) {
""",
    """    fun executeModerationCommand(
        command: String,
        targetInput: String,
        reason: String,
        durationHours: Int,
        deleteMessageSeconds: Long,
    ) {
        if (isSending) return
        val serverId = channel?.server ?: return
        val preparedMention = MessageProcessor.processOutgoing(targetInput.trim(), serverId)
        val mentionId = Regex("<@([A-Z0-9]{26})>").find(preparedMention)?.groupValues?.get(1)
        val targetId = mentionId
            ?: targetInput.trim().takeIf { it.matches(Regex("[A-Z0-9]{26}")) }
            ?: return

        isSending = true
        viewModelScope.launch {
            try {
                when (command) {
                    "ban" -> banMember(serverId, targetId, reason.takeIf { it.isNotBlank() }, deleteMessageSeconds)
                    "unban" -> unbanMember(serverId, targetId)
                    "kick" -> kickMember(serverId, targetId)
                    "timeout" -> {
                        val safeHours = durationHours.coerceIn(1, 168)
                        val until = (Clock.System.now() + safeHours.hours).toString()
                        setMemberTimeout(serverId, targetId, until)
                    }
                    "untimeout" -> setMemberTimeout(serverId, targetId, null)
                    else -> return@launch
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                Logger.withTag("ChannelScreenViewModel").e("Moderation command failed: $command", e)
            } finally {
                isSending = false
            }
        }
    }

    fun sendEmbed(embed: Embed) {
""",
)
print("Duper moderation commands connected to server API.")
