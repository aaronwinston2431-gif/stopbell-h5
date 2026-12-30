/* Browser boundary. Neither free text nor audio is logged or saved. */
(() => {
  'use strict';
  const root = '/api/v1/agent/sessions';
  const storageKey = 'stopbell.demo.session.v1';
  const cachePrefix = 'stopbell-public-v1-';
  let session;
  let memoryOnly = false;
  const channel = (() => {
    try { return new BroadcastChannel('stopbell.demo.rights.v1'); }
    catch (_) { return null; }
  })();
  function restore() {
    try {
      const pair = JSON.parse(sessionStorage.getItem(storageKey) || 'null');
      if (pair && /^[a-fA-F0-9-]{36}$/.test(pair.session_id)
          && /^[\w.~-]{16,256}$/.test(pair.session_token)) session = pair;
      else sessionStorage.removeItem(storageKey);
    } catch (_) { memoryOnly = true; }
  }
  restore();
  function save(pair) {
    session = { session_id:pair.session_id, session_token:pair.session_token };
    try { sessionStorage.setItem(storageKey, JSON.stringify(session)); }
    catch (_) { memoryOnly = true; }
  }
  function watchDeletion(fn) {
    if (channel) channel.onmessage = (e) => {
      if (session && e.data === session.session_id) fn();
    };
    return () => { if (channel) channel.onmessage = null; };
  }
  async function erase(notify) {
    const previous = session;
    session = undefined;
    if (notify && previous && channel) channel.postMessage(previous.session_id);
    try { sessionStorage.removeItem(storageKey); } catch (_) { memoryOnly = true; }
    try {
      if (window.caches) {
        const names = (await caches.keys()).filter(n => n.startsWith(cachePrefix));
        await Promise.all(names.map(n => caches.delete(n)));
      }
    } catch (_) { /* static assets only */ }
  }
  function source() {
    const code = new URL(location.href).searchParams.get('source_channel') || 'direct';
    return /^[\w.-]{1,48}$/.test(code) && /[a-zA-Z]/.test(code) && !/\d{7}/.test(code)
      ? code : 'direct';
  }
  const nonce = () => Array.from(crypto.getRandomValues(new Uint8Array(16)),
    n => n.toString(16).padStart(2, '0')).join('');
  function fault(status, message, code) {
    return Object.assign(new Error(message), {status, code});
  }
  function request(method, suffix, payload, isOpen = false) {
    const auth = isOpen ? null : session;
    const headers = { Accept:'application/json' };
    if (method !== 'GET') headers['Idempotency-Key'] = nonce();
    if (payload != null) headers['Content-Type'] = 'application/json';
    if (auth) headers.Authorization = 'Bearer ' + auth.session_token;
    const path = isOpen ? root : root + '/' + encodeURIComponent(auth.session_id) + suffix;
    // A retry reuses the entire operation, including consent time and idempotency key.
    return async () => {
      const abort = new AbortController();
      const timer = setTimeout(() => abort.abort(), 9000);
      try {
        const res = await fetch(path, {
          method, headers, cache:'no-store', credentials:'omit', redirect:'error',
          body:payload == null ? undefined : JSON.stringify(payload), signal:abort.signal
        });
        let data;
        try { data = await res.json(); } catch (_) { throw fault(0, '未收到完整回复。'); }
        if (!res.ok) throw fault(res.status, data.message || '请重试。', data.code);
        return data;
      } finally { clearTimeout(timer); }
    };
  }
  function open() {
    const command = request('POST', '', {
      source_channel:source(), consent:true, consent_version:'demo-1',
      consent_at:new Date().toISOString()
    }, true);
    return async () => {
      if (!session) save(await command());
      return request('GET', '')();
    };
  }
  function copy(data) {
    const clean = {candidate:data.candidate, booking:data.booking,
      consent_version:data.consent_version, consent_at:data.consent_at};
    const url = URL.createObjectURL(new Blob([JSON.stringify(clean, null, 2)],
      {type:'application/json;charset=utf-8'}));
    const link = document.createElement('a');
    link.href = url;
    link.download = 'Stopbell-demo.json';
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 500);
  }
  async function prepareShell() {
    if (!('serviceWorker' in navigator) || !isSecureContext) return;
    try {
      await navigator.serviceWorker.register('/sw.js', {scope:'/', updateViaCache:'none'});
      const registration = await navigator.serviceWorker.ready;
      if (registration.active) registration.active.postMessage('warm-stopbell');
    } catch (_) { /* normal network mode remains available */ }
  }
  // No language-pack installation or cloud recognition. Final text needs confirmation.
  async function recognize(done, fallback, listen) {
    const Engine = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Engine || !('processLocally' in Engine.prototype)
        || typeof Engine.available !== 'function') return fallback();
    try {
      const lang = 'zh-CN';
      if (await Engine.available({langs:[lang], processLocally:true}) !== 'available') return fallback();
      const speech = new Engine();
      speech.lang = lang;
      speech.processLocally = true;
      if (!speech.processLocally) return fallback();
      speech.continuous = false;
      speech.interimResults = false;
      let finished = false;
      function finish(text) {
        if (finished) return;
        finished = true;
        clearTimeout(expiry);
        if (text) done(text);
        else fallback();
      }
      const expiry = setTimeout(() => { speech.abort(); finish(); }, 12000);
      speech.onresult = e => finish(e.results[0][0].transcript);
      speech.onerror = speech.onend = () => finish();
      if (listen(() => { finished = true; clearTimeout(expiry); speech.abort(); }) === false) {
        clearTimeout(expiry);
        return;
      }
      try { speech.start(); } catch (_) { finish(); }
    } catch (_) { fallback(); }
  }
  window.Stopbell = Object.freeze({request, source, open, erase, watchDeletion, copy,
    active:() => !!session, memoryOnly:() => memoryOnly, prepareShell, recognize});
})();
