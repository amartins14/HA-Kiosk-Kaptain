package io.github.amartins14.kaptain

import org.junit.Assert.assertEquals
import org.junit.Test

/** The idle check reports navigation_hidden only when it flips, not on every pass. */
class FlagChangeTest {
    private val flag = FlagChange()
    private var calls = 0

    private fun update(value: Boolean) = flag.update(value) { calls++ }

    @Test
    fun unchangedValueIsSilent() {
        repeat(3) { update(false) }
        assertEquals(0, calls)
        update(true)
        repeat(3) { update(true) }
        assertEquals(1, calls)
    }

    @Test
    fun everyFlipIsReportedOnce() {
        update(true)
        assertEquals(1, calls)
        update(false)
        assertEquals(2, calls)
        update(true)
        assertEquals(3, calls)
    }
}
