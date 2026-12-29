from pathlib import Path

ROOT = Path("for-android")
TARGET = ROOT / "shared/src/commonMain/kotlin/chat/stoat/composables/gifbox/GifboxEmbed.kt"


def replace_once(source: str, old: str, new: str, label: str) -> str:
    if new in source:
        return source
    count = source.count(old)
    if count != 1:
        raise SystemExit(
            f"Expected one GIF provider patch point ({label}); found {count}."
        )
    return source.replace(old, new, 1)


source = TARGET.read_text(encoding="utf-8")

source = replace_once(
    source,
    """        return embed.type == "Website" &&
            !embed.video?.url.isNullOrBlank() &&
            (isProviderUrl(embed.originalURL) || isProviderUrl(embed.url))
""",
    """        return embed.type == "Website" &&
            (!embed.video?.url.isNullOrBlank() || !embed.image?.url.isNullOrBlank()) &&
            (isProviderUrl(embed.originalURL) || isProviderUrl(embed.url))
""",
    "recognise image-only Tenor/GIPHY embeds",
)
source = replace_once(
    source,
    "    val isGiphy = ProviderGifEmbeds.isGiphy(embed)\n",
    "    val isGiphy = ProviderGifEmbeds.isGiphy(embed)\n"
    "    val isDirectProviderGif = isGiphy || ProviderGifEmbeds.isProviderGif(embed)\n",
    "classify direct provider media",
)
source = replace_once(
    source,
    "            val proxied = !GifboxEmbeds.isGifbox(embed) && !isGiphy\n",
    "            val proxied = !GifboxEmbeds.isGifbox(embed) && !isDirectProviderGif\n",
    "avoid January proxy for Tenor/GIPHY video",
)
source = replace_once(
    source,
    "                isGiphy -> image?.url ?: embed.special?.posterURL\n",
    "                isDirectProviderGif -> image?.url ?: embed.special?.posterURL\n",
    "use original provider poster",
)
source = replace_once(
    source,
    "                url = if (isGiphy) image.url!! else asJanuaryProxyUrl(image.url!!),\n",
    "                url = if (isDirectProviderGif) image.url!! else asJanuaryProxyUrl(image.url!!),\n",
    "avoid January proxy for Tenor/GIPHY image",
)

TARGET.write_text(source, encoding="utf-8")
print("Tenor/GIPHY image and video embeds now load directly from their provider CDNs.")
