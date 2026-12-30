/* Stopbell – applicant UI. React production UMD is pinned and served locally. */
(() => {
  'use strict';
  const h = React.createElement;
  const {useState, useRef, useEffect, useLayoutEffect} = React;
  const api = window.Stopbell;
  const fields = {
    birth_ym: ['出生年月', '1998-06', '2002-09', '2012-03'],
    area_text: ['意向街道', '晴湾街道', '沐光街道', '澄溪街道'],
    job_type: ['工作类型', '全职', '兼职', '暂未确定'],
    has_ebike: ['电动车', '有车', '没车', '还没想好'],
    start_text: ['开始时间', '明天', '一周内', '下月'],
    experience_text: ['配送经验', '第一次', '半年以内', '半年以上'],
    health_cert: ['健康证', '已持有', '办理中', '暂无', '不确定']
  };
  const policies = ['政策', '装备', '薪资', '保险', '押金'];
  const paths = {
    person:'M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0M4 21v-1a8 6 0 0 1 16 0v1',
    help:'M3 14v-3a9 9 0 0 1 18 0v4a6 6 0 0 1-6 6h-3M3 11h4v7H5q-2 0-2-2ZM21 11h-4v7h2q2 0 2-2Z',
    arrow:'M4 12h16m-6-6 6 6-6 6', back:'M20 12H4m6-6-6 6 6 6',
    check:'m5 12 4 4L19 6', time:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2',
    map:'m3 6 6-3 6 3 6-3v15l-6 3-6-3-6 3ZM9 3v15M15 6v15',
    pin:'M20 10q0 5-8 12Q4 15 4 10a8 8 0 1 1 16 0ZM15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
    mic:'M9 6a3 3 0 1 1 6 0v5a3 3 0 1 1-6 0ZM5 10v1a7 7 0 0 0 14 0v-1M12 18v4M9 22h6',
    phone:'M4 3h4l2 5-2 2q1.5 4 6 6l2-2 5 2v4q0 1-2 1C11 20 4 13 3 5q0-2 1-2Z',
    guard:'m12 2 8 3v6q0 7-8 11-8-4-8-11V5Zm-4 9 3 3 5-6',
    edit:'m5 15 11-11 4 4L9 19l-6 2Zm9-9 4 4', book:'M3 4q5-2 9 1 4-3 9-1v15q-5-2-9 1-4-3-9-1ZM12 5v15',
    save:'M3 15v5h18v-5M12 3v12m-5-5 5 5 5-5',
    offline:'m3 3 18 18M9 5a17 17 0 0 1 13 3M2 8a16 16 0 0 1 4-2m7 4q4 0 6 2M5 12q2-2 5-2m-2 6q3-3 7 0m-3 4h.1'
  };
  const icon = k => h('svg', {viewBox:'0 0 24 24', fill:'none', stroke:'currentColor',
    strokeWidth:1.85, strokeLinecap:'round', strokeLinejoin:'round', className:'ic',
    'aria-hidden':true}, h('path', {d:paths[k]}));
  const qa = id => ({'data-testid':id});
  const div = (className, ...inside) => h('div', {className}, ...inside);
  const p = (body, className) => h('p', {className}, body);
  const tag = text => h('span', {className:'tag'}, text);
  const strong = text => h('strong', null, text);
  const title = (name, sub) => div('title', h('h1', null, name), sub && p(sub));
  const logo = size => h('img', {width:size, height:size, src:'bell.svg', alt:''});
  const panel = (id, ...body) => h('section', {...qa(id), className:'panel'}, ...body);
  const time = iso => new Intl.DateTimeFormat('zh-CN', {timeZone:'Asia/Shanghai',
    month:'numeric', day:'numeric', hour:'2-digit', minute:'2-digit', hourCycle:'h23'}).format(new Date(iso));
  function Clip({entries}) {
    return h('dl', {className:'facts'}, entries.map(([key, value]) =>
      h('div', {key}, h('dt', null, key), h('dd', null, value))));
  }
  function Progress({snapshot}) {
    const {done, total, fields:known} = snapshot.progress;
    return h('section', {...qa('progress'), className:'progress'},
      div('spread', strong('报名进度'), h('b', null, done + '/' + total)),
      h('progress', {max:total, value:done, 'aria-label':'已收集项数'}),
      known.length ? div('known', known.map(k => h('span', {key:k}, icon('check'), fields[k][0]))) :
        p('每次只回答一项，随时可以更正。', 'fine'));
  }
  function App() {
    const [state, update] = useState(null);
    const [page, display] = useState(api.active() ? 'loading' : 'welcome');
    const [consent, agree] = useState(false);
    const [busy, pending] = useState(false);
    const [offline, disarm] = useState(!navigator.onLine);
    const [error, alert] = useState('');
    const [hint, say] = useState('');
    const [draft, type] = useState('');
    const [echo, reflect] = useState('');
    const [field, edit] = useState('');
    const [place, choose] = useState('');
    const [slot, select] = useState('');
    const [returnPage, remember] = useState('welcome');
    const [callFor, connect] = useState(null);
    const [recording, listen] = useState(false);
    const current = useRef(null);
    const retry = useRef(null);
    const input = useRef(null);
    const recordingRef = useRef(null);
    const view = useRef(page);
    const version = useRef(0);
    const main = useRef(null);
    const prevPage = useRef(page);
    const isMinor = state?.actions.includes('end_minor');
    const human = state?.actions.includes('handoff');
    const booked = state?.booking;
    const station = state?.stations.find(s => s.id === place);
    const target = state?.stations.find(s => s.id === booked?.station_id);
    const route = data => data.actions.includes('end_minor') ? 'minor'
      : data.actions.includes('handoff') ? 'handoff'
      : data.booking ? 'result' : data.actions.includes('show_stations') ? 'stations' : 'chat';
    function stopAudio() {
      version.current++;
      if (recordingRef.current) recordingRef.current();
      recordingRef.current = null;
      listen(false);
    }
    function go(where) {
      stopAudio();
      if (!current.current) retry.current = null;
      alert('');
      say('');
      type('');
      view.current = where;
      display(where);
    }
    function navigateBack() { go(state ? route(state) : 'welcome'); }
    function openInfo() {
      if (view.current === 'info' || view.current === 'notice') return navigateBack();
      go(state ? 'info' : 'notice');
    }
    function call(person) {
      remember(view.current);
      connect(person);
      go('phone');
    }
    async function reset(reason) {
      current.current = null;
      retry.current = null;
      pending(false);
      go(reason);
      agree(false);
      reflect('');
      update(null);
      edit('');
      choose('');
      select('');
      remember('welcome');
      connect(null);
      await api.erase(reason === 'withdrawn');
    }
    function apply(data, where) {
      update(data);
      go(where || route(data));
    }
    async function run(command, receive) {
      if (current.current) return;
      const token = {};
      current.current = token;
      retry.current = null;
      stopAudio();
      pending(true);
      alert('');
      say('');
      try {
        const data = await command();
        if (current.current === token) await receive(data);
      } catch (err) {
        if (current.current !== token) return;
        if ([401, 403, 404, 410].includes(err.status)) {
          await reset('expired');
        } else if (err.status === 409 && api.active() && err.code !== 'HANDOFF') {
          try {
            const actual = await api.request('GET','')();
            if (current.current === token) {
              apply(actual);
              say(err.message + ' 已更新当前信息。');
            }
          } catch (_) {
            retry.current = () => restore();
            alert('状态已变动，请重新读取。');
          }
        } else if (!err.status || err.status >= 500 || err.status === 429) {
          retry.current = () => run(command, receive);
          alert('连接中断，操作尚未确认。可在联网后重试。');
          disarm(!navigator.onLine);
        } else alert(err.message);
      } finally {
        if (current.current === token) {
          current.current = null;
          pending(false);
        }
      }
    }
    function restore() {
      if (api.active()) run(api.request('GET',''), data => {
        const keep = view.current === 'info' ? 'info' : null;
        apply(data, keep);
      });
    }
    useEffect(() => {
      api.prepareShell();
      if (api.active() && navigator.onLine) restore();
      const lost = () => { disarm(true); stopAudio(); };
      const back = () => {
        disarm(false);
        if (retry.current) retry.current();
        else if (!current.current && api.active()) restore();
      };
      const handleCache = e => { if (e.persisted && navigator.onLine) back(); };
      window.addEventListener('online', back);
      window.addEventListener('offline', lost);
      window.addEventListener('pageshow', handleCache);
      const release = api.watchDeletion(() => reset('expired'));
      return () => {
        window.removeEventListener('online', back);
        window.removeEventListener('offline', lost);
        window.removeEventListener('pageshow', handleCache);
        release();
      };
    }, []);
    useLayoutEffect(() => {
      if (prevPage.current !== page) {
        window.scrollTo(0, 0);
        main.current?.focus({preventScroll:true});
        prevPage.current = page;
      }
    }, [page]);
    function answer(text) {
      if (!state || busy || !text) return;
      const topic = policies.find(k => text.includes(k));
      // Only built-in data and topics ever leave the text box.
      const words = /^(?:(?:请问|我想|想|一下|咨询|问问|问|看看|了解|关于|的|说说|查看|有什么|有|需要|要|交|多少|吗|呢|怎么|算|领|办|收|和|与|配送|站点|什么|样|是|哪些|问答|说明|介绍|相关|发放|计算|待遇|费用|规则|配送员|骑手|政策|装备|薪资|保险|押金|[，。！？ ?!]))+$/;
      const safe = state.quick_replies.includes(text) || ['转人工','继续报名'].includes(text)
        ? text : topic && text.length <= 24 && words.test(text) ? topic : '';
      if (!safe) {
        alert('请使用本题的演示选项，或输入“保险”“装备”等主题。无需填写真实资料。');
        return;
      }
      run(api.request('POST','/messages',{text:safe}), data => {
        reflect(safe);
        // A policy interruption must not replace the pending question, even twice in a row.
        const next = data.policy ? {...data, reply:state.reply} : data;
        apply(next, data.policy && view.current === 'stations' ? 'stations' : null);
      });
    }
    function voice() {
      if (recording) return stopAudio();
      stopAudio();
      const id = version.current;
      const valid = () => id === version.current && view.current === 'chat';
      listen(true);
      say('只用本机中文识别。请说出本题示例，识别后仍需确认。');
      api.recognize(text => {
        if (!valid()) return;
        stopAudio();
        type(text.trim().replace(/[。！？，.!?]+$/g, '').slice(0,24));
        say('请核对识别文字，再点发送。');
        input.current?.focus();
      }, () => {
        if (!valid()) return;
        stopAudio();
        say('本机语音暂不可用。请改用键盘或点选上方示例。');
        input.current?.focus();
      }, cancel => {
        if (!valid()) return false;
        recordingRef.current = cancel;
      });
    }
    const btn = (id, label, click, cls = 'secondary', glyph, disabled = false, options = {}) =>
      h('button', {type:'button', ...qa(id), key:id, className:cls, onClick:click,
        disabled:busy || disabled, ...options}, glyph && icon(glyph), h('span', null, label));
    const back = (where, label = '返回') => btn('back', label, where ? () => go(where) : navigateBack,'text','back');
    const line = (heading, body) => div('notice-row', strong(heading), p(body));
    const toHuman = () => {
      if (!state || isMinor) call(null);
      else if (human) go('handoff');
      else answer('转人工');
    };
    const header = h('header', null,
      h('div', {...qa('ai-label'), className:'topline'}, '本服务由 AI 提供 · 可随时转人工'),
      div('nav', div('brand', logo(30), strong('风铃到站')),
        div('tools', btn('agent','转人工',toHuman,'link','help',!!state && offline && !human && !isMinor),
          btn('privacy','我的',openInfo,'link','person'))),
      offline && h('div', {...qa('offline'),className:'offline',role:'status'},
        icon('offline'), '当前离线，联网后自动恢复进度'));
    const safety = div('notice',
      line('用途','仅模拟骑手报名和预约，由工作人员确认后续安排。'),
      line('范围','记录示例出生年月、意向街道、工作类型、用车、开工时间、经验和健康证状态，以及渠道、授权和预约。不收姓名、电话、证件或精确位置。'),
      line('保存','仅在本地服务中保留，最长 30 天，服务重启即清空。'),
      line('权利','在“我的”中查看、更正、下载或撤回删除。可随时转人工。'));
    const information = () => panel('my-info',
      title('我的信息', '仅供体验。更正后可立即查看结果。'),
      h(Progress,{snapshot:state}),
      div('info-list', Object.entries(fields).map(([k,values]) =>
        h('div',{key:k, className:'info-row'}, div('', p(values[0],'fine'), strong(state.answers[k] || '待填写')),
          state.answers[k] && !isMinor && btn('edit-'+k,'更正',() => {
            edit(k); go('edit');
          },'text','edit',offline,{'aria-label':'更正'+values[0]})))),
      h(Clip,{entries:[['授权版本',state.candidate.consent_version],
        ['同意时间', time(state.candidate.consent_at)], ['保留至', time(state.candidate.retention_until)],
        ['预约',booked ? target.name+' · '+time(booked.slot_start) : '暂无']]}),
      btn('download','下载信息副本',() => run(api.request('GET','/export'), data => {
        api.copy(data); say('已请求下载 JSON 副本。请妥善保管已保存的文件。');
      }),'secondary wide','save',offline),
      btn('withdraw','撤回授权并删除',() => go('delete'),'danger soft wide'),
      back(null, '返回当前进度'));
    const policyCard = state?.policy && h('article', {...qa('policy-card'), className:'policy'},
      div('row',icon('book'), strong(state.policy.title)), p(state.policy.body),
      p('出处 · ' + state.policy.source, 'policy-source'), p(state.policy.disclaimer,'disclaimer'));
    const faq = () => div('topics', policies.map((k,i) => btn(i?'topic-'+i:'policy',
      i?k:'问政策',() => answer(k),'chip',i?null:'book',offline)));
    const demoCall = who => btn('call-demo',who?'拨打站长虚拟号':'电话咨询演示',
      () => call(who),'secondary wide','phone');
    function body() {
      if (page === 'welcome') return div('welcome',
        div('hero', h('img',{src:'ride.svg',alt:'骑手正驶过晴湾的林荫道',width:640,height:316}),
          div('hero-caption', h('span', null,'晴湾 · 体验站'), h('h1',null,'骑手报名'))),
        div('welcome-box',
          div('spread', h('h2', null, '报名须知'), tag('合成资料演示')),
          safety,
          h('label',{className:'consent'},
            h('input',{...qa('consent'),type:'checkbox',checked:consent,
              disabled:busy,onChange:e => agree(e.target.checked)}),
            h('span',null,'我已阅读并同意以上说明', h('small',null,' · demo-1'))),
          btn('start','同意并开始',() => {
            api.prepareShell();
            run(api.open(), data => apply(data));
          }, 'primary wide next','arrow',!consent || offline),
          btn('decline','暂不同意，电话咨询',() => { agree(false); call(null); },'text wide','phone')));
      if (page === 'loading') return panel('loading', logo(56), title('正在恢复报名',offline?'连接网络后，会自动读取原来的进度。':'请稍等片刻。'));
      if (page === 'notice') return panel('notice', title('资料使用说明'), safety,
        p('同意前不会建立报名档案。设备仅缓存公开页面，登录凭据限本标签会话。','fine'), back('welcome'));
      if (page === 'phone') return panel('phone-card', div('badge',icon('phone')),
        title(callFor ? callFor.name+' · 站长' : '人工咨询', '这是本地电话演示，无需填写号码，也不会实际拨出。'),
        div('number',callFor?.virtual_phone || '000-0000-0100'),
        hint && h('p',{...qa('call-status'),className:'note',role:'status'},hint),
        btn('call-demo','模拟接听',() => say('已模拟接通，可咨询岗位、时间或到站路线。'),'primary wide','phone'),
        back(returnPage));
      if (page === 'expired' || page === 'withdrawn') {
        const done = page === 'withdrawn';
        return panel(page, div('badge',icon(done?'check':'guard')),
          title(done ? '授权已撤回' : '此会话已失效',done ?
            '服务中的报名与预约已删除，本机的会话和页面缓存已清理。已下载的副本需自行删除。':
            '服务重启、授权到期或在其他页面删除资料后，需要重新同意才能体验。'),
          btn('home','回到首页',() => go('welcome'),'primary wide'));
      }
      if (!state) return null;
      if (page === 'chat') return div('chat',
        h(Progress,{snapshot:state}),
        echo && div('your-line', div('answer',echo)),
        policyCard,
        div('bubble-wrap',logo(36),div('question',
          p('风铃助手 · '+fields[Object.keys(fields).find(k => !(k in state.answers))][0],'fine'),
          h('h1', {role:'status'},state.reply))),
        div('choices', state.quick_replies.map((val,i) =>
          btn('quick-'+i,val,() => answer(val),'option',null,offline))),
        div('ask',faq(),
          h('form',{onSubmit:e => {e.preventDefault(); if (!offline) answer(draft.trim());}},
            btn('mic',recording?'停止':'语音',voice,'mic','mic',offline,{'aria-pressed':recording}),
            h('input',{...qa('message'),type:'text',ref:input,value:draft,onChange:e => type(e.target.value),
              onFocus:() => { if (recording) stopAudio(); },
              maxLength:24,autoComplete:'off',spellCheck:false,placeholder:'输入文字',
              'aria-label':'输入当前示例或政策主题',enterKeyHint:'send'}),
            btn('send','发送',null,'send',null,offline || !draft.trim(),{type:'submit'})),
          p('只用示例作答。语音仅在设备支持本地识别时可用。','fine')));
      if (page === 'minor') return panel('minor', div('badge',icon('guard')),
        title('已停止收集',state.reply), btn('rights','查看已填写信息',openInfo,'secondary wide'), demoCall(null));
      if (page === 'handoff') return panel('handoff', div('badge',icon('help')),
        title('人工咨询演示',state.reply),p('演示环境没有真实坐席，不会发送联系请求。','fine'),
        demoCall(null), btn('resume','继续报名',() => answer('继续报名'),'primary wide',null,offline));
      if (page === 'stations') return div('stations',
        h(Progress,{snapshot:state}), title(booked?'重新选择站点':'选一个方便的站点',booked ?
          '确认新时段前，原预约继续保留。':'按示例距离排列。面谈时段均为北京时间。'),
        policyCard,
        state.stations.map((s,i) =>
          btn('station-'+i,div('station-body',
            div('spread',div('row',icon('pin'),strong(s.name)),tag(s.distance_km + ' 公里')),
            p(s.area_text + ' · 在招 ' + s.open_quota + ' 人'),
            div('times',icon('time'),s.slots.map(t => t.slice(11,16)).join('  /  ') || '暂时约满',icon('arrow'))),
          () => { choose(s.id); select(''); go('slot'); }, 'station wide',null,offline || !s.slots.length)),
        booked ? back('result','保留原预约') : faq());
      if (page === 'slot') return panel('timeslots', div('badge',icon('time')),
        title(station.name,'选择到站面谈时间 · 北京时间'),
        div('timeslot-list',station.slots.map((t,i) =>
          btn('slot-'+i,time(t),() => select(t),'option', t===slot?'check':null, offline,{'aria-pressed':t===slot}))),
        p(station.notice,'fine'),
        btn('book',booked?'确认改约':'确认预约',() =>
          run(api.request('POST','/booking',{station_id:place,slot_start:slot}), data => apply(data)),
          'primary wide',null,!slot || offline),back('stations','换个站点'));
      if (page === 'result') return panel('result',
        div('ticket', div('row',icon('check'),strong('预约成功 · 演示')),
          h('h1',null,target.name), div('row',icon('time'),time(booked.slot_start)),
          p('北京时间 · 面谈预约','fine')),
        h('h2',null,'到站须知'), p(target.notice),
        btn('route','查看到站路线',() => go('route'),'primary wide','map'),
        demoCall(target),
        div('pair',btn('change','改约',() => go('stations'),'text','edit',offline),
          btn('cancel','取消预约',() => go('cancel'),'danger text',null,offline)));
      if (page === 'route') return panel('route-card',
        title('前往'+target.name,'示意路线 · 不读取定位'),
        div('diagram',icon('pin'),h('span',null,'出发'),div('trail'),icon('pin'),h('span',null,'接待台')),
        p(target.route),p('这是合成路线，请勿据此前往真实地点。','fine'),back('result','返回预约'));
      if (page === 'cancel') return panel('cancel-card', title('取消这次预约？',
        target.name+' · '+time(booked.slot_start)),p('取消后会释放时段。已填的报名资料将保留，稍后可以重新预约。'),
        btn('confirm-cancel','确认取消预约',() => run(api.request('DELETE','/booking'), data => {
          apply(data); say('原预约已取消。');
        }),'danger solid wide',null,offline),back('result','保留预约'));
      if (page === 'info') return information();
      if (page === 'edit') return panel('edit',title('更正'+fields[field][0],'当前为“'+state.answers[field]+'”。选择后立即保存。'),
        field === 'birth_ym' && p('改为未成年示例会结束本次流程、清除其他回答并取消预约。','note'),
        div('timeslot-list',fields[field].slice(1).map((v,i) =>
          btn('choice-'+i,v,() => run(api.request('PATCH','/candidate',{field,value:v}), data => {
            apply(data, data.actions.includes('end_minor') ? 'minor' : 'info'); say('更正已保存。');
          }),'option',v===state.answers[field]?'check':null,offline))),back('info'));
      if (page === 'delete') return panel('delete',div('badge',icon('guard')),
        title('撤回并永久删除？','会同时取消预约，删除此会话和资料，完成后无法恢复。需要留存时，可先返回下载副本。'),
        btn('confirm-delete','确认撤回并删除',() => run(api.request('DELETE',''), async result => {
          if (result.deleted === true) await reset('withdrawn');
          else alert('删除尚未确认，请重新核对。');
        }),'danger solid wide',null,offline),back('info','先保留资料'));
    }
    return div('screen',header,
      h('main',{ref:main,tabIndex:-1,'aria-busy':busy},
        error && div('warning',h('span',{role:'alert'},error),
          retry.current && btn('retry','重新连接',() => retry.current?.(),'secondary',null,offline)),
        hint && page !== 'phone' && h('p',{className:'note',role:'status'},hint),
        api.memoryOnly() && state && p('浏览器不允许保存会话，请不要刷新或关闭此标签。','note'),
        body()),
      h('footer',null,'风铃到站 · 本地演示，不产生真实报名'));
  }
  ReactDOM.createRoot(document.getElementById('root')).render(h(App));
})();
