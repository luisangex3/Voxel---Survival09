#!/usr/bin/env python3
"""Validate Duper's Notes overlays and, in the APK build, the generated Kotlin integration."""
from pathlib import Path

ROOT = Path(".github/overlay")

def read(relative: str) -> str:
    path = ROOT / relative
    if not path.is_file():
        raise SystemExit(f"Missing Notes source file: {path}")
    return path.read_text(encoding="utf-8")

def require_all(source: str, markers: list[str], label: str) -> None:
    missing = [marker for marker in markers if marker not in source]
    if missing:
        raise SystemExit(f"{label} is incomplete; missing markers: {missing}")

# Validate the overlay implementations, not every generic upstream reference to
# the word 'notes' in the Stoat source tree.
save_action = read("apply-duper-local-notes-action.py")
require_all(save_action, [
    "val storage = koinInject<KVStorage>()",
    "val ownerId = StoatAPI.selfId",
    "DuperLocalNotes.saveMessage(storage, ownerId, message)",
], "Message 'Guardar en Notas' action")

dialog = read("assets/DuperLocalNotesDialog.kt")
require_all(dialog, [
    "DuperLocalNotes.load(storage, userId)",
    "DuperLocalNotes.remove(storage, owner, note.id)",
    'Button(onClick = { reloadKey++ })',
    "Inicia sesión para consultar tus notas.",
], "Local Notes dialog")

navigation = read("apply-duper-requested-fixes.py")
require_all(navigation, [
    'id = "duper-local-notes"',
    "DuperLocalNotesDialog(onDismiss = { showDuperLocalNotes = false })",
    "var showDuperLocalNotes by remember { mutableStateOf(false) }",
], "Notes navigation integration")

workflow = Path(".github/workflows/build-android.yml").read_text(encoding="utf-8")
save_step = workflow.find("python3 .github/overlay/apply-duper-local-notes-action.py")
navigation_step = workflow.find("python3 .github/overlay/apply-duper-requested-fixes.py")
diagnostic_step = workflow.find("python3 .github/overlay/diagnose-duper-notes.py")
if min(save_step, navigation_step, diagnostic_step) < 0 or not save_step < navigation_step < diagnostic_step:
    raise SystemExit("Android workflow must apply the save action and Notes navigation before running this diagnostic.")

print("PASS: Notes save action, local storage dialog, retry/delete handling, and build-step ordering.")

# The standalone inspection workflow checks the overlay definitions. The Android
# build invokes this same diagnostic after all overlays, so generated Kotlin files
# must then exist and contain the actual wired integration.
generated_dialog = Path("for-android/shared/src/commonMain/kotlin/chat/stoat/screens/main/DuperLocalNotesDialog.kt")
generated_drawer = Path("for-android/shared/src/commonMain/kotlin/chat/stoat/composables/screens/chat/drawer/ChannelSideDrawer.kt")
generated_context = Path("for-android/shared/src/commonMain/kotlin/chat/stoat/sheets/MessageContextSheet.kt")
generated = [generated_dialog.is_file(), generated_drawer.is_file(), generated_context.is_file()]
if any(generated):
    if not all(generated):
        raise SystemExit("Only part of the generated Notes integration exists; the overlay sequence is incomplete.")
    generated_dialog_text = generated_dialog.read_text(encoding="utf-8")
    generated_drawer_text = generated_drawer.read_text(encoding="utf-8")
    generated_context_text = generated_context.read_text(encoding="utf-8")
    require_all(generated_dialog_text, [
        "DuperLocalNotes.load(storage, userId)",
        "DuperLocalNotes.remove(storage, owner, note.id)",
    ], "Generated Notes dialog")
    require_all(generated_drawer_text, [
        'id = "duper-local-notes"',
        "DuperLocalNotesDialog(onDismiss = { showDuperLocalNotes = false })",
    ], "Generated Notes navigation")
    require_all(generated_context_text, [
        "DuperLocalNotes.saveMessage(storage, ownerId, message)",
    ], "Generated message save action")
    print("PASS: generated Android Kotlin sources contain the full Notes integration.")
else:
    print("PASS: overlay definitions validated; generated Kotlin integration is checked by the Android build.")
