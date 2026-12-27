#!/usr/bin/env python3
"""Install a private, device-local image wallpaper picker for Duper."""
from pathlib import Path

ROOT = Path("for-android")


def read(relative: str) -> str:
    path = ROOT / relative
    if not path.is_file():
        raise SystemExit(f"Missing required source file: {path}")
    return path.read_text(encoding="utf-8")


def write(relative: str, value: str) -> None:
    path = ROOT / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value, encoding="utf-8")


def replace_once(relative: str, old: str, new: str, label: str) -> None:
    source = read(relative)
    if new in source:
        return
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected one patch point in {relative}, found {count}.")
    write(relative, source.replace(old, new, 1))


asset = Path(".github/overlay/assets/DuperWallpaperProvider.kt")
if not asset.is_file():
    raise SystemExit("Missing DuperWallpaperProvider.kt asset.")
provider_target = "shared/src/commonMain/kotlin/chat/stoat/platform/DuperWallpaperProvider.kt"
provider_text = asset.read_text(encoding="utf-8")
if not (ROOT / provider_target).is_file():
    write(provider_target, provider_text)
elif (ROOT / provider_target).read_text(encoding="utf-8") != provider_text:
    write(provider_target, provider_text)

# Appearance settings: pick an image, copy it into the app's private filesDir,
# and store only that copied path locally in DataStore.
appearance = "shared/src/commonMain/kotlin/chat/stoat/screens/settings/AppearanceSettingsScreen.kt"
source = read(appearance)
if "import androidx.compose.runtime.LaunchedEffect\n" not in source:
    anchor = "import androidx.compose.runtime.Composable\n"
    if source.count(anchor) != 1:
        raise SystemExit("Could not add LaunchedEffect import to appearance settings.")
    source = source.replace(anchor, anchor + "import androidx.compose.runtime.LaunchedEffect\n", 1)
if "import chat.stoat.platform.DuperWallpaperProvider\n" not in source:
    anchor = "import chat.stoat.platform.LocalToaster\n"
    if source.count(anchor) != 1:
        raise SystemExit("Could not add wallpaper provider import to appearance settings.")
    source = source.replace(anchor, "import chat.stoat.platform.DuperWallpaperProvider\n" + anchor, 1)

scope_line = "    val scope = rememberCoroutineScope()\n"
wallpaper_logic = """    val scope = rememberCoroutineScope()

    LaunchedEffect(Unit) {
        runCatching { DuperWallpaperProvider.load() }
    }
    val wallpaperPicker = rememberFilePickerLauncher(type = FileKitType.Image) { file ->
        if (file != null) {
            scope.launch {
                runCatching { DuperWallpaperProvider.save(file) }
                    .onSuccess { toaster.show("Fondo guardado en este dispositivo.") }
                    .onFailure { toaster.show("No se pudo guardar la imagen de fondo.") }
            }
        }
    }
"""
if "val wallpaperPicker = rememberFilePickerLauncher" not in source:
    if source.count(scope_line) != 1:
        raise SystemExit("Could not add wallpaper picker after the existing appearance coroutine scope.")
    source = source.replace(scope_line, wallpaper_logic, 1)

wallpaper_settings = """                ListHeader {
                    Text("Fondo de la aplicación")
                }

                ListItem(
                    supportingContent = {
                        Text("La imagen se copia al almacenamiento privado y solo se guarda en este dispositivo.")
                    },
                    trailingContent = {
                        if (DuperWallpaperProvider.wallpaperPath != null) {
                            TextButton(
                                onClick = {
                                    scope.launch {
                                        runCatching { DuperWallpaperProvider.clear() }
                                            .onSuccess { toaster.show("Fondo eliminado.") }
                                            .onFailure { toaster.show("No se pudo eliminar el fondo.") }
                                    }
                                }
                            ) {
                                Text("Quitar")
                            }
                        }
                    },
                    modifier = Modifier.clickable { wallpaperPicker.launch() },
                ) {
                    Text(
                        if (DuperWallpaperProvider.wallpaperPath == null) {
                            "Elegir imagen"
                        } else {
                            "Cambiar imagen"
                        }
                    )
                }

"""
appearance_anchor = """                Spacer(modifier = Modifier.height(20.dp))

                Row(
                    modifier = Modifier
                        .clickable {
                            viewModel.showColourOverrides = !viewModel.showColourOverrides
"""
if wallpaper_settings not in source:
    if source.count(appearance_anchor) != 1:
        raise SystemExit("Could not add the wallpaper row after the avatar shape setting.")
    source = source.replace(appearance_anchor, wallpaper_settings + appearance_anchor, 1)
write(appearance, source)

# App root: render the copied local file behind the navigation tree. Give the
# standard Material surfaces restrained translucency so the image is visible
# without sacrificing text contrast.
entrypoint = "shared/src/commonMain/kotlin/chat/stoat/AppEntrypoint.kt"
source = read(entrypoint)
if "import androidx.compose.ui.graphics.Color\n" not in source:
    anchor = "import androidx.compose.ui.draw.scale\n"
    if source.count(anchor) != 1:
        raise SystemExit("Could not add Color import to AppEntrypoint.")
    source = source.replace(anchor, anchor + "import androidx.compose.ui.graphics.Color\n", 1)
if "import androidx.compose.ui.layout.ContentScale\n" not in source:
    anchor = "import androidx.compose.ui.graphics.Color\n"
    source = source.replace(anchor, anchor + "import androidx.compose.ui.layout.ContentScale\n", 1)
if "import chat.stoat.core.designsystem.components.RemoteImage\n" not in source:
    anchor = "import chat.stoat.composables.media.rememberMediaViewerState\n"
    if source.count(anchor) != 1:
        raise SystemExit("Could not add RemoteImage import to AppEntrypoint.")
    source = source.replace(anchor, anchor + "import chat.stoat.core.designsystem.components.RemoteImage\n", 1)
if "import chat.stoat.platform.DuperWallpaperProvider\n" not in source:
    anchor = "import chat.stoat.platform.LocalToaster\n"
    if source.count(anchor) != 1:
        raise SystemExit("Could not add wallpaper provider import to AppEntrypoint.")
    source = source.replace(anchor, "import chat.stoat.platform.DuperWallpaperProvider\n" + anchor, 1)

old_toaster = """        val toaster = LocalToaster.current
        LaunchedEffect(toasts) {
"""
new_toaster = """        val toaster = LocalToaster.current
        LaunchedEffect(Unit) {
            runCatching { DuperWallpaperProvider.load() }
        }
        val wallpaperPath = DuperWallpaperProvider.wallpaperPath
        val baseColorScheme = MaterialTheme.colorScheme
        val appColorScheme = remember(baseColorScheme, wallpaperPath) {
            if (wallpaperPath == null) {
                baseColorScheme
            } else {
                baseColorScheme.copy(
                    background = baseColorScheme.background.copy(alpha = 0.82f),
                    surface = baseColorScheme.surface.copy(alpha = 0.84f),
                    surfaceVariant = baseColorScheme.surfaceVariant.copy(alpha = 0.86f),
                    surfaceDim = baseColorScheme.surfaceDim.copy(alpha = 0.84f),
                    surfaceBright = baseColorScheme.surfaceBright.copy(alpha = 0.84f),
                    surfaceContainerLowest = baseColorScheme.surfaceContainerLowest.copy(alpha = 0.72f),
                    surfaceContainerLow = baseColorScheme.surfaceContainerLow.copy(alpha = 0.78f),
                    surfaceContainer = baseColorScheme.surfaceContainer.copy(alpha = 0.82f),
                    surfaceContainerHigh = baseColorScheme.surfaceContainerHigh.copy(alpha = 0.86f),
                    surfaceContainerHighest = baseColorScheme.surfaceContainerHighest.copy(alpha = 0.89f),
                )
            }
        }
        val wallpaperUrl = wallpaperPath?.let { path ->
            if (path.startsWith("file://") || path.startsWith("content://")) path
            else "file://$path"
        }
        LaunchedEffect(toasts) {
"""
if new_toaster not in source:
    if source.count(old_toaster) != 1:
        raise SystemExit("Could not add wallpaper state to AppEntrypoint.")
    source = source.replace(old_toaster, new_toaster, 1)

old_box = """        Box(
            Modifier
                .fillMaxSize()
                .background(MaterialTheme.colorScheme.surfaceContainerLowest)
        ) {
            Surface(
"""
new_box = """        Box(Modifier.fillMaxSize()) {
            if (wallpaperUrl != null) {
                RemoteImage(
                    url = wallpaperUrl,
                    description = "Fondo de Duper",
                    modifier = Modifier.fillMaxSize(),
                    contentScale = ContentScale.Crop,
                    width = 16000,
                    height = 16000,
                    allowAnimation = false,
                )
                Box(
                    Modifier
                        .fillMaxSize()
                        .background(Color.Black.copy(alpha = 0.24f))
                )
            }
            MaterialTheme(
                colorScheme = appColorScheme,
                typography = MaterialTheme.typography,
                shapes = MaterialTheme.shapes,
            ) {
            Surface(
"""
if new_box not in source:
    if source.count(old_box) != 1:
        raise SystemExit("Could not insert the wallpaper image layer below the Duper app root.")
    source = source.replace(old_box, new_box, 1)

# Close the nested MaterialTheme immediately after the main Surface. Keep
# the voice overlay and the original outer Box at their original nesting level.
voice_overlay_anchor = """            if (showVoiceUI) { // if tapped outside the voice UI, close it"""
if "            }\n            }\n            if (showVoiceUI)" not in source:
    if source.count(voice_overlay_anchor) != 1:
        raise SystemExit("Could not locate the voice overlay after the main app Surface.")
    source = source.replace(
        voice_overlay_anchor,
        "            }\n" + voice_overlay_anchor,
        1,
    )
write(entrypoint, source)

print("Duper local wallpaper picker, private storage, and translucent app background applied.")
