'use strict';
const coachUI=(()=>{
 const kinds={combat_turn:'战斗出牌',combat_reward:'战后奖励',hand_select:'手牌选择',map:'路线',shop:'商店',card_reward:'选牌',deck_select:'牌组选择',grid_select:'选取卡牌',event:'事件',campfire:'篝火',card_choice:'战斗选牌',neow:'开局祝福',boss_relic:'首领遗物'};
 const stops={next_turn:'下一回合',combat_end:'战斗结束',map:'地图',battle_start:'战斗开始',terminal:'终局',step_limit:'限步截断',engine_truncated:'引擎截断'};
 const tag=(i,label='#'+i)=>`<button class="jump" data-jump="${i}">${esc(label)}</button>`;
 const refs=list=>list.map(i=>tag(i)).join(' ');
 const label=(row,a)=>row.description.labels[a]||'动作 '+a;
 const text=x=>esc(x??'');
 function stories(list){
  return list.map(x=>`<section class="story"><small>${x.timing==='at_decision'?'当时可见':'事后复盘'}</small>
    <h3>${text(x.title)}</h3><p>${text(x.text)}</p>${refs(x.evidence)}</section>`).join('');
 }
 function chart(trace,act){
  const nodes=trace.nodes.filter(n=>!act||n.act===act),w=940,H=108;
  const x=i=>8+i*(w-16)/Math.max(1,nodes.length-1);
  const peak=Math.max(...nodes.map(n=>n.max_hp));
  const y=v=>H-(H-14)*v/peak;
  const line=field=>nodes.map((n,i)=>x(i).toFixed(1)+','+y(n[field]).toFixed(1)).join(' ');
  let markers='';
  for(const [i,n] of nodes.entries()){
   if(!i||n.act!==nodes[i-1].act)markers+=`<path d="M${x(i)} 5V110" stroke="#abc5ba" stroke-dasharray="3 3"/><text x="${x(i)+5}" y="126" font-size="12" fill="#40665e">第 ${n.act} 幕</text>`;
  }
  return `<svg id="health" viewBox="0 0 940 130" role="img" aria-label="逐步生命变化，点击曲线跳到对应步骤">
   <polygon points="8,108 ${line('hp')} 932,108" fill="#0b8b7310"/>
   ${markers}<polyline points="${line('max_hp')}" fill="none" stroke="#97a69e" stroke-width="1.8" stroke-dasharray="4 3"/>
   <polyline points="${line('hp')}" fill="none" stroke="#087567" stroke-width="2" stroke-linejoin="round"/>
   </svg>`;
 }
 function overview(trace,r){
  const s=r.strategy,q=r.summary;
  const areas=s.acts.map(a=>`<button data-act="${a.act}">第 ${a.act} 幕　${a.combats.length} 战</button>`).join('');
  return `<article class="overview">
   <div class="row"><h2>整局战略复盘</h2><small>${q.tested} 步归因　·　${q.tests} 项条件测试　·　${q.pairs} 对短程推演</small></div>
   <div class="actions"><button data-act="0">整局</button>${areas}</div>
   <div id="actPanel"></div>
   <details><summary>优先复核的节点 · ${r.highlights.length} 处</summary>
   <p class="hint">每幕优先展示不同类型的选择。按首选翻转、终局差异和生命差排序，仅用于定位值得研究的局面。</p>
   ${r.highlights.map(h=>`<div>${tag(h.index)} ${h.floor} 层 · ${kinds[h.kind]}　${esc(h.tags.join(' · '))}</div>`).join('')}</details>
   <details><summary>阅读方法与证据边界</summary>${s.limits.map(l=>'<p>'+esc(l)+'</p>').join('')}
   <p>候选偏好、短期资源与终局结果分开阅读。原动作的实际后果只用于事后复盘，推演从行动前重新采样隐藏状态。选择翻转不代表操作失误。</p>
   ${proof('对局标识及计算版本',{trace:r.trace_sha256,versions:r.signatures,summary:q})}</details></article>`;
 }
 function actPanel(trace,r,id,jump){
  const s=r.strategy,a=s.acts.find(x=>x.act===id);
  const nodes=trace.nodes.filter(n=>!a||n.act===id);
  const list=a?a.lessons:[...s.lessons,...s.highlights];
  const low=nodes.reduce((l,n)=>l.hp<n.hp?l:n);
  const start=nodes[0],end=nodes.at(-1);
  document.querySelectorAll('[data-act]').forEach(b=>b.setAttribute('aria-pressed',+b.dataset.act===id));
  $('actPanel').innerHTML=`<div class="row"><div><i></i> 生命　<i class="gray"></i> 上限　${tag(low.index,'最低 '+low.hp+' 血 ↗')}</div>
   <small>动作前快照 · 牌组 ${start.deck_size} → ${end.deck_size} 张　·　点击曲线回看</small></div>
   ${chart(trace,id)}
   <div class="stories">${stories(list.slice(0,2))}</div>
   ${list.length>2?`<details><summary>展开其余 ${list.length-2} 条复盘线索</summary><div class="stories">${stories(list.slice(2))}</div></details>`:''}
   ${a?`<details><summary>逐场战斗 · 战前、低点与战后生命</summary>${table(['楼层','敌人','战前','最低','战后'],a.combats.map(f=>[f.floor,esc(f.enemies.join(' / ')),tag(f.entry.node,f.entry.hp),tag(f.minimum.node,f.minimum.hp),f.end?tag(f.end.node,f.end.hp):'无读数']))}</details>${proof('本幕资源、牌组与路线原始证据',a)}`:''}`;
  $('health').onclick=e=>{
   const rect=$('health').getBoundingClientRect();
   const x=((e.clientX-rect.left)/rect.width*940-8)/924;
   jump(nodes[Math.round(Math.max(0,Math.min(1,x))*(nodes.length-1))].index);
  };
 }
 function sensitivity(row){
  const attr=row.attribution;
  const body=attr.tests.slice().sort((a,b)=>Number(b.shared_flipped)-Number(a.shared_flipped)||
    Math.abs(b.shared_after-b.shared_before)-Math.abs(a.shared_after-a.shared_before));
  return `<section class="insight"><h3>哪些条件影响首选？</h3><p>${text(attr.summary)}</p>
   ${body.length?table(['单独改变的因素','原首选偏好变化','改变后首选','可选动作'],body.map(v=>[
     `<small>${v.type==='game_edit'?'引擎副本':'输入探针'}</small><br>${text(v.factor)}`,
     pct(v.before)+' → '+(v.original_available?pct(v.after):'不可选'),
     (v.flipped&&v.comparison==='same_actions'?'<b>翻转 · </b>':'')+text(v.comparison==='same_actions'?label(row,v.preferred):v.preferred_label),
     v.comparison==='same_actions'?'不变':'有变化'
   ])):''}
   <p class="hint">${text(attr.limits)} 表格为各自完整动作集合上的概率，集合不同时不能直接归因。相同卡牌的不同位置也可能使动作编号变化。</p>
   ${proof('逐项条件、动作集合与共同候选排序',attr)}</section>`;
 }
 const end=b=>b.end?`${b.end.hp} / ${b.end.max_hp}　·　敌 ${b.end.enemy_hp}`:esc(b.terminal||'无读数');
 function orderEffect(pairs){
  const reversed=p=>p.matched&&p.a.stop==='next_turn'&&p.b.stop==='next_turn'&&
   JSON.stringify(p.a.roster)===JSON.stringify(p.b.roster)&&
   [p.a,p.b].every(v=>v.sequence.length===2&&v.sequence[0].after?.turn===v.end.turn-1)&&
   p.a.sequence[0].label!==p.b.sequence[0].label&&
   p.a.sequence.every((s,i)=>s.label===p.b.sequence[1-i].label);
  const same=pairs.filter(reversed);
  if(!same.length)return '';
  const {a,b}=same[0];
  const line=v=>v.sequence.map(s=>s.after.enemy_hp).join(' → ');
  return `<p class="actual">顺序对照 · ${same.length} 对样本中，两步操作的标签相同、顺序相反。以首个符合条件的世界为例，实走路线每步结算后敌方总生命为 ${line(a)}，替代路线为 ${line(b)}。第二步读数包含回合结算，仍需核对触发效果。</p>`;
 }
 function simulations(row){
  const experiment=row.experiment;
  if(!experiment.pairs.length)return `<p class="hint">${text(row.comparison)}</p>`;
  const {a,b,pairs}=experiment;
  return `<section class="insight"><h3>换一个动作，会怎样？</h3>
  <div class="duo"><div class="box live">实走 · ${text(label(row,a))}</div><div class="box">替代 · ${text(label(row,b))}</div></div>
  <p>${text(row.comparison)}</p>${orderEffect(pairs)}
  ${table(['世界','分支','终点','玩家生命 · 敌方总生命','执行序列'],pairs.flatMap((p,i)=>['a','b'].map(k=>{
   const v=p[k];return [i+1,k==='a'?'实走':'替代',stops[v.stop],end(v),esc(v.sequence.map((step,j)=>j?step.label:label(row,step.action)).join(' → '))];
  })))}
  <p class="hint">记录偏离首选时与首选比较，否则按偏好优先选不同标签。每对世界共享起点，强制首步后由模型继续，至下一回合、战斗边界或地图，最多 ${experiment.limit} 步。房间和敌人可能不同，敌方生命为当前观察总和。两个样本无法判断长期胜率。</p>
  ${proof('重采样编号、首步与逐步资源',experiment)}</section>`;
 }
 function lesson(row){
  const d=row.description;
  return `<div class="callout lesson"><small>行动前 · ${text(d.context)}</small><h2>${text(d.title)}</h2>
   <p>${text(d.reason)}</p></div><section class="actual">${text(d.effect)}</section>
   <p class="hint">${text(d.caution)}</p>${proof('解释依据 · 行动前状态与实走变化',d.evidence)}`;
 }
 return {kinds,overview,actPanel,sensitivity,simulations,lesson,label};
})();
