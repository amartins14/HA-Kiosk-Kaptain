package io.github.amartins14.kaptain

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** "Exit kiosk for 5 minutes" lasts exactly that long, whichever copy of the screen asks. */
class KioskExitTest {
    private val now = 1_800_000_000_000L

    @Test
    fun lastsFiveMinutes() {
        val until = now + KioskController.EXIT_MS
        assertTrue(KioskController.exitActive(until, now))
        assertTrue(KioskController.exitActive(until, now + KioskController.EXIT_MS - 1))
        assertFalse(KioskController.exitActive(until, now + KioskController.EXIT_MS))
    }

    @Test
    fun noExitByDefault() {
        assertFalse(KioskController.exitActive(0L, now))
    }

    @Test
    fun clockMovedBackDoesNotExtendIt() {
        // The clock jumped back an hour after the exit started: lock again, don't wait an hour.
        val until = now + KioskController.EXIT_MS
        assertFalse(KioskController.exitActive(until, now - 60 * 60_000L))
    }
}
