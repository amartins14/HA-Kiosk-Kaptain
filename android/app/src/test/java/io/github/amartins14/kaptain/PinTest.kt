package io.github.amartins14.kaptain

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** The tablet checks PINs the same way HA hashes them (settings.pin_hash). */
class PinTest {
    private val salt = "00112233445566778899aabbccddeeff"
    // sha256(salt + "2468"), as computed by HA.
    private val hash = "accbc08e9277700880cd444acb5e0ba92279bd9d2696120b1b5ee8913c13a3f5"

    @Test
    fun matchesHaHash() {
        assertTrue(KioskController.pinMatches("2468", salt, hash))
        assertFalse(KioskController.pinMatches("2469", salt, hash))
        assertFalse(KioskController.pinMatches("2468", null, hash))
        assertFalse(KioskController.pinMatches("2468", salt, null))
    }
}
