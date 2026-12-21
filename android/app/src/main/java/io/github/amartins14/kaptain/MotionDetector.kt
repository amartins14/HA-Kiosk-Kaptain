package io.github.amartins14.kaptain

import kotlin.math.abs

/**
 * Frame-difference motion detection on the luminance (Y) plane, done on the tablet.
 *
 * Each frame is reduced to a GRID_W x GRID_H grid of average brightness. A cell "changed"
 * when its difference from the previous frame, minus the frame's average difference,
 * exceeds CELL_THRESHOLD; subtracting the average ignores whole-frame changes such as a
 * light switching on or auto-exposure. Motion needs enough changed cells (set by the
 * sensitivity) in two consecutive frames, and ends after [cooldownMs] without motion.
 *
 * No Android types: covered by plain JVM tests.
 */
class MotionDetector(sensitivity: Int, private val cooldownMs: Long) {

    /** Fraction of cells that must change: 20% at sensitivity 1 down to 0.5% at 100. */
    val threshold: Double = 0.20 - (sensitivity.coerceIn(1, 100) - 1) * (0.195 / 99.0)

    private var previous: IntArray? = null
    private var hits = 0
    private var lastMotionAt = 0L

    var active = false
        private set

    /** Last frame's changed-cell fraction, for diagnostics. */
    var lastScore = 0.0
        private set

    /** Last frame's average brightness (0-255), for diagnostics. */
    var lastLight = 0
        private set

    /**
     * Feeds one frame. [y] is the luminance plane with [rowStride] bytes per row.
     * Returns true when [active] changed.
     */
    fun feed(y: ByteArray, width: Int, height: Int, rowStride: Int, nowMs: Long): Boolean {
        val grid = grid(y, width, height, rowStride)
        val prev = previous
        previous = grid
        if (prev == null) return false

        var sum = 0
        var light = 0
        val diffs = IntArray(grid.size)
        for (i in grid.indices) {
            diffs[i] = grid[i] - prev[i]
            sum += diffs[i]
            light += grid[i]
        }
        val mean = sum / grid.size
        lastLight = light / grid.size
        // In a dark room a moving hand changes brightness by only a few levels: scale the
        // per-cell threshold with the scene's brightness (12 in daylight, down to 3 in the dark).
        val cellThreshold = (lastLight / 8).coerceIn(MIN_CELL_THRESHOLD, CELL_THRESHOLD)
        var changed = 0
        for (d in diffs) if (abs(d - mean) > cellThreshold) changed++
        lastScore = changed.toDouble() / grid.size

        val moving = lastScore >= threshold
        hits = if (moving) hits + 1 else 0
        if (hits >= 2) lastMotionAt = nowMs

        val wasActive = active
        active = when {
            hits >= 2 -> true
            active && nowMs - lastMotionAt < cooldownMs -> true
            else -> false
        }
        return active != wasActive
    }

    fun reset() {
        previous = null
        hits = 0
        active = false
    }

    companion object {
        const val GRID_W = 32
        const val GRID_H = 24
        const val CELL_THRESHOLD = 12
        const val MIN_CELL_THRESHOLD = 3

        /** Average brightness per grid cell, sampling every other pixel for speed. */
        fun grid(y: ByteArray, width: Int, height: Int, rowStride: Int): IntArray {
            // Sample about 320 pixels per row whatever the frame size, so larger stream sizes
            // cost motion detection no more than the default.
            val step = maxOf(2, width / 320)
            val out = IntArray(GRID_W * GRID_H)
            val counts = IntArray(GRID_W * GRID_H)
            var row = 0
            while (row < height) {
                val gy = row * GRID_H / height
                val base = row * rowStride
                var col = 0
                while (col < width) {
                    val gx = col * GRID_W / width
                    val idx = gy * GRID_W + gx
                    out[idx] += y[base + col].toInt() and 0xFF
                    counts[idx]++
                    col += step
                }
                row += step
            }
            for (i in out.indices) if (counts[i] > 0) out[i] /= counts[i]
            return out
        }
    }
}
