package chat.stoat.api.routes.channel

import chat.stoat.api.StoatAPI
import chat.stoat.api.StoatHttp
import chat.stoat.api.StoatJson
import chat.stoat.api.api
import chat.stoat.api.apiError
import chat.stoat.core.model.schemas.Channel
import chat.stoat.core.model.schemas.ForumTag
import chat.stoat.core.model.schemas.Message
import chat.stoat.core.model.schemas.User
import io.ktor.client.request.delete
import io.ktor.client.request.get
import io.ktor.client.request.parameter
import io.ktor.client.request.post
import io.ktor.client.request.put
import io.ktor.client.request.setBody
import io.ktor.client.statement.bodyAsText
import io.ktor.http.ContentType
import io.ktor.http.contentType
import io.ktor.http.isSuccess
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.builtins.ListSerializer

@Serializable
data class ForumPost(
    val channel: Channel,
    val starter: Message? = null,
    val preview: Message? = null,
    val author: User? = null,
    @SerialName("last_reply") val lastReply: Message? = null,
    @SerialName("last_reply_author") val lastReplyAuthor: User? = null,
    @SerialName("reply_count") val replyCount: Int = 0,
    @SerialName("tag_ids") val tagIds: List<String> = emptyList(),
    val archived: Boolean = false,
    val locked: Boolean = false,
    val pinned: Boolean = false,
    val followed: Boolean = false,
    @SerialName("default_reaction_emoji") val defaultReactionEmoji: String? = null,
    @SerialName("created_at") val createdAt: String? = null,
    @SerialName("last_activity_at") val lastActivityAt: String? = null,
)

@Serializable
private data class CreateForumPostBody(
    val title: String,
    val content: String,
    @SerialName("tag_ids") val tagIds: List<String> = emptyList(),
    val attachments: List<String> = emptyList(),
)

suspend fun fetchForumPosts(
    channelId: String,
    query: String = "",
    tagIds: List<String> = emptyList(),
    sort: String = "activity",
    archived: Boolean = false,
    offset: Int = 0,
    limit: Int = 50,
): List<ForumPost> {
    require(sort == "activity" || sort == "created")
    val safeLimit = limit.coerceIn(1, 50)
    val safeOffset = offset.coerceAtLeast(0)
    val response = StoatHttp.get("/channels/$channelId/posts".api()) {
        if (query.isNotBlank()) parameter("q", query.take(100))
        if (tagIds.isNotEmpty()) parameter("tags", tagIds.distinct().take(10).joinToString(","))
        parameter("sort", sort)
        parameter("archived", archived)
        parameter("offset", safeOffset)
        parameter("limit", safeLimit)
    }
    val content = response.bodyAsText()
    if (!response.status.isSuccess()) throw Exception(apiError(content, response.status.value))
    return StoatJson.decodeFromString(ListSerializer(ForumPost.serializer()), content).also { posts ->
        posts.forEach { post -> post.channel.id?.let { StoatAPI.channelCache[it] = post.channel } }
    }
}

suspend fun createForumPost(
    channelId: String,
    title: String,
    content: String,
    tagIds: List<String> = emptyList(),
    attachments: List<String> = emptyList(),
): ForumPost {
    val body = CreateForumPostBody(
        title = title.trim().take(100),
        content = content.trim().take(2000),
        tagIds = tagIds.distinct().take(10),
        attachments = attachments.distinct().take(10),
    )
    val response = StoatHttp.post("/channels/$channelId/posts".api()) {
        contentType(ContentType.Application.Json)
        setBody(StoatJson.encodeToString(CreateForumPostBody.serializer(), body))
    }
    val result = response.bodyAsText()
    if (!response.status.isSuccess()) throw Exception(apiError(result, response.status.value))
    return StoatJson.decodeFromString(ForumPost.serializer(), result).also { post ->
        post.channel.id?.let { StoatAPI.channelCache[it] = post.channel }
    }
}

@Serializable
private data class ForumPostFollowStatus(
    val followed: Boolean = false,
)

suspend fun isForumPostFollowed(channelId: String): Boolean {
    val response = StoatHttp.get("/channels/$channelId/follow".api())
    val content = response.bodyAsText()
    if (!response.status.isSuccess()) throw Exception(apiError(content, response.status.value))
    return StoatJson.decodeFromString(ForumPostFollowStatus.serializer(), content).followed
}

suspend fun setForumPostFollowed(channelId: String, followed: Boolean) {
    val response = if (followed) {
        StoatHttp.put("/channels/$channelId/follow".api())
    } else {
        StoatHttp.delete("/channels/$channelId/follow".api())
    }
    if (!response.status.isSuccess()) {
        throw Exception(apiError(response.bodyAsText(), response.status.value))
    }
}

suspend fun addForumReplyImageToPost(post: ForumPost) {
    val channelId = post.channel.id ?: throw IllegalArgumentException("Publicación inválida.")
    val starter = post.starter ?: throw IllegalArgumentException("La publicación no tiene mensaje inicial.")
    val starterId = starter.id ?: throw IllegalArgumentException("La publicación no tiene mensaje inicial.")
    val existingIds = starter.attachments.orEmpty().mapNotNull { it.id }.toSet()
    val imageIds = post.preview?.attachments.orEmpty()
        .filter { attachment ->
            attachment.contentType?.startsWith("image/", ignoreCase = true) == true ||
                attachment.metadata?.type == "Image" ||
                attachment.filename?.substringAfterLast('.', "")?.lowercase() in
                    setOf("png", "jpg", "jpeg", "gif", "webp", "avif", "bmp", "heic")
        }
        .mapNotNull { it.id }
        .distinct()
        .filterNot { it in existingIds }
    if (imageIds.isEmpty()) throw IllegalStateException("No hay imágenes nuevas para añadir.")
    if (existingIds.size + imageIds.size > 10) {
        throw IllegalStateException("La publicación ya alcanzó el límite de 10 archivos.")
    }
    editMessage(
        channelId = channelId,
        messageId = starterId,
        attachments = imageIds,
    )
}

suspend fun updateForumPost(
    channelId: String,
    archived: Boolean? = null,
    locked: Boolean? = null,
    pinned: Boolean? = null,
    tagIds: List<String>? = null,
) {
    chat.stoat.api.routes.channel.patchChannel(
        channelId = channelId,
        archived = archived,
        locked = locked,
        forumPinned = pinned,
        forumTagIds = tagIds,
    )
}