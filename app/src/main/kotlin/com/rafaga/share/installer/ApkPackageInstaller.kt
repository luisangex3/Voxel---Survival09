package com.rafaga.share.installer

import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.PackageInstaller
import android.net.Uri
import android.os.Build
import android.provider.OpenableColumns
import android.provider.Settings
import com.android.apksig.ApkVerifier
import com.reandroid.apk.ApkModule
import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream
import java.security.MessageDigest
import java.util.Locale
import java.util.UUID
import java.util.zip.ZipInputStream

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
    data class Ready(
        val sessionId: Int,
        val packageName: String,
        val files: List<ApkComponent>,
        val obbFilesPreserved: Int
    ) : ApkInstallResult()
    data class Rejected(val reason: String) : ApkInstallResult()
}

class ApkPackageInstaller(private val context: Context) {
    private val packageManager = context.packageManager
    private val packageInstaller = packageManager.packageInstaller

    private data class ExtractedPackage(
        val apkFiles: MutableList<File> = mutableListOf(),
        val obbFiles: MutableList<File> = mutableListOf()
    )

    fun installSelected(uris: List<Uri>): ApkInstallResult {
        if (uris.isEmpty()) return ApkInstallResult.Rejected("No seleccionaste ningún APK o paquete.")

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O &&
            !packageManager.canRequestPackageInstalls()
        ) {
            val intent = Intent(
                Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                Uri.parse("package:" + context.packageName)
            ).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            return ApkInstallResult.NeedsPermission(intent)
        }

        val stagingDir = File(context.cacheDir, "rafaga-apk-staging/" + UUID.randomUUID()).apply {
            if (!mkdirs() && !isDirectory) {
                throw IllegalStateException("No se pudo preparar el espacio temporal del instalador.")
            }
        }
        val extracted = ExtractedPackage()
        val obbRoot = File(context.getExternalFilesDir(null) ?: context.filesDir, "Rafaga/Packages/OBB")
        var createdSessionId: Int? = null

        try {
            uris.forEachIndexed { index, uri ->
                val displayName = queryDisplayName(uri) ?: ("selected_" + index + ".apk")
                val extension = displayName.substringAfterLast('.', "").lowercase(Locale.ROOT)

                when (extension) {
                    "apk" -> {
                        val destination = File(stagingDir, "apk_" + index + "_" + safeName(displayName))
                        copyUriToFile(uri, destination, displayName)
                        extracted.apkFiles.add(destination)
                    }

                    "apks", "xapk" -> {
                        extractPackageArchive(uri, displayName, stagingDir, extracted)
                    }

                    "zip" -> {
                        throw IllegalArgumentException(
                            "Seleccionaste un ZIP genérico. Para instalar paquetes comprimidos usa .APKS o .XAPK."
                        )
                    }

                    else -> {
                        throw IllegalArgumentException(
                            "Formato no compatible: " + displayName +
                                ". Selecciona APK, APKS o XAPK."
                        )
                    }
                }
            }

            require(extracted.apkFiles.isNotEmpty()) {
                "No se encontraron APK dentro de los archivos seleccionados."
            }

            val components = extracted.apkFiles.map { file ->
                inspectApk(file)
            }
            validateSet(components)

            val base = components.single { it.splitName == null }
            preserveObbFiles(extracted.obbFiles, obbRoot, base.packageName)

            val sessionParams = PackageInstaller.SessionParams(
                PackageInstaller.SessionParams.MODE_FULL_INSTALL
            )
            sessionParams.setAppPackageName(base.packageName)
            sessionParams.setSize(components.sumOf { it.stagedFile.length() })

            val sessionId = packageInstaller.createSession(sessionParams)
            createdSessionId = sessionId

            packageInstaller.openSession(sessionId).use { session ->
                components.forEach { component ->
                    val targetName = if (component.splitName == null) {
                        "base.apk"
                    } else {
                        "split_" + safeName(component.splitName) + ".apk"
                    }

                    session.openWrite(targetName, 0L, component.stagedFile.length()).use { output ->
                        FileInputStream(component.stagedFile).use { input ->
                            input.copyTo(output, COPY_BUFFER_BYTES)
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

            return ApkInstallResult.Ready(
                sessionId = sessionId,
                packageName = base.packageName,
                files = components,
                obbFilesPreserved = extracted.obbFiles.size
            )
        } catch (e: Exception) {
            createdSessionId?.let { id ->
                runCatching { packageInstaller.abandonSession(id) }
            }
            extracted.apkFiles.forEach { it.delete() }
            stagingDir.deleteRecursively()
            return ApkInstallResult.Rejected(e.message ?: "No se pudo validar el conjunto de APK.")
        }
    }

    private fun extractPackageArchive(
        uri: Uri,
        archiveName: String,
        stagingDir: File,
        output: ExtractedPackage
    ) {
        var entryCount = 0
        var extractedBytes = 0L
        var apkCountBefore = output.apkFiles.size

        val archiveStream = context.contentResolver.openInputStream(uri)
            ?: throw IllegalArgumentException("Android no pudo leer " + archiveName + ".")

        ZipInputStream(archiveStream.buffered()).use { zip ->
            var entry = zip.nextEntry
            while (entry != null) {
                if (!entry.isDirectory) {
                    entryCount++
                    require(entryCount <= MAX_ARCHIVE_ENTRIES) {
                        "El paquete contiene demasiados archivos."
                    }

                    val normalized = entry.name.replace('\\', '/')
                    require(!normalized.startsWith("/") && !normalized.split('/').any { it == ".." }) {
                        "El paquete contiene una ruta insegura."
                    }

                    val lower = normalized.lowercase(Locale.ROOT)
                    val isApk = lower.endsWith(".apk")
                    val isObb = lower.endsWith(".obb")

                    if (isApk || isObb) {
                        val subfolder = if (isApk) "extracted-apks" else "extracted-obb"
                        val targetRoot = File(stagingDir, subfolder).apply { mkdirs() }
                        val target = File(targetRoot, entryCount.toString() + "_" + safeName(normalized.substringAfterLast('/')))
                        var entryBytes = 0L

                        FileOutputStream(target).use { out ->
                            val buffer = ByteArray(COPY_BUFFER_BYTES)
                            while (true) {
                                val read = zip.read(buffer)
                                if (read < 0) break
                                entryBytes += read
                                extractedBytes += read
                                require(entryBytes <= MAX_SINGLE_ARCHIVE_ENTRY_BYTES) {
                                    "Un componente del paquete es demasiado grande."
                                }
                                require(extractedBytes <= MAX_ARCHIVE_TOTAL_BYTES) {
                                    "El contenido extraído supera el límite de seguridad."
                                }
                                out.write(buffer, 0, read)
                            }
                            out.fd.sync()
                        }

                        if (entryBytes == 0L) {
                            target.delete()
                        } else if (isApk) {
                            output.apkFiles.add(target)
                        } else {
                            output.obbFiles.add(target)
                        }
                    }
                }
                zip.closeEntry()
                entry = zip.nextEntry
            }
        }

        require(output.apkFiles.size > apkCountBefore) {
            "No se encontraron APK dentro de " + archiveName + "."
        }
    }

    private fun preserveObbFiles(files: List<File>, root: File, packageName: String) {
        if (files.isEmpty()) return
        val packageFolder = File(root, safeName(packageName))
        require(packageFolder.mkdirs() || packageFolder.isDirectory) {
            "Los APK son válidos, pero no se pudo conservar el contenido OBB."
        }

        files.forEachIndexed { index, source ->
            val destination = File(packageFolder, safeName(source.name.substringAfter('_')))
            if (destination.exists()) destination.delete()
            source.copyTo(destination, overwrite = true)
        }
    }

    private fun copyUriToFile(uri: Uri, destination: File, displayName: String) {
        context.contentResolver.openInputStream(uri)?.use { input ->
            FileOutputStream(destination).use { output ->
                input.copyTo(output, COPY_BUFFER_BYTES)
                output.fd.sync()
            }
        } ?: throw IllegalArgumentException("Android no pudo leer " + displayName + ".")

        if (destination.length() <= 0L) {
            throw IllegalArgumentException("El archivo " + displayName + " está vacío.")
        }
    }

    /**
     * Parse each APK's own binary AndroidManifest.xml.
     *
     * PackageManager.getPackageArchiveInfo() parses a monolithic archive; it is not
     * a reliable way to discover the split name of every standalone split APK.
     * ARSCLib reads Android's compiled binary XML manifest, while apksig independently
     * verifies each APK's signature and returns its signer certificate(s).
     */
    private fun inspectApk(file: File): ApkComponent {
        val manifestInfo = ApkModule.loadApkFile(file).use { module ->
            val manifest = module.androidManifest
                ?: throw IllegalArgumentException("El archivo no contiene AndroidManifest.xml: " + file.name)

            val packageName = manifest.packageName
                ?: throw IllegalArgumentException("No se pudo leer el identificador de " + file.name)
            val versionCode = manifest.versionCode
                ?: throw IllegalArgumentException("No se pudo leer la versión de " + file.name)

            ParsedManifest(
                packageName = packageName,
                versionCode = versionCode.toLong(),
                versionName = manifest.versionName,
                splitName = manifest.split
            )
        }

        require(manifestInfo.packageName.matches(Regex("[A-Za-z0-9_]+(\\.[A-Za-z0-9_]+)+"))) {
            "El identificador de paquete no es válido en " + file.name
        }

        val verification = ApkVerifier.Builder(file)
            .setMinCheckedPlatformVersion(26)
            .setMaxCheckedPlatformVersion(Build.VERSION.SDK_INT)
            .build()
            .verify()

        require(verification.isVerified) {
            "La firma de " + file.name + " no es válida para esta versión de Android."
        }

        val signerBytes = verification.signerCertificates.map { it.encoded }
        require(signerBytes.isNotEmpty()) {
            "No se pudo identificar al firmante de " + file.name + "."
        }

        val certFingerprint = signerBytes
            .map { sha256(it) }
            .sorted()
            .joinToString(":")

        return ApkComponent(
            stagedFile = file,
            originalName = file.name,
            packageName = manifestInfo.packageName,
            versionCode = manifestInfo.versionCode,
            versionName = manifestInfo.versionName,
            splitName = manifestInfo.splitName?.takeIf { it.isNotBlank() },
            signerSha256 = certFingerprint
        )
    }

    private data class ParsedManifest(
        val packageName: String,
        val versionCode: Long,
        val versionName: String?,
        val splitName: String?
    )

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

    private fun safeName(name: String): String =
        name.replace(Regex("[^A-Za-z0-9._-]"), "_").take(180).ifBlank { "package_file" }

    private fun sha256(bytes: ByteArray): String {
        return MessageDigest.getInstance("SHA-256")
            .digest(bytes)
            .joinToString("") { "%02x".format(it) }
    }

    companion object {
        private const val COPY_BUFFER_BYTES = 256 * 1024
        private const val MAX_ARCHIVE_ENTRIES = 512
        private const val MAX_SINGLE_ARCHIVE_ENTRY_BYTES = 2L * 1024 * 1024 * 1024
        private const val MAX_ARCHIVE_TOTAL_BYTES = 4L * 1024 * 1024 * 1024
    }
}
