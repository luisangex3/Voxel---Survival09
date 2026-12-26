from __future__ import annotations

from pathlib import Path

ROOT = Path("for-android")

def replace_once(relative_path: str, old: str, new: str) -> None:
    path = ROOT / relative_path
    source = path.read_text(encoding="utf-8")
    if new in source:
        return
    count = source.count(old)
    if count != 1:
        raise SystemExit(
            f"Expected one Discord formatting patch point in {relative_path}, "
            f"found {count}; refusing to apply a partial patch."
        )
    path.write_text(source.replace(old, new, 1), encoding="utf-8")

# Share the delimiter element types with the existing spoiler implementation.
types_file = "shared/src/commonMain/kotlin/chat/stoat/markdown/SpoilerElementTypes.kt"
replace_once(
    types_file,
    'val SPOILER_ELEMENT_TYPE: IElementType = IElementType("SPOILER")',
    'val SPOILER_ELEMENT_TYPE: IElementType = IElementType("SPOILER")\n'
    'val UNDERLINE_DELIMITER_TOKEN_TYPE: IElementType = IElementType("UNDERLINE_DELIMITER")\n'
    'val UNDERLINE_ELEMENT_TYPE: IElementType = IElementType("UNDERLINE")',
)

# The lexer emits underline delimiters separately from ordinary text. It only
# splits TEXT tokens, so underscores inside inline/fenced code remain literal.
lexer_file = "shared/src/commonMain/kotlin/chat/stoat/markdown/SpoilerLexer.kt"
replace_once(
    lexer_file,
    """            if (
                cursor + 1 < contentEnd &&
                content[cursor] == '|' &&
                content[cursor + 1] == '|' &&
                !isEscaped(cursor)
            ) {
                if (segmentStart < cursor) {
                    pending += Token(MarkdownTokenTypes.TEXT, segmentStart, cursor)
                }
                pending += Token(SPOILER_DELIMITER_TOKEN_TYPE, cursor, cursor + 2)
                cursor += 2
                segmentStart = cursor
            } else {
                cursor++
            }
""",
    """            val delimiterType = when {
                cursor + 1 < contentEnd &&
                    content[cursor] == '|' && content[cursor + 1] == '|' &&
                    !isEscaped(cursor) -> SPOILER_DELIMITER_TOKEN_TYPE
                cursor + 1 < contentEnd &&
                    content[cursor] == '_' && content[cursor + 1] == '_' &&
                    !isEscaped(cursor) -> UNDERLINE_DELIMITER_TOKEN_TYPE
                else -> null
            }

            if (delimiterType != null) {
                if (segmentStart < cursor) {
                    pending += Token(MarkdownTokenTypes.TEXT, segmentStart, cursor)
                }
                pending += Token(delimiterType, cursor, cursor + 2)
                cursor += 2
                segmentStart = cursor
            } else {
                cursor++
            }
""",
)

parser_source = r'''package chat.stoat.markdown

import org.intellij.markdown.parser.sequentialparsers.RangesListBuilder
import org.intellij.markdown.parser.sequentialparsers.SequentialParser
import org.intellij.markdown.parser.sequentialparsers.TokensCache

/** Pairs Discord's __underline__ delimiters before GFM treats them as strong emphasis. */
class UnderlineSequentialParser : SequentialParser {
    override fun parse(
        tokens: TokensCache,
        rangesToGlue: List<IntRange>,
    ): SequentialParser.ParsingResult {
        val result = SequentialParser.ParsingResultBuilder()
        val delegateIndices = RangesListBuilder()
        var iterator: TokensCache.Iterator = tokens.RangesListIterator(rangesToGlue)

        while (iterator.type != null) {
            if (iterator.type == UNDERLINE_DELIMITER_TOKEN_TYPE) {
                val opening = iterator
                var closing = iterator.advance()

                while (closing.type != null) {
                    if (
                        closing.type == UNDERLINE_DELIMITER_TOKEN_TYPE &&
                        closing.start >= opening.end
                    ) {
                        var inner = opening.advance()
                        while (inner.type != null && inner.index < closing.index) {
                            delegateIndices.put(inner.index)
                            inner = inner.advance()
                        }
                        result.withNode(
                            SequentialParser.Node(
                                opening.index..closing.index + 1,
                                UNDERLINE_ELEMENT_TYPE,
                            )
                        )
                        iterator = closing.advance()
                        break
                    }
                    closing = closing.advance()
                }

                if (iterator != opening) continue
            }

            delegateIndices.put(iterator.index)
            iterator = iterator.advance()
        }

        return result.withFurtherProcessing(delegateIndices.get())
    }
}
'''
parser_path = ROOT / "shared/src/commonMain/kotlin/chat/stoat/markdown/UnderlineSequentialParser.kt"
if parser_path.exists():
    if parser_path.read_text(encoding="utf-8") != parser_source:
        raise SystemExit("UnderlineSequentialParser.kt already exists with different content.")
else:
    parser_path.parent.mkdir(parents=True, exist_ok=True)
    parser_path.write_text(parser_source, encoding="utf-8")

# Run our delimiter parser before GFM's emphasis parser, just like spoilers.
flavour_file = "shared/src/commonMain/kotlin/chat/stoat/markdown/StoatMarkdownFlavour.kt"
replace_once(
    flavour_file,
    ") + upstream.take(emphasisIndex) + SpoilerSequentialParser() +\n                    upstream.drop(emphasisIndex)",
    ") + upstream.take(emphasisIndex) + UnderlineSequentialParser() + SpoilerSequentialParser() +\n                    upstream.drop(emphasisIndex)",
)

# Render paired underline nodes as actual Compose TextDecoration spans. Unmatched
# delimiters stay visible as literal "__", and nested markdown remains annotated.
markdown_file = "shared/src/commonMain/kotlin/chat/stoat/composables/markdown/prose/ChatMarkdown.kt"
replace_once(
    markdown_file,
    "import chat.stoat.markdown.SPOILER_ELEMENT_TYPE\n",
    "import chat.stoat.markdown.SPOILER_ELEMENT_TYPE\n"
    "import chat.stoat.markdown.UNDERLINE_DELIMITER_TOKEN_TYPE\n"
    "import chat.stoat.markdown.UNDERLINE_ELEMENT_TYPE\n",
)
replace_once(
    markdown_file,
    """            when (child.type) {
                SPOILER_ELEMENT_TYPE -> {""",
    """            when (child.type) {
                UNDERLINE_ELEMENT_TYPE -> {
                    val underlined = buildAnnotatedString {
                        withStyle(SpanStyle(textDecoration = TextDecoration.Underline)) {
                            buildMarkdownAnnotatedString(
                                content = content,
                                children = child.children.drop(1).dropLast(1),
                                annotatorSettings = DefaultAnnotatorSettings(
                                    linkTextSpanStyle = textLinkStyle,
                                    codeSpanStyle = codeSpanStyle,
                                    annotator = spoilerAwareAnnotator,
                                ),
                            )
                        }
                    }
                    append(underlined)
                    true
                }

                UNDERLINE_DELIMITER_TOKEN_TYPE -> {
                    append(child.getTextInNode(content))
                    true
                }

                SPOILER_ELEMENT_TYPE -> {""",
)

print("Discord __underline__ formatting installed and validated.")
