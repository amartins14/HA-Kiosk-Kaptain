package io.github.amartins14.kaptain

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Test

class TabletConfigTest {
    @Test
    fun noStepShowsTheScreensaverByDefault() {
        val c = TabletConfig.parse(JSONObject())
        assertFalse(c.schedule.any { it.screensaver })
        assertNull(c.screensaver.weatherEntity)
    }

    @Test
    fun screensaverStepsAreRead() {
        val json = JSONObject("""{"screen": {"schedule": [{"level": 40, "seconds": 60}, {"level": 10, "seconds": 300, "screensaver": true}],
            "screensaver": {"weather_entity": "weather.my_home"}}}""")
        val c = TabletConfig.parse(json)
        assertEquals(listOf(false, true), c.schedule.map { it.screensaver })
        assertEquals("weather.my_home", c.screensaver.weatherEntity)
    }

    @Test
    fun badWeatherEntityIsIgnored() {
        val json = JSONObject("""{"screen": {"screensaver": {"weather_entity": "x'); alert(1); ('"}}}""")
        assertNull(TabletConfig.parse(json).screensaver.weatherEntity)
    }

    @Test
    fun streamSettingsDefaultToTheOldFixedValues() {
        val c = TabletConfig.parse(JSONObject())
        assertNull(c.cameraResolution)
        assertEquals(65, c.cameraQuality)
        assertEquals(15, c.cameraMaxFps)
    }

    @Test
    fun streamSettingsAreRead() {
        val c = TabletConfig.parse(JSONObject("""{"camera": {"resolution": "1280x720", "quality": 90, "max_fps": 30}}"""))
        assertEquals(1280 to 720, c.cameraResolution)
        assertEquals(90, c.cameraQuality)
        assertEquals(30, c.cameraMaxFps)
    }

    @Test
    fun badStreamSettingsFallBack() {
        val c = TabletConfig.parse(JSONObject("""{"camera": {"resolution": "big", "quality": 500, "max_fps": 0}}"""))
        assertNull(c.cameraResolution)
        assertEquals(100, c.cameraQuality)
        assertEquals(1, c.cameraMaxFps)
    }

    @Test
    fun cameraOrientationIsReadAndChecked() {
        assertEquals("screen", TabletConfig.parse(JSONObject()).cameraOrientation)
        assertEquals("landscape", TabletConfig.parse(JSONObject("""{"camera": {"orientation": "landscape"}}""")).cameraOrientation)
        assertEquals("screen", TabletConfig.parse(JSONObject("""{"camera": {"orientation": "sideways"}}""")).cameraOrientation)
    }

    @Test
    fun voiceSoundsAreOnUnlessTurnedOff() {
        assertEquals(true, TabletConfig.parse(JSONObject()).voiceSounds)
        assertFalse(TabletConfig.parse(JSONObject("""{"voice": {"sounds": false}}""")).voiceSounds)
    }

    @Test
    fun followUpIsUnknownUntilHaSendsIt() {
        assertEquals(null, TabletConfig.parse(JSONObject()).voiceFollowUp)
        assertEquals(false, TabletConfig.parse(JSONObject("""{"voice": {"follow_up": false}}""")).voiceFollowUp)
        assertEquals(true, TabletConfig.parse(JSONObject("""{"voice": {"follow_up": true}}""")).voiceFollowUp)
    }

    @Test
    fun wakeSensitivityIsNormalUnlessKnown() {
        assertEquals("normal", TabletConfig.parse(JSONObject()).voiceWakeSensitivity)
        assertEquals("low", TabletConfig.parse(JSONObject("""{"voice": {"wake_sensitivity": "low"}}""")).voiceWakeSensitivity)
        assertEquals("lowest", TabletConfig.parse(JSONObject("""{"voice": {"wake_sensitivity": "lowest"}}""")).voiceWakeSensitivity)
        assertEquals("normal", TabletConfig.parse(JSONObject("""{"voice": {"wake_sensitivity": "loud"}}""")).voiceWakeSensitivity)
    }

    @Test
    fun stopWordIsOffUnlessTurnedOn() {
        assertFalse(TabletConfig.parse(JSONObject()).voiceStopWord)
        assertEquals(true, TabletConfig.parse(JSONObject("""{"voice": {"stop_word": true}}""")).voiceStopWord)
    }

    @Test
    fun sidebarAndToolbarHideSeparately() {
        val none = TabletConfig.parse(JSONObject())
        assertFalse(none.hideSidebar || none.hideToolbar)
        val side = TabletConfig.parse(JSONObject("""{"kiosk": {"hide_sidebar": true, "hide_toolbar": false}}"""))
        assertEquals(true to false, side.hideSidebar to side.hideToolbar)
        // From an integration before 0.22.0: one switch for both.
        val old = TabletConfig.parse(JSONObject("""{"kiosk": {"hide_navigation": true}}"""))
        assertEquals(true to true, old.hideSidebar to old.hideToolbar)
    }
}
