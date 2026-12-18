package com.rafaga.share.installer

import android.content.Context
import android.content.Intent
import android.content.pm.PackageInfo
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.provider.OpenableColumns
import android.provider.Settings
import android.content.pm.PackageInstaller
import android.app.PendingIntent
import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream
import java.security.MessageDigest
import java.util.Locale

data class ApkComponent(
    val stagedFile: File,
    val originalName: String,
    val packageName: String,
    val versionCode: Long,
    val versionName: String?,
    val splitName: String?,
    val signerSha256: String
)

sealed class ApkInstallResult {
    data class NeedsPermission(val settingsIntent: Intent) : ApkInstallResult()
    data class Ready(val sessionId: Int, val packageName: String, val files: List<ApkComponent>) : ApkInstallResult()
    data class Rejected(val reason: String) : ApkInstallResult()
}

class ApkPackageInstaller(private val context: Context) {
    private val packageManager = context.packageManager
    private val packageInstaller = packageManager.packageInstaller

    fun installSelected(uris: List<Uri>): ApkInstallResult {
        if (uris.isEmpty()) return ApkInstallResult.Rejected("No seleccionaste ningún APK.")

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O &&
            !packageManager.canRequestPackageInstalls()
        ) {
            val intent = Intent(
                Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                Uri.parse("package:" + context.packageName)
            ).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            return ApkInstallResult.NeedsPermission(intent)
        }

        val stagingDir = File(context.cacheDir, "rafaga-apk-staging").apply {
            if (!exists()) mkdirs()
        }

        val staged = mutableListOf<File>()
        try {
            uris.forEachIndexed { index, uri ->
                val displayName = queryDisplayName(uri) ?: ("component_" + index + ".apk")
                if (!displayName.lowercase(Locale.ROOT).endsWith(".apk")) {
                    throw IllegalArgumentException("El archivo " + displayName + " no es un APK individual. Los contenedores APKS/XAPK se añadirán en una etapa específica.")
                }

                val safeName = displayName.replace(Regex("[^A-Za-z0-9._-]"), "_")
                val destination = File(stagingDir, index.toString() + "_" + safeName)
                context.contentResolver.openInputStream(uri)?.use { input ->
                    FileOutputStream(destination).use { output ->
                        input.copyTo(output, 256 * 1024)
                        output.fd.sync()
                    }
                } ?: throw IllegalArgumentException("Android no pudo leer " + displayName + ".")
                if (destination.length() <= 0L) {
                    throw IllegalArgumentException("El APK " + displayName + " está vacío.")
                }
                staged.add(destination)
            }

            val components = staged.mapIndexed { index, file ->
                inspectApk(file, uris[index])
            }
            validateSet(components)

            val base = components.single { it.splitName == null }
            val sessionParams = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL)
            sessionParams.setAppPackageName(base.packageName)
            sessionParams.setSize(components.sumOf { it.stagedFile.length() })

            val sessionId = packageInstaller.createSession(sessionParams)
            packageInstaller.openSession(sessionId).use { session ->
                components.forEach { component ->
                    val targetName = if (component.splitName == null) {
                        "base.apk"
                    } else {
                        "split_" + component.splitName + ".apk"
                    }
                    session.openWrite(targetName, 0L, component.stagedFile.length()).use { output ->
                        FileInputStream(component.stagedFile).use { input ->
                            input.copyTo(output, 256 * 1024)
                        }
                        session.fsync(output)
                    }
                }

                val statusIntent = Intent(context, ApkInstallStatusReceiver::class.java)
                    .setAction(ApkInstallStatusReceiver.ACTION_INSTALL_STATUS)
                    .putExtra(ApkInstallStatusReceiver.EXTRA_STAGING_DIR, stagingDir.absolutePath)
                    .putExtra(ApkInstallStatusReceiver.EXTRA_PACKAGE_NAME, base.packageName)

                val pendingIntent = PendingIntent.getBroadcast(
                    context,
                    sessionId,
                    statusIntent,
                    PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_MUTABLE
                )
                session.commit(pendingIntent.intentSender)
            }

            return ApkInstallResult.Ready(sessionId, base.packageName, components)
        } catch (e: Exception) {
            staged.forEach { it.delete() }
            stagingDir.delete()
            return ApkInstallResult.Rejected(e.message ?: "No se pudo validar el conjunto de APK.")
        }
    }

    private fun inspectApk(file: File, sourceUri: Uri): ApkComponent {
        val flags = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            PackageManager.GET_SIGNING_CERTIFICATES
        } else {
            @Suppress("DEPRECATION")
            PackageManager.GET_SIGNATURES
        }

        val info = packageManager.getPackageArchiveInfo(file.absolutePath, flags)
            ?: throw IllegalArgumentException("Android no reconoce " + file.name + " como APK válido.")

        val signerBytes = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            val signing = info.signingInfo
                ?: throw IllegalArgumentException("No se pudo leer la firma de " + file.name + ".")
            val signers = if (signing.hasMultipleSigners()) {
                signing.apkContentsSigners
            } else {
                signing.signingCertificateHistory
            }
            signers?.map { it.toByteArray() } ?: emptyList()
        } else {
            @Suppress("DEPRECATION")
            info.signatures?.map { it.toByteArray() } ?: emptyList()
        }

        if (signerBytes.isEmpty()) {
            throw IllegalArgumentException("El APK no contiene una firma verificable: " + file.name)
        }

        val certFingerprint = signerBytes
            .map { sha256(it) }
            .sorted()
            .joinToString(":")

        val versionCode = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            info.longVersionCode
        } else {
            @Suppress("DEPRECATION")
            info.versionCode.toLong()
        }

        val splitName = info.splitNames?.singleOrNull()
        val name = queryDisplayName(sourceUri) ?: file.name

        return ApkComponent(
            stagedFile = file,
            originalName = name,
            packageName = info.packageName,
            versionCode = versionCode,
            versionName = info.versionName,
            splitName = splitName,
            signerSha256 = certFingerprint
        )
    }

    private fun validateSet(components: List<ApkComponent>) {
        val packageNames = components.map { it.packageName }.distinct()
        require(packageNames.size == 1) {
            "Los APK seleccionados pertenecen a aplicaciones diferentes."
        }

        val versions = components.map { it.versionCode }.distinct()
        require(versions.size == 1) {
            "Los APK no pertenecen a la misma versión."
        }

        val signers = components.map { it.signerSha256 }.distinct()
        require(signers.size == 1) {
            "Las firmas no coinciden. No se instalará un conjunto mezclado."
        }

        val baseCount = components.count { it.splitName == null }
        require(baseCount == 1) {
            "Un conjunto dividido debe contener exactamente un base.apk."
        }

        val splitNames = components.mapNotNull { it.splitName }
        require(splitNames.distinct().size == splitNames.size) {
            "Hay componentes divididos duplicados."
        }
    }

    private fun queryDisplayName(uri: Uri): String? {
        return context.contentResolver.query(
            uri,
            arrayOf(OpenableColumns.DISPLAY_NAME),
            null,
            null,
            null
        )?.use { cursor ->
            if (cursor.moveToFirst()) {
                val index = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                if (index >= 0) cursor.getString(index) else null
            } else null
        }
    }

    private fun sha256(bytes: ByteArray): String {
        return MessageDigest.getInstance("SHA-256")
            .digest(bytes)
            .joinToString("") { "%02x".format(it) }
    }
}
