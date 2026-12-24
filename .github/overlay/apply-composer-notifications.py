from pathlib import Path

def replace_once(path: str, old: str, new: str, label: str) -> None:
    file = Path(path)
    source = file.read_text(encoding="utf-8")
    if new in source:
        return
    if old not in source:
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

print("Duper composer action menu and authenticated push registration patches applied.")
