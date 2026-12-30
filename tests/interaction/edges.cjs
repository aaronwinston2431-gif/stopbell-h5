'use strict';
// Additional client checks. Never touch an existing browser profile or a microphone.
const assert = require('node:assert/strict');
const {chromium} = require('playwright');
async function main(){
  const base = new URL(process.env.BASE_URL || 'http://127.0.0.1:8765');
  assert(['http:', 'https:'].includes(base.protocol));
  assert(['127.0.0.1','[::1]','localhost'].includes(base.hostname));
  assert(!base.username && !base.password);
  const browser = await chromium.launch({headless:true,executablePath:process.env.BROWSER_PATH || undefined,
    args:['--disable-background-networking','--disable-sync','--no-first-run','--disable-extensions']});
  try {
    const ctx=await browser.newContext({serviceWorkers:'block',viewport:{width:390,height:844}});
    const page=await ctx.newPage();
    const errors=[];
    page.on('pageerror',()=>errors.push('runtime'));
    await page.addInitScript(() => {
      class LocalStub {
        get processLocally(){return this.local;}
        set processLocally(value){this.local=value;}
        static async available(options){
          if (options.processLocally !== true || options.langs[0] !== 'zh-CN') throw Error('cloud mode');
          return 'available';
        }
        start() {
          if (!this.processLocally || this.lang!=='zh-CN') throw Error('not local');
          this.onresult({results:[[{transcript:'兼职。'}]]});
          this.onend();
        }
        abort(){}
      }
      Object.defineProperty(window,'SpeechRecognition',{value:LocalStub,configurable:true});
    });
    const ui=k=>page.getByTestId(k);
    const press=k=>ui(k).click({timeout:5000});
    const wait=k=>ui(k).waitFor({state:'visible',timeout:5000});
    const count=n=>page.waitForFunction(n=>{
      const e=document.querySelector('[data-testid=progress]');
      return e && e.textContent.includes(n+'/7') && !document.querySelector('[aria-busy=true]');
    },n,{timeout:5000});
    let messages=0, key, replay=false, discarded=false;
    await ctx.route('**/*',async route=>{
      const req=route.request(),uri=new URL(req.url());
      if (uri.origin!==base.origin){errors.push('external');return route.abort();}
      if (uri.pathname.endsWith('/messages')) {
        messages++;
        if (!discarded) {
          const reply=await route.fetch();
          assert(reply.ok());
          key=req.headers()['idempotency-key'];
          discarded=true;
          return route.abort('failed');
        }
        if(!replay) {
          if(!key || req.headers()['idempotency-key']!==key) errors.push('changed-key');
          replay=true;key=null;
        }
      }
      return route.continue();
    });
    await page.goto(base.origin+'/?source_channel=qa-isolated');
    await ui('consent').check(); await press('start'); await count(0);
    await ui('message').fill('非演示内容'); await press('send');
    await page.getByRole('alert').waitFor({timeout:4000});
    assert.equal(messages,0);
    await press('quick-0'); await wait('retry');
    await press('retry'); await count(1);
    assert(replay && messages===2);
    console.log('PASS  blocked arbitrary text; same-key retry after lost committed reply');
    await press('quick-0'); await count(2);
    const question=await page.locator('h1').innerText();
    for (const [i,k] of ['装备','薪资','保险','押金'].entries()){
      await press('topic-'+(i+1));
      await wait('policy-card'); await count(2);
      assert((await ui('policy-card').innerText()).includes(k==='保险'?'保障':k==='押金'?'费用':k));
      assert.equal(await page.locator('h1').innerText(),question);
    }
    console.log('PASS  four policy interruptions without advancing or losing the question');
    const before=messages;
    await press('mic');
    await page.waitForFunction(()=>document.querySelector('[data-testid=message]').value==='兼职',null,{timeout:3500});
    assert.equal(messages,before);
    await press('send'); await count(3);
    console.log('PASS  stubbed on-device dictation requires explicit text confirmation');
    // Duplicate the opaque session pair into a second tab inside this one disposable context.
    const other=await ctx.newPage();
    await other.goto(base.origin+'/');
    const pair=await page.evaluate(()=>sessionStorage.getItem('stopbell.demo.session.v1'));
    assert(pair);
    await other.evaluate(v=>sessionStorage.setItem('stopbell.demo.session.v1',v),pair);
    await other.reload();
    await other.getByTestId('progress').waitFor({timeout:4500});
    await press('privacy'); await press('withdraw'); await press('confirm-delete'); await wait('withdrawn');
    await other.getByTestId('expired').waitFor({timeout:4000});
    for(const tab of [page,other]) assert(await tab.evaluate(()=>!sessionStorage.length && !localStorage.length));
    assert(!errors.length);
    console.log('PASS  cross-tab deletion; both tabs cleared');
    await ctx.close();
  } finally {await browser.close();}
}
main().catch(error=>{console.error('Interaction checks failed:',error.name);process.exitCode=1;});
