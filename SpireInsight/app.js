'use strict';
const $ = id => document.getElementById(id);
const names = {base:'原牌组',Strike_R:'打击',Defend_R:'防御',Bash:'痛击',Shockwave:'震荡波',
 'Feel No Pain':'无惧疼痛','Infernal Blade':'炼狱之刃','Battle Trance':'战斗专注',Cleave:'顺劈斩',Inflame:'燃烧',AscendersBane:'进阶之灾'};
const action = a => ({207:'休息',208:'升级',209:'回忆'}[a] || '动作 '+a);
const pct = v => v==null?'未估值':v>0 && v<.00005?'<0.01%':v<1 && v>.99995?'>99.99%':(v*100).toFixed(2)+'%';
const esc = v => String(v).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
const proof = (name,data) => `<details><summary>${esc(name)}</summary><pre>${esc(JSON.stringify(data,null,2))}</pre></details>`;
const table = (headers,rows) => '<div class="scroll"><table><thead><tr>'+headers.map(h=>'<th>'+h+'</th>').join('')+'</tr></thead><tbody>'+rows.map(r=>'<tr>'+r.map(v=>'<td>'+v+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>';
const mean = a => a.reduce((x,y)=>x+y,0)/a.length;
const changes = rows => rows.filter((p,i)=>i && p[1]!==rows[i-1][1]);
function describe(rows,label=action){
 return changes(rows).map(p=>`${p[0]-1} → ${p[0]} 血 · ${label(rows.find(x=>x[0]===p[0]-1)[1])} → ${label(p[1])}`).join('；') || '扫描范围内无翻转';
}
let data,hp=40,key='base',pending,view='lab';
const live = new Set();
function cancel(message=''){
 pending?.abort();pending=null;
 $('notice').hidden=!message;
 $('notice').firstElementChild.textContent=message;
 $('cancel').hidden=true;
}
$('cancel').onclick=()=>cancel('已取消，未应用计算结果。');
async function task(url,params,apply){
 cancel('本机正在计算 · '+(params?.short===false?'完整推演可能需要几分钟':'请稍候'));
 const ticket=pending=new AbortController();
 $('cancel').hidden=false;
 try{
  const response=await fetch(url,{signal:ticket.signal,...(params?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(params)}:{})});
  if(!response.ok)throw Error((await response.json().catch(()=>({}))).error||'HTTP '+response.status);
  const result=await response.json();
  if(pending!==ticket)return;
  apply(result);
  if(pending===ticket)cancel();
 }catch(e){if(pending===ticket)cancel('计算失败 · '+e.message)}
}
function graph(el,points,base,h,select){
 const w=el.clientWidth || 550,H=156,x=v=>39+(w-58)*(v-1)/(points.length-1),y=p=>126-p*110;
 const line=rows=>rows.map(r=>x(r[0])+','+y(r[3])).join(' ');
 const path=line(points);
 el.innerHTML=`<svg viewBox="0 0 ${w} ${H}" role="img" aria-label="升级偏好曲线，当前 ${h} 血，${pct(points[h-1][3])}">
 <g fill="#526e69" font-size="11">
 ${[0,.5,1].map(v=>`<path stroke="#dae5de" d="M39 ${y(v)}H${w-19}"/><text y="${y(v)+4}" x="0">${v*100}%</text>`).join('')}
 ${[1,...[15,30,45,60].filter(v=>v<points.length-7),points.length].map(v=>`<text x="${x(v)}" y="146" text-anchor="middle">${v}</text>`).join('')}</g>
 <polygon points="39,126 ${path} ${w-19},126" fill="#0c856f12"/>
 <polyline fill="none" stroke="#889f96" stroke-width="2.5" stroke-dasharray="4 3" points="${line(base)}"/>
 <polyline fill="none" stroke="#087567" stroke-width="2.5" points="${path}"/>
 <path stroke="#b45427" stroke-dasharray="4 3" d="M${x(h)} 14V126"/>
 <circle cx="${x(h)}" cy="${y(points[h-1][3])}" r="5" fill="#d66c33" stroke="white" stroke-width="2"/></svg>`;
 el.onclick=e=>select(Math.max(1,Math.min(points.length,1+Math.round((e.clientX-el.getBoundingClientRect().left-39)*(points.length-1)/(w-58)))));
}
function policy(label,p,experiment){
 return `<div class="box ${experiment?'live':''}"><small>${label} · ${p[0]} 血</small>
 <strong class="big ${p[1]===207?'rest':''}">${action(p[1])}　${pct(p[p[1]-205])}</strong>
 <div class="meter"><div style="width:${100*p[2]}%"></div></div>
 <small>休息 ${pct(p[2])}　升级 ${pct(p[3])}<br>回忆 ${pct(p[4])}</small></div>`;
}
function cardIndex(){return key==='base'?null:data.deck.findIndex(c=>c.id===key)}
function setLab(h,k=key){
 cancel();
 if(!Number.isInteger(h)||h<1||h>75){cancel('请输入 1 到 75 的整数');$('hp').value=hp;return}
 hp=h;key=k;
 $('hp').value=$('slider').value=h;$('card').value=k;
 document.querySelectorAll('[data-hp]').forEach(b=>b.setAttribute('aria-pressed',+b.dataset.hp===h));
 const rows=data.curves[k],p=rows[h-1],base=data.curves.base;
 $('origin').textContent=(live.has(k)?'本次实时推理':'本地预计算')+' · 逐点扫描 1–75 血';
 $('policies').innerHTML=policy('原始局面',base[72],false)+policy(k==='base'?'实验局面':names[k]+'+',p,true);
 graph($('graph'),rows,base,h,h=>setLab(h));
 $('flips').textContent=describe(rows);
 const delta=100*(p[3]-base[h-1][3]);
 $('teaching').innerHTML=`<p>在这副牌下，${h} 血首选<strong>${action(p[1])}</strong>。${k==='base'?'试着只改一滴血，观察两条策略的排序。':`与同血量原牌组相比，提前升级${names[k]}后，升级偏好变化 ${delta.toFixed(2)} 个百分点。`}</p>
 <p class="hint">一种可能是恢复生命与强化牌组的相对收益发生了变化。要验证这个解释，还需比较后续战斗和终局。<a href="#raw" id="showRaw">查看本局数据</a></p>`;
 $('showRaw').onclick=()=>{$('raw').parentElement.open=true};
 $('raw').textContent=JSON.stringify({seed:data.seed,model:data.model,sha256:data.sha256,card:cardIndex(),hp,fields:['hp','preferred','rest','smith','recall'],current:p,control:base[h-1],curve:rows},null,2);
 $('paired').innerHTML=h===40 && k==='base'?archivedPairs():'<p>当前条件尚未推演。修改血量或牌组后，之前的结果不再适用。</p>';
}
function archivedPairs(){
 const pairs=data.pairs,delta=mean(pairs.map(p=>p.rest.hp-p.smith.hp));
 const f=data.full;
 return `<p>40 血原牌组 · ${pairs.length} 对共享重采样世界。第 8 层战后，休息组平均多留 <b>${delta.toFixed(2)} 血</b>。这项短期优势包含休息本身的回血。</p>
 <p class="hint">仅世界 ${f.world} 续跑至终局，休息和升级均为胜利。单对结果无法判定哪条路线更容易击心。</p>
 <details><summary>逐对战后生命与终局动作</summary>${table(['世界','休息','升级','差值'],pairs.map(p=>[p.seed,p.rest.hp,p.smith.hp,p.rest.hp-p.smith.hp]))}${proof('原始动作与整局记录',{pairs,full:f})}</details>`;
}
async function modulePage(id,file){
 cancel();view=id;
 if(!window.archive)history.replaceState(null,'','#'+id);
 for(const b of document.querySelectorAll('[data-view]')){
  b.setAttribute('aria-pressed',b.dataset.view===id);
  $(b.dataset.view).hidden=b.dataset.view!==id;
 }
 if(id==='lab'){graph($('graph'),data.curves[key],data.curves.base,hp,h=>setLab(h));return}
 if(!window[id+'Init']){
  try{await new Promise((resolve,reject)=>{
   const s=document.createElement('script');s.src=file;s.onload=resolve;s.onerror=reject;document.head.append(s);
  })}catch{cancel('无法加载页面，请重试');return}
 }
 if(view===id)window[id+'Init']();
}
function init(result){
 data=result;
 for(const k of Object.keys(data.curves))if(k!=='base')$('card').add(new Option(names[k]+' +  /  '+k,k));
 $('deck').textContent=data.deck.map(c=>names[c.id]||c.id).join(' · ');
 $('slider').oninput=e=>setLab(+e.target.value);
 $('hp').onchange=e=>setLab(+e.target.value);
 $('card').onchange=e=>setLab(hp,e.target.value);
 $('reset').onclick=()=>setLab(73,'base');
 document.querySelectorAll('[data-hp]').forEach(b=>b.onclick=()=>setLab(+b.dataset.hp));
 document.querySelectorAll('[data-view]').forEach(b=>b.onclick=()=>modulePage(b.dataset.view,b.dataset.view==='research'?'study.js':'review.js'));
 $('scan').onclick=()=>task('/scan',{card:cardIndex()},r=>{data.curves[key]=r.curves[key];live.add(key);setLab(hp)});
 $('roll').onclick=()=>task('/compare',{index:92,a:207,b:208,n:4,hp,card:cardIndex(),short:true},r=>{
  $('paired').innerHTML=`<p>世界配对 · A 休息 / B 升级 · ${r.summary.paired} 对完成，未完成样本见原始记录。</p>`+table(['世界','休息 · 战后血','升级 · 战后血'],r.pairs.map(p=>[p.seed,...[p.a,p.b].map(x=>x.end?.hp??x.terminal??'截断')]))+proof('配对轨迹、估值与误差',r);
 });
 $('topic').onchange=()=>{cancel();$('teaching').textContent='点击「按当前条件追问」，重新计算这个问题。'};
 $('ask').onclick=()=>task('/teach',{hp,card:cardIndex(),topic:$('topic').value},r=>{
  const source=r.mode==='offline'?'离线规则讲解':'本地模型排序 · 规则讲解';
  $('teaching').innerHTML='<small>'+source+'</small>'+r.statements.map(x=>`<p>${esc(x.text)}</p>${proof('依据 · '+x.id,x.evidence)}`).join('');
 });
 if(window.archive){
  document.querySelectorAll('nav,#scan,#ask,#roll,#topic').forEach(e=>e.hidden=true);
  document.querySelector('.engine').textContent='离线快照 · pi3c10';
 }
 setLab(40);
 if(!window.archive&&['#research','#replay','#practice'].includes(location.hash)){
  document.querySelector('[data-view="'+location.hash.slice(1)+'"]').click();
 }
 window.addEventListener('resize',()=>{if(view==='lab')graph($('graph'),data.curves[key],data.curves.base,hp,h=>setLab(h))});
}
if(window.archive)init(window.archive);
else if(document.body.hasAttribute('data-local-run')){
 document.querySelectorAll('[data-view]').forEach(b=>b.onclick=()=>{
  if(b.dataset.view==='lab'&&!data){
   task('/archive',null,result=>{
    history.replaceState(null,'','#lab');
    init(result);
    modulePage('lab');
   });
  }else modulePage(b.dataset.view,b.dataset.view==='research'?'study.js':'review.js');
 });
 modulePage(location.hash==='#practice'?'practice':'replay','review.js');
}else task('/archive',null,init);
