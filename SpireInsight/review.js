'use strict';
(()=>{
 const titles=coachUI.kinds;
 const pretty=n=>titles[n.kind]||n.kind;
 const num=x=>x==null?'—':x.toFixed(2);
 const interval=x=>x?x.map(num).join(' 至 '):'样本不足';
 const dist=v=>v.length?`${num(mean(v))}（${Math.min(...v)}–${Math.max(...v)}）`:'—';
 let trace,selected,report,notes={},guide,compared=new Map();
 const evenNames={identical:'观察表相同',changed:'机制分化',mismatch:'节点或敌阵不同',other:'仍有未解释差异'};
 const rejected=x=>x.even?.pairs.filter(p=>p.status==='mismatch').length||0;
 function evenOverview(){
  if(!guide?.even?.total)return '';
  const {counts,total,holdout}=guide.even;
  const selected=guide.items.filter(x=>x.even?.long);
  const examples=(holdout?.evidence?.rows||[]).filter(r=>[8644,8645].includes(r.seed)&&r.pairs);
  const guards=v=>v.fork.hand.filter(c=>c[0]==='防御').reduce((n,c)=>n+c[3],0);
  const counter=examples.flatMap(r=>r.pairs.map((p,j)=>[r.seed+' · '+(j+1),
   esc(r.root.monsters[0].name),guards(p.a)+' / '+guards(p.b),
   p.a.long.end?.resources.hp??'—',p.b.long.end?.resources.hp??'—']));
  return `<section class="insight"><h3>资源持平，下一手也一样吗？</h3>
   <p>${total} 步的短期资源持平。${counts.changed||0} 步至少一对有可指出的差异，${counts.identical||0} 步两对终点观察表都相同。其余 ${counts.other||0} 步还有未解释差异，${counts.mismatch||0} 步位置或敌阵不齐。</p>
   <div class="actions">${selected.map(x=>`<button data-jump="${x.index}">#${x.index}　${esc(x.even.focus.join('、'))}</button>`).join('')}</div>
   ${selected.length?'<small>每项选择两对合计差异较大的步骤。这里只看下一回合的分化程度，不能按它判断胜负。</small>':''}
   ${holdout?`<details><summary>独立局面检验 · 同样先防御，结果如何？</summary><p>${esc(holdout.text)}</p>
   ${counter.length?table(['种子 · 世界','敌人','下一手防御张数（先防 / 先打）','先防战后生命','先打战后生命'],counter):''}
   <p>表中手牌是下一回合才观察到的信息，不能据此假定行动前知道抽牌顺序。筛选范围为手牌、能量、能力与策略候选。每局只查前 130 步，同一起点的两对共享可见状态。</p>
   ${proof('留出筛选与逐对动作',holdout.evidence)}</details>`:''}</section>`;
 }
 function mechanism(x){
  if(!x)return '';
  const status=(p,l)=>{
   const s=p.action;
   if(s.status==='later')return '第 '+s.step+' 步执行同名操作';
   if(s.status==='other_target')return '同名改目标';
   if(s.status==='replaced')return '此处换选另一项';
   if(s.status==='same_label')return '首步同名';
   if(l?.b.first_seen)return '延至第 '+l.b.first_seen[1]+' 回合才出现同名操作';
   return l?.b.stop==='combat_end'?'至战后未见同名操作':'短窗口内未见同名操作';
  };
  const pairRows=x.pairs.map((p,j)=>[j+1,evenNames[p.status],status(p,x.long?.[j]),
   p.options?.join(' / ')||'—',p.engine_counts?.join(' / ')||'—']);
  const show=v=>Array.isArray(v)?esc(v.join('、')||'—'):v;
  const diffs=x.pairs.flatMap((p,j)=>Object.entries(p.changes).map(([k,v])=>[j+1,k==='可选指令'?'策略候选':esc(k),...v.map(show)]));
  const prev={SKILL:'技能',POWER:'能力',ATTACK:'攻击'};
  const history=x.pairs.map((p,j)=>p.previous?`<p>世界 ${j+1} 的上一张牌类型为 ${p.previous.map(v=>prev[v]||esc(v)).join(' / ')}。历史字段不同，尚未验证是否影响后续。</p>`:'').join('');
  const stop=v=>v.terminal==='VICTORY'?'胜利':v.terminal==='DEATH'?'死亡':v.stop==='combat_end'?'战后':esc(v.cut||v.stop);
  const delta=v=>v==null?'不比较':v>0?'+'+v:v;
  const verdict=x.category==='changed'?'发现差异 · '+x.fields.map(k=>k==='可选指令'?'策略候选':k).join('、'):evenNames[x.category];
  const prompt=x.fields.includes('手牌与费用')?'把不能打的牌和付不起的牌先划掉。剩下的组合能否同时防住来袭、处理首要目标？':
   x.fields.includes('格挡')?'下次受击前还有多少格挡能留下？检查这部分能否真的抵掉伤害。':
   x.fields.includes('能力与状态')?'看下一次触发前是否还有合适的牌或攻击。状态层数不等于实际收益。':
   x.fields.includes('抽牌堆构成')?'还差几次抽牌才需要洗牌？先核对关键牌在哪一堆。':'';
  return `<details ${x.long?'open':''}><summary>${esc(verdict)}</summary>
   ${x.lesson||prompt?'<p>'+esc(x.lesson||prompt)+'</p>':''}
   ${table(['世界','短期终点','替代分支如何处理实走动作','策略候选数','引擎指令数'],pairRows)}
   ${history}${diffs.length?table(['世界','差异','实走侧','替代侧'],diffs):''}
   ${x.long?`<h3>从同一世界的短期终点继续</h3>
    ${table(['世界','再过一回合生命差','战后生命差','实走 / 替代'],x.long.map((p,j)=>[j+1,delta(p.second),delta(p.end),stop(p.a)+' / '+stop(p.b)]))}
    <p>生命差为实走减替代。同幕、层、回合、决策类型与敌阵都一致才比较。战后和终局分列，两对无法估计胜率。</p>`:''}
   <p class="hint">两列或斜线前后依次为实走、替代。清单只列扣除共同项后各自多出的内容。策略候选经模型动作掩码筛选，指令数可能包含重复牌与不同目标。动作按显示名追踪，不能辨别同名副本。抽牌和弃牌堆只看公开构成，无法推出隐藏顺序。观察表相同也不能保证未来一致。</p>
   ${proof('世界编号、终点摘要和续跑记录',x)}</details>`;
 }
 function digestPanel(){
  if(!guide)return '';
  const g=guide.groups;
  const key=guide.items.filter(x=>x.deep||x.shop?.evidence?.leave);
  return `<article><h2>哪些判断值得复查？</h2>
   ${guide.warning?`<p class="hint">${esc(guide.warning)}</p>`:''}
   ${guide.reading?`<h3>本局导读 · 最多五步</h3>
   <p>先看记录与首选不同的步骤，再看终点可比、已有延长实验或发生首选翻转的步骤。每层每类最多一条。实验室和策略研究使用各自的示例。</p>
   ${guide.reading.map(v=>`<p><button class="jump" data-jump="${v.index}">#${v.index}　${esc(guide.items[v.index].a)} / ${esc(guide.items[v.index].b)}</button>　${esc(v.reason)}</p>`).join('')||'没有可安全分支的记录。'}`:''}
   <p>在时间轴筛选「优先复查」查看生命差较大、胜负不同或记录与首选有分歧的步骤。优先级只表示复查线索，不给操作打分。</p>
   ${key.length?'<small>延长实验 · 购物顺序与能力部署</small>':''}
   <div class="actions">${key.map(x=>`<button data-jump="${x.index}">#${x.index}　${esc(x.a)}</button>`).join('')}</div>
   <details><summary>各类决策的证据覆盖</summary>
    ${table(['类型','总数','有替代推演','至少一对同层同阶段','持平后发现位置或敌阵不齐','有生命差','条件翻转','优先复查'],
      Object.entries(g).map(([k,v])=>[k==='power'?'部署能力':k==='combat_turn'?'其他战斗':esc(titles[k]||k),v.total,v.paired,v.paired-(v.unaligned||0),guide.even?guide.items.filter(x=>x.kind===k&&rejected(x)).length:'未核对',v.hp_signal,v.direct,v.priority]))}
    <p>能力牌按实走动作单列。优先复查包括同边界至少一对生命差达到 6 点、双方终局胜负不同或实走与首选不同。条件翻转仅计引擎干预后可选动作不变且首选标签变化，忽略单纯手牌位置。生命差包含回血，样本不足以判断长期优劣。</p></details>${evenOverview()}</article>`;
 }
 function evidenceCard(n){
  const x=guide?.items[n.index];
  if(!x)return '';
  if(!x.total)return `<p class="hint">${x.level==='single'?'只有一个动作，按流程记录。':'未安全建立对照。'}</p>`;
  const level={contrast:'有资源差',flat:'追踪指标未分开',partial:'部分终点可比',unaligned:'终点不齐'}[x.level];
  const metric=x.delta?` · ${x.metric}差 ${x.delta.map(v=>v>0?'+'+v:v).join('、')}`:'';
  const bounds=x.matched?`${x.boundary} · ${x.matched}/${x.total} 对同层同阶段${metric}`:'不计算资源差，检查终局、截断或路径变化';
  const validation=guide.power_check;
  return `<section class="insight"><small>短推演 · ${level} · 仅供复查</small>
   <h3>${esc(x.a)}　与　${esc(x.b)}</h3>
   <p>${esc(bounds)}。${x.delta?'按实走减替代，':''}不能据此推断胜率。</p>
   ${rejected(x)?`<p>进一步核对后，${rejected(x)}/${x.total} 对节点或敌阵不齐，排除这些机制对照。</p>`:''}
   ${mechanism(x.even)}
   ${x.fire?.length?`<p>篝火后续选择（实走 / 替代） · ${esc([...new Set(x.fire.map(v=>v.join(' / ')))].join('；'))}</p>`:''}
   ${x.returns?.length?`<p>${x.returns.length}/${x.total} 条替代分支后来也执行了同名操作。先后顺序可能比是否执行更值得比较，不能认定是同一张牌。</p>`:''}
   ${x.flip?`<p>单独改变「${esc(x.flip.factor)}」，策略首选转为「${esc(x.flip.winner)}」。只检验了偏好。</p>`:''}
   ${x.shop?`<p>${esc(x.shop.text)}</p>${proof('离店清单与分支记录',x.shop.evidence)}`:
     x.priority||x.kind!=='combat_turn'?`<p class="actual">${esc(x.question)}</p>`:`<details><summary>换一局先检查什么？</summary>${esc(x.question)}</details>`}
   ${x.deep?`<h3>换 8 个隐藏世界追到战后或终局</h3><p>${esc(x.deep.text)} 这批与短推演的世界不同，不能逐对相减。</p>${proof('延长配对与终点',x.deep.evidence)}`:''}
   ${x.kind==='power'&&validation?`<details><summary>换一局，先部署能力也划算吗？</summary>
    <p>六个独立种子前 220 步，五局出现可对照的首次能力部署。每局三对，比较战后生命，不混合不同能力或对手。后续仍可能打出同一张牌，用药也会改变代价。</p>
    ${table(['种子','先部署','替代动作','战后生命差'],validation.rows.map(([seed,a,b,d])=>[seed,esc(a),esc(b),d.join('、')]))}
    ${proof('留出局前缀、世界与后续动作',validation.evidence)}</details>`:''}
   <details><summary>这条判断依据哪些记录？</summary><p>步骤 #${x.index} 的行动前状态、下方短推演逐对终点${x.flip?'、条件表原始记录第 '+(x.flip.test+1)+' 项':''}。比较生命、药水数、金币、牌数、生命上限，另在下回合阵容一致时比较敌方生命。首先展示一项非零差值。持平仍可能有能力、抽牌和后续路线差异。</p></details></section>`;
 }
 function aligned(r){
  if(r.horizon!=='combat')return r;
  // A manual comparison can use different actions or worlds at this same step.
  const a=r.alignment??(report.longer.results.includes(r)?guide?.extended?.[r.index]:null);
  const valid=a?.strict===true&&a.hp&&Array.isArray(a.pairs)&&a.pairs.length===r.pairs.length&&
   a.pairs.every((p,j)=>p?.world===r.pairs[j].seed&&(p.reason||Number.isFinite(p.hp)))&&
   a.hp.paired===a.pairs.filter(p=>!p.reason).length;
  return {...r,alignment:valid?a:null,summary:{...r.summary,endpoint_hp:valid?a.hp:null}};
 }
 function comparison(raw){
  const r=aligned(raw);
  const s=r.summary,v=s.value,h=s.endpoint_hp,run=r.horizon==='run';
  const stats=run?s:h;
  const outcome=x=>x.cut?'截断 · '+esc(x.cut):x.terminal?esc(x.terminal):(x.end?x.end.floor+' 层 · 生命 '+x.end.hp:'缺少读数');
  const unique=new Set(r.pairs.filter(p=>p.a.value.probability!=null&&p.b.value.probability!=null).map(p=>[p.a.value.probability,p.b.value.probability].join('/'))).size;
  return `<h3>配对推演 · A ${r.action_a} / B ${r.action_b}</h3>
  <p class="hint">先重采样隐藏信息，再从同一世界分别强制首步。${s.paired} / ${r.requested} 对完成，${s.cut} 对截断。模型估值有 ${unique} 组不同读数。${run?'':h?`战后可比 ${h.paired}/${r.requested} 对，已核对楼层、沿途节点、入战敌阵与初始血量、出口类型。`:'缺少有效的严格核对记录，暂不比较战后生命。'}</p>
  ${table(['测量项','A','B','有效对数'],[
    ['击心率估值',pct(v.a),pct(v.b),v.paired],
    run?['终局实测胜率',pct(s.win_a),pct(s.win_b),s.paired]:['战后生命均值',num(h?.a),num(h?.b),h?.paired??'未核对']
  ])}
  ${stats?`<div class="callout">${run?'胜负差':'血量差'} A − B　${num(stats.mean_difference)}　·　95% 区间 ${interval(stats.ci95)}<br>
  ${stats.reliable?'该时域下差异通过筛选，仍限于这次采样。':'证据不足，保留两种选择。'}${run?'':'短期资源差无法代替终局胜负。'}</div>`:''}
  <h3>共享世界</h3>${table(['世界','A 结果','B 结果','战后生命差','排除原因','A 估值','B 估值'],r.pairs.map((p,j)=>{
   const v=r.alignment?.pairs[j];
   return [p.seed,outcome(p.a),outcome(p.b),v&&!v.reason?v.hp:'—',v?esc(v.reason||'—'):run?'—':'未核对',pct(p.a.value.probability),pct(p.b.value.probability)];
  }))}
  <details open><summary>逐层资源 · 均值与范围</summary><p class="hint">仅统计双方都到达的楼层，按首次决策取值。路径不同可能遇到不同房间。</p>
  ${table(['层','对数','生命 A','生命 B','金币 A','金币 B'],s.resources.map(f=>[f.floor,f.n,dist(f.a.hp),dist(f.b.hp),dist(f.a.gold),dist(f.b.gold)]))}</details>
  ${proof('重采样编号、估值时点、逐步轨迹与截断原因',r)}`;
 }
 function routeTable(note){
  if(!note.routes)return '';
  const rows=note.routes.flatMap(g=>g.rows.map((r,j)=>{
   const delta=r.route_delta?.map(x=>x>0?'+'+x:String(x))||['—','—','—'];
   return [esc(g.label)+' · '+(j+1),g.act+'幕 '+g.target+'层',
    r.route_delta?(r.same_node?'同节点':'不同节点'):esc('不比较 · 精英 '+r.stops[0]+' / 篝火 '+r.stops[1]),
    r.path_match?'同路':'异路',r.enemy_match?'匹配':'不匹配',...delta,r.lowest?.join(' / ')||'—',r.health.join(' 对 ')];
  }));
  return `<h3>固定 43 血 · 走完四层再看</h3>
   <p>下表独立于滑块。先打精英减先去篝火，均在目标层返回地图时比较。遇敌只核对进层时可见的敌人与楼层，可能遗漏事件触发的战斗。每组的三个编号代表三个隐藏世界。</p>
   <p>最低血量按先战 / 先去篝火排列，只统计操作前可见的生命，含起点与终点。两侧最低值可能在不同楼层。</p>
   ${table(['起点 · 世界','地图边界','位置或停止原因','路径','遇敌','生命差','用药差','遗物差','最低血量','终点生命/上限'],rows)}
   <p>${esc(note.route_lesson)}</p>`;
 }
 function sweep(note){
  if(!note?.intervals)return '';
  const s=note.evidence.sweep.base.state;
  return `<h3>什么条件会改变选择？</h3><label>试调生命 · <output id="tryValue"></output>
   <input type="range" id="tryHP" min="1" max="${s.max_hp}" value="${s.hp}" style="width:100%"></label>
   <div id="tryChoices" aria-live="polite"></div>
   <p>${esc(note.exercise)}</p><details><summary>全部首选区间</summary>${note.intervals.map(x=>'<p>'+esc(x)+'</p>').join('')}</details>
   <h3>原局的实际推演</h3><p>${esc(note.outcomes)}</p>${routeTable(note)}<h3>换一局怎么判断？</h3><p>${esc(note.transfer)}</p>`;
 }
 function updateSweep(note,hp){
  const s=note.evidence.sweep;
  $('tryValue').textContent=hp+' / '+s.base.state.max_hp+'　·　原局 '+s.base.state.hp;
  $('tryChoices').innerHTML=ranking([s.base,...s.variants.map(x=>x.scan)],hp);
 }
 function ranking(scans,hp){
  const rows=scans.map(x=>{
   const point=x.points[hp-1],a=point.preferred;
   const second=x.order.filter(o=>o!==a).sort((u,v)=>point.p[x.order.indexOf(v)]-point.p[x.order.indexOf(u)])[0];
   const cell=id=>esc(x.options[id])+' '+pct(point.p[x.order.indexOf(id)]);
   return [esc(x.label),cell(a),cell(second)];
  });
  return table(['同血量比较','策略首选','次选'],rows);
 }
 const prompts=[
  [314,43,'先战还是先整备？','第 3 列打精英后最快一步到篝火。第 1 列现在就能休整，再到篝火最快五步。原有钢之精华和火焰药水。你愿意为这场战斗用掉哪瓶药？'],
  [593,75,'这副牌需要什么？','28 张牌，有坚不可摧、重振精神、两张黑暗之拥和无惧疼痛，原有敏捷药水。你更担心来不及启动，还是格挡留不到下一回合？'],
  [940,27,'要不要再加一张牌？','36 张牌，已有壁垒和放血。想想高格挡、剩余能量和攻击牌需要在哪一回合同时出现。']
 ];
 function practice(i=0){
  if(guide?.reading){
   const root=$('practice'),entry=guide.reading[i];
   if(!entry){root.textContent='本局没有可安全比较的练习节点。';return}
   const n=trace.nodes[entry.index],row=report.rows[n.index],d=row.description;
   const opts=n.options.slice().sort((a,b)=>a.action-b.action);
   root.innerHTML=`<article><small>本局练习 · ${esc(trace.seed)} · #${n.index} · ${i+1}/${guide.reading.length}</small>
    <h2>${esc(pretty(n))} · 你会怎么做？</h2><p>${esc(d.context)}</p>
    <p>按动作编号排列。当前记录不含完整画面，可以选择证据不足。</p>
    <div id="localPicks" class="actions">${opts.map(o=>`<button value="${o.action}">${esc(d.labels[o.action])}</button>`).join('')}<button value="pass">证据不足</button></div>
    <div id="localReveal" aria-live="polite"></div><button id="localNext">下一题</button></article>`;
   $('localPicks').onclick=e=>{
    const b=e.target.closest('button');
    if(!b)return;
    const onPair=[row.experiment.a,row.experiment.b].includes(Number(b.value));
    $('localReveal').innerHTML=`<p>你的判断 · ${b.value==='pass'?'证据不足':esc(d.labels[b.value])}</p>
     <p>记录动作 · ${esc(d.labels[n.chosen])}　模型首选 · ${esc(d.labels[n.preferred])}</p>
     ${!onPair?'<p>以下实验只比较记录中的两个分支，未对你的选择打分。</p>':''}
     ${evidenceCard(n)}${coachUI.simulations(row)}`;
   };
   $('localNext').onclick=()=>{practice((i+1)%guide.reading.length);root.scrollIntoView({block:'start'})};
   return;
  }
  const root=$('practice'),[step,start,title,question]=prompts[i],note=notes[step];
  if(!note?.intervals){root.textContent='当前对局没有对应的练习数据。';return}
  const {base,variants}=note.evidence.sweep,scans=[base,...variants.map(v=>v.scan)];
  root.innerHTML=`<article><small>模拟对局 · A20H · ${i+1} / ${prompts.length}</small>
   <h2>${title}</h2><p>${question}</p>
   <label>当前生命 <output id="quizValue"></output>
    <input id="quizHP" type="range" min="1" max="${base.state.max_hp}" value="${start}" style="width:100%"></label>
   <label>其他条件<select id="quizVariant">${scans.map((s,j)=>`<option value="${j}">${j?esc(s.label):'保持原有条件'}</option>`).join('')}</select></label>
   <p>先选你的做法，再看证据。可以保留判断，不按模型一致率打分。</p>
   <div class="actions" id="quizActions">${[...base.order,'pass'].map(id=>`<button value="${id}" aria-pressed="false">${esc(base.options[id]||'证据不足')}</button>`).join('')}</div>
   <div id="quizEvidence" aria-live="polite"></div>
   <button id="quizNext">${i+1===prompts.length?'回到第一题':'下一题'}</button></article>`;
  const life=$('quizHP'),variant=$('quizVariant'),out=$('quizEvidence'),actions=$('quizActions');
  function reset(){
   out.innerHTML='';
   $('quizValue').textContent=life.value+' / '+base.state.max_hp;
   for(const b of actions.children)b.setAttribute('aria-pressed','false');
  }
  life.oninput=variant.onchange=reset;
  reset();
  actions.onclick=e=>{
   const b=e.target.closest('button');
   if(!b)return;
   reset();
   b.setAttribute('aria-pressed','true');
   const h=+life.value,s=scans[+variant.value],k=s.order.findIndex(id=>String(id)===b.value);
   const choice=k<0?'证据不足':esc(s.options[b.value])+'（偏好 '+pct(s.points[h-1].p[k])+'）';
   const first=x=>x.options[x.points[h-1].preferred];
   const changes=scans.slice(1).filter(x=>first(x)!==first(base));
   const contrast=s!==base?(first(s)===first(base)?'只改这个条件，首选仍是'+first(s):'只改这个条件，首选从'+first(base)+'变成'+first(s)):
    changes.length?'分别试改条件时，会改变首选的有 '+changes.map(x=>x.label).join('、'):'已测的其他条件都没有改变首选';
   out.innerHTML=`<h3>你的判断 · ${choice}</h3><p>当前 ${h} 血 · ${esc(s===base?'保持原有条件':s.label)}。${esc(contrast)}。百分比是模型偏好，不能当作胜率。</p>
    ${ranking(s===base?scans:[s,base],h)}
    <p>${esc(note.exercise)}</p>${note.intervals.map(x=>'<p>'+esc(x)+'</p>').join('')}
    <h3>仅原局 ${base.state.hp} 血 · 未改动条件</h3><p>${esc(note.outcomes)}</p><p class="hint">${esc(note.caution)}</p>
    ${routeTable(note)}<h3>换一局先检查什么？</h3><p>${esc(note.transfer)}</p>
    ${proof('复核 #'+step+' 的策略与配对数据',note.evidence)}`;
  };
  $('quizNext').onclick=()=>{
   practice((i+1)%prompts.length);
   root.scrollIntoView({block:'start'});
  };
 }
 function choose(n){
  cancel();selected=n;
  const row=report.rows[n.index];
  const note=notes[n.index];
  const longer=report.longer.results.find(x=>x.index===n.index);
  const name=a=>esc(coachUI.label(row,a));
  $('step').value=n.index;
  for(const b of document.querySelectorAll('#nodes button'))b.setAttribute('aria-pressed',+b.value===n.index);
  const opts=n.options.slice().sort((a,b)=>b.probability-a.probability);
  const options=opts.map(o=>`<option value="${o.action}">${o.action} · ${name(o.action)}</option>`).join('');
  $('decision').innerHTML=`<div class="row"><div><h2>第 ${n.floor} 层 · ${pretty(n)}</h2><small>步骤 #${n.index} · ${n.replayable?'可重放':'缺少信息'}</small></div>
  ${window.spireCoach?'<button type="button" id="open-coach" aria-expanded="false" aria-controls="coach-panel">问 AI 教练</button>':''}</div>
  <p>生命 ${n.hp} / ${n.max_hp}　·　${n.gold} 金币　·　${n.deck_size} 张牌</p>
  <p class="hint">实走 ${n.chosen} · 模型首选 ${n.preferred} · 原始估值未记录</p>
  ${evidenceCard(n)}
  ${coachUI.lesson(row)}
  ${note?`<section class="insight" id="fieldnote"><small>局后研究 · 仅用于复盘</small>
   <h3>${esc(note.title)}</h3>${note.text.split('\n').map(x=>'<p>'+esc(x)+'</p>').join('')}${sweep(note)}<p class="hint">${esc(note.caution)}</p>
   ${note.turns?table(['第八对起手','回合4末格挡','回合5撞击前格挡','回合5末格挡','回合6初生命','战后生命'],note.turns.map((v,j)=>[j?'打击':'重振精神',...v])):''}
   ${proof('复核样本与逐对数据',note.evidence)}</section>`:''}
  ${table(['动作','策略偏好','轨迹'],opts.map(o=>[o.action+' · '+name(o.action),pct(o.probability),o.action===n.chosen?'已执行':'']))}
  <button id="verify" class="link">从头重放并核对节点</button><div id="checked"></div>
  ${proof('节点证据与观察摘要',n)}
  ${coachUI.sensitivity(row)}
  ${coachUI.simulations(row)}
  ${longer?`<section id="extended" class="insight"><h3>继续到战斗结束 · 已计算</h3>
  <p class="hint">自动选取本幕同类型中替代动作偏好最高的一步。延长推演复用了前两个世界，不能与上方样本相加。</p>
  <p>A · ${name(longer.action_a)}　/　B · ${name(longer.action_b)}</p>${comparison(longer)}</section>`:''}
  <h3>进一步验证</h3>
  ${n.branchable&&n.options.length>1?`<div class="actions"><label>动作 A<select id="a">${options}</select></label><label>动作 B<select id="b">${options}</select></label></div>
  <div class="actions"><label>推演终点<select id="horizon"><option value="combat">下一场战斗结束</option><option value="run">整局结束</option></select></label>
  <label>世界对数<select id="count">${[1,2,4,8,16,32].map(i=>'<option>'+i+'</option>').join('')}</select></label>
  <button class="primary" id="branch">重放并对比</button></div>`:`<p>无法分支 · ${esc(n.reason||'没有替代操作')}</p>`}
  <div id="comparison"></div>`;
  window.spireCoach?.select(n.index,report.trace_sha256,`第 ${n.floor} 层 · ${pretty(n)} · #${n.index}`,$('open-coach'),n.options);
  if(note?.intervals){
   $('tryHP').oninput=()=>updateSweep(note,+$('tryHP').value);
   updateSweep(note,n.hp);
  }
  $('verify').onclick=()=>task('/review-verify',{trace_sha256:report.trace_sha256,index:n.index},r=>{
   $('checked').innerHTML='已核对观察、动作与首选。'+proof('重放输出',r);
  });
  if(!n.branchable||opts.length<2)return;
  $('a').value=n.chosen;
  $('b').value=row.experiment.b;
  const prior=compared.get(n.index);
  if(prior){
   $('a').value=prior.action_a;
   $('b').value=prior.action_b;
   $('horizon').value=prior.horizon;
   $('count').value=prior.requested;
   $('comparison').innerHTML=comparison(prior);
  }
  for(const id of ['a','b','horizon','count'])$(id).onchange=()=>{cancel();$('comparison').replaceChildren()};
  $('branch').onclick=()=>{
   $('comparison').replaceChildren();
   if($('a').value===$('b').value)return cancel('请选两个不同的动作');
   task('/review-compare',{trace_sha256:report.trace_sha256,index:n.index,a:+$('a').value,b:+$('b').value,n:+$('count').value,short:$('horizon').value==='combat'},r=>{
    compared.set(n.index,r);
    $('comparison').innerHTML=comparison(r);
   });
  };
 }
 function list(index=null){
  cancel();
  const k=$('kind').value;
  const q=$('lookup').value.trim().toLowerCase();
  const rows=trace.nodes.filter(n=>{
   const row=report.rows[n.index];
   if(q && ![row.description.title,notes[n.index]?.title,pretty(n),n.floor+'层','#'+n.index,...n.options.map(o=>o.label)].join(' ').toLowerCase().includes(q))return false;
   if(k==='all')return true;
   if(k==='notes')return !!notes[n.index];
   if(k==='priority')return guide.items[n.index].priority===2;
   if(k==='power')return guide.items[n.index].kind==='power';
   if(k==='deferred')return !!guide.items[n.index].returns?.length;
   if(k.startsWith('even-'))return guide.items[n.index].even?.category===k.slice(5);
   if(k==='uncertain')return ['partial','unaligned'].includes(guide.items[n.index].level)||rejected(guide.items[n.index]);
   if(k==='extended')return report.longer.results.some(x=>x.index===n.index);
   if(k==='close')return n.options.length>1 && Math.max(...n.options.map(o=>o.probability))<.65;
   if(k==='flips'||k==='probes')return row.attribution.tests.some(x=>x.flipped&&x.comparison==='same_actions'&&x.type===(k==='flips'?'game_edit':'observation_probe'));
   if(k==='different')return n.chosen!==n.preferred;
   if(k==='strong'){
    return [compared.get(n.index),report.longer.results.find(x=>x.index===n.index)].some(
     r=>r && (r.horizon==='run'?r.summary:aligned(r).summary.endpoint_hp)?.reliable);
   }
   return n.kind===k;
  });
  $('hits').textContent=rows.length+' 项';
  $('nodes').innerHTML=rows.map(n=>`<button value="${n.index}"><small>#${n.index}　${n.floor} 层 · ${pretty(n)}　${n.hp} 血</small><br>${esc(report.rows[n.index].description.title)}</button>`).join('');
  $('nodes').scrollTop=0;
  if(rows.length)choose(index===null?rows[0]:trace.nodes[index]);
  else {
   window.spireCoach?.clear();
   $('decision').textContent=k==='strong'?'暂无通过可靠性筛选的差异。预计算与手动推演均须至少 8 对完整样本，且区间排除零。':'没有符合条件的节点。';
  }
 }
 function jump(i){
  if(!Number.isInteger(i)||!trace.nodes[i])return cancel('步骤超出对局范围');
  const b=$('nodes').querySelector('button[value="'+i+'"]');
  if(b)choose(trace.nodes[i]);
  else{$('kind').value='all';$('lookup').value='';list(i)}
  const button=$('nodes').querySelector('button[aria-pressed=true]');
  $('nodes').scrollTop+=button.getBoundingClientRect().top-$('nodes').getBoundingClientRect().top-60;
  $('decision').scrollIntoView({block:'start'});
 }
 function render(payload){
  trace=payload.trace;report=payload.report;notes=payload.notes||{};guide=payload.guide;
  const s=report.strategy;
  const filters=Object.entries(titles).map(([k,v])=>`<option value="${k}">${v}</option>`).join('');
  $('replay').innerHTML=`<div class="hero"><small>RUN　/　${esc(trace.seed)}　 ·　 A20H　 ·　 pi3c10</small><h1>从整局走势回到每一步</h1>
  <p>${trace.actor==='supplied_actions'?'导入动作 · 离线引擎重建':'模型生成对局'}　·　${trace.steps} 步　·　${s.acts.length} 幕　·　${s.acts.reduce((n,a)=>n+a.combats.length,0)} 场战斗　·　${trace.win?'击心胜利':esc(trace.terminal)}</p></div>
  ${coachUI.overview(trace,report)}
  ${digestPanel()}
  ${notes[4]?`<article><h2>把结论放到更远的回合里检验</h2>
   <p>选择一条研究笔记，回看当时有哪些选项，再看其他世界中的结果。</p>
   <div class="actions">${[314,593,940,71,4,15,303,347,356,363].filter(i=>notes[i]).map(i=>`<button class="jump" data-jump="${i}">#${i}　${esc(notes[i].title)}</button>`).join('')}</div></article>`:''}
  <div class="layout"><article class="rail"><div class="row"><label for="kind">决策时间轴</label><small id="hits"></small></div>
  <select id="kind"><option value="all">全部步骤</option><option value="extended">自动延长推演至战后</option><option value="flips">引擎干预后首选翻转</option><option value="probes">仅看输入探针有翻转的步骤</option>
  ${Object.keys(notes).length?'<option value="notes">局后研究笔记</option>':''}
  ${guide?'<option value="priority">优先复查</option><option value="power">能力牌部署</option><option value="deferred">替代分支后来也做了同名操作</option><option value="uncertain">部分或全部终点不齐</option>':''}
  ${guide?.even?Object.entries(evenNames).map(([id,name])=>`<option value="even-${id}">资源持平 · ${name}</option>`).join(''):''}
  <option value="different">实走与首选不同</option><option value="close">最高单项偏好低于 65%</option><option value="strong">深入推演中的可靠差异</option>${filters}</select>
  <input id="lookup" type="search" aria-label="搜索节点" placeholder="搜索操作、英文卡名、楼层">
  <div class="actions"><button id="prev" aria-label="上一步">←</button><input id="step" aria-label="跳到步骤" type="number" min="0" max="${trace.steps-1}"><button id="go">跳转</button><button id="next" aria-label="下一步">→</button></div>
  <div class="timeline" id="nodes"></div></article>
  <article id="decision"></article></div>`;
  $('kind').value=guide?.reading?.length?'all':trace.nodes.some(n=>n.kind==='campfire')?'campfire':'all';
  $('kind').onchange=()=>list();
  $('lookup').oninput=()=>list();
  $('prev').onclick=()=>jump(+$('step').value-1);
  $('next').onclick=()=>jump(+$('step').value+1);
  $('go').onclick=()=>jump(+$('step').value);
  $('step').onkeydown=e=>{if(e.key==='Enter')jump(+$('step').value)};
  $('replay').onclick=e=>{
   const b=e.target.closest('button');
   if(!b)return;
   if(b.dataset.jump!==undefined)jump(+b.dataset.jump);
   if(b.dataset.act!==undefined)coachUI.actPanel(trace,report,+b.dataset.act,jump);
   if(b.closest('#nodes')){
    choose(trace.nodes[+b.value]);
    if(window.innerWidth<=850)$('decision').scrollIntoView();
   }
  };
  coachUI.actPanel(trace,report,0,jump);
  list(guide?.reading?.[0]?.index??null);
 }
 window.replayInit=()=>trace?render({trace,report,notes,guide}):task('/coach',null,render);
 window.practiceInit=()=>trace?practice():task('/coach',null,p=>{
  trace=p.trace;report=p.report;notes=p.notes||{};guide=p.guide;practice();
 });
})();
