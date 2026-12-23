// Runs the app's screensaver script in a headless Chrome with a throwaway profile, because
// the browser's top layer can't be imitated: `node --test tests/test_screensaver.mjs`.
// The page stands in for Home Assistant, whose popups are native modal dialogs. Set CHROME
// to the browser when it isn't found; without one the tests are skipped.
import { spawn } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import assert from 'node:assert/strict';
import { after, before, beforeEach, test } from 'node:test';

const source = readFileSync(fileURLToPath(new URL('../android/app/src/main/assets/screensaver.js', import.meta.url)), 'utf8');
const chrome = [process.env.CHROME, '/usr/bin/google-chrome', '/usr/bin/chromium', '/usr/bin/chromium-browser',
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'].find(path => path && existsSync(path));
const options = {skip: chrome ? false : 'no Chrome found (set CHROME)'};

const page = `<!doctype html><style>
  body{margin:0;background:#111;--primary-background-color:#123456}
</style><home-assistant></home-assistant><script>
  const ha = document.querySelector('home-assistant');
  ha.attachShadow({mode: 'open'}).innerHTML = '<button id="light">Light</button>';
  ha.hass = {states: {'weather.home': {}}};
  window.loadCardHelpers = () => Promise.resolve({createCardElement(config){
    const card = document.createElement('div');
    card.className = config.type;
    card.style.cssText = 'width:200px;height:100px';
    return card;
  }});
  // Like HA's ha-dialog and ha-bottom-sheet: a modal dialog in a nested shadow root that
  // asks to close on Escape or on a press outside.
  window.popup = (id, css) => {
    const host = document.createElement('div');
    host.id = id;
    ha.shadowRoot.append(host);
    host.attachShadow({mode: 'open'}).innerHTML = '<style>dialog::backdrop{background:#f00}</style>' +
      '<dialog style="background:#fff;' + css + '"><input></dialog>';
    const dialog = host.shadowRoot.querySelector('dialog');
    window.closeRequests = 0;
    document.addEventListener('keydown', e => { if (e.key === 'Escape') closeRequests++; });
    dialog.addEventListener('pointerdown', () => closeRequests++);
    dialog.showModal();
    return dialog;
  };
  window.centred = () => popup('centred', 'width:300px;height:300px');
  window.sheet = () => popup('sheet', 'margin:auto 0 0;width:100%;max-width:none;height:60%');
  window.saver = () => ha.shadowRoot.getElementById('kaptain-saver');
  // The saver is what the browser finds at every point of the screen.
  window.covered = () => {
    for (let x = 0; x <= 10; x++) for (let y = 0; y <= 10; y++) {
      const hit = ha.shadowRoot.elementFromPoint(Math.min(innerWidth - 1, innerWidth * x / 10), Math.min(innerHeight - 1, innerHeight * y / 10));
      if (!hit || !saver() || !(hit === saver() || saver().contains(hit))) return false;
    }
    return true;
  };
</script>`;

let browser, profile, socket, nextId = 1;
const waiting = new Map();

const send = (method, params = {}) => new Promise((resolve, reject) => {
  const id = nextId++;
  waiting.set(id, message => message.error ? reject(new Error(message.error.message)) : resolve(message.result));
  socket.send(JSON.stringify({id, method, params}));
});
async function run(expression) {
  const {result, exceptionDetails} = await send('Runtime.evaluate', {expression, returnByValue: true, awaitPromise: true});
  if (exceptionDetails) throw new Error(exceptionDetails.exception?.description ?? exceptionDetails.text);
  return result.value;
}
const show = () => run(`${source}(true, null, 0);`);
const hide = () => run(`${source}(false, null, 0);`);
async function until(expression) {
  for (let i = 0; i < 100; i++) {
    if (await run(expression)) return;
    await new Promise(r => setTimeout(r, 50));
  }
  assert.fail(`timed out waiting for: ${expression}`);
}
const load = () => run(`document.open(); document.write(${JSON.stringify(page).replaceAll('</', '<\\/')}); document.close();`);
async function press(key) {
  for (const type of ['keyDown', 'keyUp']) await send('Input.dispatchKeyEvent', {type, key, code: key, windowsVirtualKeyCode: 27});
}

before(async () => {
  if (!chrome) return;
  profile = mkdtempSync(join(tmpdir(), 'kaptain-saver-'));
  // --no-sandbox: CI machines often don't allow it, and only the page above is opened.
  browser = spawn(chrome, ['--headless=new', '--no-sandbox', '--disable-gpu', '--no-first-run', '--window-size=1000,700',
    '--remote-debugging-port=0', `--user-data-dir=${profile}`, 'about:blank'], {stdio: ['ignore', 'ignore', 'pipe']});
  const port = await new Promise((resolve, reject) => {
    let log = '';
    browser.stderr.on('data', data => {
      log += data;
      const found = /DevTools listening on ws:\/\/127\.0\.0\.1:(\d+)/.exec(log);
      if (found) resolve(found[1]);
    });
    browser.once('exit', () => reject(new Error(`Chrome did not start: ${log}`)));
  });
  const target = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find(t => t.type === 'page');
  socket = new WebSocket(target.webSocketDebuggerUrl);
  socket.onmessage = ({data}) => {
    const message = JSON.parse(data);
    waiting.get(message.id)?.(message);
    waiting.delete(message.id);
  };
  await new Promise((resolve, reject) => { socket.onopen = resolve; socket.onerror = reject; });
});

after(async () => {
  if (!browser) return;
  const gone = new Promise(resolve => browser.once('exit', resolve));
  if (socket?.readyState === 1) send('Browser.close').catch(() => {}); else browser.kill();
  await gone;
  rmSync(profile, {recursive: true, force: true, maxRetries: 20, retryDelay: 100});
});

beforeEach(async () => {
  if (!chrome) return;
  await send('Page.navigate', {url: 'about:blank'});
  await until(`location.href === 'about:blank' && document.readyState === 'complete' && !window.popup`);
  await load();
});

for (const kind of ['centred', 'sheet']) {
  test(`covers an open popup (${kind}) and leaves it open`, options, async () => {
    await run(`window.dialog = ${kind}(); dialog.querySelector('input').focus();`);
    assert.equal(await run('covered()'), false);
    await show();
    assert.equal(await run('covered()'), true);
    await hide();
    assert.equal(await run('dialog.open && !saver()'), true);
    assert.equal(await run(`dialog.matches(':modal') && dialog.getRootNode().activeElement === dialog.querySelector('input')`), true);
  });

  test(`stays above a popup (${kind}) that opens later`, options, async () => {
    await show();
    await run(`window.dialog = ${kind}();`);
    assert.equal(await run('covered()'), true);
    await new Promise(r => setTimeout(r, 100));  // The re-opened saver's own close event.
    assert.equal(await run('covered() && dialog.open'), true);
    await hide();
    // The popup is usable again, and later popups open normally.
    assert.equal(await run(`dialog.open && ha.shadowRoot.elementFromPoint(innerWidth / 2, innerHeight - 1).id === '${kind}'`), true);
    await run('window.second = centred();');
    assert.equal(await run('second.open && !saver()'), true);
  });
}

test('stays above a message (popover) that opens later', options, async () => {
  await show();
  await run(`window.toast = document.createElement('div'); toast.popover = 'manual'; toast.textContent = 'Saved';
    toast.style.cssText = 'width:300px;height:200px'; document.body.append(toast); toast.showPopover();`);
  assert.equal(await run(`covered() && toast.matches(':popover-open')`), true);
});

test('Escape closes neither the screensaver nor the popup', options, async () => {
  await run('window.dialog = centred();');
  await show();
  for (let i = 0; i < 3; i++) await press('Escape');
  assert.equal(await run('covered() && dialog.open && closeRequests'), 0);
});

test('without a popup it fills the screen as before, without a frame or scrollbars', options, async () => {
  await show();
  await until(`[...saver().querySelectorAll('div')].length === 2 && [...saver().querySelectorAll('div')].every(c => c.style.opacity === '1')`);
  const look = await run(`(() => {
    const box = saver(), r = box.getBoundingClientRect(), s = getComputedStyle(box), cards = [...box.querySelectorAll('div')];
    return {full: r.x === 0 && r.y === 0 && r.width === innerWidth && r.height === innerHeight, frame: [s.borderTopWidth, s.outlineStyle],
      overflow: s.overflow, background: s.backgroundColor, scrolls: box.scrollHeight > box.clientHeight || box.scrollWidth > box.clientWidth,
      cards: cards.map(c => c.className), centred: cards.every(c => { const b = c.getBoundingClientRect(); return Math.abs(b.x + b.width / 2 - innerWidth / 2) < 1; })};
  })()`);
  assert.deepEqual(look, {full: true, frame: ['0px', 'none'], overflow: 'hidden', background: 'rgb(18, 52, 86)', scrolls: false,
    cards: ['clock', 'weather-forecast'], centred: true});
});

test('drawing it again leaves one, and it waits for a page that is still loading', options, async () => {
  await show();
  await show();
  assert.equal(await run(`covered() && ha.shadowRoot.querySelectorAll('#kaptain-saver').length`), 1);
  await hide();
  await run('window.hass = ha.hass; ha.hass = null;');
  await show();
  assert.equal(await run('!!saver()'), false);
  await run('ha.hass = window.hass; window.dialog = centred();');
  await until('!!saver()');
  assert.equal(await run('covered()'), true);
});
