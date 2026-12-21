package io.github.amartins14.kaptain

import io.github.amartins14.kaptain.ControlConnection.State
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** What each `kaptain/register` error code leads to. */
class RegisterFailureTest {

    @Test
    fun permanentErrorsAreRefusals() {
        assertEquals(State.REFUSED, registerFailureState("unauthorized"))
        assertEquals(State.UPDATE_NEEDED, registerFailureState("unsupported_protocol"))
        assertTrue(registerFailureState("unauthorized").isRefusal)
        assertTrue(registerFailureState("unsupported_protocol").isRefusal)
    }

    @Test
    fun otherErrorsKeepRetrying() {
        assertEquals(State.INTEGRATION_MISSING, registerFailureState("unknown_command"))
        for (code in listOf("invalid_format", "not_loaded", "something_new", "", null)) {
            assertEquals(State.OFFLINE, registerFailureState(code))
        }
        assertFalse(State.INTEGRATION_MISSING.isRefusal)
        assertFalse(State.OFFLINE.isRefusal)
    }
}
