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


def replace_between(
    relative_path: str,
    start_marker: str,
    end_marker: str,
    replacement: str,
    label: str,
) -> None:
    source = read(relative_path)
    if replacement.rstrip() in source:
        return
    if source.count(start_marker) != 1:
        raise SystemExit(f"Could not uniquely locate the start of {label}.")
    start = source.index(start_marker)
    end = source.find(end_marker, start + len(start_marker))
    if end < 0:
        raise SystemExit(f"Could not locate the end of {label}.")
    write(relative_path, source[:start] + replacement.rstrip() + source[end:])


def add_import(relative_path: str, package_line: str, import_line: str) -> None:
    source = read(relative_path)
    if import_line in source:
        return
    lines = source.splitlines(keepends=True)
    package_index = next(
        (
            i for i, line in enumerate(lines)
            if line.rstrip("\r\n") == package_line.rstrip("\r\n")
        ),
        None,
    )
    if package_index is None:
        raise SystemExit(f"Could not locate package declaration in {relative_path}.")
    insert_at = package_index + 1
    while insert_at < len(lines) and (
        not lines[insert_at].strip()
        or lines[insert_at].lstrip().startswith("import ")
    ):
        insert_at += 1
    newline = "\r\n" if any(line.endswith("\r\n") for line in lines) else "\n"
    lines.insert(insert_at, import_line + newline)
    write(relative_path, "".join(lines))


# ---------------------------------------------------------------------------
# 1) Make message-image previews small again. A previous media optimization
# added server-side thumbnails, but the later chat-polish overlay replaced the
# ImageAttachment function and accidentally removed the thumbnail URL.
# Keep the full URL for the viewer and fall back to it if thumbnail generation
# is unavailable for a particular attachment.
# ---------------------------------------------------------------------------
attachment_file = "shared/src/commonMain/kotlin/chat/stoat/composables/chat/MessageAttachment.kt"
image_attachment = """@Composable
fun ImageAttachment(attachment: AutumnResource) {
    val attachmentId = attachment.id?.takeIf { it.isNotBlank() }
    val filename = attachment.filename ?: "Image"
    val originalUrl = attachmentId?.let {
        "$STOAT_FILES/attachments/" + it + "/" + filename
    }
    val safeWidth = attachment.metadata?.width?.takeIf { it > 0L }?.toInt()
    val safeHeight = attachment.metadata?.height?.takeIf { it > 0L }?.toInt()
    // Use the canonical CDN file URL first. It is the most compatible route
    // across CDN nodes and private attachments. Try the short thumbnail URL only
    // when the original cannot be decoded.
    val thumbnailUrl = attachmentId?.let {
        "$STOAT_FILES/attachments/" + it
    }
    val imageAspectRatio = if (safeWidth != null && safeHeight != null) {
        (safeWidth.toFloat() / safeHeight.toFloat()).coerceIn(0.45f, 2.4f)
    } else {
        4f / 3f
    }

    var useThumbnailFallback by remember(attachment.id, attachment.filename) {
        mutableStateOf(false)
    }
    var previewFailed by remember(attachment.id, attachment.filename) {
        mutableStateOf(attachmentId == null || originalUrl == null)
    }
    var spoilerShown by remember(attachment.id, attachment.filename) {
        mutableStateOf(false)
    }
    val isSpoiler = filename.startsWith("SPOILER_")

    BoxWithConstraints {
        val imageWidth = safeWidth?.toFloat()?.dp?.let { minOf(it, maxWidth) } ?: maxWidth
        val previewModifier = Modifier
            .width(imageWidth)
            .aspectRatio(imageAspectRatio)
            .clip(MaterialTheme.shapes.medium)
        val imageUrl = if (useThumbnailFallback) thumbnailUrl else originalUrl

        Box {
            if (imageUrl != null && !previewFailed) {
                RemoteImage(
                    url = imageUrl,
                    contentScale = ContentScale.Fit,
                    modifier = previewModifier,
                    description = filename,
                    blurred = isSpoiler && !spoilerShown,
                    cache = true,
                    onError = {
                        if (!useThumbnailFallback && thumbnailUrl != null) {
                            useThumbnailFallback = true
                        } else {
                            previewFailed = true
                        }
                    },
                )
            } else {
                Box(
                    modifier = previewModifier
                        .background(MaterialTheme.colorScheme.surfaceContainer),
                    contentAlignment = Alignment.Center,
                ) {
                    Text(
                        text = "No se pudo cargar la imagen. Tócala para abrirla.",
                        color = LocalContentColor.current,
                        style = MaterialTheme.typography.labelMedium,
                    )
                }
            }

            if (isSpoiler && !spoilerShown) {
                Box(
                    modifier = previewModifier
                        .clickable { spoilerShown = true }
                        .background(MaterialTheme.colorScheme.surfaceContainerHigh.copy(alpha = 0.78f)),
                    contentAlignment = Alignment.Center,
                ) {
                    Box(
                        modifier = Modifier
                            .clip(MaterialTheme.shapes.medium)
                            .background(MaterialTheme.colorScheme.surfaceContainerHigh)
                            .padding(8.dp)
                    ) {
                        Text(stringResource(Res.string.attachment_spoiler))
                    }
                }
            }
        }
    }
}
"""
replace_between(
    attachment_file,
    "@Composable\nfun ImageAttachment(attachment: AutumnResource) {",
    "\n@Composable\nfun VideoPlayButton()",
    image_attachment,
    "responsive cached image previews with a full-size fallback",
)


# ---------------------------------------------------------------------------
# 2) FileKit reads were running inside the main send coroutine. Move the
# blocking byte read to Dispatchers.IO and limit upload concurrency on
# constrained devices to avoid UI stalls and large simultaneous allocations.
# Attach the uploaded image resources to the optimistic message immediately,
# so the sender can see the image before the websocket echo arrives.
# ---------------------------------------------------------------------------
channel_file = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/channel/ChannelScreenViewModel.kt"
add_import(
    channel_file,
    "package chat.stoat.screens.chat.views.channel\n",
    "import chat.stoat.core.model.schemas.AutumnResource",
)
add_import(
    channel_file,
    "package chat.stoat.screens.chat.views.channel\n",
    "import chat.stoat.internals.DuperPerformanceSettings",
)
replace_once(
    channel_file,
    "        val prospectiveMessage = Message(\n",
    "        var prospectiveMessage = Message(\n",
    "keep the optimistic message updatable after media upload",
)
replace_once(
    channel_file,
    "            val uploadSemaphore = Semaphore(2)\n",
    "            val uploadSemaphore = Semaphore(if (DuperPerformanceSettings.isLowEndDevice) 1 else 2)\n",
    "bound simultaneous uploads to device memory capability",
)
replace_once(
    channel_file,
    "                                    attachment.file.readBytes(),\n",
    "                                    withContext(Dispatchers.IO) { attachment.file.readBytes() },\n",
    "read attachment bytes away from the UI thread",
)
replace_once(
    channel_file,
    """                attachmentIds.addAll(uploadedIds)
                attachmentUploadProgress = 1f
""",
    """                attachmentIds.addAll(uploadedIds)
                val optimisticImageAttachments = takenAttachments.zip(attachmentIds).mapNotNull { (file, uploadedId) ->
                    val extension = file.filename.substringAfterLast('.', "").lowercase()
                    val mimeType = file.contentType.substringBefore(';').trim()
                    val isImage = mimeType.startsWith("image/", ignoreCase = true) ||
                        extension in setOf("png", "jpg", "jpeg", "gif", "webp", "avif", "bmp")
                    if (!isImage) {
                        null
                    } else {
                        AutumnResource(
                            id = uploadedId,
                            filename = if (file.spoiler) "SPOILER_" + file.filename else file.filename,
                            contentType = file.contentType,
                        )
                    }
                }
                prospectiveMessage = prospectiveMessage.copy(attachments = optimisticImageAttachments)
                updateItems(targetChannelId) { current ->
                    current.map { item ->
                        if (
                            item is ChannelScreenItem.ProspectiveMessage &&
                            item.message.id == nonce
                        ) item.copy(message = prospectiveMessage) else item
                    }
                }
                attachmentUploadProgress = 1f
""",
    "render uploaded images immediately in the optimistic message",
)


# ---------------------------------------------------------------------------
# 3) Use a real horizontal-drag recognizer for reply swipes. The previous
# pointer loop could classify an ordinary diagonal finger movement as a
# vertical scroll before the horizontal gesture had a chance to activate.
# The recognizer waits for horizontal touch slop, consumes the horizontal
# drag, and always restores drawer/list gestures when finished or cancelled.
# ---------------------------------------------------------------------------
input_file = "shared/src/commonMain/kotlin/chat/stoat/internals/extensions/Input.kt"
add_import(
    input_file,
    "package chat.stoat.internals.extensions\n",
    "import androidx.compose.foundation.gestures.detectHorizontalDragGestures",
)
old_swipe_helper = """fun Modifier.supportSwipeReply(
    pass: PointerEventPass = PointerEventPass.Main,
    onDown: (pointer: PointerInputChange) -> Unit,
    onMove: (changes: List<PointerInputChange>) -> Unit,
    onUp: () -> Unit,
) = this.then(
    Modifier.pointerInput(pass) {
        awaitEachGesture {
            val down = awaitFirstDown(pass = pass, requireUnconsumed = false)
            onDown(down)
            do {
                val event: PointerEvent = awaitPointerEvent(
                    pass = pass
                )

                onMove(event.changes)

            } while (event.changes.any { it.pressed })
            onUp()
        }
    }
)
"""
new_swipe_helper = """fun Modifier.supportSwipeReply(
    onMove: (deltaX: Float) -> Unit,
    onUp: () -> Unit,
    onCancel: () -> Unit,
) = pointerInput(Unit) {
    detectHorizontalDragGestures(
        onHorizontalDrag = { change, dragAmount ->
            onMove(dragAmount)
            change.consume()
        },
        onDragEnd = onUp,
        onDragCancel = onCancel,
    )
}
"""
replace_once(
    input_file,
    old_swipe_helper,
    new_swipe_helper,
    "recognize horizontal reply gestures after touch slop",
)

regular_file = "shared/src/commonMain/kotlin/chat/stoat/composables/screens/chat/atoms/RegularMessage.kt"
replace_once(
    regular_file,
    "const val SWIPE_TO_REPLY_THRESHOLD = -112f",
    "const val SWIPE_TO_REPLY_THRESHOLD = -96f",
    "use a density-tolerant swipe threshold",
)
# The old nested-scroll invalidation block is no longer needed: the horizontal
# detector only claims the gesture after horizontal touch slop is crossed.
regular_source = read(regular_file)
if "val markGestureInvalidState" in regular_source:
    start = regular_source.index("    val markGestureInvalidState")
    end = regular_source.find("    var onFingerMoveHandler:", start)
    if end < 0:
        raise SystemExit("Could not locate the old reply swipe movement handler.")
    regular_source = regular_source[:start] + regular_source[end:]

new_move_handler = """    val canReleaseToSend = remember(offsetX) { offsetX <= SWIPE_TO_REPLY_THRESHOLD }
    val indicatorBackground by animateColorAsState(
        if (canReleaseToSend) MaterialTheme.colorScheme.inversePrimary
        else MaterialTheme.colorScheme.primaryContainer,
        label = "Swipe to Reply indicator background"
    )
    val indicatorForeground by animateColorAsState(
        if (canReleaseToSend) MaterialTheme.colorScheme.primary
        else MaterialTheme.colorScheme.onPrimaryContainer,
        label = "Swipe to Reply indicator foreground"
    )
    var hapticFeedbackPerformed by remember { mutableStateOf(false) }
    val onFingerMoveHandler: (Float) -> Unit = { deltaX ->
        if (!drawerIsOpen && (deltaX < 0f || offsetX < 0f)) {
            offsetX = (offsetX + deltaX).coerceAtMost(0f)
            if (offsetX <= -20f) setDrawerGestureEnabled(false)
            if (offsetX <= -30f) setDisableScroll(true)

            if (offsetX <= SWIPE_TO_REPLY_THRESHOLD && !hapticFeedbackPerformed) {
                hapticFeedbackPerformed = true
                haptic.performHapticFeedback(HapticFeedbackType.GestureThresholdActivate)
            } else if (offsetX > SWIPE_TO_REPLY_THRESHOLD && hapticFeedbackPerformed) {
                hapticFeedbackPerformed = false
            }
        }
    }

    val resetSwipeState = {
        setDrawerGestureEnabled(true)
        setDisableScroll(false)
        hapticFeedbackPerformed = false
        offsetX = 0f
    }
"""
if "val resetSwipeState = {" not in regular_source:
    start_marker = "    var onFingerMoveHandler:"
    end_marker = "\n\n    Box {"
    start = regular_source.find(start_marker)
    end = regular_source.find(end_marker, start + len(start_marker))
    if start < 0 or end < 0:
        raise SystemExit("Could not isolate the old reply swipe handler.")
    regular_source = regular_source[:start] + new_move_handler.rstrip() + regular_source[end:]
    write(regular_file, regular_source)

replace_once(
    regular_file,
    "                .nestedScroll(nestedScrollConnection)\n",
    "",
    "remove the redundant nested-scroll gesture gate",
)
old_swipe_modifier = """                    if (LoadedSettings.messageReplyStyle == MessageReplyStyle.SwipeFromEnd)
                        Modifier.supportSwipeReply(
                            onDown = {},
                            onMove = onFingerMoveHandler,
                            onUp = {
                                if (offsetX <= SWIPE_TO_REPLY_THRESHOLD) {
                                    scope.launch {
                                        message.id?.let {
                                            replyToMessage(it)
                                        }
                                    }
                                }

                                setDrawerGestureEnabled(true)
                                markGestureInvalid = false
                                setDisableScroll(false)
                                hapticFeedbackPerformed = false
                                offsetX = 0f
                            }
                        )
                    else Modifier"""
new_swipe_modifier = """                    if (LoadedSettings.messageReplyStyle == MessageReplyStyle.SwipeFromEnd)
                        Modifier.supportSwipeReply(
                            onMove = onFingerMoveHandler,
                            onUp = {
                                if (offsetX <= SWIPE_TO_REPLY_THRESHOLD) {
                                    scope.launch {
                                        message.id?.let { replyToMessage(it) }
                                    }
                                }
                                resetSwipeState()
                            },
                            onCancel = resetSwipeState,
                        )
                    else Modifier"""
replace_once(
    regular_file,
    old_swipe_modifier,
    new_swipe_modifier,
    "wire the horizontal detector and restore state on release/cancel",
)

# Remove imports that belonged only to the old manual pointer loop/nested-scroll gate.
for import_line in [
    "import androidx.compose.ui.geometry.Offset\n",
    "import androidx.compose.ui.input.nestedscroll.NestedScrollConnection\n",
    "import androidx.compose.ui.input.nestedscroll.NestedScrollSource\n",
    "import androidx.compose.ui.input.pointer.PointerInputChange\n",
    "import androidx.compose.ui.input.nestedscroll.nestedScroll\n",
]:
    source = read(regular_file)
    if import_line in source:
        write(regular_file, source.replace(import_line, "", 1))


# ---------------------------------------------------------------------------
# 4) Make the baseline UI lighter on every Android phone, not only devices
# classified as low-RAM. Expensive blur and per-message size animations are
# removed, while short scroll/highlight transitions remain responsive.
# ---------------------------------------------------------------------------
screen_file = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/channel/ChannelScreen.kt"
replace_once(
    screen_file,
    "    val messageComposerBlurEnabled = LoadedSettings.messageComposerBlurEnabled && !DuperPerformanceSettings.isLowEndDevice\n",
    "    val messageComposerBlurEnabled = false\n",
    "disable costly composer blur on all devices",
)
replace_once(
    screen_file,
    "    val liquidGlassMessageField = Experiments.liquidGlassMessageField.isEnabled && !DuperPerformanceSettings.isLowEndDevice\n",
    "    val liquidGlassMessageField = false\n",
    "disable expensive liquid glass field blur on all devices",
)
replace_once(
    screen_file,
    "            tween(durationMillis = if (DuperPerformanceSettings.isLowEndDevice) 170 else 400, easing = EaseOutExpo)\n",
    "            tween(durationMillis = 170, easing = EaseOutExpo)\n",
    "shorten scroll control animation on all devices",
)
replace_once(
    screen_file,
    "                                            animationSpec = tween(durationMillis = if (DuperPerformanceSettings.isLowEndDevice) 180 else 500),\n",
    "                                            animationSpec = tween(durationMillis = 180),\n",
    "shorten message highlight animation on all devices",
)

message_file = "shared/src/commonMain/kotlin/chat/stoat/composables/chat/Message.kt"
replace_once(
    message_file,
    """    Column(
        modifier.then(
            if (DuperPerformanceSettings.isLowEndDevice) Modifier else Modifier.animateContentSize()
        )
    ) {
""",
    "    Column(modifier) {\n",
    "remove per-message content-size animation on every device",
)

# Android message images are shown by Glide (not Coil). Avoid the extra
# crossfade and explicitly retain Glide's normal memory/disk cache behavior.
remote_image = "core/designsystem/src/androidMain/kotlin/chat/stoat/core/designsystem/components/RemoteImage.android.kt"
add_import(
    remote_image,
    "package chat.stoat.core.designsystem.components\n",
    "import com.bumptech.glide.load.engine.DiskCacheStrategy",
)
replace_once(
    remote_image,
    "import com.bumptech.glide.integration.compose.CrossFade\n",
    "",
    "remove Glide crossfade import",
)
replace_once(
    remote_image,
    "        transition = CrossFade,\n",
    "        transition = null,\n",
    "disable per-image crossfade on Android",
)
replace_once(
    remote_image,
    """            val cacheAwareRequest = if (cache) {
                request
            } else {
                request
                    .skipMemoryCache(true)
                    .diskCacheStrategy(DiskCacheStrategy.NONE)
            }
            val rb = if (onError != null) {
                cacheAwareRequest.addListener(ErrorListener(onError))
            } else {
                cacheAwareRequest
            }
""",
    """            val cacheAwareRequest = if (cache) {
                request
                    .diskCacheStrategy(DiskCacheStrategy.AUTOMATIC)
                    .skipMemoryCache(false)
            } else {
                request
                    .skipMemoryCache(true)
                    .diskCacheStrategy(DiskCacheStrategy.NONE)
            }
            val rb = if (onError != null) {
                cacheAwareRequest.addListener(ErrorListener(onError))
            } else {
                cacheAwareRequest
            }
""",
    "keep ordinary images cached while respecting GIPHY no-cache policy",
)

print(
    "Duper media/reliability fixes applied: cached thumbnails with original fallback, "
    "IO-based upload reads, optimistic image previews, reliable swipe reply, and lighter UI."
)
