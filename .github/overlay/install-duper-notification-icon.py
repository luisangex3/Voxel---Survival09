from __future__ import annotations

from pathlib import Path

ROOT = Path("for-android")

handler_path = ROOT / "app/src/main/java/chat/stoat/c2dm/HandlerService.kt"
handler = handler_path.read_text(encoding="utf-8")
old_icon = ".setSmallIcon(R.drawable.ic_stoat_24dp)"
new_icon = ".setSmallIcon(R.drawable.ic_notification_monochrome)"
if old_icon in handler:
    if handler.count(old_icon) != 1:
        raise SystemExit("Expected exactly one old Stoat push notification icon.")
    handler = handler.replace(old_icon, new_icon, 1)
elif new_icon not in handler:
    raise SystemExit("Could not identify the push notification small-icon call.")
handler_path.write_text(handler, encoding="utf-8")

# Android's small notification icon is a monochrome silhouette. Use the Duper
# speech-bubble mark and connected nodes, without an app-icon background.
notification = ROOT / "app/src/main/res/drawable/ic_notification_monochrome.xml"
notification.parent.mkdir(parents=True, exist_ok=True)
notification.write_text(
    """<?xml version="1.0" encoding="utf-8"?>
<vector xmlns:android="http://schemas.android.com/apk/res/android"
    android:width="24dp"
    android:height="24dp"
    android:viewportWidth="256"
    android:viewportHeight="256">
    <path
        android:fillColor="@android:color/transparent"
        android:strokeColor="#FFFFFFFF"
        android:strokeWidth="14"
        android:strokeLineCap="round"
        android:strokeLineJoin="round"
        android:pathData="M62,30 L142,30 C190,30 220,60 220,108 L220,136 C220,184 190,214 142,214 L116,214 L72,246 L72,214 L62,214 C46,214 34,202 34,186 L34,58 C34,42 46,30 62,30 Z"/>
    <path
        android:fillColor="@android:color/transparent"
        android:strokeColor="#FFFFFFFF"
        android:strokeWidth="10"
        android:strokeLineCap="round"
        android:pathData="M112,94 L174,128 L112,164 L112,94"/>
    <path
        android:fillColor="#FFFFFFFF"
        android:pathData="M112,74 A20,20 0,1 0,112.1 74 Z"/>
    <path
        android:fillColor="#FFFFFFFF"
        android:pathData="M174,108 A20,20 0,1 0,174.1 108 Z"/>
    <path
        android:fillColor="#FFFFFFFF"
        android:pathData="M112,144 A20,20 0,1 0,112.1 144 Z"/>
</vector>
""",
    encoding="utf-8",
)

print("Duper monochrome notification icon installed for message, call and FCM notification surfaces.")
