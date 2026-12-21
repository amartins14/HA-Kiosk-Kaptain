package io.github.amartins14.kaptain

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class HaUrlsTest {

    @Test
    fun normalizesAddresses() {
        assertEquals("http://homeassistant.local:8123", HaUrls.normalizeBase("homeassistant.local:8123"))
        assertEquals("https://ha.example.com", HaUrls.normalizeBase("ha.example.com"))
        assertEquals("https://ha.example.com", HaUrls.normalizeBase(" https://HA.example.com/lovelace/0?x=1 "))
        assertEquals("http://192.0.2.10:8123", HaUrls.normalizeBase("http://192.0.2.10:8123/"))
    }

    @Test
    fun rejectsUnusableAddresses() {
        assertNull(HaUrls.normalizeBase(""))
        assertNull(HaUrls.normalizeBase("ftp://ha.example.com"))
        assertNull(HaUrls.normalizeBase("https://user:pw@ha.example.com"))
        assertNull(HaUrls.normalizeBase("ha example.com"))
    }

    @Test
    fun loginUsesSameHostClientAndRedirect() {
        val url = HaUrls.authorizeUrl("https://ha.example.com", "abc")
        assertTrue(url.startsWith("https://ha.example.com/auth/authorize?response_type=code"))
        assertTrue(url.contains("client_id=https%3A%2F%2Fha.example.com%2F"))
        assertTrue(url.contains("redirect_uri=https%3A%2F%2Fha.example.com%2Fkaptain%2Fauth-callback"))
        assertTrue(url.contains("state=abc"))
    }

    @Test
    fun parsesCallback() {
        val base = "https://ha.example.com"
        assertEquals(
            HaUrls.Callback.Code("c0de"),
            HaUrls.parseCallback("$base/kaptain/auth-callback?code=c0de&state=s1", base, "s1")
        )
        assertEquals(
            HaUrls.Callback.Error("state_mismatch"),
            HaUrls.parseCallback("$base/kaptain/auth-callback?code=c0de&state=other", base, "s1")
        )
        assertEquals(
            HaUrls.Callback.Error("access_denied"),
            HaUrls.parseCallback("$base/kaptain/auth-callback?error=access_denied&state=s1", base, "s1")
        )
        assertNull(HaUrls.parseCallback("$base/lovelace/0", base, "s1"))
        assertNull(HaUrls.parseCallback("https://evil.example.com/kaptain/auth-callback?code=x&state=s1", base, "s1"))
    }

    @Test
    fun originChecks() {
        val base = "https://ha.example.com"
        assertTrue(HaUrls.sameOrigin("https://ha.example.com:443/lovelace", base))
        assertFalse(HaUrls.sameOrigin("http://ha.example.com/lovelace", base))
        assertFalse(HaUrls.sameOrigin("https://ha.example.com.evil.net/", base))
        assertFalse(HaUrls.sameOrigin(null, base))
    }

    @Test
    fun buildsWebsocketAndDashboardUrls() {
        assertEquals("wss://ha.example.com/api/websocket", HaUrls.websocketUrl("https://ha.example.com"))
        assertEquals("ws://192.0.2.20:8123/api/websocket", HaUrls.websocketUrl("http://192.0.2.20:8123"))
        assertEquals("https://ha.example.com/lovelace/0?external_auth=1", HaUrls.dashboardUrl("https://ha.example.com", "lovelace/0"))
        assertEquals("https://ha.example.com/x?kiosk&external_auth=1", HaUrls.dashboardUrl("https://ha.example.com", "/x?kiosk"))
    }
}
