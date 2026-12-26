from __future__ import annotations

from pathlib import Path

ROOT = Path("for-android")

def replace_once(relative_path: str, old: str, new: str, label: str) -> None:
    path = ROOT / relative_path
    source = path.read_text(encoding="utf-8")
    if new in source:
        return
    if source.count(old) != 1:
        raise SystemExit(f"Expected one {label} insertion point; found {source.count(old)}.")
    path.write_text(source.replace(old, new, 1), encoding="utf-8")

stories_path = ROOT / "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/FriendGameStoriesRow.kt"
stories_source = r'''package chat.stoat.screens.chat.views

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.foundation.border
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import chat.stoat.api.internals.FriendRequests
import chat.stoat.api.routes.user.fetchGameActivity
import chat.stoat.composables.generic.UserAvatar
import chat.stoat.core.model.schemas.GameActivity
import chat.stoat.core.model.schemas.User
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withPermit

private data class FriendGameStory(
    val user: User,
    val userId: String,
    val activity: GameActivity,
)

@Composable
internal fun FriendGameStoriesRow(
    onUserClick: (String) -> Unit,
    modifier: Modifier = Modifier,
) {
    var stories by remember { mutableStateOf<List<FriendGameStory>>(emptyList()) }
    var hasLoaded by remember { mutableStateOf(false) }

    LaunchedEffect(Unit) {
        val requestGate = Semaphore(4)
        while (isActive) {
            val friends = FriendRequests.getFriends()
                .filter { !it.id.isNullOrBlank() }
                .sortedByDescending { it.online == true }
                .take(24)

            val fresh = coroutineScope {
                friends.map { friend ->
                    async {
                        val userId = friend.id ?: return@async null
                        try {
                            val activity = requestGate.withPermit {
                                fetchGameActivity(userId)
                            } ?: return@async null
                            FriendGameStory(friend, userId, activity)
                        } catch (cancelled: CancellationException) {
                            throw cancelled
                        } catch (_: Exception) {
                            null
                        }
                    }
                }.awaitAll().filterNotNull()
            }

            stories = fresh.sortedByDescending { it.user.online == true }
            hasLoaded = true
            delay(90_000L)
        }
    }

    if (!hasLoaded || stories.isEmpty()) return

    Column(
        modifier = modifier
            .fillMaxWidth()
            .padding(top = 8.dp, bottom = 10.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Text(
            text = "Jugando ahora",
            style = MaterialTheme.typography.titleSmall,
            color = MaterialTheme.colorScheme.onSurface,
            modifier = Modifier.padding(horizontal = 16.dp),
        )
        LazyRow(
            contentPadding = PaddingValues(horizontal = 16.dp),
            horizontalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            items(stories, key = { it.userId }) { story ->
                val name = story.user.displayName
                    ?.takeIf { it.isNotBlank() }
                    ?: story.user.username
                    ?: "Amigo"

                Column(
                    modifier = Modifier
                        .width(88.dp)
                        .clickable { onUserClick(story.userId) },
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.spacedBy(5.dp),
                ) {
                    Box(
                        modifier = Modifier
                            .size(70.dp)
                            .border(
                                BorderStroke(
                                    2.5.dp,
                                    Brush.sweepGradient(
                                        listOf(
                                            MaterialTheme.colorScheme.primary,
                                            MaterialTheme.colorScheme.tertiary,
                                            MaterialTheme.colorScheme.secondary,
                                            MaterialTheme.colorScheme.primary,
                                        ),
                                    ),
                                ),
                                CircleShape,
                            )
                            .padding(4.dp),
                        contentAlignment = Alignment.Center,
                    ) {
                        UserAvatar(
                            username = name,
                            userId = story.userId,
                            avatar = story.user.avatar,
                            size = 58.dp,
                            presence = null,
                            modifier = Modifier.clip(CircleShape),
                        )
                    }
                    Text(
                        text = name,
                        style = MaterialTheme.typography.labelMedium,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                    Surface(
                        color = MaterialTheme.colorScheme.surfaceContainerHigh,
                        shape = MaterialTheme.shapes.small,
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Text(
                            text = story.activity.gameName,
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                            modifier = Modifier.padding(horizontal = 6.dp, vertical = 4.dp),
                        )
                    }
                }
            }
        }
    }
}
'''
if stories_path.exists():
    if stories_path.read_text(encoding="utf-8") != stories_source:
        raise SystemExit("FriendGameStoriesRow.kt already exists with unexpected content.")
else:
    stories_path.parent.mkdir(parents=True, exist_ok=True)
    stories_path.write_text(stories_source, encoding="utf-8")

friends = "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/FriendsScreen.kt"
replace_once(
    friends,
    "import chat.stoat.screens.chat.LocalIsConnected\n",
    "import chat.stoat.screens.chat.LocalIsConnected\n"
    "import chat.stoat.screens.chat.views.FriendGameStoriesRow\n",
    "friend game stories import",
)
replace_once(
    friends,
    """            LazyColumn {
                stickyHeader(key = "incoming") {""",
    """            LazyColumn {
                item(key = "friend-game-stories") {
                    FriendGameStoriesRow(
                        onUserClick = { userId ->
                            scope.launch {
                                ActionChannel.send(Action.OpenUserSheet(userId, null))
                            }
                        },
                    )
                }

                stickyHeader(key = "incoming") {""",
    "insert friend game story row above friend requests",
)

print("Friends screen now shows friend-only game stories with bounded refresh and tap-to-profile.")
