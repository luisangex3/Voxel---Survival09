from pathlib import Path

def replace_once(path: str, old: str, new: str, label: str) -> None:
    file = Path(path)
    source = file.read_text(encoding="utf-8")
    if new and new in source:
        return
    if old not in source:
        if not new:
            return
        raise SystemExit(f"Expected source block not found ({label}); refusing to patch.")
    file.write_text(source.replace(old, new, 1), encoding="utf-8")


# Put media, polls and embeds inside the existing plus menu. Use vector icons,
# not emoji/text glyphs, and keep the actual poll/embed dialogs and send actions.
field = "for-android/shared/src/commonMain/kotlin/chat/stoat/composables/chat/MessageField.kt"
replace_once(
    field,
    "import androidx.compose.material3.AlertDialog\n",
    "import androidx.compose.material3.AlertDialog\n"
    "import androidx.compose.material3.DropdownMenu\n"
    "import androidx.compose.material3.DropdownMenuItem\n",
    "composer action menu imports",
)
replace_once(
    field,
    "    var isEmbedDialogOpen by remember { mutableStateOf(false) }\n",
    "    var isEmbedDialogOpen by remember { mutableStateOf(false) }\n"
    "    var composerActionsExpanded by remember { mutableStateOf(false) }\n",
    "composer action menu state",
)

poll_button = """                    AnimatedVisibility(visible = !editMode && !disabled) {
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

"""
replace_once(field, poll_button, "", "remove inline poll glyph")

embed_button = """                    AnimatedVisibility(visible = !editMode && !disabled) {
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

"""
replace_once(field, embed_button, "", "remove inline embed glyph")

old_plus = """                    AnimatedVisibility(canAttach) {
                        Icon(
                            StoatIcons.Add.painter(),
                            tint = voiceAuxiliaryContentColor,
                            contentDescription = stringResource(Res.string.add_attachment_alt),
                            modifier = Modifier
                                .clip(CircleShape)
                                .size(32.dp)
                                .clickable(enabled = !isRecordingVoiceMessage) {
                                    if (!editMode) {
                                        // hide keyboard because it's annoying
                                        focusManager.clearFocus()
                                        onAddAttachment()
                                    }
                                }
                                .padding(4.dp)
                                .testTag("add_attachment")
                        )
                    }
"""
new_plus = """                    AnimatedVisibility(canAttach || (!editMode && !disabled)) {
                        Box {
                            Icon(
                                StoatIcons.Add.painter(),
                                tint = voiceAuxiliaryContentColor,
                                contentDescription = stringResource(Res.string.add_attachment_alt),
                                modifier = Modifier
                                    .clip(CircleShape)
                                    .size(32.dp)
                                    .clickable(enabled = !isRecordingVoiceMessage) {
                                        if (!editMode) {
                                            focusManager.clearFocus()
                                            composerActionsExpanded = true
                                        }
                                    }
                                    .padding(4.dp)
                                    .testTag("add_attachment")
                            )
                            DropdownMenu(
                                expanded = composerActionsExpanded,
                                onDismissRequest = { composerActionsExpanded = false },
                            ) {
                                if (canAttach) {
                                    DropdownMenuItem(
                                        text = { Text("Fotos y archivos") },
                                        leadingIcon = {
                                            Icon(StoatIcons.AttachFile.painter(), contentDescription = null)
                                        },
                                        onClick = {
                                            composerActionsExpanded = false
                                            focusManager.clearFocus()
                                            onAddAttachment()
                                        },
                                    )
                                }
                                if (!editMode && !disabled) {
                                    DropdownMenuItem(
                                        text = { Text("Crear encuesta") },
                                        leadingIcon = {
                                            Icon(StoatIcons.EmbedViews.painter(), contentDescription = null)
                                        },
                                        onClick = {
                                            composerActionsExpanded = false
                                            focusManager.clearFocus()
                                            isPollDialogOpen = true
                                        },
                                    )
                                    DropdownMenuItem(
                                        text = { Text("Crear embed") },
                                        leadingIcon = {
                                            Icon(StoatIcons.NotesChannel.painter(), contentDescription = null)
                                        },
                                        onClick = {
                                            composerActionsExpanded = false
                                            focusManager.clearFocus()
                                            isEmbedDialogOpen = true
                                        },
                                    )
                                }
                            }
                        }
                    }
"""
replace_once(field, old_plus, new_plus, "replace plus with attachment/poll/embed menu")


# A missing avatar image must not suppress an otherwise valid push notification.
handler = "for-android/app/src/main/java/chat/stoat/c2dm/HandlerService.kt"
replace_once(
    handler,
    """        val image = data["image"] ?: run {
            Logger.withTag("HandlerService").w { "No image in message, abort" }
            return
        }
""",
    """        val image = data["image"]?.takeIf { it.isNotBlank() }
""",
    "make push avatar optional",
)
replace_once(
    handler,
    """        val authorBitmap = runCatching { loadBitmap(image) }.getOrElse { generateLetterBitmap(authorName) }
""",
    """        val authorBitmap = image?.let { url ->
            runCatching { loadBitmap(url) }.getOrNull()
        } ?: generateLetterBitmap(authorName)
""",
    "fallback avatar bitmap",
)


# Always refresh the authenticated FCM registration when the user enables
# notifications. The same token may exist locally from before the user logged in.
settings = "for-android/shared/src/commonMain/kotlin/chat/stoat/screens/settings/NotificationsSettingsScreen.kt"
replace_once(
    settings,
    """                val existingToken = kvStorage.get("fcmToken")
                if (existingToken != newToken) {
                    subscribePush(auth = newToken)
                    kvStorage.set("fcmToken", newToken)
                }
""",
    """                subscribePush(auth = newToken)
                kvStorage.set("fcmToken", newToken)
""",
    "always repair authenticated FCM registration",
)


# On cold start / OAuth return, re-register the current device token once a
# valid Duper session exists. Respect both Android permission and the user's
# in-app opt-out flag.
activity = "for-android/app/src/main/java/chat/stoat/activities/MainActivity.kt"
replace_once(
    activity,
    "import android.content.Intent\n",
    "import android.Manifest\n"
    "import android.content.Intent\n"
    "import android.content.pm.PackageManager\n"
    "import android.os.Build\n",
    "push sync Android imports",
)
replace_once(
    activity,
    "import androidx.activity.compose.setContent\n",
    "import androidx.activity.compose.setContent\n"
    "import androidx.core.app.NotificationManagerCompat\n"
    "import androidx.core.content.ContextCompat\n"
    "import androidx.lifecycle.lifecycleScope\n",
    "push sync lifecycle imports",
)
replace_once(
    activity,
    "import chat.stoat.api.StoatAPI\n",
    "import chat.stoat.api.StoatAPI\n"
    "import chat.stoat.api.routes.push.subscribePush\n"
    "import chat.stoat.persistence.KVStorage\n"
    "import com.google.android.gms.tasks.Tasks\n"
    "import com.google.firebase.messaging.FirebaseMessaging\n"
    "import kotlinx.coroutines.CancellationException\n"
    "import kotlinx.coroutines.Dispatchers\n"
    "import kotlinx.coroutines.Job\n"
    "import kotlinx.coroutines.delay\n"
    "import kotlinx.coroutines.launch\n"
    "import kotlinx.coroutines.withContext\n"
    "import org.koin.android.ext.android.inject\n",
    "push sync imports",
)
replace_once(
    activity,
    "class MainActivity : AppCompatActivity() {\n",
    "class MainActivity : AppCompatActivity() {\n"
    "    private val kvStorage: KVStorage by inject()\n"
    "    private var pushSyncJob: Job? = null\n"
    "    private var lastPushSyncToken: String? = null\n"
    "    private var lastPushSyncUser: String? = null\n\n",
    "push sync fields",
)
replace_once(
    activity,
    """        window.statusBarColor = Color.Transparent.toArgb()
    }

    // Same as above for configuration changes (rotation, dark mode, etc.)
""",
    """        window.statusBarColor = Color.Transparent.toArgb()
        syncPushRegistration()
    }

    private fun syncPushRegistration() {
        if (pushSyncJob?.isActive == true) return
        pushSyncJob = lifecycleScope.launch {
            val storage = kvStorage
            repeat(300) {
                if (!StoatAPI.isLoggedIn()) {
                    delay(1000)
                    return@repeat
                }
                if (storage.getBoolean("pushNotificationsRejected") == true) return@launch
                if (!NotificationManagerCompat.from(this@MainActivity).areNotificationsEnabled()) return@launch
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
                    ContextCompat.checkSelfPermission(
                        this@MainActivity,
                        Manifest.permission.POST_NOTIFICATIONS,
                    ) != PackageManager.PERMISSION_GRANTED
                ) return@launch

                val userId = StoatAPI.selfId ?: return@launch
                try {
                    val token = withContext(Dispatchers.IO) {
                        Tasks.await(FirebaseMessaging.getInstance().token)
                    }
                    if (token.isBlank()) return@launch
                    if (token == lastPushSyncToken && userId == lastPushSyncUser) return@launch

                    withContext(Dispatchers.IO) {
                        subscribePush(auth = token)
                    }
                    storage.set("fcmToken", token)
                    lastPushSyncToken = token
                    lastPushSyncUser = userId
                    return@launch
                } catch (e: CancellationException) {
                    throw e
                } catch (e: Exception) {
                    android.util.Log.w("DuperPush", "Could not register FCM token; will retry while app is open.", e)
                    delay(1500)
                }
            }
        }
    }

    // Same as above for configuration changes (rotation, dark mode, etc.)
""",
    "authenticated push registration on resume",
)
replace_once(
    activity,
    """        setIntent(intent)
        handleNavigationIntent(intent)
""",
    """        setIntent(intent)
        handleNavigationIntent(intent)
        syncPushRegistration()
""",
    "retry push registration on OAuth/deep link return",
)

# Native Google Sign-In for Android (Credential Manager). The common login screen
# receives a launcher through a CompositionLocal, while the Android app module
# owns Google Play Services and Credential Manager dependencies.
google_contract = """package chat.stoat.screens.login

import androidx.compose.runtime.staticCompositionLocalOf

data class GoogleAuthCredential(
    val idToken: String,
    val nonce: String,
)

fun interface GoogleAuthLauncher {
    suspend fun signIn(): GoogleAuthCredential
}

val LocalGoogleAuthLauncher = staticCompositionLocalOf<GoogleAuthLauncher?> { null }
"""
contract_path = "for-android/shared/src/commonMain/kotlin/chat/stoat/screens/login/GoogleAuthContract.kt"
contract_file = Path(contract_path)
contract_file.parent.mkdir(parents=True, exist_ok=True)
if not contract_file.exists() or contract_file.read_text(encoding="utf-8") != google_contract:
    contract_file.write_text(google_contract, encoding="utf-8")

google_provider = """package chat.stoat.activities

import android.app.Activity
import android.content.Context
import android.content.ContextWrapper
import android.util.Base64
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.remember
import androidx.compose.ui.platform.LocalContext
import androidx.credentials.CredentialManager
import androidx.credentials.CustomCredential
import androidx.credentials.GetCredentialRequest
import chat.stoat.screens.login.GoogleAuthCredential
import chat.stoat.screens.login.GoogleAuthLauncher
import chat.stoat.screens.login.LocalGoogleAuthLauncher
import com.google.android.libraries.identity.googleid.GetSignInWithGoogleOption
import com.google.android.libraries.identity.googleid.GoogleIdTokenCredential
import java.security.MessageDigest
import java.security.SecureRandom

@Composable
fun DuperGoogleAuthProvider(content: @Composable () -> Unit) {
    val context = LocalContext.current
    val launcher = remember(context) {
        GoogleAuthLauncher {
            val activity = context.findActivity()
                ?: throw IllegalStateException("No se pudo abrir la pantalla de Google.")
            val explicitWebClientIdResource = context.resources.getIdentifier(
                "duper_google_web_client_id",
                "string",
                context.packageName,
            )
            val firebaseWebClientIdResource = context.resources.getIdentifier(
                "default_web_client_id",
                "string",
                context.packageName,
            )
            val webClientIdResource = when {
                explicitWebClientIdResource != 0 -> explicitWebClientIdResource
                else -> firebaseWebClientIdResource
            }
            if (webClientIdResource == 0) {
                throw IllegalStateException(
                    "Falta el Client ID Web de Google. Añade DUPER_GOOGLE_WEB_CLIENT_ID en GitHub Actions usando el mismo ID configurado en Supabase."
                )
            }
            val webClientId = context.getString(webClientIdResource)
            if (webClientId.isBlank()) {
                throw IllegalStateException("El cliente OAuth web de Google está vacío.")
            }

            val rawNonceBytes = ByteArray(32).also { SecureRandom().nextBytes(it) }
            val rawNonce = Base64.encodeToString(
                rawNonceBytes,
                Base64.URL_SAFE or Base64.NO_WRAP or Base64.NO_PADDING,
            )
            val hashedNonce = MessageDigest.getInstance("SHA-256")
                .digest(rawNonce.toByteArray(Charsets.UTF_8))
                .joinToString("") { byte -> "%02x".format(byte) }

            val credentialManager = CredentialManager.create(activity)

            val googleOption = GetSignInWithGoogleOption.Builder(webClientId)
                .setNonce(hashedNonce)
                .build()
            val request = GetCredentialRequest.Builder()
                .addCredentialOption(googleOption)
                .build()
            val result = credentialManager.getCredential(
                context = activity,
                request = request,
            )
            val credential = result.credential
            if (credential !is CustomCredential ||
                credential.type != GoogleIdTokenCredential.TYPE_GOOGLE_ID_TOKEN_CREDENTIAL
            ) {
                throw IllegalStateException("Google no devolvió una credencial válida.")
            }
            val idToken = GoogleIdTokenCredential.createFrom(credential.data).idToken
            GoogleAuthCredential(idToken = idToken, nonce = rawNonce)
        }
    }

    CompositionLocalProvider(
        LocalGoogleAuthLauncher provides launcher,
        content = content,
    )
}

private tailrec fun Context.findActivity(): Activity? = when (this) {
    is Activity -> this
    is ContextWrapper -> baseContext.findActivity()
    else -> null
}
"""
provider_path = "for-android/app/src/main/java/chat/stoat/activities/DuperGoogleAuthProvider.kt"
provider_file = Path(provider_path)
provider_file.parent.mkdir(parents=True, exist_ok=True)
if not provider_file.exists() or provider_file.read_text(encoding="utf-8") != google_provider:
    provider_file.write_text(google_provider, encoding="utf-8")

# Credential Manager + Google ID dependencies are kept in the Android app module,
# not the shared multiplatform module.
app_gradle = "for-android/app/build.gradle.kts"
replace_once(
    app_gradle,
    "    implementation(platform(libs.firebase.bom))\n",
    "    implementation(platform(libs.firebase.bom))\n"
    "    implementation(\"androidx.credentials:credentials:1.6.0\")\n"
    "    implementation(\"androidx.credentials:credentials-play-services-auth:1.6.0\")\n"
    "    implementation(\"com.google.android.libraries.identity.googleid:googleid:1.2.1\")\n",
    "native Google Credential Manager dependencies",
)

# Expose the Android launcher to the shared Compose login tree.
activity = "for-android/app/src/main/java/chat/stoat/activities/MainActivity.kt"
replace_once(
    activity,
    "        setContent {\n            StoatApp(calculateWindowSizeClass(this), viewModel)\n        }\n",
    "        setContent {\n"
    "            DuperGoogleAuthProvider {\n"
    "                StoatApp(calculateWindowSizeClass(this), viewModel)\n"
    "            }\n"
    "        }\n",
    "provide native Google sign-in to Compose screens",
)

# The existing deployed Duper API exchanges this ID token for a Duper session.
login_api = "for-android/core/api/src/commonMain/kotlin/chat/stoat/api/routes/account/Login.kt"
google_api_code = """

@Serializable
data class DuperGoogleSessionPayload2026(
    @SerialName("id_token")
    val idToken: String,
    val nonce: String,
    @SerialName("friendly_name")
    val friendlyName: String,
)

suspend fun exchangeDuperGoogleSession(
    idToken: String,
    nonce: String,
): UserHints {
    val response: HttpResponse = StoatHttp.post("/auth/session/oauth".api()) {
        contentType(ContentType.Application.Json)
        setBody(DuperGoogleSessionPayload2026(idToken, nonce, friendlySessionName()))
    }

    val responseContent = response.bodyAsText()
    if (response.status.value !in 200..299) {
        val apiError = try {
            StoatJson.decodeFromString(StoatAPIError.serializer(), responseContent)
        } catch (_: SerializationException) {
            null
        }
        throw IllegalStateException(apiError?.type ?: "GoogleSignInFailed")
    }

    return StoatJson.decodeFromString(UserHints.serializer(), responseContent)
}
"""
login_api_file = Path(login_api)
login_api_source = login_api_file.read_text(encoding="utf-8")
if "suspend fun exchangeDuperGoogleSession(" not in login_api_source:
    login_api_file.write_text(login_api_source.rstrip() + google_api_code + "\n", encoding="utf-8")

# Add the Google button and route its ID token/nonce through the existing session flow.
login_screen = "for-android/shared/src/commonMain/kotlin/chat/stoat/screens/login/LoginScreen.kt"
replace_once(
    login_screen,
    "import chat.stoat.api.routes.account.negotiateAuthentication\n",
    "import chat.stoat.api.routes.account.negotiateAuthentication\n"
    "import chat.stoat.api.routes.account.exchangeDuperGoogleSession\n",
    "Google session API import",
)
replace_once(
    login_screen,
    "import kotlinx.coroutines.launch\n",
    "import kotlinx.coroutines.CancellationException\n"
    "import kotlinx.coroutines.launch\n",
    "Google sign-in cancellation import",
)
replace_once(
    login_screen,
    "    private var _error by mutableStateOf<String?>(null)\n",
    "    private var _error by mutableStateOf<String?>(null)\n"
    "    private var _isGoogleLoading by mutableStateOf(false)\n"
    "    val isGoogleLoading: Boolean\n"
    "        get() = _isGoogleLoading\n",
    "Google sign-in loading state",
)
google_view_model = """    fun doGoogleLogin(launcher: GoogleAuthLauncher?) {
        if (_isGoogleLoading) return
        if (launcher == null) {
            _error = "El inicio de sesión con Google no está configurado."
            return
        }

        _error = null
        _isGoogleLoading = true
        viewModelScope.launch {
            try {
                val credential = launcher.signIn()
                val hints = exchangeDuperGoogleSession(
                    idToken = credential.idToken,
                    nonce = credential.nonce,
                )

                kvStorage.set("sessionToken", hints.token)
                kvStorage.set("sessionId", hints.id)

                if (needsOnboarding(hints.token)) {
                    _navigateTo = "onboarding"
                    return@launch
                }

                StoatAPI.loginAs(hints.token)
                StoatAPI.setSessionId(hints.id)
                _navigateTo = "home"
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                _error = e.message ?: "No se pudo iniciar sesión con Google."
            } finally {
                _isGoogleLoading = false
            }
        }
    }

"""
replace_once(
    login_screen,
    "    fun navigationComplete() {\n",
    google_view_model + "    fun navigationComplete() {\n",
    "Google login ViewModel action",
)
replace_once(
    login_screen,
    "    val showPassword = remember { mutableStateOf(false) }\n",
    "    val showPassword = remember { mutableStateOf(false) }\n"
    "    val googleAuthLauncher = LocalGoogleAuthLauncher.current\n",
    "read Google launcher in login screen",
)
replace_once(
    login_screen,
    "            Row {\n"
    "                TextButton(onClick = {\n"
    "                    navigator.popBackStack()\n"
    "                }) {\n"
    "                    Text(text = stringResource(Res.string.back))\n"
    "                }\n"
    "\n"
    "                Spacer(modifier = Modifier.width(10.dp))\n"
    "\n"
    "                Button(onClick = {\n"
    "                    viewModel.doLogin()\n"
    "                }) {\n"
    "                    Text(text = stringResource(Res.string.login))\n"
    "                }\n"
    "            }\n",
    "            Row {\n"
    "                TextButton(onClick = {\n"
    "                    navigator.popBackStack()\n"
    "                }) {\n"
    "                    Text(text = stringResource(Res.string.back))\n"
    "                }\n"
    "\n"
    "                Spacer(modifier = Modifier.width(10.dp))\n"
    "\n"
    "                Button(onClick = {\n"
    "                    viewModel.doLogin()\n"
    "                }) {\n"
    "                    Text(text = stringResource(Res.string.login))\n"
    "                }\n"
    "            }\n"
    "\n"
    "            Spacer(modifier = Modifier.height(12.dp))\n"
    "            Button(\n"
    "                onClick = { viewModel.doGoogleLogin(googleAuthLauncher) },\n"
    "                enabled = !viewModel.isGoogleLoading,\n"
    "                modifier = Modifier.fillMaxWidth(),\n"
    "            ) {\n"
    "                Text(\n"
    "                    if (viewModel.isGoogleLoading) \"Conectando con Google…\"\n"
    "                    else \"Continuar con Google\"\n"
    "                )\n"
    "            }\n",
    "Google sign-in button",
)

# Low-memory and faster cold-start improvements.
api = "for-android/core/api/src/commonMain/kotlin/chat/stoat/api/StoatAPI.kt"
replace_once(
    api,
    "    val messageCache = mutableStateMapOf<String, Message>()\n",
    "    val messageCache = mutableStateMapOf<String, Message>()\n"
    "    private const val MAX_MESSAGE_CACHE_ENTRIES = 600\n"
    "    private const val MESSAGE_CACHE_TRIM_TO = 500\n"
    "    private val messageCacheInsertionOrder = linkedMapOf<String, Long>()\n"
    "    private var messageCacheSequence = 0L\n"
    "    private val messageCacheMutex = Mutex()\n",
    "add bounded message cache metadata",
)
cache_helpers = """    suspend fun cacheMessage(message: Message) {
        val id = message.id ?: return
        messageCacheMutex.withLock {
            messageCache[id] = message
            messageCacheInsertionOrder.remove(id)
            messageCacheInsertionOrder[id] = ++messageCacheSequence

            if (messageCacheInsertionOrder.size > MAX_MESSAGE_CACHE_ENTRIES) {
                val evictCount = messageCacheInsertionOrder.size - MESSAGE_CACHE_TRIM_TO
                val staleIds = messageCacheInsertionOrder.keys.take(evictCount)
                staleIds.forEach { staleId ->
                    messageCache.remove(staleId)
                    messageCacheInsertionOrder.remove(staleId)
                }
            }
        }
    }

    suspend fun removeCachedMessage(messageId: String) {
        messageCacheMutex.withLock {
            messageCache.remove(messageId)
            messageCacheInsertionOrder.remove(messageId)
        }
    }

"""
if "fun cacheMessage(message: Message)" not in Path(api).read_text(encoding="utf-8"):
    replace_once(
        api,
        "    val members = Members()\n",
        "    val members = Members()\n\n" + cache_helpers,
        "add bounded message cache helpers",
    )

replace_once(
    api,
    """    suspend fun loginAs(token: String) {
        setSessionHeader(token)
        fetchSelf()
        startSocketOps()
        unreads.sync()
    }
""",
    """    suspend fun loginAs(token: String, refreshSelf: Boolean = true) {
        setSessionHeader(token)
        if (refreshSelf || selfId == null) fetchSelf()
        startSocketOps()
        unreads.sync()
    }
""",
    "reuse the already fetched self profile during cold start",
)
replace_once(
    api,
    "        messageCache.clear()\n",
    "        messageCache.clear()\n        messageCacheInsertionOrder.clear()\n",
    "clear message cache eviction order on logout",
)

# Keep every message insertion/update in the bounded cache.
realtime = "for-android/core/api/src/commonMain/kotlin/chat/stoat/api/realtime/RealtimeSocket.kt"
replace_once(
    realtime,
    "                StoatAPI.messageCache[messageFrame.id!!] = messageFrame\n",
    "                StoatAPI.cacheMessage(messageFrame)\n",
    "bound realtime message-created cache",
)
replace_once(
    realtime,
    "                StoatAPI.messageCache[messageAppendFrame.id] = message!!\n",
    "                StoatAPI.cacheMessage(message!!)\n",
    "bound realtime message-append cache",
)
replace_once(
    realtime,
    """                StoatAPI.messageCache[messageUpdateFrame.id] =
                    oldMessage.mergeWithPartial(rawMessage).clearFields(messageUpdateFrame.clear)
""",
    """                StoatAPI.cacheMessage(
                    oldMessage.mergeWithPartial(rawMessage).clearFields(messageUpdateFrame.clear)
                )
""",
    "bound realtime message-update cache",
)
replace_once(
    realtime,
    "                StoatAPI.messageCache.remove(messageDeleteFrame.id)\n",
    "                StoatAPI.removeCachedMessage(messageDeleteFrame.id)\n",
    "remove deleted messages from bounded cache metadata",
)
replace_once(
    realtime,
    """                StoatAPI.messageCache[messageReactFrame.id] =
                    oldMessage.copy(reactions = reactions)
""",
    """                StoatAPI.cacheMessage(oldMessage.copy(reactions = reactions))
""",
    "bound realtime message-reaction cache",
)
replace_once(
    realtime,
    """                StoatAPI.messageCache[messageUnreactFrame.id] =
                    oldMessage.copy(reactions = reactions)
""",
    """                StoatAPI.cacheMessage(oldMessage.copy(reactions = reactions))
""",
    "bound realtime message-unreaction cache",
)

channel_vm = "for-android/shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/channel/ChannelScreenViewModel.kt"
replace_once(
    channel_vm,
    "            message.id?.let { StoatAPI.messageCache[it] = message }\n",
    "            StoatAPI.cacheMessage(message)\n",
    "bound loaded channel message cache",
)
replace_once(
    channel_vm,
    "                        it.id?.let { messageId -> StoatAPI.messageCache[messageId] = it }\n",
    "                        StoatAPI.cacheMessage(it)\n",
    "bound live channel message cache",
)

in_reply_to = "for-android/shared/src/commonMain/kotlin/chat/stoat/composables/chat/InReplyTo.kt"
replace_once(
    in_reply_to,
    "                StoatAPI.messageCache[messageId] = fetchSingleMessage(channelId, messageId)\n",
    "                StoatAPI.cacheMessage(fetchSingleMessage(channelId, messageId))\n",
    "bound reply preview cache",
)

# Validate once, reuse the hydrated self profile, and avoid the extra GET / reachability probe.
entrypoint = "for-android/shared/src/commonMain/kotlin/chat/stoat/AppEntrypointViewModel.kt"
replace_once(
    entrypoint,
    "import chat.stoat.api.StoatHttp\n",
    "",
    "remove redundant startup HttpClient import",
)
replace_once(
    entrypoint,
    "import chat.stoat.api.api\n",
    "",
    "remove redundant startup URL helper import",
)
replace_once(
    entrypoint,
    "import io.ktor.client.request.get\n",
    "",
    "remove redundant startup GET import",
)
replace_once(
    entrypoint,
    """    private suspend fun canReachStoat(): Boolean {
        try {
            val res = StoatHttp.get("/".api())
            return res.status.value == 200
        } catch (e: Exception) {
            return false
        }
    }

""",
    "",
    "remove separate startup reachability request",
)
replace_once(
    entrypoint,
    """            Logger.withTag("AppEntrypoint").d("We have a session token, checking if it's valid and if we can still reach Stoat")

            val canReachStoat = canReachStoat()
            val valid = try {
                StoatAPI.checkSessionToken(token)
            } catch (e: Throwable) {
                false
            }

            if (canReachStoat && !valid) {
                Logger.withTag("AppEntrypoint").d("Session token is invalid, could not log in")
                couldNotLogIn.emit(true)
            } else {
                try {
                    Logger.withTag("AppEntrypoint").d("Session token is valid, checking onboarding state")
                    val onboard = needsOnboarding(token)
                    if (onboard) {
                        Logger.withTag("AppEntrypoint").d("Onboarding state is incomplete, starting onboarding")
                        startWithDestination(Route.Register.Onboarding)
                        return@launch
                    }
                } catch (e: HitRateLimitException) {
                    Logger.withTag("AppEntrypoint").e("Rate limited while checking onboarding state", e)
                    toasts.tryEmit(getString(Res.string.rate_limit_toast))
                    return@launch startWithoutDestination()
                } catch (e: Exception) {
                    Logger.withTag("AppEntrypoint").e("Failed to check onboarding state, could not log in", e)
                    couldNotLogIn.emit(true)
                }

                try {
                    Logger.withTag("AppEntrypoint").d("Onboarding state is complete, logging in")
                    StoatAPI.loginAs(token)
                    StoatAPI.setSessionId(id)
                    if (Experiments.usePolar.isEnabled) {
                        startWithDestination(Route.Main.Home)
                    } else {
                        startWithDestination(Route.Chat)
                    }
                } catch (e: Exception) {
                    Logger.withTag("AppEntrypoint").e("Failed to login, could not log in", e)
                    couldNotLogIn.emit(true)
                }
            }
""",
    """            Logger.withTag("AppEntrypoint").d("Validating the saved session")

            val valid = try {
                StoatAPI.checkSessionToken(token)
            } catch (e: Exception) {
                Logger.withTag("AppEntrypoint").e("Could not validate the saved session; network may be unavailable", e)
                isConnected.emit(false)
                return@launch startWithoutDestination()
            }

            if (!valid) {
                Logger.withTag("AppEntrypoint").d("Saved session is invalid")
                couldNotLogIn.emit(true)
                return@launch startWithoutDestination()
            }

            try {
                Logger.withTag("AppEntrypoint").d("Session is valid, checking onboarding state")
                val onboard = needsOnboarding(token)
                if (onboard) {
                    Logger.withTag("AppEntrypoint").d("Onboarding state is incomplete, starting onboarding")
                    startWithDestination(Route.Register.Onboarding)
                    return@launch
                }
            } catch (e: HitRateLimitException) {
                Logger.withTag("AppEntrypoint").e("Rate limited while checking onboarding state", e)
                toasts.tryEmit(getString(Res.string.rate_limit_toast))
                return@launch startWithoutDestination()
            } catch (e: Exception) {
                Logger.withTag("AppEntrypoint").e("Failed to check onboarding state, could not log in", e)
                couldNotLogIn.emit(true)
                return@launch startWithoutDestination()
            }

            try {
                Logger.withTag("AppEntrypoint").d("Onboarding state is complete, logging in")
                StoatAPI.loginAs(token, refreshSelf = false)
                StoatAPI.setSessionId(id)
                if (Experiments.usePolar.isEnabled) {
                    startWithDestination(Route.Main.Home)
                } else {
                    startWithDestination(Route.Chat)
                }
            } catch (e: Exception) {
                Logger.withTag("AppEntrypoint").e("Failed to login, could not log in", e)
                couldNotLogIn.emit(true)
                startWithoutDestination()
            }
""",
    "remove duplicate session and startup profile requests",
)

# Preserve network errors for the caller while classifying an expired session as invalid.
replace_once(
    api,
    """    suspend fun checkSessionToken(token: String): Boolean {
        return try {
            setSessionHeader(token)
            fetchSelf()
            true
        } catch (e: Exception) {
            false
        }
    }
""",
    """    suspend fun checkSessionToken(token: String): Boolean {
        setSessionHeader(token)
        return try {
            fetchSelf()
            true
        } catch (e: Exception) {
            if (e.message == "InvalidSession" || e.message == "InvalidCredentials") {
                false
            } else {
                throw e
            }
        }
    }
""",
    "distinguish invalid session from network failure",
)


# Keep a small image cache while Duper is backgrounded. Find the OUTER
# ImageLoader.Builder build call, not a nested MemoryCache.Builder.build().
application = Path("for-android/app/src/main/java/chat/stoat/StoatApplication.kt")
application_source = application.read_text(encoding="utf-8")
if "memoryCacheMaxSizePercentWhileInBackground" not in application_source:
    loader_anchor = "ImageLoader.Builder(context)"
    loader_start = application_source.find(loader_anchor)
    if loader_start < 0:
        raise SystemExit("Coil ImageLoader builder was not found; refusing to patch.")
    function_end = application_source.find("\n    }", loader_start)
    if function_end < 0:
        raise SystemExit("Coil newImageLoader function end was not found; refusing to patch.")
    build_end = application_source.rfind(".build()", loader_start, function_end)
    if build_end < 0:
        raise SystemExit("Outer Coil ImageLoader build call was not found; refusing to patch.")
    application_source = (
        application_source[:build_end]
        + ".memoryCacheMaxSizePercentWhileInBackground(0.25)\n            "
        + application_source[build_end:]
    )
    application.write_text(application_source, encoding="utf-8")

print("Duper composer, native Google account chooser, bounded caches and faster startup patches applied.")


