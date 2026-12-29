#!/usr/bin/env python3
"""Disable cloud/device backups for Duper's local session and conversation data."""
from pathlib import Path

ROOT = Path("for-android")
manifest = ROOT / "app/src/main/AndroidManifest.xml"
source = manifest.read_text(encoding="utf-8")
old = 'android:allowBackup="true"'
new = 'android:allowBackup="false"'
if old in source:
    if source.count(old) != 1:
        raise SystemExit("Expected one Android allowBackup setting.")
    source = source.replace(old, new, 1)
elif new not in source:
    raise SystemExit("Android allowBackup setting is missing or has an unexpected value.")
if 'android:fullBackupContent="@xml/backup_rules"' not in source:
    raise SystemExit("Android fullBackupContent must point to the hardened backup rules.")
if 'android:dataExtractionRules="@xml/data_extraction_rules"' not in source:
    raise SystemExit("Android dataExtractionRules must point to the hardened extraction rules.")
manifest.write_text(source, encoding="utf-8")

legacy_rules = '''<?xml version="1.0" encoding="utf-8"?>
<full-backup-content>
    <exclude domain="root" path="." />
    <exclude domain="file" path="." />
    <exclude domain="database" path="." />
    <exclude domain="sharedpref" path="." />
    <exclude domain="external" path="." />
    <exclude domain="device_root" path="." />
    <exclude domain="device_file" path="." />
    <exclude domain="device_database" path="." />
    <exclude domain="device_sharedpref" path="." />
</full-backup-content>
'''

modern_rules = '''<?xml version="1.0" encoding="utf-8"?>
<data-extraction-rules>
    <cloud-backup>
        <exclude domain="root" path="." />
        <exclude domain="file" path="." />
        <exclude domain="database" path="." />
        <exclude domain="sharedpref" path="." />
        <exclude domain="external" path="." />
        <exclude domain="device_root" path="." />
        <exclude domain="device_file" path="." />
        <exclude domain="device_database" path="." />
        <exclude domain="device_sharedpref" path="." />
    </cloud-backup>
    <device-transfer>
        <exclude domain="root" path="." />
        <exclude domain="file" path="." />
        <exclude domain="database" path="." />
        <exclude domain="sharedpref" path="." />
        <exclude domain="external" path="." />
        <exclude domain="device_root" path="." />
        <exclude domain="device_file" path="." />
        <exclude domain="device_database" path="." />
        <exclude domain="device_sharedpref" path="." />
    </device-transfer>
</data-extraction-rules>
'''

(ROOT / "app/src/main/res/xml/backup_rules.xml").write_text(legacy_rules, encoding="utf-8")
(ROOT / "app/src/main/res/xml/data_extraction_rules.xml").write_text(modern_rules, encoding="utf-8")
print("Duper app backups disabled; session tokens, local notes, and cached chat data are excluded from cloud backup and device transfer.")
