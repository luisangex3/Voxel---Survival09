package com.rafaga.share.transfer

import kotlin.math.max
import kotlin.math.min

data class TransferTuning(
    val chunkBytes: Int,
    val inFlightBytes: Int,
    val socketBufferBytes: Int,
    val parallelFileCount: Int
)

/**
 * Starts conservatively, then adapts to measured throughput instead of assuming
 * every phone has the same Wi-Fi chipset, antenna, thermal limit, or storage speed.
 */
class AdaptiveTransferTuner(
    private val memoryClassMb: Int,
    private val isLowRamDevice: Boolean
) {
    private var smoothedBytesPerSecond = 0.0
    private var smoothedRttMillis = 0.0

    fun initial(): TransferTuning {
        val lowMemory = isLowRamDevice || memoryClassMb < 192
        return if (lowMemory) {
            TransferTuning(
                chunkBytes = 256 * 1024,
                inFlightBytes = 2 * 1024 * 1024,
                socketBufferBytes = 512 * 1024,
                parallelFileCount = 1
            )
        } else {
            TransferTuning(
                chunkBytes = 1024 * 1024,
                inFlightBytes = 8 * 1024 * 1024,
                socketBufferBytes = 1024 * 1024,
                parallelFileCount = 1
            )
        }
    }

    @Synchronized
    fun observe(bytesPerSecond: Long, rttMillis: Long): TransferTuning {
        if (bytesPerSecond > 0L) {
            smoothedBytesPerSecond = if (smoothedBytesPerSecond == 0.0) {
                bytesPerSecond.toDouble()
            } else {
                smoothedBytesPerSecond * 0.72 + bytesPerSecond.toDouble() * 0.28
            }
        }
        if (rttMillis > 0L) {
            smoothedRttMillis = if (smoothedRttMillis == 0.0) {
                rttMillis.toDouble()
            } else {
                smoothedRttMillis * 0.70 + rttMillis.toDouble() * 0.30
            }
        }

        val lowMemory = isLowRamDevice || memoryClassMb < 192
        val rate = smoothedBytesPerSecond
        val chunk = when {
            lowMemory -> 256 * 1024
            rate >= 40.0 * 1024 * 1024 -> 4 * 1024 * 1024
            rate >= 12.0 * 1024 * 1024 -> 2 * 1024 * 1024
            rate >= 3.0 * 1024 * 1024 -> 1024 * 1024
            else -> 512 * 1024
        }

        val targetWindow = if (rate > 0.0 && smoothedRttMillis > 0.0) {
            (rate * max(0.05, smoothedRttMillis / 1000.0) * 2.5).toLong()
        } else {
            chunk.toLong() * 4L
        }

        val maximumWindow = if (lowMemory) 4L * 1024 * 1024 else 24L * 1024 * 1024
        val window = min(max(chunk.toLong() * 2L, targetWindow), maximumWindow).toInt()

        return TransferTuning(
            chunkBytes = chunk,
            inFlightBytes = window,
            socketBufferBytes = min(max(window, 512 * 1024), 4 * 1024 * 1024),
            parallelFileCount = 1
        )
    }

    fun measuredBytesPerSecond(): Long = smoothedBytesPerSecond.toLong()
}
