package io.github.amartins14.kaptain

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class MotionDetectorTest {
    private val w = 160
    private val h = 120

    private fun frame(fill: Int, block: Pair<Int, Int>? = null): ByteArray {
        val y = ByteArray(w * h) { fill.toByte() }
        if (block != null) {
            val (bx, by) = block
            for (row in by until (by + 40).coerceAtMost(h)) for (col in bx until (bx + 40).coerceAtMost(w)) {
                y[row * w + col] = 230.toByte()
            }
        }
        return y
    }

    @Test
    fun stillSceneIsQuiet() {
        val d = MotionDetector(50, 5000)
        repeat(10) { d.feed(frame(80), w, h, w, it * 300L) }
        assertFalse(d.active)
    }

    @Test
    fun globalLightChangeIsIgnored() {
        val d = MotionDetector(80, 5000)
        d.feed(frame(40), w, h, w, 0)
        d.feed(frame(140), w, h, w, 300)
        d.feed(frame(200), w, h, w, 600)
        assertFalse(d.active)
    }

    @Test
    fun movingObjectStartsAndCooldownEnds() {
        val d = MotionDetector(70, 1000) // threshold ~6.4%; a 40x40 block is ~8% of the grid
        d.feed(frame(60), w, h, w, 0)
        assertFalse(d.feed(frame(60, 0 to 0), w, h, w, 300))   // one moving frame is not enough
        assertTrue(d.feed(frame(60, 60 to 40), w, h, w, 600))  // second consecutive: motion
        assertTrue(d.active)
        d.feed(frame(60, 60 to 40), w, h, w, 900)              // still: no change, within cooldown
        assertTrue(d.active)
        assertTrue(d.feed(frame(60, 60 to 40), w, h, w, 2000)) // cooldown passed: stops
        assertFalse(d.active)
    }

    @Test
    fun motionInTheDarkIsSeen() {
        // Dark scene (brightness 12) with a hand only 8 levels brighter: below the daylight
        // threshold, above the dark one.
        fun dark(block: Pair<Int, Int>?): ByteArray {
            val y = ByteArray(w * h) { 12 }
            if (block != null) for (row in block.second until block.second + 40) for (col in block.first until block.first + 40) y[row * w + col] = 20
            return y
        }
        val d = MotionDetector(70, 1000)
        d.feed(dark(null), w, h, w, 0)
        d.feed(dark(0 to 0), w, h, w, 300)
        d.feed(dark(60 to 40), w, h, w, 600)
        assertTrue(d.active)
        assertTrue(d.lastLight < 20)
    }

    @Test
    fun darkNoiseIsQuiet() {
        val d = MotionDetector(70, 1000)
        val rnd = java.util.Random(1)
        repeat(10) { i -> d.feed(ByteArray(w * h) { (10 + rnd.nextInt(3)).toByte() }, w, h, w, i * 300L) }
        assertFalse(d.active)
    }

    @Test
    fun sensitivityMapsToThreshold() {
        assertEquals(0.20, MotionDetector(1, 1).threshold, 1e-9)
        assertEquals(0.005, MotionDetector(100, 1).threshold, 1e-9)
    }

    @Test
    fun nightWindowCrossesMidnight() {
        assertTrue(TabletConfig.inWindow(23 * 60 + 30, "23:00", "06:30"))
        assertTrue(TabletConfig.inWindow(5 * 60, "23:00", "06:30"))
        assertFalse(TabletConfig.inWindow(12 * 60, "23:00", "06:30"))
        assertTrue(TabletConfig.inWindow(13 * 60, "12:00", "14:00"))
        assertFalse(TabletConfig.inWindow(14 * 60, "12:00", "14:00"))
        assertFalse(TabletConfig.inWindow(0, "bad", "06:30"))
    }
}
