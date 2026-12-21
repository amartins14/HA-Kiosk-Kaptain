package io.github.amartins14.kaptain

/**
 * Camera frame conversion for streaming, in one pass: YUV_420_888 planes (copied into
 * arrays) to NV21, downscaled by an integer [factor] and rotated by 0/90/180/270 degrees.
 * Doing this on raw bytes is far cheaper than encoding, decoding, rotating and
 * re-encoding a bitmap, and a smaller frame is faster to compress and to send.
 * No allocations per pixel.
 *
 * No Android types: covered by plain JVM tests.
 */
object Frames {

    class Nv21(val data: ByteArray, val width: Int, val height: Int)

    fun convert(
        y: ByteArray, yRowStride: Int,
        u: ByteArray, v: ByteArray, uvRowStride: Int, uvPixelStride: Int,
        width: Int, height: Int, factor: Int, rotation: Int,
    ): Nv21 {
        // Size before rotation; even, so chroma halves line up.
        val sw = (width / factor) and 1.inv()
        val sh = (height / factor) and 1.inv()
        val swap = rotation == 90 || rotation == 270
        val ow = if (swap) sh else sw
        val oh = if (swap) sw else sh
        val out = ByteArray(ow * oh * 3 / 2)

        // Luma: walk output pixels, map each to its source pixel.
        var o = 0
        for (oy in 0 until oh) {
            for (ox in 0 until ow) {
                val sx: Int
                val sy: Int
                when (rotation) {
                    90 -> { sx = oy; sy = sh - 1 - ox }
                    180 -> { sx = sw - 1 - ox; sy = sh - 1 - oy }
                    270 -> { sx = sw - 1 - oy; sy = ox }
                    else -> { sx = ox; sy = oy }
                }
                out[o++] = y[sy * factor * yRowStride + sx * factor]
            }
        }

        // Chroma: one V,U pair per 2x2 output block.
        val cw = ow / 2
        val ch = oh / 2
        for (cy in 0 until ch) {
            for (cx in 0 until cw) {
                val ox = cx * 2
                val oy = cy * 2
                val sx: Int
                val sy: Int
                when (rotation) {
                    90 -> { sx = oy; sy = sh - 1 - ox }
                    180 -> { sx = sw - 1 - ox; sy = sh - 1 - oy }
                    270 -> { sx = sw - 1 - oy; sy = ox }
                    else -> { sx = ox; sy = oy }
                }
                val idx = (sy * factor / 2) * uvRowStride + (sx * factor / 2) * uvPixelStride
                out[o++] = v[idx]
                out[o++] = u[idx]
            }
        }
        return Nv21(out, ow, oh)
    }

    /** Downscale factor so the longer side is at most [maxSide]. */
    fun factorFor(width: Int, height: Int, maxSide: Int): Int {
        var f = 1
        while (maxOf(width, height) / f > maxSide) f++
        return f
    }

    /**
     * From the camera's frame rate ranges, the one that lets auto-exposure slow down the
     * most (lowest minimum) while still reaching at least [minTop] fps in good light;
     * the highest maximum breaks ties. Null when none qualifies.
     */
    fun slowestRange(ranges: List<Pair<Int, Int>>, minTop: Int = 15): Pair<Int, Int>? =
        ranges.filter { it.second >= minTop && it.first in 1..it.second }
            .minWithOrNull(compareBy<Pair<Int, Int>> { it.first }.thenByDescending { it.second })

    /**
     * The camera's choices for the panel: frame sizes, largest first, without duplicates
     * or sizes too small to be useful; and the highest frame rate any range reaches.
     */
    fun capabilities(sizes: List<Pair<Int, Int>>, ranges: List<Pair<Int, Int>>): Pair<List<Pair<Int, Int>>, Int?> =
        sizes.distinct().filter { minOf(it.first, it.second) >= 120 }
            .sortedWith(compareByDescending<Pair<Int, Int>> { it.first * it.second }.thenByDescending { it.first }) to
            ranges.maxOfOrNull { if (it.second >= 1000) it.second / 1000 else it.second }

    /**
     * The screen rotation (0 to 3, as Surface.ROTATION_*) at which this device is in
     * [landscape] or portrait, from its current [rotation] and screen size. Tablets are
     * usually landscape at 0, phones portrait.
     */
    fun fixedRotation(landscape: Boolean, rotation: Int, width: Int, height: Int): Int {
        val turned = rotation == 1 || rotation == 3
        val naturalLandscape = (width > height) != turned
        return if (landscape == naturalLandscape) 0 else 1
    }

    /** Whether recognised text holds real words: at least two letters (Whisper can turn silence into "."). */
    fun isSpeech(text: String?): Boolean = (text ?: "").count { it.isLetter() } >= 2
}
