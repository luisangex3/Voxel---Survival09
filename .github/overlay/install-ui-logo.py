from __future__ import annotations

import base64
import hashlib
from pathlib import Path

ROOT = Path("for-android")
ASSETS = Path(".github/assets")
EXPECTED_SHA256 = "ca32413c13997679535da87b5fc28ae64e289a8476b1ad52f9ccd2c9b4e0c8e7"

def replace_once(relative_path: str, old: str, new: str) -> None:
    path = ROOT / relative_path
    source = path.read_text(encoding="utf-8")
    if new in source:
        return
    count = source.count(old)
    if count != 1:
        raise SystemExit(
            f"Expected one Duper logo patch point in {relative_path}, found {count}; "
            "refusing to leave a mixed brand."
        )
    path.write_text(source.replace(old, new, 1), encoding="utf-8")

parts = sorted(ASSETS.glob("duper-ui-logo-*.b64"))
if len(parts) != 4:
    raise SystemExit(f"Expected four Duper UI logo chunks, found {len(parts)}.")
encoded = "".join(part.read_text(encoding="ascii").strip() for part in parts)
png = base64.b64decode(encoded, validate=True)
actual = hashlib.sha256(png).hexdigest()
if actual != EXPECTED_SHA256:
    raise SystemExit(f"Duper UI logo checksum mismatch: {actual}")

resource = ROOT / "shared/src/commonMain/composeResources/drawable/duper_logo.png"
resource.parent.mkdir(parents=True, exist_ok=True)
resource.write_bytes(png)

# The Android splash theme still expects this drawable name. It must display
# the same Duper logo as the launcher icon, not a missing upstream vector.
splash_foreground = ROOT / "app/src/main/res/drawable/ic_launcher_foreground.xml"
splash_foreground.parent.mkdir(parents=True, exist_ok=True)
splash_foreground.write_text(
    """<?xml version="1.0" encoding="utf-8"?>
<bitmap xmlns:android="http://schemas.android.com/apk/res/android"
    android:src="@mipmap/ic_launcher_graphic"
    android:gravity="center" />
""",
    encoding="utf-8",
)

# Replace the old horizontal Stoat wordmark with the exact square Duper logo.
init_file = "shared/src/commonMain/kotlin/chat/stoat/screens/login2/InitScreen.kt"
replace_once(
    init_file,
    "import chat.stoat.shared.resources.stoat_logo_white\n",
    "import chat.stoat.shared.resources.duper_logo\n",
)
replace_once(
    init_file,
    """        Image(
            painter = painterResource(Res.drawable.stoat_logo_white),
            contentDescription = null,
            colorFilter = ColorFilter.tint(
                MaterialTheme.colorScheme.onBackground
            ),
            modifier = if (windowSizeClass.widthSizeClass <= WindowWidthSizeClass.Compact)
                Modifier.fillMaxWidth(0.5f) else Modifier.height(32.dp)
        )""",
    """        Image(
            painter = painterResource(Res.drawable.duper_logo),
            contentDescription = "Duper",
            modifier = if (windowSizeClass.widthSizeClass <= WindowWidthSizeClass.Compact)
                Modifier.height(116.dp) else Modifier.height(76.dp)
        )""",
)
replace_once(
    init_file,
    "Stoat is the chat app that’s truly built with you in mind.",
    "Duper is the chat app that’s truly built with you in mind.",
)

login_file = "shared/src/commonMain/kotlin/chat/stoat/screens/login/LoginGreetingScreen.kt"
replace_once(
    login_file,
    "import chat.stoat.shared.resources.stoat_logo_white\n",
    "import chat.stoat.shared.resources.duper_logo\n",
)
replace_once(
    login_file,
    """                painter = painterResource(Res.drawable.stoat_logo_white),
                colorFilter = ColorFilter.tint(LocalContentColor.current),
                contentDescription = "Stoat",
                contentScale = ContentScale.Fit,
                modifier = Modifier
                    .height(100.dp)
                    .padding(bottom = 15.dp)""",
    """                painter = painterResource(Res.drawable.duper_logo),
                contentDescription = "Duper",
                contentScale = ContentScale.Fit,
                modifier = Modifier
                    .height(112.dp)
                    .padding(bottom = 15.dp)""",
)
# ColorFilter is no longer used in this screen.
replace_once(
    login_file,
    "import androidx.compose.ui.graphics.ColorFilter\n",
    "",
)

about_file = "shared/src/commonMain/kotlin/chat/stoat/screens/about/AboutScreen.kt"
replace_once(
    about_file,
    "import chat.stoat.shared.resources.stoat_logo_white\n",
    "import chat.stoat.shared.resources.duper_logo\n",
)
replace_once(
    about_file,
    """                    painter = painterResource(Res.drawable.stoat_logo_white),
                    contentDescription = stringResource(aboutFullName),
                    colorFilter = ColorFilter.tint(LocalContentColor.current),
                    modifier = Modifier
                        .width(250.dp)""",
    """                    painter = painterResource(Res.drawable.duper_logo),
                    contentDescription = "Duper",
                    modifier = Modifier
                        .height(112.dp)""",
)
replace_once(
    about_file,
    'plainTextClipEntry(\n                                                "Stoat Debug Information",',
    'plainTextClipEntry(\n                                                "Duper Debug Information",',
)
# The About screen no longer uses ColorFilter after the logo is replaced.
replace_once(
    about_file,
    "import androidx.compose.ui.graphics.ColorFilter\n",
    "",
)

# Update the default and Spanish-visible brand copy, not just the artwork.
app_strings = "app/src/main/res/values/strings.xml"
replace_once(
    app_strings,
    '<string name="app_name" translatable="false">Stoat</string>',
    '<string name="app_name" translatable="false">Duper</string>',
)

shared_strings = "shared/src/commonMain/composeResources/values/strings.xml"
replace_once(
    shared_strings,
    '<string name="login_onboarding_body">Stoat is one of the best ways to stay connected with your friends and community, anywhere, anytime.</string>',
    '<string name="login_onboarding_body">Duper is a simple place to stay connected with your friends and communities, anywhere, anytime.</string>',
)
replace_once(
    shared_strings,
    '<string name="register_heading">Welcome to Stoat</string>',
    '<string name="register_heading">Welcome to Duper</string>',
)
replace_once(
    shared_strings,
    '<string name="about_full_name_android">Stoat for Android</string>',
    '<string name="about_full_name_android">Duper for Android</string>',
)
replace_once(
    shared_strings,
    '<string name="about_full_name_generic">Stoat for Mobile (Multiplatform)</string>',
    '<string name="about_full_name_generic">Duper for Mobile</string>',
)
replace_once(
    shared_strings,
    '<string name="about_brought_to_you_by">Brought to you with ❤️ by the Stoat team.</string>',
    '<string name="about_brought_to_you_by">Made with ❤️ by the Duper team.</string>',
)

spanish_strings = "shared/src/commonMain/composeResources/values-es/strings.xml"
replace_once(
    spanish_strings,
    '<string name="login_onboarding_body">Stoat es una de las mejores formas de mantenerse conectado con tus amigos y la comunidad, en cualquier lugar y en cualquier momento.</string>',
    '<string name="login_onboarding_body">Duper es un espacio sencillo para mantenerte conectado con tus amigos y comunidades, en cualquier lugar y en cualquier momento.</string>',
)
replace_once(
    spanish_strings,
    '<string name="register_heading">Te damos la bienvenida a Stoat</string>',
    '<string name="register_heading">Te damos la bienvenida a Duper</string>',
)
replace_once(
    spanish_strings,
    '<string name="about_brought_to_you_by">Presentado con ❤️ por el equipo de Stoat.</string>',
    '<string name="about_brought_to_you_by">Hecho con ❤️ por el equipo de Duper.</string>',
)

old_wordmark = ROOT / "shared/src/commonMain/composeResources/drawable/stoat_logo_white.xml"
if old_wordmark.exists():
    old_wordmark.unlink()

print("Duper UI logo installed in onboarding, login and About screens; old Stoat wordmark removed.")
