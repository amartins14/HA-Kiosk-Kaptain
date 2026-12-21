package io.github.amartins14.kaptain

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class VoiceCardTest {
    @Test
    fun theCardShowsWhatWasHeardAboveTheAnswer() {
        assertEquals("“Liga a luz”\nFeito.", VoiceController.heardAndAnswer("Liga a luz", "Feito."))
        assertEquals("“Liga a luz”", VoiceController.heardAndAnswer(" Liga a luz ", ""))
        assertEquals("Feito.", VoiceController.heardAndAnswer("", "Feito."))
        assertNull(VoiceController.heardAndAnswer("", " "))
    }
}
