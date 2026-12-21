/*
 * Kiosk Kaptain: color-mix() fallback for older Android WebViews (before Chrome 111).
 *
 * Some dashboard cards colour their parts with CSS color-mix(), usually through custom
 * properties (for example `background: var(--tone-ink)` where --tone-ink holds a
 * color-mix()). An older WebView keeps such values as text but cannot compute them, so
 * the part is drawn without colour. This script finds the rules in the page's
 * stylesheets (document and shadow roots) whose values use var() or color-mix(),
 * resolves them for each matching element with that element's own custom properties and
 * works out the colour in JavaScript. The rule is pointed at a per-element custom
 * property holding that colour, so the cascade is unchanged. A light re-check every
 * second follows state changes (a light turning on, a new card).
 *
 * Only runs when the WebView lacks color-mix(); does nothing elsewhere. Values written
 * directly as color-mix() without var() are dropped by an old WebView's parser and
 * cannot be recovered; cards almost always go through var().
 */
(function () {
  'use strict';
  if (window.__kaptainColorMix) return;
  window.__kaptainColorMix = true;
  var supported = window.CSS && CSS.supports && CSS.supports('color', 'color-mix(in srgb, red, blue)');
  if (supported && !window.__kaptainForceColorMix) return;

  var SPACES = '(oklab|oklch|lab|lch|srgb-linear|srgb|hsl|hwb|xyz-d50|xyz-d65|xyz|display-p3)';
  var MARK = new RegExp('color-mix\\(|\\bin\\s+' + SPACES + '\\b', 'i');
  // A gradient's interpolation colour space ("in oklab", "in oklch longer hue").
  var SPACE = new RegExp('\\s*\\bin\\s+' + SPACES + '(\\s+(shorter|longer|increasing|decreasing)\\s+hue)?\\b', 'gi');

  // ---- colour parsing and maths ------------------------------------------------

  var probe = null;
  function parseColor(text, el) {
    text = text.trim();
    if (!text) return null;
    if (/^currentcolor$/i.test(text)) text = el ? getComputedStyle(el).color : 'black';
    if (/^transparent$/i.test(text)) return [0, 0, 0, 0];
    var m = /^rgba?\(\s*([\d.]+)[\s,]+([\d.]+)[\s,]+([\d.]+)(?:\s*[,/]\s*([\d.]+)(%?))?\s*\)$/i.exec(text);
    if (m) {
      var a = m[4] === undefined ? 1 : parseFloat(m[4]) / (m[5] ? 100 : 1);
      return [parseFloat(m[1]), parseFloat(m[2]), parseFloat(m[3]), a];
    }
    m = /^#([0-9a-f]{3,8})$/i.exec(text);
    if (m) {
      var h = m[1];
      if (h.length === 3 || h.length === 4) h = h.split('').map(function (c) { return c + c; }).join('');
      if (h.length === 6) h += 'ff';
      if (h.length !== 8) return null;
      return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16), parseInt(h.slice(6, 8), 16) / 255];
    }
    // Anything else the WebView understands (names, hsl(), ...): let it normalise.
    if (!(window.CSS && CSS.supports('color', text))) return null;
    if (!probe) {
      probe = document.createElement('span');
      probe.style.display = 'none';
    }
    if (!probe.isConnected) (document.body || document.documentElement).appendChild(probe);
    probe.style.color = '';
    probe.style.color = text;
    var out = getComputedStyle(probe).color;
    return out && out !== text ? parseColor(out, null) : null;
  }

  function toLinear(c) { c /= 255; return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); }
  function fromLinear(c) { var v = c <= 0.0031308 ? 12.92 * c : 1.055 * Math.pow(c, 1 / 2.4) - 0.055; return v * 255; }

  function rgbToOklab(c) {
    var r = toLinear(c[0]), g = toLinear(c[1]), b = toLinear(c[2]);
    var l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
    var m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
    var s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
    return [
      0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
      1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
      0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s
    ];
  }
  function oklabToRgb(o) {
    var l = Math.pow(o[0] + 0.3963377774 * o[1] + 0.2158037573 * o[2], 3);
    var m = Math.pow(o[0] - 0.1055613458 * o[1] - 0.0638541728 * o[2], 3);
    var s = Math.pow(o[0] - 0.0894841775 * o[1] - 1.2914855480 * o[2], 3);
    return [
      fromLinear(4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s),
      fromLinear(-1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s),
      fromLinear(-0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s)
    ];
  }

  // Mixes two parsed colours the way CSS does: premultiplied alpha, weights p1 + p2,
  // and when they add up to less than 100% the result's alpha is scaled down.
  function mix(space, c1, p1, c2, p2) {
    var sum = p1 + p2;
    if (sum <= 0) return null;
    var w1 = p1 / sum, w2 = p2 / sum, scale = Math.min(sum, 1);
    var alpha = c1[3] * w1 + c2[3] * w2;
    function coords(c) {
      if (space === 'srgb') return [c[0], c[1], c[2]];
      if (space === 'srgb-linear') return [toLinear(c[0]), toLinear(c[1]), toLinear(c[2])];
      return rgbToOklab(c);
    }
    var a = coords(c1), b = coords(c2), out = [0, 0, 0];
    for (var i = 0; i < 3; i++) {
      out[i] = alpha > 0 ? (a[i] * c1[3] * w1 + b[i] * c2[3] * w2) / alpha : a[i] * w1 + b[i] * w2;
    }
    var rgb = space === 'srgb' ? out
      : space === 'srgb-linear' ? [fromLinear(out[0]), fromLinear(out[1]), fromLinear(out[2])]
      : oklabToRgb(out);
    return [rgb[0], rgb[1], rgb[2], alpha * scale];
  }

  function format(c) {
    function ch(v) { return Math.max(0, Math.min(255, Math.round(v))); }
    var a = Math.max(0, Math.min(1, c[3]));
    return 'rgba(' + ch(c[0]) + ', ' + ch(c[1]) + ', ' + ch(c[2]) + ', ' + (Math.round(a * 1000) / 1000) + ')';
  }

  // ---- text helpers ------------------------------------------------------------------

  // Index of the parenthesis closing the one at `open`.
  function closing(text, open) {
    var depth = 0;
    for (var i = open; i < text.length; i++) {
      var ch = text.charAt(i);
      if (ch === '(') depth++;
      else if (ch === ')' && --depth === 0) return i;
    }
    return -1;
  }

  function splitTop(text, sep) {
    var parts = [], depth = 0, start = 0;
    for (var i = 0; i < text.length; i++) {
      var ch = text.charAt(i);
      if (ch === '(') depth++;
      else if (ch === ')') depth--;
      else if (ch === sep && depth === 0) { parts.push(text.slice(start, i)); start = i + 1; }
    }
    parts.push(text.slice(start));
    return parts;
  }

  // A percentage, possibly written as calc() of numbers and percentages.
  function percent(text) {
    text = text.trim();
    var m = /^(-?[\d.]+)%$/.exec(text);
    if (m) return parseFloat(m[1]) / 100;
    m = /^calc\((.*)\)$/i.exec(text);
    if (m) {
      var expr = m[1].replace(/%/g, '');
      if (!/^[\d.\s+\-*/()]+$/.test(expr)) return null;
      try {
        var v = Function('"use strict";return (' + expr + ');')();
        return typeof v === 'number' && isFinite(v) ? v / 100 : null;
      } catch (e) { return null; }
    }
    return null;
  }

  // "red 40%" -> {color, p}; the percentage may come first or last.
  function colorStop(text, el) {
    var parts = [], depth = 0, start = 0;
    text = text.trim();
    for (var i = 0; i <= text.length; i++) {
      var ch = text.charAt(i);
      if (ch === '(') depth++;
      else if (ch === ')') depth--;
      else if ((ch === ' ' || i === text.length) && depth === 0) {
        if (i > start) parts.push(text.slice(start, i));
        start = i + 1;
      }
    }
    var p = null, words = [];
    parts.forEach(function (part) {
      var v = percent(part);
      if (v !== null && p === null) p = v; else words.push(part);
    });
    var color = parseColor(words.join(' '), el);
    return color ? { color: color, p: p } : null;
  }

  function evalColorMix(args, el) {
    var parts = splitTop(args, ',');
    if (parts.length !== 3) return null;
    var head = /^\s*in\s+([a-z0-9-]+)/i.exec(parts[0]);
    if (!head) return null;
    var space = head[1].toLowerCase();
    if (space !== 'srgb' && space !== 'srgb-linear') space = 'oklab';
    var a = colorStop(parts[1], el), b = colorStop(parts[2], el);
    if (!a || !b) return null;
    var p1 = a.p, p2 = b.p;
    if (p1 === null && p2 === null) { p1 = 0.5; p2 = 0.5; }
    else if (p1 === null) p1 = 1 - p2;
    else if (p2 === null) p2 = 1 - p1;
    if (p1 < 0 || p2 < 0) return null;
    var out = mix(space, a.color, p1, b.color, p2);
    return out ? format(out) : null;
  }

  // Replaces var(--x, fallback) with the element's computed custom property.
  function substitute(text, el, cs, depth) {
    if (depth > 8) return null;
    var out = '', i = 0;
    for (;;) {
      var at = text.indexOf('var(', i);
      if (at < 0) { out += text.slice(i); break; }
      var end = closing(text, at + 3);
      if (end < 0) return null;
      var inner = text.slice(at + 4, end);
      var comma = splitTop(inner, ',');
      var name = comma[0].trim();
      var value = cs.getPropertyValue(name).trim();
      if (!value && comma.length > 1) value = substitute(comma.slice(1).join(',').trim(), el, cs, depth + 1);
      if (value === null || value === undefined || value === '') return null;
      out += text.slice(i, at) + value;
      i = end + 1;
    }
    return out.indexOf('var(') >= 0 ? substitute(out, el, cs, depth + 1) : out;
  }

  // Resolves every color-mix(), innermost first, then drops gradient colour spaces
  // ("linear-gradient(in oklab 90deg, ...)") the old WebView does not know.
  function resolve(text, el) {
    for (var guard = 0; guard < 64; guard++) {
      var at = text.toLowerCase().lastIndexOf('color-mix(');
      if (at < 0) break;
      var end = closing(text, at + 9);
      if (end < 0) return null;
      var value = evalColorMix(text.slice(at + 10, end), el);
      if (!value) return null;
      text = text.slice(0, at) + value + text.slice(end + 1);
    }
    text = text.replace(SPACE, '');
    text = text.replace(/gradient\(\s*,/gi, 'gradient(');
    return text;
  }

  // ---- stylesheets -----------------------------------------------------------------

  // Declarations ("prop: value") of a rule that use var() or color-mix(), as the WebView
  // kept them. Custom properties are skipped: they are inputs, not drawn.
  function declarations(rule) {
    var css = rule.style && rule.style.cssText;
    if (!css || (css.indexOf('var(') < 0 && css.indexOf('color-mix(') < 0)) return null;
    var list = [];
    splitTop(css, ';').forEach(function (part) {
      var colon = part.indexOf(':');
      if (colon < 0) return;
      var name = part.slice(0, colon).trim().toLowerCase();
      if (!name || name.indexOf('--') === 0) return;
      var value = part.slice(colon + 1).trim();
      var important = /!\s*important$/i.test(value);
      if (important) value = value.replace(/!\s*important$/i, '').trim();
      if (value.indexOf('var(') >= 0 || value.indexOf('color-mix(') >= 0) {
        list.push({ name: name, value: value, priority: important ? 'important' : '' });
      }
    });
    return list.length ? list : null;
  }

  // "a .b::before, .c" -> [{selector: 'a .b', pseudo: '::before'}, {selector: '.c', pseudo: null}]
  // Pseudo-elements other than ::before/::after are not handled.
  function targets(selectorText) {
    var out = [];
    splitTop(selectorText, ',').forEach(function (sel) {
      sel = sel.trim();
      var m = /::?(before|after)$/i.exec(sel);
      var pseudo = m ? '::' + m[1].toLowerCase() : null;
      if (m) sel = sel.slice(0, m.index).trim() || '*';
      if (/::|:(first-line|first-letter)\b/i.test(sel)) return;
      out.push({ selector: sel, pseudo: pseudo });
    });
    return out;
  }

  var nextId = 0;
  var sheetCache = new WeakMap();

  // The rules worth handling in one stylesheet, or [] when the sheet never mentions
  // color-mix() (so Home Assistant's own sheets are left untouched). Each such
  // declaration is rewritten once to `prop: var(--kaptain-cm-N, <original value>)`:
  // the rule keeps its place in the cascade, and each matching element gets its own
  // --kaptain-cm-N, a colour this script worked out, as an inline custom property.
  function sheetRules(sheet) {
    if (sheetCache.has(sheet)) return sheetCache.get(sheet);
    var found = [], mentions = false;
    try {
      (function collect(list) {
        for (var i = 0; i < list.length; i++) {
          var r = list[i];
          if (r.cssRules && !r.selectorText) { collect(r.cssRules); continue; }
          if (!r.selectorText || !r.style) continue;
          if (MARK.test(r.style.cssText)) mentions = true;
          var decls = declarations(r);
          var tg = decls && targets(r.selectorText);
          if (tg && tg.length) found.push({ rule: r, decls: decls, targets: tg });
        }
      })(sheet.cssRules);
    } catch (e) { found = []; }
    var rules = [];
    if (mentions) {
      found.forEach(function (f) {
        f.decls.forEach(function (d) {
          d.prop = '--kaptain-cm-' + (nextId++);
          try { f.rule.style.setProperty(d.name, 'var(' + d.prop + ', ' + d.value + ')', d.priority); } catch (e) {}
        });
        rules.push({ targets: f.targets, decls: f.decls });
      });
    }
    sheetCache.set(sheet, rules);
    return rules;
  }

  function sheetsOf(root) {
    var out = [];
    if (root.adoptedStyleSheets) out = out.concat(Array.prototype.slice.call(root.adoptedStyleSheets));
    if (root.styleSheets) out = out.concat(Array.prototype.slice.call(root.styleSheets));
    return out;
  }

  // ---- applying ----------------------------------------------------------------------

  function apply(el, pseudo, decl) {
    var cs = getComputedStyle(el, pseudo);
    var text = substitute(decl.value, el, cs, 0);
    var value = text !== null && MARK.test(text) ? resolve(text, el) : null;
    if (value && !CSS.supports(decl.name, value)) value = null;
    var current = el.style.getPropertyValue(decl.prop);
    if (value) {
      if (current.trim() !== value) el.style.setProperty(decl.prop, value);
    } else if (current) {
      // Nothing to work out here (any more): the original value applies as it is.
      el.style.removeProperty(decl.prop);
    }
  }

  // querySelectorAll, plus a shadow root's own host for ":host" and ":host(.x)".
  function select(root, selector) {
    var host = /^:host(?:\((.*)\))?$/.exec(selector);
    if (!host) return root.querySelectorAll(selector);
    if (!root.host || (host[1] && !root.host.matches(host[1]))) return [];
    return [root.host];
  }

  function walk(root) {
    sheetsOf(root).forEach(function (sheet) {
      sheetRules(sheet).forEach(function (rule) {
        rule.targets.forEach(function (t) {
          var els;
          try { els = select(root, t.selector); } catch (e) { return; }
          for (var i = 0; i < els.length; i++) {
            for (var j = 0; j < rule.decls.length; j++) apply(els[i], t.pseudo, rule.decls[j]);
          }
        });
      });
    });
    var all = root.querySelectorAll('*');
    for (var k = 0; k < all.length; k++) if (all[k].shadowRoot) walk(all[k].shadowRoot);
  }

  function pass() {
    if (document.hidden) return;
    try { walk(document); } catch (e) {}
  }

  window.__kaptainColorMixPass = pass;
  pass();
  setInterval(pass, 1000);
})();
