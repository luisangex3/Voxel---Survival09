from pathlib import Path

ROOT = Path("for-android")
TARGET = ROOT / "shared/src/commonMain/kotlin/chat/stoat/screens/chat/views/OverviewScreen.kt"


def replace_once(source: str, old: str, new: str, label: str) -> str:
    if new in source:
        return source
    count = source.count(old)
    if count != 1:
        raise SystemExit(
            f"Expected one OverviewScreen patch point ({label}); found {count}."
        )
    return source.replace(old, new, 1)


source = TARGET.read_text(encoding="utf-8")

source = replace_once(
    source,
    "import chat.stoat.platform.InviteLinks\n",
    "",
    "remove stale external invite dependency",
)
source = replace_once(
    source,
    "import chat.stoat.screens.chat.LocalIsConnected\n",
    "import chat.stoat.callbacks.Action\n"
    "import chat.stoat.callbacks.ActionChannel\n"
    "import chat.stoat.screens.chat.ChatRouterDestination\n"
    "import chat.stoat.screens.chat.LocalIsConnected\n",
    "add internal server navigation imports",
)
source = replace_once(
    source,
    "    val openInvite = koinInject<InviteLinks>().rememberOpener()\n",
    "",
    "remove invite opener",
)
source = replace_once(
    source,
    'onClick = { openInvite("https://stt.gg/Testers") },',
    'onClick = { ActionChannel.trySend(Action.ChatNavigate(ChatRouterDestination.Channel("01DUPERGENERAL000000000000"))) },',
    "open Duper's existing general channel",
)

TARGET.write_text(source, encoding="utf-8")
print("Duper's overview server card now opens the existing #general channel directly.")
