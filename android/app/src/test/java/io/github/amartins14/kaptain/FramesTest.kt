package io.github.amartins14.kaptain

import org.junit.Assert.assertEquals
import org.junit.Test

class FramesTest {
    // 4x4 luma with values 0..15 (row-major), chroma 2x2 interleaved V/U (pixelStride 2).
    private val w = 4
    private val h = 4
    private val y = ByteArray(16) { it.toByte() }
    private val u = byteArrayOf(100, 0, 101, 0, 102, 0, 103, 0)
    private val v = byteArrayOf(50, 0, 51, 0, 52, 0, 53, 0)

    private fun luma(f: Frames.Nv21) = (0 until f.width * f.height).map { f.data[it].toInt() }

    @Test
    fun identity() {
        val f = Frames.convert(y, 4, u, v, 4, 2, w, h, 1, 0)
        assertEquals(4, f.width)
        assertEquals((0..15).toList(), luma(f))
        // First chroma pair: V then U.
        assertEquals(50, f.data[16].toInt())
        assertEquals(100, f.data[17].toInt())
    }

    @Test
    fun downscaleByTwo() {
        val f = Frames.convert(y, 4, u, v, 4, 2, w, h, 2, 0)
        assertEquals(2, f.width)
        assertEquals(2, f.height)
        assertEquals(listOf(0, 2, 8, 10), luma(f))
    }

    @Test
    fun rotate180() {
        val f = Frames.convert(y, 4, u, v, 4, 2, w, h, 1, 180)
        assertEquals((15 downTo 0).toList(), luma(f))
    }

    @Test
    fun rotate90SwapsSides() {
        val wide = ByteArray(8 * 4) { it.toByte() } // 8x4
        val f = Frames.convert(wide, 8, ByteArray(16), ByteArray(16), 8, 2, 8, 4, 1, 90)
        assertEquals(4, f.width)
        assertEquals(8, f.height)
        // Rotating clockwise: the top-left output pixel comes from the bottom-left source pixel.
        assertEquals(24, f.data[0].toInt())
    }

    @Test
    fun factorKeepsLongSideWithinLimit() {
        assertEquals(2, Frames.factorFor(1280, 720, 640))
        assertEquals(1, Frames.factorFor(640, 480, 640))
        assertEquals(3, Frames.factorFor(1920, 1080, 640))
    }

    @Test
    fun darkRoomsGetTheSlowestFrameRate() {
        // The SM-T580 front camera's ranges.
        val ranges = listOf(15 to 15, 8 to 30, 10 to 30, 15 to 30, 30 to 30)
        assertEquals(8 to 30, Frames.slowestRange(ranges))
        // A range that can't reach 15 fps in good light is not used.
        assertEquals(10 to 30, Frames.slowestRange(listOf(5 to 10, 10 to 30, 10 to 20)))
        assertEquals(null, Frames.slowestRange(emptyList()))
    }

    @Test
    fun capabilitiesAreSortedAndCapped() {
        val (sizes, maxFps) = Frames.capabilities(
            listOf(640 to 480, 1920 to 1080, 640 to 480, 176 to 144, 160 to 96, 1280 to 720),
            listOf(15 to 15, 8 to 30, 10 to 30))
        assertEquals(listOf(1920 to 1080, 1280 to 720, 640 to 480, 176 to 144), sizes)
        assertEquals(30, maxFps)
        // Some cameras give ranges in thousandths of a frame per second.
        assertEquals(30, Frames.capabilities(emptyList(), listOf(15000 to 30000)).second)
        assertEquals(null, Frames.capabilities(emptyList(), emptyList()).second)
    }

    @Test
    fun fixedOrientationPicksTheMatchingScreenRotation() {
        // A landscape tablet held in portrait (rotation 1, 1200 x 1920).
        assertEquals(0, Frames.fixedRotation(landscape = true, rotation = 1, width = 1200, height = 1920))
        assertEquals(1, Frames.fixedRotation(landscape = false, rotation = 1, width = 1200, height = 1920))
        // The same tablet held in landscape.
        assertEquals(0, Frames.fixedRotation(landscape = true, rotation = 0, width = 1920, height = 1200))
        // A phone (portrait at rotation 0).
        assertEquals(1, Frames.fixedRotation(landscape = true, rotation = 0, width = 1080, height = 2400))
        assertEquals(0, Frames.fixedRotation(landscape = false, rotation = 0, width = 1080, height = 2400))
    }

    @Test
    fun silenceIsNotSpeech() {
        assertEquals(false, Frames.isSpeech("."))
        assertEquals(false, Frames.isSpeech(""))
        assertEquals(false, Frames.isSpeech(null))
        assertEquals(true, Frames.isSpeech("yes"))
    }
}
