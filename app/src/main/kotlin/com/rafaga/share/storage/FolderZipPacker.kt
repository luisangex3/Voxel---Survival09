package com.rafaga.share.storage

import android.content.Context
import androidx.documentfile.provider.DocumentFile
import java.io.BufferedOutputStream
import java.io.File
import java.io.FileOutputStream
import java.util.zip.Deflater
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

object FolderZipPacker {
    fun createZip(context: Context, folder: DocumentFile): File {
        require(folder.isDirectory) { "El elemento seleccionado no es una carpeta." }
        val outputDirectory = File(
            context.getExternalFilesDir(null) ?: context.filesDir,
            "Rafaga/Outbox"
        ).apply { if (!exists()) mkdirs() }

        val folderName = safeSegment(folder.name ?: "carpeta")
        val destination = File(
            outputDirectory,
            folderName + "_" + System.currentTimeMillis() + ".zip"
        )

        try {
            ZipOutputStream(BufferedOutputStream(FileOutputStream(destination), BUFFER_BYTES)).use { zip ->
                zip.setLevel(Deflater.BEST_SPEED)
                addFolder(context, folder, folderName, zip, 0)
            }
            if (destination.length() <= 0L) {
                throw IllegalStateException("La carpeta no contenía archivos que se pudieran comprimir.")
            }
            return destination
        } catch (error: Exception) {
            destination.delete()
            throw error
        }
    }

    private fun addFolder(
        context: Context,
        folder: DocumentFile,
        relativePath: String,
        zip: ZipOutputStream,
        depth: Int
    ) {
        require(depth <= MAX_DEPTH) { "La carpeta tiene demasiados niveles de profundidad." }
        val children = folder.listFiles().sortedBy { it.name?.lowercase() ?: "" }
        if (children.isEmpty()) {
            zip.putNextEntry(ZipEntry(relativePath.trimEnd('/') + "/"))
            zip.closeEntry()
            return
        }

        children.forEach { child ->
            val segment = safeSegment(child.name ?: "archivo")
            val childPath = relativePath.trimEnd('/') + "/" + segment
            if (child.isDirectory) {
                addFolder(context, child, childPath, zip, depth + 1)
            } else if (child.isFile) {
                val input = context.contentResolver.openInputStream(child.uri)
                    ?: throw IllegalStateException("Android no permitió leer " + (child.name ?: "un archivo") + ".")
                zip.putNextEntry(ZipEntry(childPath))
                input.use { source ->
                    source.copyTo(zip, BUFFER_BYTES)
                }
                zip.closeEntry()
            }
        }
    }

    private fun safeSegment(value: String): String =
        value.replace('\\', '_')
            .replace('/', '_')
            .replace("..", "_")
            .replace(Regex("[\\u0000-\\u001F]"), "_")
            .take(180)
            .ifBlank { "archivo" }

    private const val BUFFER_BYTES = 256 * 1024
    private const val MAX_DEPTH = 64
}
