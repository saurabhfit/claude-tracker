const RANGES=['1h','8h','24h','7d','14d','30d','1y','all'];
const LONG={'1h':'hour','8h':'8h','24h':'24h','7d':'7 days','14d':'14 days','30d':'30 days','1y':'year','all':''};
const $=s=>document.querySelector(s);
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const nfmt=x=>x>=1e9?(x/1e9).toFixed(2)+'B':x>=1e6?(x/1e6).toFixed(1)+'M':x>=1e3?(x/1e3).toFixed(1)+'K':String(Math.round(x));
const usd=x=>'≈$'+(x<10?x.toFixed(2):x.toFixed(0));
const MC=[1,2,3,4,5,6].map(i=>`var(--m${i})`);
const mcolor=(names,n)=>MC[Math.max(0,names.indexOf(n))%MC.length];
const THEME_NAMES=[['auto','Auto'],['glass-light','Glass Light'],['glass-dark','Glass Dark']];
const applyTheme=t=>{if(t)document.documentElement.dataset.theme=t};
const themeSeg=cur=>`<div class="seg themes" id="themeseg">${THEME_NAMES.map(([k,l])=>`<button data-theme-pick="${k}" class="${k===cur?'on':''}">${l}</button>`).join('')}</div>`;
function bindThemes(cb){const el=document.getElementById('themeseg');if(!el)return;el.onclick=async e=>{const t=e.target.dataset.themePick;if(!t)return;applyTheme(t);await act('theme_'+t);cb()}}
const getRange=()=>localStorage.getItem('ct-range')||'24h';
const setRange=r=>localStorage.setItem('ct-range',r);
const native=m=>{try{window.webkit.messageHandlers.native.postMessage(m);return true}catch(e){return false}};
const inApp=()=>!!(window.webkit&&window.webkit.messageHandlers&&window.webkit.messageHandlers.native);
async function getStats(range,model){const q=new URLSearchParams({range});if(model)q.set('model',model);return(await fetch('/api/stats?'+q)).json()}
async function act(name){const r=await fetch('/api/action',{method:'POST',headers:{'X-Token':TOKEN,'Content-Type':'application/json'},body:JSON.stringify({name})});return r.json()}
function pills(el,cur,cb){el.innerHTML=RANGES.map(r=>`<button class="${r===cur?'on':''}" data-r="${r}">${r.toUpperCase()}</button>`).join('');
  el.onclick=e=>{const r=e.target.dataset&&e.target.dataset.r;if(r){setRange(r);cb(r)}}}
function spark(vals,h=46,color='var(--acc)'){
  const W=300,m=Math.max(...vals,1e-9),n=Math.max(vals.length-1,1);
  const p=vals.map((v,i)=>[(i/n*W).toFixed(1),(h-3-(v/m)*(h-9)).toFixed(1)]);
  const line=p.map((q,i)=>(i?'L':'M')+q[0]+' '+q[1]).join(' ');
  return `<svg viewBox="0 0 ${W} ${h}" preserveAspectRatio="none" style="height:${h}px"><path d="${line} L${W} ${h} L0 ${h} Z" fill="${color}" opacity=".12"/><path d="${line}" fill="none" stroke="${color}" stroke-width="2" vector-effect="non-scaling-stroke" stroke-linejoin="round"/></svg>`}
function delta(cur,prev,range,f){
  if(range==='all')return{t:'',c:''};
  if(!prev)return{t:`no traffic previous ${LONG[range]}`,c:''};
  const d=cur-prev;return{t:`${d>=0?'+':'−'}${f(Math.abs(d))} vs prior ${LONG[range]}`,c:d>0?'up':'dn'}}
function ago(sec){return sec<90?'just now':sec<5400?Math.round(sec/60)+' min ago':Math.round(sec/3600)+' h ago'}
function limitsHTML(l,compact,live){
  if(!l)return `<div class="note">Plan limits aren't connected yet. ${compact?'Open Settings (⚙) below to turn on live usage or the Claude Code hook.':'Turn on “Live account usage” or the “Plan limits hook” under Connected tools.'}</div>`;
  const row=(w,name)=>w?`<div><div class="t">${name}</div><div class="r">${w.expired?'Window reset':'Resets '+w.resets}</div></div><div class="track"><i class="${w.pct>=85?'hot':''}" style="width:${Math.min(100,w.pct)}%"></i></div><div class="p">${Math.round(w.pct)}%${compact?'':' used'}</div>`:'';
  const extra=(l.models||[]).map(m=>row(m,compact?m.name.replace('Weekly · ','Wk '):m.name)).join('');
  const isLive=l.source==='live';
  const src=isLive?`<b style="color:var(--good)">● Live</b> · all Claude usage on your plan · ${ago(l.age_s)}`
    :`${l.stale?'<b>May be out of date</b> · ':''}From Claude Code · ${ago(l.age_s)}`;
  const hint=!isLive&&!(live&&live.enabled)?`<div class="note" style="margin-top:3px">Only updates while Claude Code runs and can miss claude.ai and other devices. ${compact?'Settings (⚙) → Live usage':'Turn on “Live account usage” below'} for the exact figure.</div>`:'';
  const err=live&&live.enabled&&live.state!=='ok'&&live.message?`<div class="note" style="margin-top:3px;${live.state==='error'?'color:var(--bad)':''}">Live usage: ${esc(live.message)}</div>`:'';
  return `<div class="lim" style="opacity:${l.stale&&!isLive?.55:1}">${row(l.five_hour,compact?'Session':'Current session')}${row(l.seven_day,compact?'Weekly':'Weekly · all models')}${extra}</div><div class="note">${src}</div>${hint}${err}`}
