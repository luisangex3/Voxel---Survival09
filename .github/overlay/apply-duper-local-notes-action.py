from pathlib import Path

ROOT = Path("for-android")
SHEET = ROOT / "shared/src/commonMain/kotlin/chat/stoat/sheets/MessageContextSheet.kt"
source = SHEET.read_text(encoding="utf-8")

def add_import(line: str, anchor: str) -> None:
    global source
    if line in source:
        return
    if source.count(anchor) != 1:
        raise SystemExit(f"Could not add {line.strip()}: import anchor is not unique.")
    source = source.replace(anchor, anchor + line, 1)

add_import(
    "import chat.stoat.persistence.DuperLocalNotes\n",
    "import chat.stoat.platform.show\n",
)
add_import(
    "import chat.stoat.persistence.KVStorage\n",
    "import chat.stoat.persistence.DuperLocalNotes\n",
)
add_import(
    "import org.koin.compose.koinInject\n",
    "import org.jetbrains.compose.resources.stringResource\n",
)

storage_anchor = (
    "    val clipboardManager = LocalClipboardManager.current\n"
    "    val coroutineScope = rememberCoroutineScope()\n"
)
storage_block = (
    "    val clipboardManager = LocalClipboardManager.current\n"
    "    val storage = koinInject<KVStorage>()\n"
    "    val coroutineScope = rememberCoroutineScope()\n"
)
if storage_block not in source:
    if source.count(storage_anchor) != 1:
        raise SystemExit("Could not locate MessageContextSheet storage initialization.")
    source = source.replace(storage_anchor, storage_block, 1)

reply_anchor = """        SheetButton(
            leadingContent = {
                Icon(
                    painter = StoatIcons.Reply.painter(),
                    contentDescription = null
                )
            },
"""
save_action = """        SheetButton(
            leadingContent = {
                Icon(
                    painter = StoatIcons.NotesChannel.painter(),
                    contentDescription = null
                )
            },
            headlineContent = {
                Text("Guardar en Notas")
            },
            onClick = {
                val ownerId = StoatAPI.selfId
                if (ownerId.isNullOrBlank()) {
                    toaster.show("Inicia sesión para guardar notas.")
                    return@SheetButton
                }
                coroutineScope.launch {
                    try {
                        val isNew = DuperLocalNotes.saveMessage(storage, ownerId, message)
                        toaster.show(
                            if (isNew) "Mensaje guardado en Notas."
                            else "La nota ya existía y se actualizó."
                        )
                        onHideSheet()
                    } catch (cancelled: CancellationException) {
                        throw cancelled
                    } catch (error: Exception) {
                        toaster.show(error.message ?: "No se pudo guardar la nota.")
                    }
                }
            }
        )

"""
if "DuperLocalNotes.saveMessage(storage, ownerId, message)" not in source:
    if source.count(reply_anchor) != 1:
        raise SystemExit("Could not locate the reply action to insert Save to Notes.")
    source = source.replace(reply_anchor, save_action + reply_anchor, 1)

SHEET.write_text(source, encoding="utf-8")
print("Message context menu now saves the selected message to device-local Duper Notes.")
