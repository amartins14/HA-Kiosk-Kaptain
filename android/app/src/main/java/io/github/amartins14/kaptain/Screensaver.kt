package io.github.amartins14.kaptain

import android.webkit.WebView
import org.json.JSONObject

/**
 * The screensaver: Home Assistant's own clock card (with the date) and, when there is a
 * weather entity, its weather forecast card, over the dashboard in Kaptain's WebView. They
 * are built with HA's card helpers inside HA's own element, so the dashboard's theme and
 * HA's language, time zone and time format apply, exactly as on a dashboard. It is a modal
 * dialog that stays the topmost one, so it also covers HA's popups, which stay open under
 * it. The page side is assets/screensaver.js.
 *
 * [ScreenController] decides when it shows; the first touch only dismisses it (the app
 * consumes that touch, so nothing underneath is pressed). If HA's cards can't be built
 * (an older HA), it shows nothing rather than a home-made clock.
 */
class Screensaver(private val webView: WebView) {
    private var shown = false
    private var weather: String? = null

    fun show(weatherEntity: String?) {
        shown = true
        weather = weatherEntity
        webView.evaluateJavascript(script(true, weatherEntity), null)
    }

    fun hide() {
        shown = false
        webView.evaluateJavascript(script(false, null), null)
    }

    /** A full page load drops it: draw it again if it should be showing. */
    fun onPageFinished() {
        if (shown) webView.evaluateJavascript(script(true, weather), null)
    }

    private val source by lazy { webView.context.assets.open(SCRIPT_ASSET).bufferedReader().use { it.readText() } }

    private fun script(on: Boolean, weatherEntity: String?) =
        "$source($on, ${if (weatherEntity == null) "null" else JSONObject.quote(weatherEntity)}, 0);"

    private companion object {
        const val SCRIPT_ASSET = "screensaver.js"
    }
}
