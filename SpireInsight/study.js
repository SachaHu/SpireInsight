'use strict';
(()=>{
 let study,cases,active,factor;
 const option=a=>({RestOption:'休息',SmithOption:'升级',RecallOption:'回忆',DigOption:'挖掘',TokeOption:'移除牌',LiftOption:'力量训练'}[factor.metadata[active.id].options[a]]||'动作 '+a);
 const variantNames={base:'原牌组',defend:'预升级防御',no_potions:'清空药水',defend_no_potions:'防御升级 + 清空药水'};
 const resolve=pointer=>pointer.slice(1).split('/').reduce((v,k)=>v[k],study);
 function facts(f){
  return `<details><summary>${esc(f.title)}</summary><p>${esc(f.observation)}</p>
  <p class="hint">可检验的解释 · ${esc(f.hypothesis)}</p><p class="hint">限制 · ${esc(f.limits)}</p>
  ${f.evidence.map(e=>proof(e.label,{path:e.pointer,value:resolve(e.pointer)})).join('')}</details>`;
 }
 function pick(id,variant='base',hp=41){
  active=cases.find(c=>c.id===id);
  $('case').value=id;
  $('variant').replaceChildren();
  for(const v of Object.keys(active.variants))$('variant').add(new Option(variantNames[v],v));
  $('variant').value=variant;
  $('testhp').max=$('low').max=active.max_hp;
  $('testhp').value=hp;$('low').value=1;
  draw();
 }
 function draw(){
  cancel();
  $('recomputed').replaceChildren();
  const v=$('variant').value, all=active.variants,rows=all[v].points,base=all.base.points;
  const bound=id=>Math.min(rows.length,Math.max(1,Math.floor(+$(id).value)||1));
  const h=bound('testhp'),lo=bound('low');
  $('testhp').value=h;$('low').value=lo;
  const p=rows[h-1],b=base[h-1];
  $('reading').innerHTML=`第 ${active.floor} 层 · 原始 ${active.hp}/${active.max_hp} 血 · 实验 ${h} 血<br>
  <b>${variantNames[v]}首选${option(p[1])}</b> · 休息 ${pct(p[2])} / 升级 ${pct(p[3])}　同血量原局首选${option(b[1])}
  <br><small>原始药水 · ${factor.metadata[active.id].potions.join(' / ')||'无'}　·　图表来自逐点预计算</small>`;
  graph($('studyPlot'),rows,base,h,x=>{$('testhp').value=x;draw()});
  $('edges').textContent=lo+'–'+rows.length+' 血 · '+describe(rows.slice(lo-1),option);
  $('matrix').innerHTML=table(['条件','首选','升级偏好','全部翻转点'],Object.entries(all).map(([k,t])=>{
   const q=t.points[h-1];return [variantNames[k],option(q[1]),pct(q[3]),changes(t.points).map(r=>r[0]).join('、')||'无'];
  }))+proof('完整实验记录 · '+active.id,active);
 }
 function bottles(){
  const keys=['both','fairy','power','empty'];
  const rows=factor.cases.map(c=>[c.seed,...keys.map(k=>c.variants[k].first_smith_hp)]);
  const [,both,fairy,power,empty]=rows[0];
  const ok=rows.slice(1).filter(r=>r[2]<r[3]).length;
  const changed=factor.cases.filter(c=>keys.some(k=>c.variants[k].first_smith_hp!==c.swapped[k].first_smith_hp));
  $('bottles').innerHTML=`<div class="row"><h2>是哪一瓶药水改变了选择？</h2><a href="/factor.json" download>下载逐瓶对照 ↓</a></div>
  <p>种子 2008 同时持有能力药水和瓶中精灵。两瓶都在时，${both} 血开始偏好升级。只移除瓶中精灵，分界推迟 ${power-both} 血。只移除能力药水，推迟 ${fairy-both} 血。两瓶都移除，推迟 ${empty-both} 血。</p>
  <p class="callout">判断 41 血是否值得升级，可以先问自己还剩哪瓶药。这个局面只留瓶中精灵时仍偏好升级，只留能力药水时转向休息。</p>
  <h3>每种药水组合下，首次从休息转向升级的血量</h3>
  ${table(['种子','两瓶都有','仅瓶中精灵','仅能力药水','空药水栏'],rows)}
  <p>再取 ${rows.length-1} 个独立种子，统一设置这两瓶药水。${ok} 个局面只留瓶中精灵时，比只留能力药水更早偏好升级。交换槽位后，有 ${changed.length} 个局面的分界发生变化。</p>
  <p class="hint">瓶中精灵能在致命伤害后恢复生命，这可能降低休息的吸引力。实验只检验选择排序。新种子的药水是人为设置，未验证实际拾取路径或长期胜率。</p>
  ${proof('逐瓶实验 · 动作前缀、置换槽位与完整曲线',factor)}`;
 }
 function render(d){
  study=d;cases=Object.values(d.cohorts).flatMap(g=>g.cases);
  const g=d.summary.holdout;
  $('research').innerHTML=`<div class="hero"><small>STUDY 01　/　独立对局检验</small><h1>带着药水，还需要休息吗？</h1>
  <p>${d.summary.discovery.n} 个发现局面　·　${g.n} 个留出局面　·　${d.summary.discovery.point_count+g.point_count} 个干预点</p></div>
  <article><div class="row"><h2>先看一个会改变选择的条件</h2><a href="/study.json" download>下载实验 JSON ↓</a></div>
  <p>${esc(d.findings.find(f=>f.id==='hp-is-local').observation)}</p>
  <p class="hint">在留出局面 2008 把血量固定在 41。切换药水条件，观察同一副牌的变化。再看 2003，检查方向是否相同。</p>
  <div class="actions"><button id="potions">2008 · 清空药水</button><button id="opposite">2003 · 反向变化</button><button id="reverse">2010 · 防御反例</button><button id="multi">1012 · 两次翻转</button></div>
  <div class="actions"><label>局面<select id="case"></select></label>
  <label>干预条件<select id="variant"></select></label>
  <label>当前血量　<input type="number" min="1" id="testhp"></label>
  <label>扫描起点　<input type="number" min="1" id="low"></label></div>
  <div class="callout" id="reading"></div>
  <div class="row"><h3>升级偏好</h3><small><i></i>实验　<i class="gray"></i>原牌组</small></div>
  <div id="studyPlot" class="plot"></div><h3 id="edges"></h3>
  <div id="matrix"></div><button class="primary" id="recheck">重建局面并核对同血量对照</button><div id="recomputed"></div></article>
  <article id="bottles"></article>
  <article><h2>检验规律与反例</h2><p class="hint">每个种子只取第一个符合条件的篝火。同一局内的多个血量点彼此相关。分界统计只纳入单次休息转升级的可比局面。</p>
  ${table(['组别','有效 / 排除','单次休息转升级','分界范围','41 血未选升级'],Object.entries(d.summary).map(([k,s])=>[k==='discovery'?'发现':'留出',s.n+' / '+d.cohorts[k].excluded.length,s.shape_counts.rest_to_smith,s.threshold_min_hp+'–'+s.threshold_max_hp,s.rule_41.non_smith_at_41.length]))}
  ${d.findings.filter(f=>f.kind==='policy').map(facts).join('')}
  ${proof('研究设计、种子与逐局指标',{design:d.design,summary:d.summary,excluded:Object.values(d.cohorts).map(g=>g.excluded)})}</article>
  <article><h2>偏好翻转，收益也翻转了吗？</h2><p>差值均为升级减休息。估值取自后续决策节点，样本终局单列。相同读数可能来自相同的估值状态。</p>
  ${table(['种子','干预','血量','击心估值差','不同估值对 / 总对数','双存活血差','双存活 / 总对数','完整终局对数'],d.rollouts.map(r=>{
    const v=r.summary.value_difference,h=r.summary.next_combat_hp_difference;
    return [r.case_id,variantNames[r.variant],r.hp,v.n?(100*v.mean_smith_minus_rest).toFixed(2)+' 个百分点':'缺失',r.summary.distinct_value_pairs+' / '+r.pairs.length,h.n?h.mean_smith_minus_rest.toFixed(2):'缺失',h.n+' / '+r.pairs.length,r.summary.full_run_pairs.length];
  }))}
  ${d.rollouts.map(r=>r.pairs.map(p=>Object.entries(p.branches).map(([k,b])=>{
    const o=b.outcome;
    if(o?.stop==='next_combat_cleared')return '';
    const status=o?.terminal==='DEATH'?(b.next_combat?.after?'后续阵亡':'阵亡，不计入双存活血差'):o?.heart_win?'击心胜利':o?.cut||b.error||o?.terminal||'未完成';
    return `<p>${r.case_id} · ${variantNames[r.variant]} · 世界 ${p.seed} · ${k==='smith'?'升级':'休息'}分支 · ${esc(status)}</p>`;
  }).join('')).join('')).join('')}
  ${d.findings.filter(f=>f.kind==='rollout').map(facts).join('')}
  ${d.rollouts.map(r=>proof('世界与动作 · '+r.case_id+' · '+variantNames[r.variant],r)).join('')}</article>`;
  for(const [k,cohort] of Object.entries(d.cohorts))for(const c of cohort.cases)$('case').add(new Option((k==='discovery'?'发现':'留出')+' · '+c.seed,c.id));
  $('case').onchange=e=>pick(e.target.value);
  $('recheck').onclick=()=>task('/recheck',{seed:active.seed,hp:+$('testhp').value,variant:$('variant').value},r=>{
   $('recomputed').innerHTML=esc(r.text)+proof('实时逐项结果',r);
  });
  for(const id of ['testhp','low','variant'])$(id).onchange=draw;
  for(const id of ['low','testhp'])$(id).onkeydown=e=>{if(e.key==='Enter')draw()};
  $('potions').onclick=()=>pick('seed-2008','no_potions');
  $('opposite').onclick=()=>pick('seed-2003','no_potions',28);
  $('reverse').onclick=()=>pick('seed-2010','defend',46);
  $('multi').onclick=()=>pick('seed-1012');
  pick('seed-2008','no_potions');
  bottles();
 }
 window.addEventListener('resize',()=>{if(view==='research'&&active)draw()});
 window.researchInit=()=>study?render(study):task('/factor.json',null,f=>{
  factor=f;task('/study.json',null,render);
 });
})();
