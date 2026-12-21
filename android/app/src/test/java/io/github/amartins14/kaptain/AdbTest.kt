package io.github.amartins14.kaptain

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class AdbTest {
    @Test
    fun adbIsLeftAloneUnlessHaChooses() {
        assertNull(TabletConfig.parse(JSONObject()).adb)
        assertNull(TabletConfig.parse(JSONObject("""{"kiosk": {"adb": null}}""")).adb)
        assertEquals(true, TabletConfig.parse(JSONObject("""{"kiosk": {"adb": true}}""")).adb)
        assertEquals(false, TabletConfig.parse(JSONObject("""{"kiosk": {"adb": false}}""")).adb)
    }

    @Test
    fun tcpPortFollowsAdbd() {
        assertEquals(5555, AdbController.tcpPort("5555", null))
        assertEquals(5555, AdbController.tcpPort("", "5555"))
        assertEquals(5556, AdbController.tcpPort("5556", "5555"))
        // "adb usb" sets 0: no network port, even with a persistent one.
        assertNull(AdbController.tcpPort("0", "5555"))
        assertNull(AdbController.tcpPort(null, null))
        assertNull(AdbController.tcpPort("", ""))
        assertNull(AdbController.tcpPort("70000", null))
    }
}
