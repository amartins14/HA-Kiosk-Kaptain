package io.github.amartins14.kaptain

import android.view.KeyEvent
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** Remote control maths: where a panel tap lands, frame size and change detection. */
class RemoteInputTest {
    @Test
    fun fractionsMapOntoTheScreen() {
        assertEquals(0f, RemoteInput.toPixel(0.0, 1920), 0f)
        assertEquals(1919f, RemoteInput.toPixel(1.0, 1920), 0f)
        assertEquals(959.5f, RemoteInput.toPixel(0.5, 1920), 0.01f)
        // Out of range or nonsense values stay on the screen.
        assertEquals(1919f, RemoteInput.toPixel(3.0, 1920), 0f)
        assertEquals(0f, RemoteInput.toPixel(-1.0, 1920), 0f)
        assertEquals(0f, RemoteInput.toPixel(Double.NaN, 1920), 0f)
        assertEquals(0f, RemoteInput.toPixel(0.5, 0), 0f)
    }

    @Test
    fun framesShrinkToTheLongestSide() {
        assertEquals(1024f / 1920f, RemoteInput.scaleFor(1920, 1200, 1024), 0.0001f)
        assertEquals(1024f / 1920f, RemoteInput.scaleFor(1200, 1920, 1024), 0.0001f)
        assertEquals(1f, RemoteInput.scaleFor(800, 600, 1024), 0f)
    }

    @Test
    fun unchangedScreensHashTheSame() {
        val a = IntArray(100) { it }
        assertEquals(RemoteInput.hash(a), RemoteInput.hash(a.copyOf()))
        val b = a.copyOf().also { it[57] = -1 }
        assertNotEquals(RemoteInput.hash(a), RemoteInput.hash(b))
    }

    @Test
    fun keyNamesFromThePanel() {
        assertEquals(KeyEvent.KEYCODE_BACK, RemoteInput.keyCode("back"))
        assertEquals(KeyEvent.KEYCODE_DEL, RemoteInput.keyCode("backspace"))
        assertEquals(KeyEvent.KEYCODE_ENTER, RemoteInput.keyCode("enter"))
        assertNull(RemoteInput.keyCode("power"))
    }
}
