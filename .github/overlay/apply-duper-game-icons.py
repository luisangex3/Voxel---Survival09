from pathlib import Path

ROOT = Path("for-android")


def write_new(relative_path: str, content: str) -> None:
    target = ROOT / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        if target.read_text(encoding="utf-8") != content:
            raise SystemExit("Refusing to overwrite unexpected game icon source: " + relative_path)
        return
    target.write_text(content, encoding="utf-8")


def replace_once(relative_path: str, old: str, new: str, label: str) -> None:
    target = ROOT / relative_path
    source = target.read_text(encoding="utf-8")
    if new in source:
        return
    if source.count(old) != 1:
        raise SystemExit("Expected one " + label + " patch point; found " + str(source.count(old)))
    target.write_text(source.replace(old, new, 1), encoding="utf-8")


common = r'''package chat.stoat.screens.chat.views

import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier

@Composable
internal expect fun GameAppIcon(
    packageName: String,
    gameName: String,
    modifier: Modifier,
)
'''

android = r'''package chat.stoat.screens.chat.views

import android.graphics.Bitmap
import android.graphics.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.foundation.shape.RoundedCornerShape

@Composable
internal actual fun GameAppIcon(
    packageName: String,
    gameName: String,
    modifier: Modifier,
) {
    val context = LocalContext.current
    val bitmap = remember(packageName) {
        runCatching {
            val drawable = context.packageManager.getApplicationIcon(packageName)
            val size = 96
            Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888).also { image ->
                drawable.setBounds(0, 0, size, size)
                drawable.draw(Canvas(image))
            }.asImageBitmap()
        }.getOrNull()
    }

    if (bitmap != null) {
        Image(
            bitmap = bitmap,
            contentDescription = "$gameName icon",
            modifier = modifier.clip(RoundedCornerShape(5.dp)),
        )
    } else {
        Box(
            modifier = modifier
                .clip(RoundedCornerShape(5.dp))
                .background(MaterialTheme.colorScheme.surfaceVariant),
            contentAlignment = Alignment.Center,
        ) {
            Text(
                text = gameName.trim().take(1).uppercase().ifBlank { "?" },
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                fontWeight = FontWeight.Bold,
                style = MaterialTheme.typography.labelSmall,
            )
        }
    }
}
'''

jvm = r'''package chat.stoat.screens.chat.views

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.foundation.shape.RoundedCornerShape

@Composable
internal actual fun GameAppIcon(
    packageName: String,
    gameName: String,
    modifier: Modifier,
) {
    Box(
        modifier = modifier
            .clip(RoundedCornerShape(5.dp))
            .background(MaterialTheme.colorScheme.surfaceVariant),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = gameName.trim().take(1).uppercase().ifBlank { "?" },
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            fontWeight = FontWeight.Bold,
            style = MaterialTheme.typography.labelSmall,
        )
    }
}
'''

write_new("shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/GameAppIcon.kt", common)
write_new("shared/src/androidMain/kotlin/chat/stoat/screens/chat/views/GameAppIcon.android.kt", android)
write_new("shared/src/jvmMain/kotlin/chat/stoat/screens/chat/views/GameAppIcon.jvm.kt", jvm)

row = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/FriendGameStoriesRow.kt"
replace_once(
    row,
    "import androidx.compose.foundation.layout.PaddingValues\n",
    "import androidx.compose.foundation.layout.PaddingValues\nimport androidx.compose.foundation.layout.Row\n",
    "game icon row import",
)
replace_once(
    row,
    '''                        Text(
                            text = story.activity.gameName,
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                            modifier = Modifier.padding(horizontal = 6.dp, vertical = 4.dp),
                        )''',
    '''                        Row(
                            modifier = Modifier.fillMaxWidth().padding(horizontal = 6.dp, vertical = 4.dp),
                            horizontalArrangement = Arrangement.spacedBy(5.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            GameAppIcon(
                                packageName = story.activity.packageName,
                                gameName = story.activity.gameName,
                                modifier = Modifier.size(22.dp),
                            )
                            Text(
                                text = story.activity.gameName,
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                                modifier = Modifier.weight(1f),
                            )
                        }''',
    "game icon beside friend game name",
)

print("Game activity stories now show installed Android app icons, with a lightweight fallback.")
