// Renders the fleet panel with a tiny DOM stand-in (no browser needed): run with `node --test tests/test_panel.mjs`.
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import assert from 'node:assert/strict';
import { test } from 'node:test';

const source = readFileSync(fileURLToPath(new URL('../custom_components/kaptain/frontend/panel.js', import.meta.url)), 'utf8');

class FakeNode {
  constructor(tag) { this.tagName = tag.toUpperCase(); this.children = []; this.attrs = {}; this.on = {}; this.style = {}; this.dataset = {}; }
  setAttribute(key, value) { this.attrs[key] = value; }
  getAttribute(key) { return this.attrs[key]; }
  addEventListener(type, fn) { this.on[type] = fn; }
  append(...children) {
    // The real DOM turns an array into "[object HTMLDivElement],…" text: never pass one.
    assert.ok(children.every(child => !Array.isArray(child)), 'append got a nested list');
    this.children.push(...children);
  }
  replaceChildren(...children) {
    assert.ok(children.every(child => !Array.isArray(child)), 'replaceChildren got a nested list');
    this.children = children;
  }
  querySelector() { return null; }
}
const text = node => typeof node === 'string' ? node : (node.children || []).map(text).join(' ');
const all = (node, pred, out = []) => {
  if (typeof node !== 'string') { if (pred(node)) out.push(node); (node.children || []).forEach(c => all(c, pred, out)); }
  return out;
};
const buttons = (root, label) => all(root, n => n.tagName === 'BUTTON' && text(n).trim() === label);

globalThis.document = {createElement: tag => new FakeNode(tag), createElementNS: (_ns, tag) => new FakeNode(tag), createTextNode: s => s};
globalThis.Node = FakeNode;
globalThis.HTMLElement = class { addEventListener() {} dispatchEvent() {} attachShadow() { this.shadowRoot = new FakeNode('shadow'); return this.shadowRoot; } };
globalThis.window = {location: {origin: 'http://ha.example.com:8123'}};
let Panel;
globalThis.customElements = {get: () => undefined, define: (_name, cls) => { Panel = cls; }};
// panel.js imports the bundled ha-panel-kit copy: load the real kit and hand it in.
const kitImport = /import\s*\{([^}]*)\}\s*from\s*'(\.\/ha-panel-kit-[\d.]+\/index\.js)';/;
const [, kitNames, kitPath] = source.match(kitImport);
const kit = await import(new URL(`../custom_components/kaptain/frontend/${kitPath.slice(2)}`, import.meta.url));
const qrImport = /import qrcode from '(\.\/qrcode-generator-[\d.]+\/qrcode\.mjs)';/;
const [, qrPath] = source.match(qrImport);
const {default: qrcode} = await import(new URL(`../custom_components/kaptain/frontend/${qrPath.slice(2)}`, import.meta.url));
new Function('__kit', '__qrcode', source.replace(kitImport, `const {${kitNames}} = __kit;`).replace(qrImport, 'const qrcode = __qrcode;'))(kit, qrcode);

const SETTINGS = {
  dashboard: {path: '/', return_after: 0},
  screen: {schedule: [{level: 100, seconds: 60}, {level: 10, seconds: 300}], off_after: false, wake_on_touch: true,
    wake_on_motion: true, night: {enabled: false, start: '23:00', end: '06:30', max_level: 5},
    screensaver: {weather_entity: null}},
  kiosk: {mode: 'off', hide_sidebar: false, hide_toolbar: false, allow_packages: [], adb: null, has_pin: false},
  motion: {enabled: false, sensitivity: 50, cooldown: 10},
  camera: {enabled: false, security: false, rotation: 0, orientation: 'screen', resolution: null, quality: 65, max_fps: 15},
  voice: {enabled: false, wake_word: null, button: true, volume: null, sounds: true, stop_word: false},
};

const tablet = (over = {}) => ({
  installation_id: 'abc-123-def', status: 'adopted', display_name: 'My other tablet', online: true,
  manufacturer: 'samsung', model: 'SM-T580', android_version: '8.1.0', sdk: 27, app_version: '0.2.0',
  first_seen: new Date(Date.now() - 86400e3).toISOString(), last_seen: new Date().toISOString(),
  user_name: 'My other Kiosk', area_id: 'example', device_id: 'dev1',
  entities: {online: 'binary_sensor.my_other_online', motion: 'binary_sensor.my_other_motion', camera: 'camera.my_other',
    screen_capture: 'image.my_other_screen_capture'},
  settings: JSON.parse(JSON.stringify(SETTINGS)), revision: 2, applied_revision: 2, in_sync: true,
  state: {page: '/home/overview', battery: {level: 80, charging: true}, screen: {on: true, level: 40}, kiosk: {state: 'off'}},
  ...over,
});

function panelWith(tablets, ws = async () => ({})) {
  const calls = [];
  const panel = new Panel();
  panel._hass = {callWS: async payload => { calls.push(payload); return ws(payload); }, states: {}};
  panel.areas = [{id: 'example', name: 'My other'}, {id: 'my_tablet', name: 'My tablet'}];
  panel.dashboards = [{path: '/lovelace-my-other', title: 'My other'}];
  panel.tablets = tablets;
  panel.message = {text: '', error: false};
  panel.render();
  return {panel, calls, root: panel.shadowRoot};
}

test('empty fleet shows setup steps with this HA address', () => {
  const {root} = panelWith([]);
  const page = text(root);
  assert.match(page, /No tablets yet/);
  assert.match(page, /http:\/\/ha\.example\.com:8123/);
  assert.doesNotMatch(page, /role/i, 'no wording from other integrations');
});

test('pending tablets get Adopt and Reject; adopted are grouped by area with status chips', () => {
  const {root} = panelWith([
    tablet(),
    tablet({installation_id: 'p-1-2-3-4', status: 'pending', display_name: 'samsung SM-T580', area_id: null, online: false}),
    tablet({installation_id: 'x-1-2-3-4', display_name: 'Loose tablet', area_id: null, in_sync: false}),
  ]);
  const page = text(root);
  assert.match(page, /Waiting for adoption/);
  assert.equal(buttons(root, 'Adopt').length, 1);
  assert.match(page, /2 tablets · 2 online/);
  assert.match(page, /No area/);
  assert.match(page, /80% · charging/);
  assert.match(page, /Settings pending/);
});

test('adopt sends name and area from the dialog', async () => {
  const pendingTablet = tablet({status: 'pending', display_name: 'samsung SM-T580', area_id: null});
  const {panel, calls} = panelWith([pendingTablet]);
  const done = panel.adopt(pendingTablet);
  panel.overlay.form.values.name = 'My tablet';
  panel.overlay.form.values.area_id = 'my_tablet';
  panel.dismiss(true);
  await done;
  assert.deepEqual(calls.at(-1), {type: 'kaptain/tablet/adopt', installation_id: 'abc-123-def', name: 'My tablet', area_id: 'my_tablet'});
});

test('a confirm button that cannot take focus yet does not break the dialog', async () => {
  const {panel} = panelWith([tablet()]);
  // HA's ha-button throws from focus() until it has drawn.
  panel.shadowRoot.querySelector = () => ({focus() { throw new TypeError("Cannot read properties of null (reading 'focus')"); }});
  const done = panel.setFleetView('camera');
  panel.dismiss(true);
  await done;
  assert.equal(panel.fleetView, 'camera');
});

test('cancelling a dialog sends nothing', async () => {
  const t = tablet();
  const {panel, calls} = panelWith([t]);
  const done = panel.remove(t);
  panel.dismiss(false);
  await done;
  assert.equal(calls.filter(c => c.type.startsWith('kaptain/tablet/remove')).length, 0);
});

test('every tab renders and saves only the changed sections', async () => {
  const t = tablet();
  const {panel, calls, root} = panelWith([t]);
  panel.open(t);
  for (const tab of ['overview', 'dashboard', 'screen', 'kiosk', 'camera', 'voice']) {
    panel.tab = tab;
    panel.render();
    assert.ok(text(root).length > 50, `${tab} renders`);
  }
  assert.equal(panel.dirty(), false);
  panel.draft.settings.dashboard.return_after = 300;
  panel.draft.settings.screen.schedule.push({level: 5, seconds: 60});
  panel.draft.area_id = '';
  assert.equal(panel.dirty(), true);
  await panel.save();
  const update = calls.find(c => c.type === 'kaptain/tablet/update');
  assert.deepEqual(update, {type: 'kaptain/tablet/update', installation_id: 'abc-123-def', area_id: null});
  const configure = calls.find(c => c.type === 'kaptain/tablet/configure');
  assert.deepEqual(Object.keys(configure.patch).sort(), ['dashboard', 'screen']);
  assert.equal(configure.patch.dashboard.return_after, 300);
});

test('a snapshot address is signed whole, with nothing added after signing', async () => {
  const t = tablet();
  const signedPaths = [];
  const {panel} = panelWith([t], async p => {
    if (p.type === 'auth/sign_path') { signedPaths.push(p.path); return {path: `${p.path}${p.path.includes('?') ? '&' : '?'}authSig=x`}; }
    if (p.type === 'kaptain/tablet/action') return {results: {[t.installation_id]: {result: 'ok'}}};
    return {};
  });
  await panel.snapshot(t);
  assert.match(signedPaths[0], /\/snapshot\?t=\d+$/, 'the cache-busting time is part of the signed path');
  assert.match(panel.snapshotUrl, /authSig=x$/, 'nothing is appended after the signature');
});

test('the screensaver is a brightness step and saved with the schedule', async () => {
  const t = tablet({state: {...tablet().state, screen: {on: true, level: 40, screensaver: true}}});
  const {panel, calls, root} = panelWith([t]);
  assert.match(text(root), /Screensaver/, 'the fleet card says the screensaver is showing');
  panel.open(t, 'screen');
  assert.equal(all(root, n => n.attrs?.class === 'saver').length, 2, 'each step has a screensaver switch');
  assert.doesNotMatch(text(root), /Screensaver weather/, 'no weather field while no step shows it');
  panel.draft.settings.screen.schedule[1].screensaver = true;
  panel.render();
  assert.match(text(root), /only the clock/, 'says only the clock shows without a weather entity');
  await panel.save();
  const configure = calls.find(c => c.type === 'kaptain/tablet/configure');
  assert.deepEqual(configure.patch.screen.schedule[1], {level: 10, seconds: 300, screensaver: true});
});

test('an unedited form follows changes made elsewhere; an edited one keeps the edits', () => {
  const t = tablet();
  const {panel} = panelWith([t]);
  panel.open(t, 'camera');
  const changed = tablet({settings: {...JSON.parse(JSON.stringify(SETTINGS)), camera: {enabled: true, security: false, rotation: 0}}});
  panel.tablets = [changed];
  panel.followLiveChanges();
  assert.equal(panel.draft.settings.camera.enabled, true, 'picked up the outside change');
  assert.equal(panel.dirty(), false);

  panel.draft.settings.motion.enabled = true;
  panel.tablets = [tablet({display_name: 'Renamed elsewhere'})];
  panel.followLiveChanges();
  assert.equal(panel.draft.settings.motion.enabled, true, 'local edit kept');
  assert.deepEqual(Object.keys(panel.changes().patch), ['motion'], 'only the edited section would be sent');
});

test('camera access is one choice; motion is on the Screen tab', () => {
  const t = tablet();
  const {panel, root} = panelWith([t]);
  panel.open(t, 'screen');
  assert.match(text(root), /Detect motion/);
  panel.tab = 'camera';
  panel.render();
  assert.doesNotMatch(text(root), /Detect motion/);
  // The kit's radio list: one LABEL per choice inside role=radiogroup "Camera use".
  const choices = r => all(all(r, n => n.attrs.role === 'radiogroup' && n.attrs['aria-label'] === 'Camera use')[0], n => n.tagName === 'LABEL');
  const tap = node => node.on.click({target: {}, preventDefault() {}});
  assert.equal(choices(root).length, 3);
  assert.equal(all(root, n => n.tagName === 'INPUT' && ['radio', 'checkbox', 'range', 'number', 'time'].includes(n.attrs.type)).length, 0,
    'no native controls');
  tap(choices(root)[2]);  // Security
  assert.deepEqual([panel.draft.settings.camera.enabled, panel.draft.settings.camera.security], [true, true]);
  tap(choices(panel.shadowRoot)[1]);  // Motion only
  assert.deepEqual([panel.draft.settings.camera.enabled, panel.draft.settings.camera.security], [true, false]);
  tap(choices(panel.shadowRoot)[0]);  // Off
  assert.deepEqual([panel.draft.settings.camera.enabled, panel.draft.settings.camera.security], [false, false]);
});

test('a new PIN is sent once and never the hash flag', async () => {
  const t = tablet();
  const {panel, calls} = panelWith([t]);
  panel.open(t, 'kiosk');
  panel.draft.pin = '12';
  assert.match(panel.draftError(), /4 to 8 digits/);
  panel.draft.pin = '2468';
  await panel.save();
  const configure = calls.find(c => c.type === 'kaptain/tablet/configure');
  assert.equal(configure.patch.kiosk.pin, '2468');
  assert.equal('has_pin' in configure.patch.kiosk, false);
});

test('bulk actions use the selection and report results', async () => {
  const a = tablet();
  const b = tablet({installation_id: 'b-1-2-3-4', display_name: 'My tablet'});
  const {panel, calls} = panelWith([a, b], async p => p.type === 'kaptain/tablet/action'
    ? {results: {'abc-123-def': {result: 'ok'}, 'b-1-2-3-4': {result: 'offline'}}} : {});
  panel.selected = new Set(['abc-123-def', 'b-1-2-3-4']);
  panel.render();
  assert.match(text(panel.shadowRoot), /2 tablets selected/);
  await panel.bulk('reload');
  assert.deepEqual(calls.at(-1).installation_ids, ['abc-123-def', 'b-1-2-3-4']);
  assert.match(panel.message.text, /1 done, 1 not \(offline\)/);

  const copying = panel.bulk('copy');
  panel.overlay.form.values.source = 'abc-123-def';
  panel.dismiss(true);
  await copying;
  const copy = calls.at(-1);
  assert.equal(copy.type, 'kaptain/tablet/configure');
  assert.deepEqual(copy.installation_ids, ['b-1-2-3-4'], 'the source is not copied onto itself');
  assert.equal('has_pin' in copy.patch.kiosk, false);
});

test('history bars render segments from compact history', async () => {
  const now = Date.now() / 1000;
  const t = tablet();
  const {panel, root} = panelWith([t], async p => p.type === 'history/history_during_period' ? {
    'binary_sensor.my_other_online': [{s: 'off', lu: now - 20 * 3600}, {s: 'on', lu: now - 2 * 3600}],
  } : {});
  panel.open(t);
  await new Promise(r => setTimeout(r, 0));
  panel.render();
  const spans = all(root, n => n.tagName === 'SPAN' && /left:/.test(n.attrs.style || ''));
  assert.equal(spans.length, 2);
  assert.equal(spans[0].attrs.class, 'off');
  assert.equal(spans[1].attrs.class, 'on');
});

test('live updates wait while a dialog is open', () => {
  const t = tablet();
  const {panel} = panelWith([t]);
  panel.reject(t);
  const before = panel._page.children;
  panel.tablets = [tablet({online: false})];
  panel.renderSoon();
  assert.equal(panel._page.children, before, 'not re-rendered under the dialog');
  panel.dismiss(false);
  assert.notEqual(panel._page.children, before);
});

test('fleet cards capture every tablet and flag those that do not answer', async () => {
  const a = tablet();
  const b = tablet({installation_id: 'b-1-2-3-4', display_name: 'My tablet'});
  const {panel, calls} = panelWith([a, b], async p => p.type === 'kaptain/tablet/action'
    ? {results: {'abc-123-def': {result: 'ok'}, 'b-1-2-3-4': {result: 'timeout'}}} : {});
  panel.render();
  assert.match(text(panel.shadowRoot), /Capture all/);
  assert.match(text(panel.shadowRoot), /No capture yet/);
  await panel.captureScreens(['abc-123-def', 'b-1-2-3-4']);
  assert.equal(calls.at(-1).action, 'capture_screen');
  assert.match(text(panel.shadowRoot), /Did not respond at/);
  assert.equal(panel.captureFailed['abc-123-def'], undefined);
});

test('no browser controls anywhere: no native selects, pickers, sliders, number boxes, checkboxes or radios', () => {
  const t = tablet();
  t.settings.screen.night.enabled = true;
  t.settings.camera.enabled = true;
  t.settings.motion.enabled = true;
  t.settings.voice.enabled = true;
  const {panel, root} = panelWith([t]);
  const banned = r => all(r, n => n.tagName === 'SELECT' || n.tagName === 'DATALIST'
    || (n.tagName === 'INPUT' && ['radio', 'checkbox', 'range', 'number', 'time', 'date', 'datetime-local', 'color'].includes(n.attrs.type)));
  assert.equal(banned(root).length, 0, 'fleet view');
  panel.open(t);
  for (const tab of ['overview', 'dashboard', 'screen', 'kiosk', 'camera', 'voice']) {
    panel.tab = tab;
    panel.render();
    assert.equal(banned(panel.shadowRoot).length, 0, `${tab} tab`);
  }
});

test('stream size, quality and frame rate come from what the tablet reports', async () => {
  const settings = JSON.parse(JSON.stringify(SETTINGS));
  settings.camera = {...settings.camera, enabled: true, security: true};
  const caps = {sizes: ['1616x1212', '1280x720', '640x480'], max_fps: 30};
  const t = tablet({settings, state: {...tablet().state, camera: {state: 'running', streaming: true, fps: 15, stream_size: '640x360', capabilities: caps}}});
  const {panel, calls, root} = panelWith([t]);
  // Render HA's select fields (ha-selector) so their options can be read.
  const get = customElements.get;
  customElements.get = name => name === 'ha-selector' ? FakeNode : undefined;
  panel._hass = panel._hass || {states: {}};
  try {
    panel.open(t, 'camera');
  } finally {
    customElements.get = get;
  }
  const lists = all(root, n => n.tagName === 'HA-SELECTOR' && n.selector?.select)
    .map(n => n.selector.select.options.map(o => o.label));
  const options = first => lists.find(l => l.some(label => label.includes(first))) || [];
  assert.deepEqual(options('640 wide'), ['Default (640 wide)', '1616 × 1212', '1280 × 720', '640 × 480'], 'offers the sizes the tablet reports');
  const rates = options('fps');
  assert.equal(rates.at(-1), '30 fps', 'offers up to the highest frame rate the camera reaches');
  assert.ok(rates.includes('15 fps (default)'));
  assert.ok(options('65 (default)').length > 5, 'offers JPEG qualities');
  assert.match(text(root), /640 × 360/, 'shows the size being streamed');
  assert.ok(options('Follow screen').includes('Landscape'), 'offers a fixed orientation');
  Object.assign(panel.draft.settings.camera, {resolution: '1616x1212', quality: 95, max_fps: 30, orientation: 'landscape'});
  await panel.save();
  const configure = calls.find(c => c.type === 'kaptain/tablet/configure');
  assert.equal(configure.patch.camera.resolution, '1616x1212');
  assert.equal(configure.patch.camera.quality, 95);
  assert.equal(configure.patch.camera.max_fps, 30);
  assert.equal(configure.patch.camera.orientation, 'landscape');
});

test('without the camera’s capabilities the stream choices wait for the app', () => {
  const settings = JSON.parse(JSON.stringify(SETTINGS));
  settings.camera = {...settings.camera, enabled: true};
  const t = tablet({settings});
  const {panel, root} = panelWith([t]);
  panel.open(t, 'camera');
  assert.ok(text(root).includes('once the tablet’s app (0.4.0 or later) reports'));
  assert.doesNotMatch(text(root), /Frame rate/);
});

test('the Camera tab says when the tablet streams a smaller size than chosen', () => {
  const settings = JSON.parse(JSON.stringify(SETTINGS));
  settings.camera = {...settings.camera, enabled: true, security: true, resolution: '1616x1212'};
  const caps = {sizes: ['1616x1212', '1280x720'], max_fps: 30};
  const camera = {state: 'running', streaming: true, fps: 8, stream_size: '720x1280', capabilities: caps};
  const {panel, root} = panelWith([tablet({settings, state: {...tablet().state, camera}})]);
  panel.open(panel.tablets[0], 'camera');
  assert.ok(text(root).includes('The tablet streams 720 × 1280: the closest size its camera accepts for 1616 × 1212.'));
  // The same size turned on its side is not a difference.
  const same = {...camera, stream_size: '1212x1616'};
  const second = panelWith([tablet({settings, state: {...tablet().state, camera: same}})]);
  second.panel.open(second.panel.tablets[0], 'camera');
  assert.ok(!text(second.root).includes('closest size'));
});

test('the Voice tab says the app cannot listen for a wake word yet', () => {
  const t = tablet();
  const {panel, root} = panelWith([t]);
  panel.open(t, 'voice');
  assert.match(text(root), /Use voice/);
  assert.match(text(root), /Now: Off/);
  assert.doesNotMatch(text(root), /Microphone button on the screen/, 'only once voice is on');
  panel.draft.settings.voice.enabled = true;
  panel.render();
  assert.match(text(root), /Microphone button on the screen/);
  assert.ok(text(root).includes('can’t listen for a wake word yet'), 'explains how conversations start without a wake word');
  assert.match(text(root), /Talk button/);
});

test('turning voice on saves the voice section', async () => {
  const t = tablet();
  const {panel, calls} = panelWith([t]);
  panel.open(t, 'voice');
  panel.draft.settings.voice.enabled = true;
  await panel.save();
  const configure = calls.find(c => c.type === 'kaptain/tablet/configure');
  assert.deepEqual(Object.keys(configure.patch), ['voice']);
  assert.deepEqual(configure.patch.voice, {enabled: true, wake_word: null, button: true, volume: null, sounds: true, stop_word: false});
});

test('the wake word choices are the ones the tablet reports', async () => {
  const settings = JSON.parse(JSON.stringify(SETTINGS));
  settings.voice.enabled = true;
  const voice = {state: 'idle', wake_words: [{id: 'okay_tablet', wake_word: 'Okay Tablet', trained_languages: ['en']},
    {id: 'hey_home', wake_word: 'Hey Home', trained_languages: ['en']}]};
  const t = tablet({settings, state: {...tablet().state, voice}});
  const {panel, calls, root} = panelWith([t]);
  const get = customElements.get;
  customElements.get = name => name === 'ha-selector' ? FakeNode : undefined;
  try {
    panel.open(t, 'voice');
  } finally {
    customElements.get = get;
  }
  const lists = all(root, n => n.tagName === 'HA-SELECTOR' && n.selector?.select)
    .map(n => n.selector.select.options.map(o => [o.value, o.label]));
  const words = lists.find(l => l.some(([, label]) => label.startsWith('None')));
  assert.deepEqual(words, [['', 'None (button and Home Assistant only)'], ['okay_tablet', 'Okay Tablet'], ['hey_home', 'Hey Home']]);
  assert.match(text(root), /Now: Ready/);
  assert.ok(!text(root).includes('can’t listen for a wake word yet'));
  panel.draft.settings.voice.wake_word = 'hey_home';
  await panel.save();
  assert.equal(calls.find(c => c.type === 'kaptain/tablet/configure').patch.voice.wake_word, 'hey_home');
});

test('with a wake word chosen, its sensitivity can be lowered', async () => {
  const settings = JSON.parse(JSON.stringify(SETTINGS));
  settings.voice = {...settings.voice, enabled: true, wake_word: 'hey_home', follow_up: false, wake_sensitivity: 'normal'};
  const voice = {state: 'idle', wake_words: [{id: 'hey_home', wake_word: 'Hey Home', trained_languages: ['en']}]};
  const t = tablet({settings, state: {...tablet().state, voice}});
  const {panel, calls, root} = panelWith([t]);
  const get = customElements.get;
  customElements.get = name => name === 'ha-selector' ? FakeNode : undefined;
  try {
    panel.open(t, 'voice');
  } finally {
    customElements.get = get;
  }
  const lists = all(root, n => n.tagName === 'HA-SELECTOR' && n.selector?.select)
    .map(n => n.selector.select.options.map(o => o.value));
  assert.ok(lists.some(l => l.join() === 'normal,low,lowest'), 'a sensitivity choice');
  assert.match(text(root), /Wake word sensitivity/);
  panel.draft.settings.voice.wake_sensitivity = 'low';
  await panel.save();
  assert.equal(calls.find(c => c.type === 'kaptain/tablet/configure').patch.voice.wake_sensitivity, 'low');
});

test('background noise reduction can be turned up', async () => {
  const settings = JSON.parse(JSON.stringify(SETTINGS));
  settings.voice = {...settings.voice, enabled: true, follow_up: false, wake_sensitivity: 'normal', noise_reduction: 0};
  const t = tablet({settings, state: {...tablet().state, voice: {state: 'idle', wake_words: []}}});
  const {panel, calls, root} = panelWith([t]);
  const get = customElements.get;
  customElements.get = name => name === 'ha-selector' ? FakeNode : undefined;
  try {
    panel.open(t, 'voice');
  } finally {
    customElements.get = get;
  }
  const lists = all(root, n => n.tagName === 'HA-SELECTOR' && n.selector?.select)
    .map(n => n.selector.select.options.map(o => o.value));
  assert.ok(lists.some(l => l.join() === '0,1,2,3,4'), 'a noise reduction choice');
  panel.draft.settings.voice.noise_reduction = 2;
  await panel.save();
  assert.equal(calls.find(c => c.type === 'kaptain/tablet/configure').patch.voice.noise_reduction, 2);
});

test('the Voice tab tests a chosen volume before it is saved', async () => {
  const settings = JSON.parse(JSON.stringify(SETTINGS));
  settings.voice.enabled = true;
  const t = tablet({settings, state: {voice: {state: 'idle', volume: 40, wake_words: []}}});
  const {panel, root, calls} = panelWith([t]);
  panel.open(t, 'voice');
  panel.draft.settings.voice.volume = 70;
  panel.render();
  const [test] = buttons(root, 'Test');
  assert.ok(test, 'a Test button');
  test.on.click({target: {}, preventDefault() {}});
  await new Promise(r => setTimeout(r, 0));
  const call = calls.find(c => c.type === 'kaptain/voice/test');
  assert.deepEqual(call, {type: 'kaptain/voice/test', installation_id: t.installation_id, volume: 70});
  assert.ok(!calls.some(c => c.type === 'kaptain/tablet/configure'), 'testing does not save');
});

test('the Voice tab lists recent conversations with who answered and how long it took', async () => {
  const settings = JSON.parse(JSON.stringify(SETTINGS));
  settings.voice.enabled = true;
  const t = tablet({settings, state: {voice: {state: 'idle', wake_words: []}}});
  const conversations = [
    {started: new Date().toISOString(), heard: 'turn on the kitchen light', answer: 'Turned on the light', local: true,
      error: null, timings: {stt: 400, agent: 60, tts: 200, wait: 700}},
    {started: new Date().toISOString(), heard: 'tell me a joke', answer: 'Why did…', local: false,
      error: null, timings: {stt: 500, agent: 2400, tts: 300, wait: 3300}},
    {started: new Date().toISOString(), heard: null, answer: null, local: null, error: 'No text recognized', timings: {}},
  ];
  const {panel, root, calls} = panelWith([t], async p => p.type === 'kaptain/voice/log' ? {conversations} : {});
  panel.open(t, 'voice');
  await new Promise(r => setTimeout(r, 0));
  const shown = text(root);
  assert.ok(calls.some(c => c.type === 'kaptain/voice/log' && c.installation_id === t.installation_id));
  assert.match(shown, /turn on the kitchen light/);
  assert.match(shown, /Answer after 0\.7 s/);
  assert.match(shown, /Answer after 3\.3 s/);
  assert.match(shown, /No text recognized/);
  assert.match(shown, /50% answered by Home Assistant itself/);
  assert.match(shown, /Agent 2\.4 s/);
});

test('the Voice tab offers misheard words as other names and removes names', async () => {
  const settings = JSON.parse(JSON.stringify(SETTINGS));
  settings.voice.enabled = true;
  const t = tablet({settings, state: {voice: {state: 'idle', wake_words: []}}});
  const names = {
    areas: [{area_id: 'lounge', name: 'Lounge', aliases: ['Front room']}],
    entities: [{entity_id: 'light.ceiling', name: 'Ceiling', aliases: ['Big lamp'], area_id: null}],
    suggestions: [{word: 'zorbly', count: 2, example: 'turn on the zorbly light'}],
  };
  const {panel, root, calls} = panelWith([t], async p =>
    p.type === 'kaptain/voice/names' ? names : p.type === 'kaptain/voice/log' ? {conversations: []} : names);
  panel.open(t, 'voice');
  await new Promise(r => setTimeout(r, 0));
  const shown = text(root);
  assert.match(shown, /Heard but not understood/);
  assert.match(shown, /zorbly/);
  assert.match(shown, /Front room/);
  assert.match(shown, /Big lamp/);

  panel.nameDraft['sg:zorbly'] = 'area:lounge';
  panel.render();
  const add = all(root, n => n.tagName === 'BUTTON' && text(n).trim() === 'Add' && !n.attrs['aria-label']?.startsWith?.('Add a name'));
  add[0].on.click({target: {}, preventDefault() {}});
  await new Promise(r => setTimeout(r, 0));
  assert.deepEqual(calls.find(c => c.type === 'kaptain/voice/names/set'),
    {type: 'kaptain/voice/names/set', area_id: 'lounge', aliases: ['Front room', 'zorbly']});

  const [x] = all(root, n => n.attrs?.['aria-label'] === 'Remove Big lamp');
  x.on.click({preventDefault() {}});
  await new Promise(r => setTimeout(r, 0));
  assert.deepEqual(calls.filter(c => c.type === 'kaptain/voice/names/set').at(-1),
    {type: 'kaptain/voice/names/set', entity_id: 'light.ceiling', aliases: []});
});

test('the Voice tab says when every command goes to the agent and turns on local answers', async () => {
  const settings = JSON.parse(JSON.stringify(SETTINGS));
  settings.voice.enabled = true;
  const t = tablet({settings, state: {voice: {state: 'idle', wake_words: []}}});
  const info = {id: 'p1', name: 'Claude', agent: 'conversation.claude', agent_name: 'Claude conversation',
    agent_is_local: false, prefer_local: false};
  const {panel, root, calls} = panelWith([t], async p =>
    p.type === 'kaptain/voice/assistant' ? info
    : p.type === 'kaptain/voice/assistant/prefer_local' ? {...info, prefer_local: true}
    : p.type === 'kaptain/voice/log' ? {conversations: []} : {areas: [], entities: [], suggestions: []});
  panel.open(t, 'voice');
  await new Promise(r => setTimeout(r, 0));
  assert.match(text(root), /every command goes to Claude conversation/);
  const [turnOn] = buttons(root, 'Answer simple commands locally');
  turnOn.on.click({target: {}, preventDefault() {}});
  await new Promise(r => setTimeout(r, 0));
  assert.ok(calls.some(c => c.type === 'kaptain/voice/assistant/prefer_local' && c.installation_id === t.installation_id));
  assert.match(text(root), /answers the commands it understands by itself and asks Claude conversation/);
  assert.equal(buttons(root, 'Answer simple commands locally').length, 0);
});

test('the Voice tab edits the agent instructions', async () => {
  const settings = JSON.parse(JSON.stringify(SETTINGS));
  settings.voice.enabled = true;
  const t = tablet({settings, state: {voice: {state: 'idle', wake_words: []}}});
  const info = {id: 'p1', name: 'Claude', agent: 'conversation.claude', agent_name: 'Claude conversation',
    agent_is_local: false, prefer_local: true, prompt: 'Answer briefly.'};
  const {panel, root, calls} = panelWith([t], async p =>
    p.type === 'kaptain/voice/assistant' ? info
    : p.type === 'kaptain/voice/assistant/prompt' ? {...info, prompt: p.prompt}
    : p.type === 'kaptain/voice/log' ? {conversations: []} : {areas: [], entities: [], suggestions: []});
  panel.open(t, 'voice');
  await new Promise(r => setTimeout(r, 0));
  assert.match(text(root), /Instructions for Claude conversation/);
  panel.promptDraft.text = 'Answer briefly. Say (silêncio) for TV speech.';
  const [save] = buttons(root, 'Save instructions');
  save.on.click({target: {}, preventDefault() {}});
  await new Promise(r => setTimeout(r, 0));
  assert.deepEqual(calls.find(c => c.type === 'kaptain/voice/assistant/prompt'),
    {type: 'kaptain/voice/assistant/prompt', installation_id: t.installation_id, prompt: 'Answer briefly. Say (silêncio) for TV speech.'});
});

test('the Voice tab adds, tunes and removes custom wake words', async () => {
  const settings = JSON.parse(JSON.stringify(SETTINGS));
  settings.voice.enabled = true;
  const kaptain = {id: 'kaptain', wake_word: 'Kaptain', trained_languages: ['en'], size: 61440,
    probability_cutoff: 0.9, default_cutoff: 0.9, sha256: 'ab'};
  const t = tablet({settings, state: {voice: {state: 'idle', wake_words: [{id: 'kaptain', wake_word: 'Kaptain'}],
    wake_word_errors: [{id: 'other', error: 'could not be loaded'}]}}});
  let list = [];
  const {panel, root, calls} = panelWith([t], async p => {
    if (p.type === 'kaptain/wake_words') return {wake_words: list};
    if (p.type === 'kaptain/wake_words/add') { list = [kaptain]; return {wake_word: kaptain, wake_words: list}; }
    if (p.type === 'kaptain/wake_words/cutoff') { list = [{...kaptain, probability_cutoff: p.probability_cutoff ?? 0.9}]; return {wake_words: list}; }
    if (p.type === 'kaptain/wake_words/remove') { list = []; return {wake_words: list}; }
    return p.type === 'kaptain/voice/log' ? {conversations: []} : {areas: [], entities: [], suggestions: []};
  });
  panel.open(t, 'voice');
  await new Promise(r => setTimeout(r, 0));
  assert.match(text(root), /Custom wake words/);
  assert.match(text(root), /None yet/);

  // Only one of the two files: nothing is sent.
  await panel.addWakeWord([{name: 'kaptain.tflite', arrayBuffer: async () => new Uint8Array([1, 2, 3]).buffer}]);
  assert.ok(!calls.some(c => c.type === 'kaptain/wake_words/add'));
  assert.match(panel.message.text, /both files/);

  const manifest = {type: 'micro', wake_word: 'Kaptain', model: 'old.tflite', micro: {probability_cutoff: 0.9}};
  await panel.addWakeWord([
    {name: 'kaptain.json', text: async () => JSON.stringify(manifest)},
    {name: 'Kaptain.tflite', arrayBuffer: async () => new Uint8Array([0, 1, 2, 255]).buffer},
  ]);
  const add = calls.find(c => c.type === 'kaptain/wake_words/add');
  assert.equal(add.model, 'AAEC/w==');
  assert.equal(add.manifest.model, 'Kaptain.tflite');
  assert.match(text(root), /Kaptain/);
  assert.match(text(root), /Ready on this tablet/);

  await panel.setWakeWordCutoff(kaptain, 0.97);
  assert.deepEqual(calls.at(-1), {type: 'kaptain/wake_words/cutoff', wake_word_id: 'kaptain', probability_cutoff: 0.97});

  const removing = panel.removeWakeWord(kaptain);
  assert.match(panel.overlay.title, /Remove “Kaptain”/);
  panel.dismiss(true);
  await removing;
  assert.deepEqual(calls.at(-1), {type: 'kaptain/wake_words/remove', wake_word_id: 'kaptain'});
  assert.match(text(root), /None yet/);
});

test('Control mode streams the screen and sends taps, keys and text as fractions of the screen', async () => {
  const t = tablet({state: {...tablet().state, remote: {supported: true, active: false}}});
  const {panel, calls, root} = panelWith([t], async payload => payload.type === 'auth/sign_path' ? {path: `${payload.path}?authSig=x`} : {});
  panel.open(t, 'control');
  assert.equal(panel.tab, 'control');
  assert.ok(panel._remote, 'opening the Control tab from the Overview turns Control mode on');
  await new Promise(r => setTimeout(r, 0));
  assert.equal(panel._remote.img.src, '/api/kaptain/screen/abc-123-def/stream?authSig=x');
  // The live view is kept across renders (fleet updates must not restart the stream).
  const view = panel._remote.view;
  panel.render();
  assert.equal(panel._remote.view, view);

  // A click on the middle of the picture: down and up at (0.5, 0.25).
  panel._remote.img.getBoundingClientRect = () => ({left: 100, top: 50, right: 500, bottom: 250, width: 400, height: 200});
  const at = {button: 0, clientX: 300, clientY: 100, pointerId: 1, preventDefault() {}};
  view.on.pointerdown(at);
  view.on.pointerup(at);
  const inputs = () => calls.filter(c => c.type === 'kaptain/tablet/input').map(c => c.event);
  assert.deepEqual(inputs(), [{input: 'down', x: 0.5, y: 0.25}, {input: 'up', x: 0.5, y: 0.25}]);
  // Outside the picture (the black bars) nothing is sent.
  view.on.pointerdown({...at, clientX: 20});
  assert.equal(inputs().length, 2);

  view.on.keydown({key: 'Escape', preventDefault() {}});
  for (const key of 'hi') view.on.keydown({key, preventDefault() {}});
  panel.flushRemoteText();
  assert.deepEqual(inputs().slice(2), [{input: 'key', key: 'back'}, {input: 'text', text: 'hi'}]);
  assert.match(text(root), /Remote control/);

  // Leaving the tab ends the stream.
  const img = panel._remote.img;
  panel.close();
  assert.equal(panel._remote, null);
  assert.equal(img.src, '');
});

test('Control mode waits for an app that supports it and for the tablet to be online', () => {
  const old = tablet();
  const {panel, root} = panelWith([old]);
  panel.open(old, 'control');
  assert.ok(!panel._remote);
  assert.match(text(root), /app 0\.17\.0 or later/);

  const offline = tablet({online: false, state: {remote: {supported: true}}});
  panel.tablets = [offline];
  panel.render();
  assert.ok(!panel._remote);
  assert.match(text(root), /offline/);
});

test('a quick drag sends where it ended before letting go, so the tablet scrolls', () => {
  const t = tablet({state: {...tablet().state, remote: {supported: true}}});
  const {panel, calls} = panelWith([t]);
  panel.open(t, 'control');
  const view = panel._remote.view;
  panel._remote.img.getBoundingClientRect = () => ({left: 0, top: 0, right: 100, bottom: 100, width: 100, height: 100});
  const at = (x, y) => ({button: 0, clientX: x, clientY: y, pointerId: 1, preventDefault() {}});
  view.on.pointerdown(at(50, 80));
  view.on.pointermove(at(50, 40));  // Let go before the 30 ms move timer fires.
  view.on.pointerup(at(50, 20));
  const inputs = calls.filter(c => c.type === 'kaptain/tablet/input').map(c => c.event);
  assert.deepEqual(inputs, [{input: 'down', x: 0.5, y: 0.8}, {input: 'move', x: 0.5, y: 0.2}, {input: 'up', x: 0.5, y: 0.2}]);
  // A plain tap still sends only down and up.
  view.on.pointerdown(at(10, 10));
  view.on.pointerup(at(10, 10));
  assert.deepEqual(calls.filter(c => c.type === 'kaptain/tablet/input').slice(3).map(c => c.event.input), ['down', 'up']);
  panel.close();
});

test('ADB debugging is one choice on the Kiosk tab, with what the tablet reports', async () => {
  const adb = {managed: null, can_manage: true, enabled: true, wifi_port: null, wifi_listening: false};
  const t = tablet({state: {...tablet().state, kiosk: {state: 'off', device_owner: true}, adb}});
  const {panel, root, calls} = panelWith([t]);
  panel.open(t, 'kiosk');
  assert.ok(text(root).includes('run “adb tcpip 5555” once'), 'says how to bring Wi-Fi ADB back after a restart');
  const choices = r => all(all(r, n => n.attrs.role === 'radiogroup' && n.attrs['aria-label'] === 'ADB debugging')[0], n => n.tagName === 'LABEL');
  assert.equal(choices(root).length, 3);
  choices(root)[1].on.click({target: {}, preventDefault() {}});  // Always on
  assert.equal(panel.draft.settings.kiosk.adb, true);
  await panel.save();
  const configure = calls.find(c => c.type === 'kaptain/tablet/configure');
  assert.equal(configure.patch.kiosk.adb, true);

  const wifi = tablet({state: {...tablet().state, adb: {...adb, wifi_port: 5555, wifi_listening: true}}});
  const second = panelWith([wifi]);
  second.panel.open(wifi, 'kiosk');
  assert.ok(text(second.root).includes('answers over Wi-Fi on port 5555'));
});

const APPS = [{file: 'io.github.amartins14.kaptain-0.23.0.apk', package: 'io.github.amartins14.kaptain', version_code: 34,
  version_name: '0.23.0', size: 20 * 1048576, sha256: 'a'.repeat(64), checksum: 'x'}];
const settle = () => new Promise(resolve => setTimeout(resolve, 0));

test('Apps lists uploaded APKs and installs one on the selected tablets', async () => {
  const t = tablet({state: {...tablet().state, install: {state: 'failed', package: 'io.github.amartins14.kaptain', error: 'download did not match its checksum'}}});
  const {panel, root, calls} = panelWith([t], async p => p.type === 'kaptain/apps' ? {apps: APPS}
    : p.type === 'kaptain/apps/install' ? {results: {[t.installation_id]: {result: 'ok'}}} : {});
  await settle();
  assert.ok(text(root).includes('Kiosk Kaptain 0.23.0'));
  assert.ok(text(root).includes('App install failed'), 'the tablet card shows a failed install');
  const done = panel.installApp(panel.apps.items[0]);
  await settle();
  assert.equal(panel.overlay.title, 'Install an app');
  panel.dismiss(true);
  await done;
  const install = calls.find(c => c.type === 'kaptain/apps/install');
  assert.deepEqual(install, {type: 'kaptain/apps/install', file: APPS[0].file, installation_ids: [t.installation_id]});
  assert.match(panel.message.text, /Install started on 1 tablet/);
});

test('QR setup asks for the app first, then shows a QR code of the setup text', async () => {
  let apps = [];
  const payload = '{"android.app.extra.PROVISIONING_DEVICE_ADMIN_COMPONENT_NAME":"io.github.amartins14.kaptain/.KaptainAdminReceiver"}';
  const {panel, calls} = panelWith([], async p => p.type === 'kaptain/apps' ? {apps}
    : p.type === 'kaptain/apps/provisioning' ? {payload, expires_in: 86400} : {});
  await settle();
  await panel.qrSetup();
  assert.match(panel.message.text, /Upload the Kiosk Kaptain app/);

  apps = APPS;
  await panel.loadApps();
  const done = panel.qrSetup();
  await settle();
  Object.assign(panel.overlay.form.values, {ssid: 'My network', password: 'secret-pass'});
  panel.dismiss(true);
  await settle();
  await settle();
  const sent = calls.find(c => c.type === 'kaptain/apps/provisioning');
  assert.deepEqual(sent, {type: 'kaptain/apps/provisioning', file: APPS[0].file, base_url: 'http://ha.example.com:8123',
    wifi: {ssid: 'My network', password: 'secret-pass', security: 'WPA'}});
  assert.equal(panel.overlay.title, 'Scan this on the new tablet');
  const qr = all(panel.overlay.body, n => n.tagName === 'SVG')[0];
  assert.ok(qr, 'a QR code is drawn');
  const path = all(qr, n => n.tagName === 'PATH')[0];
  assert.ok(path.attrs.d.length > 100);
  panel.dismiss(true);
  await done;
});

test('tablets on an older app show Update available, and Update all installs the bundled app', async () => {
  const bundled = {version: '0.23.0', state: 'ready', file: APPS[0].file, error: null};
  const old = tablet({app_version: '0.22.0'});
  const current = tablet({installation_id: 'xyz-789-abc', display_name: 'Hall', app_version: '0.23.0'});
  const {panel, root, calls} = panelWith([old, current], async p => p.type === 'kaptain/apps' ? {apps: APPS, bundled}
    : p.type === 'kaptain/apps/install' ? {results: {[old.installation_id]: {result: 'ok'}}} : {});
  await settle();
  panel.render();
  assert.equal(all(root, n => n.tagName === 'SPAN' && text(n) === 'Update available').length, 1);
  assert.ok(text(root).includes('1 tablet runs an older app'));
  const update = buttons(root, 'Update tablet')[0];
  assert.ok(update, 'one-tap update');
  const done = panel.installApp(APPS[0], [old.installation_id]);
  await settle();
  panel.dismiss(true);
  await done;
  assert.deepEqual(calls.find(c => c.type === 'kaptain/apps/install').installation_ids, [old.installation_id]);
});

test('a bundled app that could not be downloaded offers Download', async () => {
  const bundled = {version: '0.23.0', state: 'failed', file: null, error: 'No GitHub release carries kaptain-0.23.0.apk yet.'};
  const {root} = panelWith([tablet()], async p => p.type === 'kaptain/apps' ? {apps: [], bundled} : {});
  await settle();
  assert.ok(text(root).includes('No GitHub release carries kaptain-0.23.0.apk yet.'));
  assert.equal(buttons(root, 'Download').length, 1);
});
