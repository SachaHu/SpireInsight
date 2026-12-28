// Run the actual app entry point against non-demo payloads, without a GUI.
import {readFileSync} from 'node:fs';
import {execFileSync} from 'node:child_process';
import {gunzipSync} from 'node:zlib';
import {createContext,runInContext} from 'node:vm';
import assert from 'node:assert/strict';
const read=name=>readFileSync('SpireInsight/'+name,'utf8');
assert.ok(process.argv.length>2,'pass --review-dir paths as positional arguments');
for(const directory of process.argv.slice(2)){
 const payload=JSON.parse(gunzipSync(execFileSync('.venv/Scripts/python.exe',['-X','utf8','-c',
  'from SpireInsight.server import review_payload;import sys;sys.stdout.buffer.write(review_payload(sys.argv[1])[1])',directory],
  {maxBuffer:48*1024*1024})));
 const {trace,guide}=payload;
 assert.deepEqual(payload.notes,{});
 assert.ok(guide.reading.length>0);
 const elements=new Map();
 function get(id){
  if(!elements.has(id))elements.set(id,{value:'',dataset:{view:id},firstElementChild:{},setAttribute(){},
   getBoundingClientRect:()=>({top:0}),querySelector:()=>get('dummy'),scrollIntoView(){}});
  return elements.get(id);
 }
 const urls=[];
 const nav=['lab','replay','practice','research'].map(view=>({dataset:{view},setAttribute(){}}));
 const context=createContext({console,AbortController,location:{hash:'#replay'},history:{replaceState(){}},
  window:{addEventListener(){}},fetch:async url=>{urls.push(url);return {ok:true,json:async()=>payload}},
  document:{body:{hasAttribute:key=>key==='data-local-run'},getElementById:get,createElement:()=>({}),
   querySelectorAll:q=>q==='[data-view]'?nav:[],
   head:{append:s=>{assert.equal(s.src,'review.js');runInContext(read(s.src),context);s.onload()}}}});
 runInContext(read('lessons.js')+'\n'+read('app.js'),context);
 await new Promise(resolve=>setImmediate(resolve));
 assert.deepEqual(urls,['/coach']);
 assert.match(get('replay').innerHTML,/本局导读/);
 assert.doesNotMatch(get('replay').innerHTML,/undefined|局后研究笔记|六个独立种子|留出 7253/);
 assert.equal(+get('step').value,guide.reading[0].index);
 for(const item of guide.reading){
  get('step').value=item.index;
  get('go').onclick();
  const n=trace.nodes[item.index];
  assert.equal(+get('a').value,n.chosen);
  if(item.disagreement)assert.equal(+get('b').value,n.preferred);
  assert.doesNotMatch(get('decision').innerHTML,/局后研究 ·|换 8 个隐藏世界|六个独立种子/);
 }
 get('kind').value='uncertain';
 get('kind').onchange();
 if(trace.seed==='7249'){
  assert.match(get('nodes').innerHTML,/value="5"/);
  get('step').value=62;
  get('go').onclick();
  assert.match(get('decision').innerHTML,/战后楼层不同/);
  assert.match(get('decision').innerHTML,/战后可比 0\/3 对/);
  assert.match(get('decision').innerHTML,/血量差.*—/);
  assert.equal(guide.extended['62'].hp.paired,0);
  assert.deepEqual(guide.extended['14'].pairs.map(p=>p.hp),[2,0,5]);
  get('step').value=5;
  get('go').onclick();
  assert.match(get('decision').innerHTML,/路线不同或节点不明/);
  const old=payload.report.longer.results.find(r=>r.index===62);
  const saved={...old},strict=guide.extended[62];
  old.summary={...old.summary,endpoint_hp:{paired:3,mean_difference:-98765,reliable:true}};
  delete old.alignment;
  for(const bad of [undefined,{...strict,strict:false,hp:old.summary.endpoint_hp},
                    {...strict,pairs:strict.pairs.slice().reverse()}]){
   guide.extended[62]=bad;
   get('step').value=62;
   get('go').onclick();
   const section=get('decision').innerHTML.split('id="extended"')[1].split('</section>')[0];
   assert.match(section,/暂不比较战后生命/);
   assert.doesNotMatch(section,/98765|差异通过筛选|血量差 A/);
   get('kind').value='strong';
   get('kind').onchange();
   assert.doesNotMatch(get('nodes').innerHTML,/value="62"/);
  }
  guide.extended[62]=strict;
  Object.assign(old,saved);
 }
 if(trace.seed==='43')assert.deepEqual(guide.extended['158'].pairs.map(p=>p.hp),[-1,5,-1]);
 await nav[2].onclick();
 for(const item of guide.reading){
  assert.ok(get('practice').innerHTML.includes('#'+item.index+' ·'));
  assert.doesNotMatch(get('practice').innerHTML,/首选|偏好|实走|胜率|<details|配对|战后可比|排除原因/);
  get('localPicks').onclick({target:{closest:()=>({value:'pass'})}});
  assert.match(get('localReveal').innerHTML,/模型首选/);
  get('localNext').onclick();
 }
 await nav[1].onclick();
 assert.deepEqual(urls,['/coach']);
 console.log(trace.seed,trace.steps,'local review and practice verified');
}
