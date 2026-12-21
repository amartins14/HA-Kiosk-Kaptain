package io.github.amartins14.kaptain

import android.webkit.WebView
import org.json.JSONObject

/**
 * The screensaver: Home Assistant's own clock card (with the date) and, when there is a
 * weather entity, its weather forecast card, over the dashboard in Kaptain's WebView. They
 * are built with HA's card helpers inside HA's own element, so the dashboard's theme and
 * HA's language, time zone and time format apply, exactly as on a dashboard.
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

    private fun script(on: Boolean, weatherEntity: String?) = """
        (function saver(on, weather, tries){
          var ID = 'kaptain-saver';
          function host(){ var h = document.querySelector('home-assistant'); return h && h.shadowRoot ? h : null; }
          var ha = host();
          var old = ha && ha.shadowRoot.getElementById(ID);
          clearInterval(window.__kaptainSaverTick);
          clearTimeout(window.__kaptainSaverWait);
          if (!on) { if (old) old.remove(); return; }
          if (old) old.remove();
          // Right after a page load HA's page is still starting: wait for it (up to 30 s).
          if (!ha || !ha.hass || !ha.hass.states) {
            if (tries < 60) window.__kaptainSaverWait = setTimeout(function(){ saver(on, weather, tries + 1); }, 500);
            return;
          }
          // Inside <home-assistant>, so cards get HA's locale and settings like on a dashboard.
          var box = document.createElement('div');
          box.id = ID;
          box.style.cssText = 'position:fixed;inset:0;z-index:2147483646;display:flex;flex-direction:column;' +
            'align-items:center;justify-content:center;gap:24px;padding:24px;box-sizing:border-box;overflow:hidden;' +
            'background:var(--lovelace-background,var(--primary-background-color))';
          ha.shadowRoot.appendChild(box);
          function helpers(){
            if (typeof window.loadCardHelpers === 'function') return window.loadCardHelpers();
            // Pages other than dashboards (such as HA's Home) haven't loaded the dashboard code yet.
            var r = document.createElement('partial-panel-resolver');
            var get = r._getRoutes || r.getRoutes;
            var routes = get && get.call(r, [{component_name: 'lovelace', url_path: 'kaptain-saver'}]);
            var route = routes && routes.routes && routes.routes['kaptain-saver'];
            return Promise.resolve(route && route.load && route.load()).then(function(){ return window.loadCardHelpers(); });
          }
          function fit(card, share, max){
            var b = card.getBoundingClientRect();
            if (!b.width || !b.height) return;
            card.style.zoom = String(Math.max(1, Math.min(innerWidth * 0.85 / b.width, innerHeight * share / b.height, max)));
          }
          function sizes(cards){
            var empty = false;
            var key = cards.map(function(c){
              var b = c.getBoundingClientRect();
              if (!b.width || !b.height) empty = true;
              return b.width + 'x' + b.height;
            }).join(',');
            return empty ? '' : key;
          }
          // Cards are drawn at their small natural size first and enlarged once they have
          // rendered: keep them invisible until then, so the saver never opens small and
          // then jumps to full size. Enlarge once their sizes stop changing (the weather
          // card grows when its forecast arrives), or after 2 s at the latest.
          // (They stay invisible, not the whole saver, so its background covers the dashboard at once.)
          function reveal(cards, enlarge){
            var last = '', start = Date.now();
            (function check(){
              if (!box.isConnected) return;
              var now = sizes(cards);
              var waited = Date.now() - start;
              var ready = now && now === last && waited >= 450;
              if (!ready && waited < 2000) { last = now; window.__kaptainSaverWait = setTimeout(check, 150); return; }
              enlarge();
              cards.forEach(function(c){ c.style.opacity = '1'; });
            })();
          }
          helpers().then(function(h){
            if (!box.isConnected) return;
            var hass = ha.hass;
            var w = weather || Object.keys(hass.states).filter(function(e){ return e.indexOf('weather.') === 0; }).sort()[0];
            var clock = h.createCardElement({type: 'clock', clock_size: 'large', no_background: true,
              date_format: ['weekday-long', 'day-numeric', 'month-long']});
            clock.hass = hass;
            // Cards stretch to fill a flex column: keep each at its own height, so they stay centred.
            clock.style.flex = 'none';
            clock.style.opacity = '0';
            clock.style.transition = 'opacity .25s';
            box.appendChild(clock);
            var cards = [clock];
            if (w && hass.states[w]) {
              var wx = h.createCardElement({type: 'weather-forecast', entity: w, forecast_type: 'daily',
                show_current: true, show_forecast: true});
              wx.hass = hass;
              wx.style.width = '420px';
              wx.style.maxWidth = '100%';
              // HA's weather card takes all the height it is given (height:100%), which pushed
              // the clock to the top edge and kept the card from being enlarged.
              wx.style.height = 'auto';
              wx.style.flex = 'none';
              wx.style.opacity = '0';
              wx.style.transition = 'opacity .25s';
              box.appendChild(wx);
              cards.push(wx);
            }
            reveal(cards, function(){ fit(clock, cards.length > 1 ? 0.35 : 0.5, 5); if (cards[1]) fit(cards[1], 0.4, 1.6); });
            window.__kaptainSaverTick = setInterval(function(){
              if (!box.isConnected) return clearInterval(window.__kaptainSaverTick);
              var now = ha.hass;
              cards.forEach(function(c){ if (c.hass !== now) c.hass = now; });
            }, 1000);
          }).catch(function(){});
        })($on, ${if (weatherEntity == null) "null" else JSONObject.quote(weatherEntity)}, 0);
    """.trimIndent()
}
