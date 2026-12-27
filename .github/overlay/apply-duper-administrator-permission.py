#!/usr/bin/env python3
"""Add Discord-style Administrator permission to Duper roles.

The permission uses an unused server permission bit and is expanded server-side
and client-side to the current safe permission mask. Administrator skips channel
overrides, while membership checks, role hierarchy and timeout restrictions
continue to apply.
"""
from pathlib import Path

ROOT = Path("for-android")

def read(relative: str) -> str:
    path = ROOT / relative
    if not path.is_file():
        raise SystemExit(f"Missing required source file: {path}")
    return path.read_text(encoding="utf-8")

def write(relative: str, source: str) -> None:
    (ROOT / relative).write_text(source, encoding="utf-8")

def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count == 0 and new in source:
        return source
    if count != 1:
        raise SystemExit(f"{label}: expected one matching block, found {count}")
    return source.replace(old, new, 1)

# ---------------------------------------------------------------------------
# Permission bit: bit 42 is unused by the current Duper permission map.
# GrantAllSafe already spans bits 0..51, so it includes this flag.
# ---------------------------------------------------------------------------
permissions_path = "core/api/src/commonMain/kotlin/chat/stoat/api/internals/Permissions.kt"
permissions = read(permissions_path)
# The base patch may already contain the enum entry. This overlay is
# intentionally run twice by CI, so insertion must be idempotent.
import re
administrator_entries = re.findall(r"(?m)^\s*Administrator\s*\([^\n]*\),?\s*$", permissions)
if len(administrator_entries) > 1:
    raise SystemExit(
        f"Administrator permission bit is duplicated ({len(administrator_entries)} entries)."
    )
if len(administrator_entries) == 0:
    permissions = replace_once(
        permissions,
        "    // * Grant all permissions\n    GrantAllSafe(0x000FFFFFFFFFFFFFL),\n",
        "    // * Server-wide administrator (bypasses channel permission overrides)\n"
        "    Administrator(1L shl 42),\n\n"
        "    // * Grant all permissions\n    GrantAllSafe(0x000FFFFFFFFFFFFFL),\n",
        "add Administrator permission bit",
    )
else:
    if "Administrator(1L shl 42)" not in permissions:
        raise SystemExit("An Administrator enum entry exists with an unexpected permission bit.")
    print("Administrator permission bit: already present exactly once; leaving enum unchanged.")
write(permissions_path, permissions)

# ---------------------------------------------------------------------------
# Client-side effective permission calculation. Aggregate server role grants
# first, then bypass channel overrides when Administrator is present.
# Member restrictions (including timeout) are still applied last.
# ---------------------------------------------------------------------------
roles_path = "core/api/src/commonMain/kotlin/chat/stoat/api/internals/Roles.kt"
roles = read(roles_path)
roles = replace_once(
    roles,
    """        var calculated = server.defaultPermissions ?: BitDefaults.Server
        assignedRolesByPriority(server, member).forEach { (_, role) ->
            calculated = calculated.apply(role.permissions)
        }

        return calculated.withMemberRestrictions(member)
""",
    """        var calculated = server.defaultPermissions ?: BitDefaults.Server
        assignedRolesByPriority(server, member).forEach { (_, role) ->
            calculated = calculated.apply(role.permissions)
        }

        if (calculated.hasPermission(PermissionBit.Administrator)) {
            calculated = PermissionBit.GrantAllSafe.value
        }

        return calculated.withMemberRestrictions(member)
""",
    "expand server Administrator permission",
)
roles = replace_once(
    roles,
    """                val roles = assignedRolesByPriority(server, chMember)
                var calculated = (server.defaultPermissions ?: BitDefaults.Server)
                    .apply(channel.defaultPermissions)
                roles.forEach { (_, role) -> calculated = calculated.apply(role.permissions) }
                roles.forEach { (roleId, _) ->
                    calculated = calculated.apply(channel.rolePermissions?.get(roleId))
                }

                calculated = calculated.withMemberRestrictions(chMember)
""",
    """                val roles = assignedRolesByPriority(server, chMember)
                var serverPermissions = server.defaultPermissions ?: BitDefaults.Server
                roles.forEach { (_, role) ->
                    serverPermissions = serverPermissions.apply(role.permissions)
                }

                val isAdministrator =
                    serverPermissions.hasPermission(PermissionBit.Administrator)
                var calculated = if (isAdministrator) {
                    PermissionBit.GrantAllSafe.value
                } else {
                    var channelPermissions = serverPermissions.apply(channel.defaultPermissions)
                    roles.forEach { (roleId, _) ->
                        channelPermissions =
                            channelPermissions.apply(channel.rolePermissions?.get(roleId))
                    }
                    channelPermissions
                }

                calculated = calculated.withMemberRestrictions(chMember)
""",
    "bypass channel overrides for Administrator",
)
write(roles_path, roles)

# ---------------------------------------------------------------------------
# Show Administrator first in the role editor's Admin group.
# ---------------------------------------------------------------------------
groups_path = "shared/src/commonMain/kotlin/chat/stoat/internals/server/ServerRolePermissions.kt"
groups = read(groups_path)
# Compose resource accessors require explicit imports in this Kotlin source.
resource_imports = (
    "import chat.stoat.shared.resources.permission_administrator\\n"
    "import chat.stoat.shared.resources.permission_administrator_description\\n"
)
if "import chat.stoat.shared.resources.permission_administrator\\n" not in groups:
    groups = replace_once(
        groups,
        "import chat.stoat.shared.resources.permission_manage_channels_description\\n",
        "import chat.stoat.shared.resources.permission_manage_channels_description\\n" + resource_imports,
        "import Administrator localized resources",
    )
groups = replace_once(
    groups,
    """        listOf(
            ServerPermissionOption(
                PermissionBit.ManageChannel,
""",
    """        listOf(
            ServerPermissionOption(
                PermissionBit.Administrator,
                Res.string.permission_administrator,
                Res.string.permission_administrator_description
            ),
            ServerPermissionOption(
                PermissionBit.ManageChannel,
""",
    "add Administrator to role permission picker",
)
write(groups_path, groups)

# Users who have ManagePermissions may grant Administrator even when they do
# not themselves have Administrator. Backend already authorizes this endpoint
# using ManagePermissions; keep the UI consistent with that rule.
editor_path = "shared/src/commonMain/kotlin/chat/stoat/screens/settings/server/ServerSettingsRoleEditor.kt"
editor = read(editor_path)
# The pinned source may already import PermissionBit; do not add it twice.
permission_bit_import = "import chat.stoat.api.internals.PermissionBit\\n"
if permission_bit_import not in editor:
    editor = replace_once(
        editor,
        "import chat.stoat.api.internals.BitDefaults\\n",
        "import chat.stoat.api.internals.BitDefaults\\n" + permission_bit_import,
        "import Administrator permission bit for role editor",
    )
editor = replace_once(
    editor,
    """                        enabled = editorCapabilities.canManagePermissions &&
                                permissions!!.hasPermission(option.bit) && !viewModel.saving,
""",
    """                        enabled = editorCapabilities.canManagePermissions &&
                                (
                                    permissions!!.hasPermission(option.bit) ||
                                        (option.bit == PermissionBit.Administrator &&
                                            permissions!!.hasPermission(PermissionBit.ManagePermissions))
                                ) &&
                                !viewModel.saving,
""",
    "allow permission managers to grant Administrator",
)
write(editor_path, editor)

# ---------------------------------------------------------------------------
# Localized label and a clear security warning in the existing description.
# ---------------------------------------------------------------------------
strings = [
    (
        "shared/src/commonMain/composeResources/values/strings.xml",
        '<string name="permission_manage_channels_description">Edit and delete channels.</string>\n',
        '<string name="permission_manage_channels_description">Edit and delete channels.</string>\n'
        '    <string name="permission_administrator">Administrator</string>\n'
        '    <string name="permission_administrator_description">Grants every server permission and bypasses channel-specific permission overrides. Only grant it to people you trust.</string>\n',
        "English permission strings",
    ),
    (
        "shared/src/commonMain/composeResources/values-es/strings.xml",
        '<string name="permission_manage_channels_description">Permite editar y eliminar canales.</string>\n',
        '<string name="permission_manage_channels_description">Permite editar y eliminar canales.</string>\n'
        '    <string name="permission_administrator">Administrador</string>\n'
        '    <string name="permission_administrator_description">Concede todos los permisos del servidor e ignora los permisos específicos de cada canal. Concédelo solo a personas de confianza.</string>\n',
        "Spanish permission strings",
    ),
    (
        "shared/src/commonMain/composeResources/values-b+es+419/strings.xml",
        '<resources>\n',
        '<resources>\n'
        '    <string name="permission_administrator">Administrador</string>\n'
        '    <string name="permission_administrator_description">Concede todos los permisos del servidor e ignora los permisos específicos de cada canal. Concédelo solo a personas de confianza.</string>\n',
        "Latin American Spanish permission strings",
    ),
]
for relative, old, new, label in strings:
    path = ROOT / relative
    if not path.is_file():
        raise SystemExit(f"Missing required resource file: {path}")
    source = path.read_text(encoding="utf-8")

    # This overlay runs more than once in CI: first with the shared overlays,
    # then again after branding/translation updates. The XML anchor remains
    # unchanged after insertion, so replace_once() would append duplicate keys
    # on every run. Treat the two resource keys as an atomic, idempotent unit.
    import re
    keys = ("permission_administrator", "permission_administrator_description")
    counts = {
        key: len(re.findall(r'<string\s+name="' + re.escape(key) + r'"(?:\s|>)', source))
        for key in keys
    }
    if all(count == 1 for count in counts.values()):
        print(f"{label}: already present exactly once; leaving resources unchanged.")
        continue
    if any(count != 0 for count in counts.values()):
        raise SystemExit(
            f"{label}: expected both Administrator keys absent or present exactly once; "
            f"found {counts}. Refusing to create invalid XML."
        )

    source = replace_once(source, old, new, label)
    path.write_text(source, encoding="utf-8")

# The Compose resource accessors are generated from the default resource set.
# Fail early if the new keys did not land in that source file.
english_resources = read("shared/src/commonMain/composeResources/values/strings.xml")
for resource_name in ("permission_administrator", "permission_administrator_description"):
    if f'name="{resource_name}"' not in english_resources:
        raise SystemExit(f"Compose resource {resource_name} was not installed in the default locale.")

print(
    "Duper Administrator permission applied: all current safe permissions, "
    "channel-override bypass, localized role picker, and ManagePermissions grant path."
)
