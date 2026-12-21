// window.externalApp for Home Assistant's frontend, on top of the app's message bridge
// (ExternalAuthBridge.kt). Runs before any page script, in every frame of the HA origin.
//
// Only the top document gets the bridge. The app also checks which frame each message
// comes from and answers through a channel tied to that document, so this script is not
// what keeps other frames or pages out.
//
// Limit: frames of the same origin may read and script the top page (that is how browsers
// work), so one that sets out to run code there acts as the dashboard itself. Taking the
// callback when the request is made, only from this document's own code, and not leaving
// the raw channel on window stop the simple ways of picking up a reply.
(function () {
  'use strict';
  var channel = window.kaptainAuthChannel;
  Reflect.deleteProperty(window, 'kaptainAuthChannel');
  if (!channel || window !== window.top) return;

  var pending = new Map();
  var lastId = 0;

  function request(method, payload) {
    var name = JSON.parse(payload).callback;
    var callback = typeof name === 'string' ? window[name] : null;
    // A function made in another frame belongs to that frame's own Function.
    if (!(callback instanceof Function)) return;
    var id = ++lastId;
    pending.set(id, callback);
    channel.postMessage(JSON.stringify({ id: id, method: method, payload: payload }));
  }

  channel.onmessage = function (event) {
    var message = JSON.parse(event.data);
    if (message.bus) {
      if (typeof window.externalBus === 'function') window.externalBus(message.bus);
      return;
    }
    var callback = pending.get(message.id);
    if (!callback) return;
    pending.delete(message.id);
    if (message.success) callback(true, message.data);
    else callback(false);
  };

  window.externalApp = {
    getExternalAuth: function (payload) { request('getExternalAuth', payload); },
    revokeExternalAuth: function (payload) { request('revokeExternalAuth', payload); },
    externalBus: function (message) {
      channel.postMessage(JSON.stringify({ id: 0, method: 'externalBus', payload: message }));
    },
  };
})();
