'use strict';
// Optional synthetic cold-start check (Chromium, local server, CDP).
// Independent browser contexts. No accounts, external requests or real devices.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
async function main() {
  const url = new URL(process.env.BASE_URL || 'http://127.0.0.1:8765');
  assert(['127.0.0.1','localhost','[::1]'].includes(url.hostname));
  assert(['http:','https:'].includes(url.protocol));
  assert(!url.username && !url.password);
  const conditions = {offline:false,latency:125,downloadThroughput:4e6/8,
    uploadThroughput:1e6/8,connectionType:'cellular4g'};
  const cpu = 4;
  const rows = [];
  const browser = await chromium.launch({
    executablePath:process.env.BROWSER_PATH || undefined,headless:true,
    args:['--disable-background-networking','--disable-sync','--no-first-run','--disable-extensions']
  });
  try {
    for (const [width,height] of [[375,812],[390,844],[414,896]]) for(let run=1;run<=3;run++){
      const context = await browser.newContext({
        viewport:{width,height}, isMobile:true, hasTouch:true, deviceScaleFactor:2, locale:'zh-CN'
      });
      const page = await context.newPage();
      const errors = [];
      page.on('pageerror', () => errors.push('script'));
      page.on('request', req => {
        const u = new URL(req.url());
        if(u.origin !== url.origin || u.pathname.startsWith('/api/')) errors.push('unexpected-request');
      });
      const cdp = await context.newCDPSession(page);
      await cdp.send('Network.enable');
      await cdp.send('Network.setCacheDisabled',{cacheDisabled:true});
      await cdp.send('Network.emulateNetworkConditions',conditions);
      await cdp.send('Emulation.setCPUThrottlingRate',{rate:cpu});
      await page.addInitScript(() => {
        window.firstReady = new Promise(resolve => {
          const observer = new MutationObserver(async () => {
            const c = document.querySelector('[data-testid="consent"]');
            const art = document.querySelector('.hero img');
            if(!c || !art || !document.querySelector('[data-testid="ai-label"]')) return;
            observer.disconnect();
            await art.decode();
            await new Promise(requestAnimationFrame);
            await new Promise(requestAnimationFrame);
            const b = document.querySelector('[data-testid="start"]');
            resolve({readyMs:Math.ceil(performance.now()), gated:!c.checked && b.disabled,
              inView:b.getBoundingClientRect().bottom <= innerHeight,
              art:art.naturalWidth > 0, noOverflow:document.documentElement.scrollWidth <= innerWidth});
          });
          observer.observe(document, {subtree:true,childList:true});
        });
      });
      await page.goto(url.origin + '/?source_channel=field-qr',{waitUntil:'load',timeout:15000});
      const sample = await page.evaluate(async () => {
        const a = await Promise.race([window.firstReady, new Promise((_,reject) =>
          setTimeout(() => reject(new Error('shell-timeout')), 6000))]);
        const paint = performance.getEntriesByName('first-contentful-paint')[0];
        return {...a, fcpMs:paint ? Math.ceil(paint.startTime) : null};
      });
      rows.push({width,height,run,...sample,errors});
      await context.close();
    }
    const summary = {
      method:'Local Chromium CDP simulation only. Navigation to consent rendered, hero decoded and two animation frames.',
      browser:browser.version(), conditions, cpuThrottle:cpu, cold:true, budgetMs:2000,
      worstMs:Math.max(...rows.map(r=>r.readyMs)), medianMs:rows.map(r=>r.readyMs).sort((a,b)=>a-b)[4],
      passed:rows.every(r=>r.readyMs<=2000 && r.inView && r.gated && r.art && r.noOverflow && !r.errors.length),
      rows
    };
    if(process.argv[2]){
      const dest=path.resolve(process.argv[2]);
      await fs.mkdir(path.dirname(dest),{recursive:true});
      await fs.writeFile(dest, JSON.stringify(summary,null,2)+'\n',{flag:'wx'});
    }
    console.log(JSON.stringify({samples:rows.length,medianMs:summary.medianMs,
      worstMs:summary.worstMs,passed:summary.passed}));
    if (!summary.passed) process.exitCode=1;
  } finally { await browser.close(); }
}
main().catch(e => {console.error('Cold-start test failed:',e.name); process.exitCode=1;});
