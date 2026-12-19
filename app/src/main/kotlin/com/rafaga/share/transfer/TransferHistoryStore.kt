package com.rafaga.share.transfer

import android.content.ContentValues
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper

data class TransferRecord(
    val id: String,
    val name: String,
    val mimeType: String,
    val direction: String,
    val peerName: String,
    val totalBytes: Long,
    val transferredBytes: Long,
    val status: String,
    val localUri: String,
    val sourceUri: String,
    val updatedAt: Long,
    val bytesPerSecond: Long = 0L,
    val peerId: String = ""
) {
    val progress: Float
        get() = if (totalBytes <= 0L) 0f else
            (transferredBytes.toFloat() / totalBytes.toFloat()).coerceIn(0f, 1f)
}

class TransferHistoryStore(context: Context) :
    SQLiteOpenHelper(context.applicationContext, "rafaga-transfers.db", null, 2) {

    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL(
            """CREATE TABLE transfers (
                transfer_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                mime_type TEXT NOT NULL,
                direction TEXT NOT NULL,
                peer_name TEXT NOT NULL,
                peer_id TEXT NOT NULL DEFAULT '',
                total_bytes INTEGER NOT NULL,
                transferred_bytes INTEGER NOT NULL,
                status TEXT NOT NULL,
                local_uri TEXT NOT NULL,
                source_uri TEXT NOT NULL,
                updated_at INTEGER NOT NULL,
                bytes_per_second INTEGER NOT NULL DEFAULT 0
            )"""
        )
        db.execSQL("CREATE INDEX idx_transfers_updated ON transfers(updated_at DESC)")
    }

    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) {
        // Keep existing history and add stable peer identity for safe auto-resume.
        if (oldVersion < 2) {
            db.execSQL("ALTER TABLE transfers ADD COLUMN peer_id TEXT NOT NULL DEFAULT ''")
        }
    }

    @Synchronized
    fun upsert(record: TransferRecord) {
        val values = ContentValues().apply {
            put("transfer_id", record.id)
            put("name", record.name)
            put("mime_type", record.mimeType)
            put("direction", record.direction)
            put("peer_name", record.peerName)
            put("peer_id", record.peerId)
            put("total_bytes", record.totalBytes)
            put("transferred_bytes", record.transferredBytes)
            put("status", record.status)
            put("local_uri", record.localUri)
            put("source_uri", record.sourceUri)
            put("updated_at", record.updatedAt)
            put("bytes_per_second", record.bytesPerSecond)
        }
        writableDatabase.insertWithOnConflict(
            "transfers",
            null,
            values,
            SQLiteDatabase.CONFLICT_REPLACE
        )
    }

    @Synchronized
    fun updateProgress(
        id: String,
        transferredBytes: Long,
        status: String,
        bytesPerSecond: Long,
        updatedAt: Long = System.currentTimeMillis()
    ) {
        val values = ContentValues().apply {
            put("transferred_bytes", transferredBytes)
            put("status", status)
            put("bytes_per_second", bytesPerSecond)
            put("updated_at", updatedAt)
        }
        writableDatabase.update("transfers", values, "transfer_id = ?", arrayOf(id))
    }

    @Synchronized
    fun updateDestination(id: String, localUri: String, status: String = "COMPLETED") {
        val values = ContentValues().apply {
            put("local_uri", localUri)
            put("status", status)
            put("transferred_bytes", "total_bytes")
            put("updated_at", System.currentTimeMillis())
        }
        // Set the final byte count using an SQL expression without replacing metadata.
        writableDatabase.execSQL(
            "UPDATE transfers SET local_uri = ?, status = ?, transferred_bytes = total_bytes, updated_at = ? WHERE transfer_id = ?",
            arrayOf<Any>(localUri, status, System.currentTimeMillis(), id)
        )
    }

    @Synchronized
    fun recent(limit: Int = 150): List<TransferRecord> {
        val result = mutableListOf<TransferRecord>()
        readableDatabase.query(
            "transfers",
            null,
            null,
            null,
            null,
            null,
            "updated_at DESC",
            limit.toString()
        ).use { cursor ->
            while (cursor.moveToNext()) {
                result += TransferRecord(
                    id = cursor.getString(cursor.getColumnIndexOrThrow("transfer_id")),
                    name = cursor.getString(cursor.getColumnIndexOrThrow("name")),
                    mimeType = cursor.getString(cursor.getColumnIndexOrThrow("mime_type")),
                    direction = cursor.getString(cursor.getColumnIndexOrThrow("direction")),
                    peerName = cursor.getString(cursor.getColumnIndexOrThrow("peer_name")),
                    peerId = cursor.getString(cursor.getColumnIndexOrThrow("peer_id")),
                    totalBytes = cursor.getLong(cursor.getColumnIndexOrThrow("total_bytes")),
                    transferredBytes = cursor.getLong(cursor.getColumnIndexOrThrow("transferred_bytes")),
                    status = cursor.getString(cursor.getColumnIndexOrThrow("status")),
                    localUri = cursor.getString(cursor.getColumnIndexOrThrow("local_uri")),
                    sourceUri = cursor.getString(cursor.getColumnIndexOrThrow("source_uri")),
                    updatedAt = cursor.getLong(cursor.getColumnIndexOrThrow("updated_at")),
                    bytesPerSecond = cursor.getLong(cursor.getColumnIndexOrThrow("bytes_per_second"))
                )
            }
        }
        return result
    }

    @Synchronized
    fun paused(): List<TransferRecord> =
        recent().filter { it.status == "PAUSED" || it.status == "INTERRUPTED" }

    @Synchronized
    fun remove(id: String) {
        writableDatabase.delete("transfers", "transfer_id = ?", arrayOf(id))
    }
}
