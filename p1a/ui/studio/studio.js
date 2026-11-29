'use strict';
const $ = id => document.getElementById(id);
const mint = '#82d3c1', rose = '#efa4be', violet = '#aa94da', grid = '#35343f';
const finite = Number.isFinite;
const escapeText = value => String(value).replace(/[&<>"']/g, ch => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[ch]));
const fmt = (value, digits = 2) => finite(value) ? value.toLocaleString('en-IN', {minimumFractionDigits:digits, maximumFractionDigits:digits}) : 'Unavailable';
const human = value => value.replaceAll('_',' ');
const delta = value => finite(value) ? (value > 0 ? '+' : '') + fmt(value,3) + ' pp' : 'Unavailable';
const svg = (w,h,content,label) => '<svg role="img" aria-label="'+escapeText(label)+'" viewBox="0 0 '+w+' '+h+'">'+content+'</svg>';
const path = (d,color,fill='none',width=1) => '<path d="'+d+'" stroke="'+color+'" fill="'+fill+'" stroke-width="'+width+'"/>';
const line = (x,y,X,Y,color=grid,width=1) => path('M'+x+' '+y+' L'+X+' '+Y,color,'none',width);
const txt = (x,y,label,align='start') => '<text x="'+x+'" y="'+y+'" text-anchor="'+align+'">'+escapeText(label)+'</text>';
const rect = (x,y,w,h,color) => '<rect x="'+x+'" y="'+y+'" width="'+w+'" height="'+h+'" fill="'+color+'"/>';
const dot = (x,y,color) => '<circle cx="'+x+'" cy="'+y+'" r="4" fill="'+color+'"/>';
const el = (tag,content) => {const node=document.createElement(tag); node.textContent=content; return node;};
let historyData=null, reportId=null, epoch=0, source='injected', ruleIndex=0, coords=[], hoverIndex=0;
let pending=null, parentOrigin=null;

function post(type, data={}) {
  window.parent.postMessage({isStreamlitMessage:true,type:'streamlit:'+type,...data},parentOrigin || '*');
}
function send(action, extra={}) {
  pending=action;
  post('setComponentValue',{dataType:'json',value:{action,source,epoch,id:crypto.randomUUID(),...extra}});
}
function showError(message) {
  $('error').textContent=message || ''; $('error').hidden=!message;
}
function setBusy(message='') {
  $('busy').textContent=message; $('busy').hidden=!message;
  $('open').disabled=Boolean(message);
  $('choices').querySelectorAll('button').forEach(b=>b.disabled=Boolean(message));
  $('csv').disabled=Boolean(message);
}
function choose(key) {
  source=key;
  $('choices').querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.key===key));
  $('upload').hidden=key!=='upload';
  showError('');
}
$('choices').onclick=e=>{const button=e.target.closest('[data-key]'); if(button) choose(button.dataset.key);};
$('open').onclick=async ()=>{
  showError('');
  const file=$('csv').files[0];
  if(source==='upload' && !file){showError('Choose a CSV file to enter the studio.'); $('csv').focus(); return;}
  setBusy('Analyzing history…');
  try {
    const extra=source==='upload' ? {csv:new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(await file.arrayBuffer())} : {};
    send('analyze',extra);
  } catch {setBusy(); showError('Unable to read this file as a UTF-8 CSV.');}
};
$('back').onclick=()=>{if(pending==='change')return; send('change');};
$('home').onclick=e=>{e.preventDefault(); $('open').focus();};
$('generate').onclick=()=>{
  if(!historyData || pending || reportId) return;
  $('generate').setAttribute('aria-disabled','true');
  $('reportStatus').textContent='Preparing evidence report…';
  send('report',{run_id:historyData.run_id});
};

// Scaled coordinates keep large magnitudes finite. Every axis has a bounded tick count.
function scale(values, start, end, symmetric=false) {
  let magnitude=0;
  for(const v of values) if(finite(v)) magnitude=Math.max(magnitude,Math.abs(v));
  magnitude=magnitude||1;
  let low=0,high=0;
  for(const v of values) if(finite(v)){low=Math.min(low,v/magnitude); high=Math.max(high,v/magnitude);}
  if(symmetric){low=-1;high=1;} else if(low===high){low=-1;high=1;}
  const step=(high-low)/4;
  return {at:v=>start+((v/magnitude-low)/(high-low))*(end-start),
    ticks:Array.from({length:5},(_,i)=>(i===4?high:low+i*step)*magnitude)};
}
function tick(v){
  if(v===0)return '0';
  if(Math.abs(v)>=1e6 || Math.abs(v)<.001)return v.toExponential(1);
  return Number(v.toPrecision(3)).toLocaleString('en-IN',{maximumSignificantDigits:3});
}
function span(){
  const d=historyData, mode=$('range').value;
  return [mode==='held'?d.cut:0,mode==='discovery'?d.cut:d.pnl.length];
}
function resetRange(){
  const [first,last]=span(), n=last-first;
  $('zoom').min=Math.min(10,n); $('zoom').max=n; $('zoom').value=n;
  $('pan').value=0; plot();
}
function plot(){
  const d=historyData;
  if(!d)return;
  const [first,last]=span(), count=Number($('zoom').value);
  $('pan').max=Math.max(0,last-first-count);
  const start=first+Number($('pan').value), values=d.pnl.slice(start,start+count);
  hoverIndex=0; coords=[];
  const W=innerWidth<=700?415:760,H=W===415?218:250,L=W===415?54:68,R=W-24,T=18,B=H-36;
  $('total').textContent=finite(values.at(-1))?'₹'+fmt(values.at(-1)):'Unavailable';
  const n=d.pnl.length;
  $('partition').innerHTML='<div class="split"><i style="width:'+ (n?100*d.cut/n:0)+'%"></i></div>';
  $('partition').append('Discovery · '+d.cut+' sessions / '+d.counts[0]+' trades　 |　 Held-out · '+(n-d.cut)+' sessions / '+d.counts[1]+' trades');
  if(!values.length){$('linechart').textContent='No sessions in this range.';return;}
  const x=i=>values.length===1?(R+L)/2:L+i*(R-L)/(values.length-1);
  const axis=scale(values,B,T);
  let marks='';
  for(const v of axis.ticks)marks+=line(L,axis.at(v),R,axis.at(v))+txt(L-7,axis.at(v)+4,tick(v),'end');
  for(const i of new Set([0,.25,.5,.75,1].map(f=>Math.round(f*(values.length-1))))){
    marks+=line(x(i),T,x(i),B)+txt(x(i),H-8,d.dates[start+i].slice(5),'middle');
  }
  coords=values.map((v,i)=>[x(i),axis.at(v),d.dates[start+i],v]);
  const trace=coords.map(([a,b],i)=>(i?'L':'M')+a+' '+b).join(' ');
  marks+=path(trace+' L'+coords.at(-1)[0]+' '+axis.at(0)+' L'+coords[0][0]+' '+axis.at(0)+' Z','none','#22333c')+path(trace,mint,'none',2.8);
  if(count===1) marks+=dot(x(0),axis.at(values[0]),mint);
  if(start<d.cut&&start+count>d.cut){const split=x(d.cut-start-.5);marks+=line(split,T,split,B,violet)+txt(split+4,T+10,'Held-out →');}
  $('linechart').innerHTML=svg(W,H,marks+'<g id="cursor"></g>','Cumulative realized net P&L by IST session date')+'<output hidden></output>';
}
function inspect(index){
  if(!coords.length)return;
  hoverIndex=index;
  const [x,y,date,v]=coords[index], chart=$('linechart').querySelector('svg'), bb=chart.getBoundingClientRect();
  $('cursor').innerHTML=line(x,12,x,chart.viewBox.baseVal.height-32,rose)+line(coords[0][0],y,coords.at(-1)[0],y,'#77707e')+dot(x,y,rose);
  const tip=$('linechart').querySelector('output');tip.hidden=false;tip.textContent=date+' · ₹'+fmt(v);
  tip.style.top='0';tip.style.left=Math.max(0,Math.min(bb.width-tip.offsetWidth,x*bb.width/chart.viewBox.baseVal.width))+'px';
}
$('linechart').onpointermove=e=>{
  if(!coords.length)return;
  const chart=$('linechart').querySelector('svg'), bb=chart.getBoundingClientRect(), px=(e.clientX-bb.left)*chart.viewBox.baseVal.width/bb.width;
  inspect(Math.min(coords.length-1,Math.max(0,Math.round((px-coords[0][0])/(coords.at(-1)[0]-coords[0][0]||1)*(coords.length-1)))));
};
$('linechart').onpointerleave=$('linechart').onblur=()=>{if($('cursor')){$('cursor').replaceChildren(); $('linechart').querySelector('output').hidden=true;}};
$('linechart').onkeydown=e=>{
  if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key)||!coords.length)return;
  e.preventDefault();inspect(e.key==='Home'?0:e.key==='End'?coords.length-1:Math.min(coords.length-1,Math.max(0,hoverIndex+(e.key==='ArrowLeft'?-1:1))));
};
$('range').onchange=resetRange;
$('zoom').oninput=$('pan').oninput=plot;
const streaks=['0','1','2+'], entries=['0','1','2','3+'];
function heatmap(){
  let marks=entries.map((v,j)=>txt(95+j*95,18,v,'middle')).join('');
  const hints=[];
  historyData.heat.forEach((row,i)=>{
    marks+=txt(32,54+i*46,streaks[i],'end');
    row.forEach(([n,v],j)=>{
      const x=50+j*95,y=25+i*46, display=n&&finite(v)?fmt(v)+'%':'—';
      const fill=finite(v)?'color-mix(in srgb,'+(v<0?'#435e94':'#86396e')+' '+Math.min(96,30+Math.abs(v)*180)+'%,#23222b)':'#29252e';
      marks+=rect(x,y,91,42,fill)+txt(x+45,y+16,display,'middle')+txt(x+45,y+33,'n '+n,'middle');
      hints.push('Loss streak '+streaks[i]+' · entries '+entries[j]+' · '+(display==='—'?'Unavailable':display)+' · n = '+n);
    });
  });
  $('heat').innerHTML=svg(435,168,marks,'Discovery mean net return and trade count');
  $('heat').firstChild.setAttribute('role','group');
  $('heat').querySelectorAll('rect').forEach((cell,i)=>{
    cell.setAttribute('tabindex','0');cell.setAttribute('aria-label',hints[i]);cell.setAttribute('role','img');
    cell.onfocus=cell.onpointerenter=cell.onclick=()=>{$('cellhint').textContent=hints[i];cell.setAttribute('stroke','#f6d5e1');};
    cell.onblur=cell.onpointerleave=()=>cell.removeAttribute('stroke');
  });
  $('cellhint').textContent='Inspect a cell for its observed mean and trade count.';
}
function plotEffects(){
  const rules=historyData.rules, bottom=20+rules.length*36;
  const axis=scale(rules.flatMap(g=>[g.value,...(g.ci||[])]),80,397);
  let gridlines=line(axis.at(0),10,axis.at(0),bottom,'#b3abc1',1.5);
  for(const v of axis.ticks)gridlines+=line(axis.at(v),10,axis.at(v),bottom,v===0?'#b3abc1':grid)+txt(axis.at(v),bottom+18,tick(v),'middle');
  for(const id of ['forest','bars']){
    let marks=gridlines;
    rules.forEach((g,i)=>{
      const y=28+i*36,c=i===ruleIndex?mint:violet;
      marks+=txt(0,y+4,g.id);
      if(id==='forest'){
        const [l,h]=g.ci||[];
        if(finite(l)&&finite(h))marks+=line(axis.at(l),y,axis.at(h),y,c,3)+line(axis.at(l),y-5,axis.at(l),y+5,c)+line(axis.at(h),y-5,axis.at(h),y+5,c);
        if(finite(g.value))marks+=dot(axis.at(g.value),y,c);
        if(!finite(l)||!finite(h))marks+=txt(478,y+4,'No CI','end');
      }else if(finite(g.value)){
        marks+=rect(Math.min(axis.at(0),axis.at(g.value)),y-7,Math.abs(axis.at(0)-axis.at(g.value)),14,c)+txt(478,y+4,tick(g.value),'end');
      }else marks+=txt(478,y+4,'Unavailable','end');
    });
    $(id).innerHTML=svg(485,bottom+25,marks,id==='forest'?'Held-out differences and nominal intervals':'Signed held-out mean differences');
  }
}
function distribution(boxes){
  const usable=boxes.filter(row=>row[0]&&row.slice(1).every(finite));
  if(!usable.length){$('boxes').textContent='Return distributions unavailable.';return;}
  const axis=scale(usable.flatMap(row=>[row[1],row[5]]),155,425);
  let marks=axis.ticks.map(v=>line(axis.at(v),5,axis.at(v),132)+txt(axis.at(v),152,tick(v)+'%','middle')).join('');
  boxes.forEach(([n,l,q1,m,q3,h],i)=>{
    const y=18+i*32;
    marks+=txt(0,y+5,['Disc. match','Disc. complement','Held match','Held complement'][i]+' · '+n);
    if(n&&[l,q1,m,q3,h].every(finite))marks+=line(axis.at(l),y,axis.at(h),y,violet,2)+rect(axis.at(q1),y-8,Math.max(1,axis.at(q3)-axis.at(q1)),16,i%2?'#937daf':'#bc708c')+line(axis.at(m),y-9,axis.at(m),y+9,'white',2);
  });
  $('boxes').innerHTML=svg(455,160,marks,'Net return distributions by partition and matching group');
}
function selectRule(i,animate=false){
  ruleIndex=i;filterReport();
  const d=historyData, f=d.rules[i], record=f.record;
  $('candidate').value=f.id;
  $('rules').querySelectorAll('button').forEach((b,j)=>b.setAttribute('aria-pressed',j===i));
  $('predicates').replaceChildren();
  record.conditions.forEach((c,j)=>{
    if(j){const and=el('small','AND');and.className='and';$('predicates').append(and);}
    const row=el('div','');row.className='predicate';
    row.append(el('b',c.display_label),el('span',c.operator+' '+c.threshold+' '+c.unit));
    $('predicates').append(row);
  });
  const axes=record.conditions.filter(c=>['prior_completed_loss_streak','prior_entries_60m'].includes(c.feature)).map(c=>c.display_label);
  $('axislink').textContent=axes.length?'Rule uses '+[...new Set(axes)].join(' and '):'Neither heatmap axis appears in this rule.';
  $('distLabel').textContent='Selected rule / '+f.id;
  $('selname').textContent=f.id+'　/　Frozen rule';
  $('status').textContent=f.status==='tentative'?'Tentative (exploratory)':human(f.status);
  $('effect').textContent=delta(f.value);
  $('detail').textContent=f.gates.length?f.gates.map(human).join(' · '):'All frozen qualification gates met.';
  $('recovery').textContent=d.recovery?'Archived injection recovery · '+d.recovery.recovered+' of '+d.recovery.total:'';
  const [lo,hi]=f.ci||[];
  const axis=scale(d.rules.flatMap(g=>[g.value,...(g.ci||[])]),46,394,true);
  let graph=line(38,71,402,71,'#bdaab3')+line(220,25,220,104,'#776674')+txt(220,128,'0 pp','middle');
  if(finite(lo)&&finite(hi)){
    graph+=line(axis.at(lo),71,axis.at(hi),71,'#86396e',9)+line(axis.at(lo),56,axis.at(lo),86,'#52366f',2)+line(axis.at(hi),56,axis.at(hi),86,'#52366f',2)+txt(axis.at(lo),45,tick(lo),'middle')+txt(axis.at(hi),102,tick(hi),'middle');
  }else graph+=txt(220,45,'Interval unavailable','middle');
  if(finite(f.value))graph+=dot(axis.at(f.value),71,'#1d356d');
  $('ciHero').innerHTML=svg(440,142,graph,'Nominal 95% interval: '+(finite(lo)&&finite(hi)?fmt(lo,3)+' to '+fmt(hi,3)+' pp':'unavailable'));
  $('compare').replaceChildren();$('stats').replaceChildren();
  $('stats').append(el('p',record.conditions.map(c=>c.display_label+' '+c.operator+' '+c.threshold+' '+c.unit).join(' AND ')));
  for(const [key,title] of [['discovery','Discovery'],['held_out','Held-out']]){
    const partition=record[key], block=el('div','');
    block.append(el('small',title+' · contrast'),el('b',delta(partition.delta_return_pp)));$('compare').append(block);
    for(const name of ['matching','complement']){
      const g=partition[name];
      $('stats').append(el('p',title+' · '+name+' · '+g.trades+' trades on '+g.session_dates+' dates · mean net return '+(finite(g.mean_return_pct)?fmt(g.mean_return_pct,3)+'%':'unavailable')+' · mean net P&L '+(finite(g.mean_net_pnl_inr)?'₹'+fmt(g.mean_net_pnl_inr):'unavailable')+' per trade.'));
    }
  }
  const ci=record.evidence.held_out_return_ci;
  $('stats').append(el('p','Nominal, unadjusted held-out interval · '+(finite(lo)&&finite(hi)?fmt(lo,3)+' to '+fmt(hi,3)+' pp':human(ci.reason||'unavailable'))+' · '+ci.valid_resamples+'/'+ci.resamples_requested+' valid whole-date resamples.'));
  distribution(f.boxes);plotEffects();
  $('refRule').textContent='Evidence brief　/　'+f.id;
  $('narrative').textContent=f.id+' · '+human(f.status)+'. Held-out mean return difference '+delta(f.value)+'. '+$('detail').textContent;
  if(animate&&!matchMedia('(prefers-reduced-motion: reduce)').matches){
    for(const name of ['ciHero','compare','predicates','narrative','effect','boxes','forest','bars'])
      $(name).animate([{opacity:.55,transform:'translateY(5px)'},{opacity:1,transform:'none'}],{duration:300});
  }
}
function renderHistory(d){
  $('notesList').replaceChildren(...[...(d.warnings || []),...d.limits].map(note=>el('li',note)));
  const supported=d.rules.filter(g=>g.status==='held_out_supported').length;
  $('history').textContent=d.name+'　/　'+d.pnl.length+' sessions';
  $('summary').replaceChildren(el('b',supported+' of '+d.rules.length+' audited rules supported'));
  if(d.recovery)$('summary').append(' · Archived injection recovery: '+d.recovery.recovered+' of '+d.recovery.total);
  else if(!supported)$('summary').append(' · No sufficiently supported pattern');
  $('rules').replaceChildren();$('candidate').replaceChildren();
  d.rules.forEach((g,i)=>{
    const b=el('button','');b.className='rule';b.dataset.rule=i;b.append(el('b',g.id),el('small',human(g.status)));
    b.onclick=()=>selectRule(i,true);$('rules').append(b);
    $('candidate').append(new Option(g.id,g.id));
  });
  const empty=!d.rules.length;
  $('candidate').disabled=empty;
  for(const node of document.querySelectorAll('#validate .validation,#validate .lower,#validate>details'))node.hidden=empty;
  $('ruleEmpty').hidden=!empty;
  $('range').value='all';resetRange();heatmap();
  if(empty){
    $('rules').textContent='No eligible frozen rules.';
    $('predicates').replaceChildren();$('axislink').textContent='';
    $('refRule').textContent='Evidence brief';$('narrative').textContent='No sufficiently supported pattern was identified under the frozen synthetic evaluation rubric.';
  }else selectRule(0);
}
$('candidate').onchange=()=>selectRule($('candidate').selectedIndex,true);
const emptyMessage=el('p','No candidate qualified for a held-out audit.');emptyMessage.id='ruleEmpty';
document.querySelector('#validate .title').after(emptyMessage);

function renderReport(report){
  if(!report || report.run_id!==historyData?.run_id || reportId===report.run_id)return;
  reportId=report.run_id;
  const nodes=report.sections.map(section=>{
    const block=el('section','');
    block.dataset.section=section.section_id;
    block.append(el('h3',section.heading),el('p',section.narrative));
    const details=el('details','');details.append(el('summary','Trace the facts · '+section.referenced_fact_ids.length));
    const list=el('dl','');
    for(const id of section.referenced_fact_ids){
      const fact=report.facts[id];if(!fact)continue;
      list.append(el('dt',fact.label),el('dd',fact.display_value),el('dd',id));
    }
    details.append(list);block.append(details);return block;
  });
  $('reportSections').replaceChildren(...nodes);
  filterReport();
  $('disclosures').replaceChildren(...report.disclosures.map(s=>el('li',s)));
  $('reportStatus').textContent='Report ready.';$('reportBody').hidden=false;
  $('generate').setAttribute('aria-disabled','true');
}
function filterReport(){
  const selected=historyData?.rules[ruleIndex]?.id;
  for(const node of $('reportSections').children)node.hidden=node.dataset.section!=='overview' && node.dataset.section!==selected;
}
function clearReport(){
  reportId=null;$('reportBody').hidden=true;$('reportSections').replaceChildren();$('disclosures').replaceChildren();
  $('reportStatus').textContent='';$('generate').removeAttribute('aria-disabled');
}
const chapterLinks=Array.from(document.querySelectorAll('.chapter-nav a'));
function syncChapter(){
  if($('work').hidden)return;
  const current=chapterLinks.filter(a=>document.querySelector(a.hash).getBoundingClientRect().top<innerHeight*.45).at(-1)||chapterLinks[0];
  chapterLinks.forEach(a=>{if(a===current)a.setAttribute('aria-current','location');else a.removeAttribute('aria-current');});
  const section=document.querySelector(current.hash), traversed=(innerHeight*.45-section.getBoundingClientRect().top)/section.offsetHeight;
  const nav=document.querySelector('.chapter-nav');
  nav.style.setProperty('--read',(chapterLinks.indexOf(current)+Math.max(0,Math.min(1,traversed)))/chapterLinks.length);
  nav.dataset.scene=current.hash.slice(1);
}
let queued=false;
document.body.addEventListener('scroll',()=>{if(!queued&&!$('work').hidden){queued=true;requestAnimationFrame(()=>{syncChapter();queued=false;});}},{passive:true});
function setFocus(expanded){
  $('equity').classList.toggle('focus',expanded);
  $('focus').setAttribute('aria-expanded',expanded);
  document.body.classList.toggle('focused',expanded);
  document.querySelectorAll('.chapter-nav,.chapter:not(#observe),#observe>.ohead,#observe>.chapter-label').forEach(node=>node.inert=expanded);
}
$('focus').onclick=()=>setFocus(!$('equity').classList.contains('focus'));
document.addEventListener('keydown',e=>{
  if(!$('equity').classList.contains('focus'))return;
  if(e.key==='Escape'){setFocus(false);$('focus').focus({preventScroll:true});}
  if(e.key==='Tab'){
    const controls=[...$('equity').querySelectorAll('select,button,[tabindex="0"],input')].filter(node=>!node.disabled);
    if(e.shiftKey && document.activeElement===controls[0]){e.preventDefault();controls.at(-1).focus();}
    else if(!e.shiftKey && document.activeElement===controls.at(-1)){e.preventDefault();controls[0].focus();}
  }
});
matchMedia('(max-width:700px)').addEventListener('change',()=>{if(historyData)plot();});
new IntersectionObserver((entries,observer)=>entries.forEach(entry=>{if(entry.isIntersecting){entry.target.classList.add('seen');observer.unobserve(entry.target);}})).observe($('equity'));

function render(args){
  epoch=args.epoch;
  const next=args.history, changed=historyData?.run_id!==next?.run_id, wasOpen=Boolean(historyData);
  if(changed){
    setFocus(false);clearReport();
    document.querySelectorAll('#work details[open]').forEach(node=>node.open=false);
    historyData=next;
    $('landing').hidden=!!next;$('work').hidden=!next;document.body.classList.toggle('opened',!!next);
    if(next){renderHistory(next);syncChapter();$('workspaceTitle').focus({preventScroll:true});}
    else if(wasOpen){$('csv').value='';$('open').focus({preventScroll:true});}
    document.body.scrollTo({top:0,behavior:'instant'});
  }
  // A report response only fills the evidence record. Client-side chart and reading state survive reruns.
  if(args.error || changed || args.report || pending==='analyze' && !next){
    pending=null;setBusy();
  }
  if(next){
    renderReport(args.report);
    if(args.error){
      $('reportStatus').textContent=args.error;
      if(!reportId)$('generate').removeAttribute('aria-disabled');
    }
  }else showError(args.error);
}
function sizeFrame(){
  // The component is served by the same Streamlit host. Only read the viewport dimensions.
  let height=innerHeight;
  try {height=window.parent.innerHeight;} catch {height=window.screen.availHeight;}
  if(parentOrigin)post('setFrameHeight',{height:Math.max(1,Math.round(height))});
}
window.addEventListener('message',event=>{
  if(event.source!==window.parent || event.data?.type!=='streamlit:render')return;
  if(parentOrigin && event.origin!==parentOrigin)return;
  parentOrigin=event.origin;
  render(event.data.args);
  sizeFrame();
});
try {window.parent.addEventListener('resize',sizeFrame);} catch {window.addEventListener('resize',sizeFrame);}
post('componentReady',{apiVersion:1});
