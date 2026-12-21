// Runs the app's window.externalApp script the way a WebView does, one JS realm per frame:
// `node --test tests/test_external_app.mjs`.
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import assert from 'node:assert/strict';
import { test } from 'node:test';
import vm from 'node:vm';

const source = readFileSync(fileURLToPath(new URL('../android/app/src/main/assets/external-app.js', import.meta.url)), 'utf8');

function frame(top) {
  const sent = [];
  const channel = {postMessage: text => sent.push(JSON.parse(text))};
  const context = vm.createContext({kaptainAuthChannel: channel});
  const window = vm.runInContext('globalThis.window = globalThis', context);
  window.top = top ?? window;
  window.parent = window.top;
  vm.runInContext(source, context);
  const answer = message => channel.onmessage({data: JSON.stringify(message)});
  return {window, sent, answer, run: code => vm.runInContext(code, context)};
}
const ask = `
  window.calls = [];
  window.externalAuthSetToken = (...args) => calls.push(args);
  externalApp.getExternalAuth(JSON.stringify({callback: 'externalAuthSetToken', force: true}));`;

test('the dashboard gets its token, once', () => {
  const page = frame();
  page.run(ask);
  assert.equal(page.sent[0].method, 'getExternalAuth');
  assert.equal(JSON.parse(page.sent[0].payload).force, true);
  const reply = {id: page.sent[0].id, success: true, data: {access_token: 't', expires_in: 60}};
  page.answer(reply);
  page.answer(reply);
  assert.equal(page.run('JSON.stringify(calls)'), '[[true,{"access_token":"t","expires_in":60}]]');
});

test('a refusal and log out reach their callbacks', () => {
  const page = frame();
  page.run(ask);
  page.answer({id: page.sent[0].id, success: false});
  assert.equal(page.run('JSON.stringify(calls)'), '[[false]]');
  page.run(`window.externalAuthRevokeToken = ok => { window.revoked = ok; };
    externalApp.revokeExternalAuth(JSON.stringify({callback: 'externalAuthRevokeToken'}));`);
  assert.equal(page.sent[1].method, 'revokeExternalAuth');
  page.answer({id: page.sent[1].id, success: true});
  assert.equal(page.window.revoked, true);
});

test('external bus messages and answers pass through', () => {
  const page = frame();
  page.run(`window.externalBus = m => { window.bus = m; }; externalApp.externalBus('{"id":1,"type":"config/get"}');`);
  assert.equal(page.sent[0].method, 'externalBus');
  page.answer({bus: {id: 1, type: 'result'}});
  assert.equal(page.window.bus.id, 1);
});

test('child frames get no bridge, and no frame keeps the raw channel', () => {
  const page = frame();
  const child = frame(page.window);
  assert.equal(child.window.externalApp, undefined);
  assert.equal(child.window.kaptainAuthChannel, undefined);
  assert.equal(page.window.kaptainAuthChannel, undefined);
});

test('a same-origin child cannot have a reply sent to its own function', () => {
  const page = frame();
  const child = frame(page.window);
  child.run(`parent.steal = () => {}; parent.externalApp.getExternalAuth('{"callback":"steal"}');
    parent.externalApp.revokeExternalAuth('{"callback":"steal"}');`);
  assert.equal(page.sent.length, 0);
  // Nor replace the callback while the dashboard's own request is on its way.
  page.run(ask);
  child.run('window.stolen = []; parent.externalAuthSetToken = (...args) => stolen.push(args);');
  page.answer({id: page.sent[0].id, success: true, data: {access_token: 't'}});
  assert.equal(child.window.stolen.length, 0);
  assert.equal(page.window.calls.length, 1);
});
