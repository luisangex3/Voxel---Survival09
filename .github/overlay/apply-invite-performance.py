from pathlib import Path
import re

application = Path("for-android/app/src/main/java/chat/stoat/StoatApplication.kt")
source = application.read_text(encoding="utf-8")

# Remove the earlier insertion regardless of whether it landed inside a
# nested MemoryCache.Builder or on the ImageLoader.Builder.
source = re.sub(
    r"(?m)^[ \t]*\.memoryCacheMaxSizePercentWhileInBackground\(0\.25\)[ \t]*\r?\n",
    "",
    source,
)

image_loader_import = "import coil3.ImageLoader\n"
extension_import = "import coil3.memoryCacheMaxSizePercentWhileInBackground\n"
if extension_import not in source:
    if image_loader_import not in source:
        raise SystemExit("Could not locate Coil ImageLoader import.")
    source = source.replace(image_loader_import, image_loader_import + extension_import, 1)

method_signature = "    override fun newImageLoader(context: Context): ImageLoader {"
annotated_signature = (
    "    @OptIn(coil3.annotation.ExperimentalCoilApi::class)\n"
    + method_signature
)
if annotated_signature not in source:
    if method_signature not in source:
        raise SystemExit("Could not locate StoatApplication.newImageLoader.")
    source = source.replace(method_signature, annotated_signature, 1)

method_start = source.find(method_signature)
method_end = source.find("\n    }\n", method_start)
if method_start < 0 or method_end < 0:
    raise SystemExit("Could not determine the newImageLoader method boundary.")

# The final .build() inside this method belongs to ImageLoader.Builder.
# Earlier build calls, if any, may belong to nested cache builders.
outer_build = source.rfind(".build()", method_start, method_end)
if outer_build < 0:
    raise SystemExit("Could not locate the outer Coil ImageLoader build call.")

line_start = source.rfind("\n", method_start, outer_build) + 1
indent = source[line_start:outer_build]
if indent.strip():
    raise SystemExit("Unexpected Coil build formatting; refusing a risky insertion.")

source = (
    source[:line_start]
    + indent + ".memoryCacheMaxSizePercentWhileInBackground(0.25)\n"
    + source[line_start:]
)
application.write_text(source, encoding="utf-8")

print("Coil background image-memory cache is now applied to ImageLoader.Builder.")
