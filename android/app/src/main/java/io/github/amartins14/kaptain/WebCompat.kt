package io.github.amartins14.kaptain

import android.util.Log
import android.webkit.WebView

/**
 * Compatibility shims for older Android WebViews (for example Chrome 101 on Android 8).
 *
 * Viewport units: Home Assistant sizes its dialogs with `dvh`/`svh`/`lvh`, which
 * Chrome only understands from version 108. On older WebViews the dialog's maximum
 * height becomes "none", so tall popups run off the screen and cannot scroll. HA uses
 * these units inside CSS variables and `var()` fallbacks, which are kept as text, so
 * they can be rewritten to plain `vh` in the page's stylesheets (document and shadow
 * roots). Each stylesheet is rewritten once; a light re-check picks up parts of HA
 * that load later. Does nothing on WebViews that support the units.
 *
 * color-mix(): dashboard cards (for example Fluvy's sliders) colour parts with CSS
 * color-mix(), which Chrome only computes from version 111, so on older WebViews those
 * parts are drawn without colour. assets/webcompat-colormix.js works the colours out
 * in JavaScript instead. Does nothing on WebViews that support color-mix().
 */
object WebCompat {

    private const val COLOR_MIX_ASSET = "webcompat-colormix.js"

    @Volatile
    private var colorMixScript: String? = null

    fun apply(webView: WebView) {
        webView.evaluateJavascript(SCRIPT, null)
        colorMix(webView)?.let { webView.evaluateJavascript(it, null) }
    }

    private fun colorMix(webView: WebView): String? {
        colorMixScript?.let { return it }
        return try {
            webView.context.assets.open(COLOR_MIX_ASSET).bufferedReader().use { it.readText() }
                .also { colorMixScript = it }
        } catch (e: Exception) {
            Log.w("KaptainCompat", "color-mix fallback unavailable", e)
            null
        }
    }

    private val SCRIPT = """
        (function(){
          if (window.__kaptainCompat) return;
          window.__kaptainCompat = true;
          if (window.CSS && CSS.supports && CSS.supports('height', '1dvh')) return;
          var UNIT = /(\d*\.?\d+)(d|s|l)vh\b/g;
          var seen = new WeakSet();
          function fixRules(list){
            for (var i = 0; i < list.length; i++) {
              var r = list[i];
              if (r.cssRules) fixRules(r.cssRules);
              var st = r.style;
              if (!st) continue;
              for (var j = 0; j < st.length; j++) {
                var name = st[j];
                var value = st.getPropertyValue(name);
                UNIT.lastIndex = 0;
                if (UNIT.test(value)) {
                  UNIT.lastIndex = 0;
                  st.setProperty(name, value.replace(UNIT, '$1vh'), st.getPropertyPriority(name));
                }
              }
            }
          }
          function sheets(root){
            var out = [];
            if (root.adoptedStyleSheets) out = out.concat(Array.prototype.slice.call(root.adoptedStyleSheets));
            if (root.styleSheets) out = out.concat(Array.prototype.slice.call(root.styleSheets));
            return out;
          }
          function walk(root){
            sheets(root).forEach(function(s){
              if (seen.has(s)) return;
              seen.add(s);
              try { fixRules(s.cssRules); } catch (e) {}
            });
            var all = root.querySelectorAll('*');
            for (var i = 0; i < all.length; i++) if (all[i].shadowRoot) walk(all[i].shadowRoot);
          }
          function pass(){ try { walk(document); } catch (e) {} }
          pass();
          setInterval(pass, 2000);
        })();
    """.trimIndent()
}
