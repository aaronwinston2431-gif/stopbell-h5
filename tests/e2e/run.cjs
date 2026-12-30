'use strict';

// node tests/e2e/run.cjs --output DIR [--offline-shell]
// Temporary contexts, synthetic inputs. Never persist raw errors, API bodies,
// tokens, the downloaded copy, browser logs or traces.
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const { performance } = require('node:perf_hooks');
const { setTimeout: sleep } = require('node:timers/promises');

const SESSIONS = '/api/v1/agent/sessions';
const FIELDS = ['birth_ym', 'area_text', 'job_type', 'has_ebike', 'start_text',
  'experience_text', 'health_cert'];
const ANSWERS = ['1998-06', '晴湾街道', '全职', '有车', '明天', '第一次', '已持有'];
const VIEWPORTS = [[375, 812], [390, 844], [414, 896]];
const SOURCE = 'test-qr';
const VERSION = 'demo-1';
const WAIT = 8000;

function settings(args) {
  const offlineShell = args.includes('--offline-shell');
  args = args.filter(arg => arg !== '--offline-shell');
  if (args[0] === '--output') args.shift();
  if (args.length !== 1) throw new Error('usage');
  const dir = args[0].replace(/^--output=/, '');
  if (!dir || dir.startsWith('--')) throw new Error('usage');
  const base = new URL(process.env.BASE_URL || 'http://127.0.0.1:8765');
  if (!['http:', 'https:'].includes(base.protocol) ||
      !['localhost', '127.0.0.1', '[::1]'].includes(base.hostname) ||
      base.username || base.password || base.search || base.hash || base.pathname !== '/') {
    throw new Error('loopback-required');
  }
  return { origin: base.origin, dir: path.resolve(dir), offlineShell };
}

// Runs inside Chromium. Restore every scroll position before the screenshot.
// A modal owns focus while open. Test vertical reachability and pointer hits,
// in addition to the page's overall width and the controls' text bounds.
function measure() {
  const root = document.documentElement;
  const ai = document.querySelector('[data-testid="ai-label"]');
  const visible = el => {
    if (!el || !el.getClientRects().length) return false;
    const r = el.getBoundingClientRect();
    const css = getComputedStyle(el);
    return r.width > 1 && r.height > 1 && css.visibility === 'visible' &&
      css.display !== 'none' && Number(css.opacity) > 0;
  };
  const hits = (el, x, y) => {
    const top = document.elementFromPoint(x, y);
    return !!top && (top === el || el.contains(top) ||
      (el.closest('label') && el.closest('label').contains(top)));
  };
  const aiVisible = () => {
    if (!visible(ai)) return false;
    const r = ai.getBoundingClientRect();
    return r.top >= -1 && r.bottom <= innerHeight + 1 && r.left >= -1 &&
      r.right <= innerWidth + 1 && ai.scrollWidth <= ai.clientWidth + 1 &&
      ai.scrollHeight <= ai.clientHeight + 1 &&
      hits(ai, r.left + r.width / 2, r.top + r.height / 2);
  };
  const problems = [];
  const remember = el => [el, el.scrollLeft, el.scrollTop];
  const offsets = [remember(document.scrollingElement),
    ...Array.from(document.querySelectorAll('body,body *'))
      .filter(el => el.scrollHeight > el.clientHeight + 1 ||
        el.scrollWidth > el.clientWidth + 1).map(remember)];
  const modal = Array.from(document.querySelectorAll('dialog[open],[role="dialog"],[aria-modal="true"]'))
    .filter(visible).at(-1);
  const controls = Array.from((modal || document).querySelectorAll(
    'button,a[href],input:not([type="hidden"]),textarea,select,[role="button"],' +
    '[role="checkbox"],label:has(input[type="checkbox"])'
  )).filter(el => visible(el) && !el.closest('[inert],[aria-hidden="true"]'));
  const result = {
    width: innerWidth, height: innerHeight, rootPx: parseFloat(getComputedStyle(root).fontSize),
    documentWidth: Math.max(root.scrollWidth, document.body.scrollWidth),
    aiVisible: aiVisible(), controls: controls.length, hitTests: 0, problems
  };
  try {
    for (const [index, el] of controls.entries()) {
      el.scrollIntoView({ block: 'center', inline: 'nearest', behavior: 'instant' });
      const r = el.getBoundingClientRect();
      const issue = reason => problems.push({ index, tag: el.tagName, reason });
      if (r.left < -1 || r.right > innerWidth + 1) issue('horizontal');
      if (r.top < -1 || r.bottom > innerHeight + 1) issue('vertical');
      if (el.matches('button,[role="button"]') &&
          (el.scrollWidth > el.clientWidth + 1 || el.scrollHeight > el.clientHeight + 1)) {
        issue('clipped-content');
      }
      if (!el.matches(':disabled,[aria-disabled="true"]')) {
        const probes = [[0.5, 0.5], [0.2, 0.5], [0.8, 0.5], [0.5, 0.2], [0.5, 0.8]];
        const clear = probes.every(([x, y]) => {
          result.hitTests++;
          return hits(el, r.left + r.width * x, r.top + r.height * y);
        });
        if (!clear) issue('covered');
      }
      if (!aiVisible()) result.aiVisible = false;
    }
  } finally {
    for (const [el, left, top] of offsets) {
      if (el.scrollTop !== top || el.scrollLeft !== left) {
        el.scrollTo({ left, top, behavior: 'instant' });
      }
    }
  }
  return result;
}

async function exercise(browser, options, spec, record) {
  const { origin, dir } = options;
  const { width, height, percent, flow } = spec;
  const shell = flow === 'offline-shell';
  const context = await browser.newContext({
    viewport: { width, height }, screen: { width, height }, deviceScaleFactor: 1,
    isMobile: true, hasTouch: true, locale: 'zh-CN', timezoneId: 'Asia/Shanghai',
    acceptDownloads: true, reducedMotion: 'reduce', permissions: [],
    serviceWorkers: shell ? 'allow' : 'block'
  });
  context.setDefaultTimeout(WAIT);
  let page;
  let session = '';
  let sessionToken = '';
  let created = 0;
  let unexpected = 0;
  const blockedEvents = [];
  const downloadPanels = [];
  function blocked(kind) {
    unexpected++;
    blockedEvents.push({ kind, phase: record.phase });
  }
  let pageErrors = 0;
  let consentAt = '';
  let documentNumber = 0;
  const check = (ok, name) => {
    assert.ok(ok, name);
    record.checks++;
  };
  const step = name => {
    record.phase = name;
    if (process.env.E2E_STEPS === '1') console.log(record.id + ' ' + name);
  };
  const by = id => page.getByTestId(id);
  const shown = id => by(id).waitFor({ state: 'visible' });
  const click = id => by(id).click();
  const center = id => by(id).evaluate(el => {
    el.scrollIntoView({ block: 'center', inline: 'nearest', behavior: 'instant' });
  });
  const sessionPath = () => SESSIONS + '/' + encodeURIComponent(session);
  const entry = origin + '/?source_channel=' + SOURCE;
  const isResponse = (method, pathname) => res =>
    res.request().method() === method && res.url() === origin + pathname;

  async function screenshot(label) {
    const file = record.id + '-' + label + '.png';
    // Mask accidental identifiers in a failing UI as well as in normal shots.
    const mask = [
      page.locator('[data-sensitive],input[type="password"]'),
      page.getByText(/\b[0-9a-f]{8}-[0-9a-f-]{27,}\b|\b1[3-9]\d{9}\b|(?:token|session_id)\s*[:=]/i)
    ];
    for (const secret of [session, sessionToken]) {
      if (secret) mask.push(page.getByText(secret, { exact: false }));
    }
    await page.screenshot({ path: path.join(dir, file), fullPage: false,
      animations: 'disabled', caret: 'hide', mask, timeout: WAIT });
    return file;
  }

  async function screen(name, capture = true) {
    step(name);
    await shown('ai-label');
    await page.evaluate(async () => {
      await document.fonts.ready;
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    });
    const stats = await page.evaluate(measure);
    stats.name = name;
    stats.document = documentNumber;
    stats.scale = stats.rootPx / 16;
    record.screens.push(stats);
    // Preserve visual defects while continuing the functional checks.
    const verify = (ok, label) => {
      if (ok) record.checks++;
      else record.layoutFailures.push({ screen: name, reason: label });
    };
    const count = record.layoutFailures.length;
    verify((await by('ai-label').innerText()).replace(/\s/g, '').includes('本服务由AI提供·可随时转人工'),
      'ai-label-text');
    verify(stats.aiVisible, 'ai-label-hidden');
    verify(Math.abs(stats.rootPx - 16 * percent / 100) < 0.1, 'font-scale');
    verify(stats.width === width && stats.documentWidth <= width + 1, 'page-overflow');
    verify(stats.problems.length === 0, 'control-layout');
    if (capture || record.layoutFailures.length > count) stats.file = await screenshot(name);
  }

  async function font() {
    documentNumber++;
    await page.addStyleTag({ content: 'html {font-size:' + percent + '% !important;}' });
  }

  async function progress(done) {
    await page.waitForFunction(expected => {
      const current = document.querySelector('[data-testid="progress"]');
      return current && new RegExp('(^|[^0-9])' + expected + '\\s*/\\s*7(?![0-9])')
        .test(current.textContent);
    }, done);
    await shown('progress');
  }

  async function state() {
    // Inspect the local mock independently of rendering. Never follow redirects
    // with the synthetic session token or retain the response in the report.
    const res = await context.request.get(origin + sessionPath(), {
      headers: { Authorization: 'Bearer ' + sessionToken }, maxRedirects: 0, timeout: WAIT
    });
    check(res.ok(), 'session-read');
    const result = await res.json();
    await res.dispose();
    check(result && result.session_id === session, 'session-mismatch');
    return result;
  }

  function checkProgress(value, done) {
    check(value?.done === done && value.total === 7 && Array.isArray(value.fields) &&
      value.fields.length === done && value.fields.every((key, i) => key === FIELDS[i]),
      'progress-fields');
  }

  async function start() {
    step('consent');
    check(!(await by('consent').isChecked()) && await by('start').isDisabled(), 'consent-gate');
    check(created === 0, 'created-before-consent');
    await center('start');
    await screen('consent-disabled');
    await by('consent').check();
    check(await by('start').isEnabled(), 'consent-enable');
    await screen('consent-enabled');
    step('create');
    const before = Date.now();
    const [response] = await Promise.all([
      page.waitForResponse(isResponse('POST', SESSIONS)), click('start')
    ]);
    check(response.ok(), 'create-response');
    const input = response.request().postDataJSON();
    consentAt = input.consent_at;
    check(input.consent === true && input.source_channel === SOURCE &&
      input.consent_version === VERSION, 'consent-body');
    check(typeof consentAt === 'string' && /^\d{4}-\d\d-\d\dT.*(?:Z|[+-]\d\d:\d\d)$/.test(consentAt) &&
      Date.parse(consentAt) >= before - 5000 && Date.parse(consentAt) <= Date.now() + 5000,
      'consent-iso-time');
    const issued = await response.json();
    session = issued.session_id;
    sessionToken = issued.session_token;
    check(typeof session === 'string' && /^[\w.-]+$/.test(session), 'session-missing');
    check(typeof sessionToken === 'string' && sessionToken.length > 0, 'token-missing');
    await progress(0);
    const data = await state();
    check(data.candidate?.source_channel === SOURCE && data.candidate.consent_version === VERSION &&
      Date.parse(data.candidate.consent_at) === Date.parse(consentAt), 'consent-persisted');
    record.consent = {
      version: input.consent_version, source: input.source_channel,
      submittedAtOffsetMs: Date.parse(consentAt) - before, persisted: true
    };
    await screen('chat-empty');
  }

  async function answer(index, expected) {
    step('answer-' + expected);
    if (index === 0) {
      await shown('quick-0');
      check((await by('quick-0').innerText()).includes(ANSWERS[expected - 1]), 'unexpected-option');
    }
    const [res] = await Promise.all([
      page.waitForResponse(isResponse('POST', sessionPath() + '/messages')),
      click('quick-' + index)
    ]);
    check(res.ok(), 'message-response');
    const payload = await res.json();
    if (flow === 'minor') {
      check(payload.actions?.includes('end_minor'), 'minor-action');
      return;
    }
    checkProgress(payload.progress, expected);
    record.progress.push(payload.progress.done);
    await progress(expected);
    if (expected < 7) await shown('quick-0');
    await screen('progress-' + expected, expected === 3);
  }

  async function textFallback() {
    step('voice-fallback');
    await shown('mic');
    if (await by('mic').isEnabled()) await click('mic');
    await shown('message');
    check(await by('message').isEditable(), 'text-fallback-unavailable');
    await by('message').fill(ANSWERS[0]);
    await screen('voice-fallback');
    const [res] = await Promise.all([
      page.waitForResponse(isResponse('POST', sessionPath() + '/messages')), click('send')
    ]);
    check(res.ok() && res.request().postDataJSON().text === ANSWERS[0], 'text-send');
    checkProgress((await res.json()).progress, 1);
    await progress(1);
    record.textFallbackVerified = true;
  }

  async function outage() {
    step('pre-offline');
    const before = await state();
    checkProgress(before.progress, 3);
    if (shell) {
      await page.waitForFunction(() => !!navigator.serviceWorker?.getRegistration);
      await page.waitForFunction(async () => !!(await navigator.serviceWorker.getRegistration())?.active);
      if (!await page.evaluate(() => !!navigator.serviceWorker.controller)) {
        await page.reload({ waitUntil: 'domcontentloaded' });
        await font();
        await progress(3);
      }
      await page.waitForFunction(() => !!navigator.serviceWorker.controller);
      record.shellBuild = await page.evaluate(async () =>
        (await caches.keys()).join(' ').match(/\br\d{3}-\d{2}\b/i)?.[0] ?? null);
    }
    await context.setOffline(true);
    const t0 = performance.now();
    try {
      await shown('offline');
      await progress(3);
      await screen('offline');
      if (shell) {
        step('offline-reload');
        await page.reload({ waitUntil: 'domcontentloaded' });
        await font();
        await shown('offline');
        check(!await by('quick-0').isVisible() && !await by('progress').isVisible(),
          'offline-shell-not-anonymous');
        await screen('anonymous-shell');
      }
      step('offline-hold');
      const offlineStart = await page.evaluate(() => {
        window.addEventListener('online', () => { window.__unexpectedOnline = true; }, { once: true });
        return !navigator.onLine;
      });
      check(offlineStart, 'offline-not-observed');
      for (const target of [5000, 10050]) {
        await sleep(Math.max(0, Math.ceil(t0 + target - performance.now())));
        check(await page.evaluate(() => !navigator.onLine && !window.__unexpectedOnline) &&
          await by('offline').isVisible(),
          'offline-interrupted');
        if (!shell) await progress(3);
      }
      record.offlineMs = Math.floor(performance.now() - t0);
      check(record.offlineMs >= 10000, 'offline-too-short');
    } finally {
      await context.setOffline(false);
    }
    step('online');
    await by('offline').waitFor({ state: 'hidden' });
    await progress(3);
    await shown('quick-0');
    const [restore] = await Promise.all([
      page.waitForResponse(isResponse('GET', sessionPath())),
      page.reload({ waitUntil: 'domcontentloaded' })
    ]);
    await font();
    const after = await restore.json();
    check(restore.ok() && after.session_id === session && created === 1, 'reconnect-session');
    checkProgress(after.progress, 3);
    check(FIELDS.slice(0, 3).every(k => Object.hasOwn(before.answers, k) &&
      after.answers[k] === before.answers[k]), 'reconnect-answers');
    await progress(3);
    await shown('quick-0');
    await screen('restored');
    record.sameSessionAfterReconnect = true;
  }

  async function demoCall() {
    const localButton = async () => {
      await shown('call-demo');
      const demo = by('call-demo');
      check(!await demo.evaluate(el => !!el.closest('a[href],form[action^="tel:"]')), 'real-call-link');
      await demo.click();
    };
    if (flow !== 'decline') await localButton();
    await shown('phone-card');
    await screen('phone');
    await localButton();
    await shown('call-status');
    check((await by('call-status').innerText()).trim(), 'call-status-empty');
    check(new URL(page.url()).origin === origin && context.pages().length === 1, 'call-not-local');
    await screen('call-status');
    await click('back');
  }

  async function policy(expected = 7, name = 'policy') {
    step(name + '-request');
    const [res] = await Promise.all([
      page.waitForResponse(isResponse('POST', sessionPath() + '/messages')), click('policy')
    ]);
    check(res.ok(), 'policy-response');
    const message = await res.json();
    checkProgress(message.progress, expected);
    check(!!message.policy, 'missing-policy');
    const card = by('policy-card').last();
    await card.waitFor({ state: 'visible' });
    const source = card.locator('.policy-source');
    const disclaimer = card.locator('.disclaimer');
    check(message.policy.source && await source.isVisible() &&
      (await source.innerText()).includes(message.policy.source), 'policy-citation');
    check(message.policy.disclaimer && await disclaimer.isVisible() &&
      (await disclaimer.innerText()).includes(message.policy.disclaimer), 'policy-disclaimer');
    record.policyVerified = true;
    await screen(name);
  }

  async function book(index) {
    step('select-station-' + index);
    await shown('station-' + index);
    const text = await by('station-' + index).innerText();
    check(text.includes('公里') && text.includes('在招'), 'station-details');
    await screen('stations-' + index);
    await click('station-' + index);
    await shown('slot-' + index);
    await click('slot-' + index);
    await shown('book');
    await screen('slot-' + index);
    await click('book');
    await shown('result');
    await screen(index ? 'rescheduled' : 'booked');
    const { booking } = await state();
    check(booking?.status === 'booked' && booking.station_id &&
      Number.isFinite(Date.parse(booking.slot_start)), 'booking-state');
    return booking;
  }

  async function appointment() {
    const original = await book(0);
    step('navigation');
    await click('route');
    await shown('route-card');
    await screen('directions');
    await click('back');
    await shown('result');
    await demoCall();
    await shown('result');
    step('change');
    await click('change');
    const revised = await book(1);
    record.rescheduled = {
      stationChanged: revised.station_id !== original.station_id,
      timeChanged: revised.slot_start !== original.slot_start
    };
    check(record.rescheduled.stationChanged || record.rescheduled.timeChanged, 'booking-unchanged');
    step('cancel');
    await click('cancel');
    await shown('confirm-cancel');
    await screen('confirm-cancel');
    await click('confirm-cancel');
    await shown('station-0');
    const data = await state();
    checkProgress(data.progress, 7);
    check(data.booking === null, 'not-cancelled');
    await screen('cancelled');
    record.bookingVerified = true;
  }

  async function copy() {
    const current = await state();
    step('download');
    const [file] = await Promise.all([page.waitForEvent('download'), click('download')]);
    try {
      check(/\.json$/i.test(file.suggestedFilename()), 'download-extension');
      const stream = await file.createReadStream();
      const chunks = [];
      let size = 0;
      for await (const chunk of stream) {
        size += chunk.length;
        check(size <= 1024 * 1024, 'download-size');
        chunks.push(chunk);
      }
      const obj = JSON.parse(Buffer.concat(chunks).toString('utf8').replace(/^\uFEFF/, ''));
      check(obj.consent_version === VERSION && Date.parse(obj.consent_at) === Date.parse(consentAt) &&
        Object.hasOwn(obj, 'booking'), 'download-metadata');
      check(obj.candidate?.job_type === 'parttime' && obj.candidate.source_channel === SOURCE &&
        obj.candidate.id === current.candidate.id && current.booking === null && obj.booking === null &&
        FIELDS.every(k => Object.hasOwn(obj.candidate, k) &&
          obj.candidate[k] === current.candidate[k]), 'download-candidate');
      check(!Object.hasOwn(obj, 'session_id') && !Object.hasOwn(obj, 'session_token') &&
        !JSON.stringify(obj).includes(sessionToken),
        'download-session-secret');
      record.downloadVerified = true;
    } finally {
      await file.delete();
      await Promise.all(downloadPanels);
    }
  }

  async function rights() {
    step('privacy');
    await click('privacy');
    await shown('my-info');
    await screen('my-info');
    check((await by('my-info').innerText()).includes('全职'), 'job-not-displayed');
    await click('edit-job_type');
    await shown('choice-1');
    await screen('edit-job');
    await click('choice-1');
    await shown('my-info');
    await page.waitForFunction(() =>
      document.querySelector('[data-testid="my-info"]')?.textContent.includes('兼职'));
    check((await state()).candidate.job_type === 'parttime', 'edit-not-saved');
    await center('edit-job_type');
    await screen('corrected');
    await copy();
    step('withdraw');
    await click('withdraw');
    await shown('confirm-delete');
    await screen('confirm-delete');
    await click('confirm-delete');
    await shown('withdrawn');
    await screen('withdrawn');
    // Empty context at creation: every storage item belongs to the test app.
    const cleared = await page.evaluate(async () => ({
      local: localStorage.length, session: sessionStorage.length,
      indexedDB: typeof indexedDB.databases === 'function' ? (await indexedDB.databases()).length : 0,
      caches: 'caches' in window ? (await caches.keys()).length : 0
    }));
    cleared.cookies = (await context.cookies(origin)).length;
    record.remainingStores = cleared;
    check(Object.values(cleared).every(n => n === 0), 'frontend-not-cleared');
    step('home');
    await click('home');
    await shown('consent');
    await page.reload({ waitUntil: 'domcontentloaded' });
    await font();
    await shown('consent');
    check(!await by('consent').isChecked() && await by('start').isDisabled() &&
      !await by('progress').isVisible() && created === 1, 'withdrawn-restored');
    await screen('clean-entry', false);
    record.withdrawalVerified = true;
  }

  async function runFlow() {
    step('entry');
    await page.goto(entry, { waitUntil: 'domcontentloaded' });
    await font();
    await shown('consent');
    await screen('consent');
    if (flow === 'decline') {
      check(await by('start').isDisabled(), 'start-without-consent');
      await click('decline');
      await demoCall();
      await shown('consent');
      await screen('decline-return', false);
      check(created === 0 && await by('start').isDisabled(), 'decline-created-session');
      record.declineExitVerified = true;
      return;
    }
    await start();
    if (flow === 'minor') {
      await answer(2, 0);
      await shown('minor');
      await screen('minor');
      for (const id of ['quick-0', 'message', 'send', 'station-0', 'book']) {
        check(!await by(id).isVisible() || await by(id).isDisabled(), 'minor-can-proceed');
      }
      record.underageStopped = true;
      return;
    }
    if (flow === 'handoff') {
      await textFallback();
      for (const n of [1, 2]) {
        await policy(1, 'policy-during-question-' + n);
        await progress(1);
        await shown('quick-0');
        check((await by('quick-0').innerText()).includes(ANSWERS[1]), 'policy-lost-question');
      }
      record.repeatedPolicyPreservedQuestion = true;
      step('handoff');
      await click('agent');
      await shown('handoff');
      await screen('handoff');
      check((await state()).candidate.status === 'handoff', 'handoff-not-saved');
      await click('resume');
      await progress(1);
      await shown('quick-0');
      await screen('resume');
      checkProgress((await state()).progress, 1);
      record.handoffResumed = true;
      return;
    }
    for (let i = 1; i <= 7; i++) {
      await answer(0, i);
      if (i === 3 && (shell || (width === 390 && percent === 150))) {
        await outage();
      }
    }
    const complete = await state();
    checkProgress(complete.progress, 7);
    check(FIELDS.every((key, i) => complete.answers[key] === ANSWERS[i]) &&
      complete.candidate.job_type === 'fulltime', 'seven-answers');
    await policy();
    await appointment();
    await rights();
  }

  try {
    if (flow === 'handoff') {
      // Reproduce a browser without speech support, without microphone access.
      await context.addInitScript(() => {
        for (const key of ['SpeechRecognition', 'webkitSpeechRecognition']) {
          Object.defineProperty(window, key, { value: undefined, configurable: true });
        }
      });
    }
    // App assets and APIs are same-origin only. Even accidental third-party
    // requests and additional tabs count as failures.
    await context.route('**/*', route => {
      const url = new URL(route.request().url());
      if (url.origin !== origin || !['http:', 'https:'].includes(url.protocol) ||
          url.username || url.password) {
        const category = ['http:', 'https:', 'blob:', 'data:', 'file:'].includes(url.protocol)
          ? url.protocol.slice(0, -1) : 'other';
        blocked('request-' + category + (url.origin === origin ? '-local' : '-outside'));
        return route.abort('blockedbyclient');
      }
      return route.continue();
    });
    if (context.routeWebSocket) {
      await context.routeWebSocket(/.*/, ws => {
        blocked('socket');
        return ws.close();
      });
    }
    context.on('request', req => {
      if (req.method() === 'POST' && req.url() === origin + SESSIONS) created++;
    });
    page = await context.newPage();
    context.on('page', extra => {
      // Edge first reports an empty URL for its native downloads panel.
      // Permit exactly one verified internal panel during the JSON export.
      const internal = 'edge://downloads-hub/';
      if (record.phase !== 'download' || downloadPanels.length ||
          (extra.url() !== '' && extra.url() !== internal)) {
        blocked('additional-page');
        return extra.close().catch(() => {});
      }
      downloadPanels.push(extra.waitForURL(url => url.href === internal,
        { waitUntil: 'commit', timeout: 3000 })
        .then(() => { record.browserDownloadsPanel = true; })
        .catch(() => blocked('unverified-page'))
        .finally(() => {
          // Edge's internal panel may keep the close promise pending until
          // the context itself exits. The test owns and closes that context.
          extra.close().catch(() => {});
        }));
    });
    page.on('pageerror', () => { pageErrors++; });
    await runFlow();
    await Promise.all(downloadPanels);
    check(!downloadPanels.length || record.downloadVerified, 'panel-without-verified-copy');
    check(created === (flow === 'decline' ? 0 : 1), 'creation-count');
    check(unexpected === 0, 'nonlocal-request-or-popup');
    check(pageErrors === 0, 'unhandled-page-error');
    if (record.layoutFailures.length) {
      const first = record.layoutFailures[0];
      step(first.screen);
      check(false, first.reason);
    }
    step('complete');
  } catch (error) {
    if (page && !page.isClosed() && page.url().startsWith(origin + '/')) {
      record.failureScreenshot = record.screens.find(s => s.name === record.phase)?.file ||
        await screenshot('failure').catch(() => null);
    }
    throw error;
  } finally {
    record.unexpectedRequestsOrPopups = unexpected;
    record.blockedEvents = blockedEvents;
    record.unhandledPageErrors = pageErrors;
    record.sessionCreations = created;
    await context.close();
  }
}

function reason(error) {
  if (error instanceof assert.AssertionError && /^[a-z0-9-]{1,64}$/.test(error.message)) {
    return error.message;
  }
  if (error?.name === 'TimeoutError') return 'timeout';
  if (error instanceof SyntaxError) return 'invalid-json';
  return 'browser-or-app-error';
}

async function main() {
  const opts = settings(process.argv.slice(2));
  const { chromium } = require('playwright');
  await fs.mkdir(opts.dir, { recursive: true });
  opts.dir = await fs.mkdtemp(path.join(opts.dir, 'run-'));
  const report = { cases: [], status: 'running', offlineShell: opts.offlineShell };
  const save = () => fs.writeFile(path.join(opts.dir, 'report.json'),
    JSON.stringify(report, null, 2) + '\n', 'utf8');
  await save();
  let browser;
  try {
    browser = await chromium.launch({
      headless: true, executablePath: process.env.BROWSER_PATH || undefined,
      args: [
        '--disable-background-networking', '--disable-component-update', '--disable-sync',
        '--no-first-run', '--disable-default-apps', '--disable-quic',
        '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1, EXCLUDE [::1]',
        '--proxy-server=http://127.0.0.1:9', '--proxy-bypass-list=127.0.0.1;localhost;[::1]'
      ]
    });
    const cases = VIEWPORTS.flatMap(([width, height]) =>
      [100, 150].map(percent => ({ flow: 'full', width, height, percent })));
    const extras = ['decline', 'minor', 'handoff'];
    if (opts.offlineShell) extras.push('offline-shell');
    for (const flow of extras) cases.push({ flow, width: 390, height: 844, percent: 150 });
    for (const spec of cases) {
      const id = [spec.flow, spec.width, spec.percent].join('-');
      const record = { id, ...spec, phase: 'context', checks: 0,
        screens: [], layoutFailures: [], progress: [] };
      report.cases.push(record);
      try {
        await exercise(browser, opts, spec, record);
        record.status = 'passed';
      } catch (error) {
        record.status = 'failed';
        record.reason = reason(error);
      }
      console.log([id, record.status, record.phase, record.reason || ''].join(' ').trim());
      await save();
    }
    report.passed = report.cases.filter(c => c.status === 'passed').length;
    report.status = report.passed === cases.length ? 'passed' : 'failed';
    if (report.status === 'failed') process.exitCode = 1;
    console.log(report.passed + '/' + cases.length + ' ' + path.basename(opts.dir) + '/report.json');
  } catch (error) {
    report.status = 'failed';
    report.reason = browser ? 'runner-error' : 'browser-launch';
    throw error;
  } finally {
    await save();
    if (browser) await browser.close();
  }
}

main().catch(error => {
  const code = ['usage', 'loopback-required'].includes(error.message)
    ? error.message : error.code === 'MODULE_NOT_FOUND' ? 'playwright-required' : 'runner-error';
  console.error(code + ' | node tests/e2e/run.cjs --output DIR [--offline-shell]');
  process.exitCode = 1;
});
