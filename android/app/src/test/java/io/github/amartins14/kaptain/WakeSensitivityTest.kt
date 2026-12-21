package io.github.amartins14.kaptain

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class WakeSensitivityTest {
    @Test
    fun normalKeepsTheModelsOwnCutoffAndWindow() {
        assertEquals(0.8f to 3, MicroWakeWord.tuned(0.8f, 3, "normal"))
        assertEquals(0.8f to 3, MicroWakeWord.tuned(0.8f, 3, "unknown"))
    }

    @Test
    fun lowerSensitivitiesNeedMoreCertaintyForLonger() {
        val (low, lowWindow) = MicroWakeWord.tuned(0.8f, 3, "low")
        val (lowest, lowestWindow) = MicroWakeWord.tuned(0.8f, 3, "lowest")
        assertEquals(0.9f, low, 1e-4f)
        assertEquals(4, lowWindow)
        assertEquals(0.95f, lowest, 1e-4f)
        assertEquals(5, lowestWindow)
        // A model that is already strict still gets stricter, without reaching certainty.
        val (strict, _) = MicroWakeWord.tuned(0.99f, 5, "lowest")
        assertTrue(strict > 0.99f && strict < 1f)
    }

    @Test
    fun stricterStepsDownAndStopsAtLowest() {
        assertEquals("low", MicroWakeWord.stricter("normal"))
        assertEquals("lowest", MicroWakeWord.stricter("low"))
        assertEquals("lowest", MicroWakeWord.stricter("lowest"))
        assertEquals("low", MicroWakeWord.stricter("unknown"))
    }
}
