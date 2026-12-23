// The screensaver, drawn in Home Assistant's page: see Screensaver.kt, which calls this
// function with (show, weather entity or null, 0). tests/test_screensaver.mjs runs it.
(function saver(on, weather, tries){
  var ID = 'kaptain-saver';
  function host(){ var h = document.querySelector('home-assistant'); return h && h.shadowRoot ? h : null; }
  var ha = host();
  var old = ha && ha.shadowRoot.getElementById(ID);
  clearInterval(window.__kaptainSaverTick);
  clearTimeout(window.__kaptainSaverWait);
  window.__kaptainSaverRaise = null;
  if (old) {
    // Closing gives the focus back to what had it, such as a field in an open popup.
    if (old.open) old.close();
    old.remove();
  }
  if (!on) return;
  // Right after a page load HA's page is still starting: wait for it (up to 30 s).
  if (!ha || !ha.hass || !ha.hass.states) {
    if (tries < 60) window.__kaptainSaverWait = setTimeout(function(){ saver(on, weather, tries + 1); }, 500);
    return;
  }
  // Inside <home-assistant>, so cards get HA's locale and settings like on a dashboard.
  // A modal dialog, because HA's popups are modal dialogs too: the browser draws those in
  // its top layer, above any z-index, in the order they were opened.
  var box = document.createElement('dialog');
  box.id = ID;
  // The first line undoes the browser's own look for a dialog.
  box.style.cssText = 'margin:0;border:0;outline:0;width:100%;height:100%;max-width:none;max-height:none;color:inherit;' +
    'position:fixed;inset:0;z-index:2147483646;display:flex;flex-direction:column;' +
    'align-items:center;justify-content:center;gap:24px;padding:24px;box-sizing:border-box;overflow:hidden;' +
    'background:var(--lovelace-background,var(--primary-background-color))';
  // Opaque even in a theme whose dashboard background lets things through.
  var backdrop = document.createElement('style');
  backdrop.textContent = '#' + ID + '::backdrop{background:var(--primary-background-color,#000)}';
  box.appendChild(backdrop);
  // Only the app ends the saver: Escape must not close it, nor the popup underneath.
  box.setAttribute('closedby', 'none');
  box.addEventListener('keydown', function(e){ if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); } });
  box.addEventListener('cancel', function(e){ if (e.target === box) e.preventDefault(); });
  box.addEventListener('close', function(e){ if (e.target === box && box.isConnected && !box.open) box.showModal(); });
  ha.shadowRoot.appendChild(box);
  box.showModal();
  // Whatever opens in the top layer later goes above the saver: put the saver back on top.
  window.__kaptainSaverRaise = function(el){
    if (el === box || !box.isConnected) return;
    if (box.open) box.close();
    box.showModal();
  };
  if (!window.__kaptainSaverHooks) {
    window.__kaptainSaverHooks = true;
    [[HTMLDialogElement, 'showModal'], [HTMLElement, 'showPopover'], [HTMLElement, 'togglePopover']].forEach(function(m){
      var proto = m[0].prototype, original = proto[m[1]];
      if (!original) return;  // Popovers need Chrome 114.
      proto[m[1]] = function(){
        var result = original.apply(this, arguments);
        if (window.__kaptainSaverRaise) window.__kaptainSaverRaise(this);
        return result;
      };
    });
  }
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
})
