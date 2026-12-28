// DOM-independent smoke check. No browser, OS input or running server required.
import {readFileSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';
import {execFileSync} from 'node:child_process';
import {runInNewContext} from 'node:vm';
import assert from 'node:assert/strict';
const payload=JSON.parse(gunzipSync(execFileSync('.venv/Scripts/python.exe',['-c',
 'from SpireInsight.server import review_payload,HERE;import sys;sys.stdout.buffer.write(review_payload(HERE)[1])'],
 {maxBuffer:12*1024*1024})));
const elements=new Map();
function get(id){
 if(!elements.has(id)) elements.set(id,{value:'',scrollTop:0,firstElementChild:{},getBoundingClientRect:()=>({top:0}),
   querySelector:()=>get('dummy'),scrollIntoView:()=>{},addEventListener:()=>{}});
 return elements.get(id);
}
const context={console,window:{addEventListener(){}},document:{getElementById:get,querySelectorAll:()=>[]}};
const read=name=>readFileSync('SpireInsight/'+name,'utf8');
const base=read('app.js').split('if(window.archive)init(')[0];
runInNewContext(base+'\n'+read('lessons.js')+'\n'+read('review.js'),context);
context.task=(url,params,apply)=>{assert.equal(url,'/coach');apply(payload)};
assert.match(read('index.html'),/data-view="practice"/);
const button=value=>({value,setAttribute(k,v){this[k]=v}});
const actions=get('quizActions'),life=get('quizHP'),variant=get('quizVariant'),out=get('quizEvidence');
function prepare(h){
 actions.children=[];
 life.value=h;
 variant.value=variant.selectedIndex=0;
}
function blind(){
 assert.doesNotMatch(get('practice').innerHTML.replaceAll('width:100%',''),/首选|偏好|%|<details|战后|翻转|胜率|7251|7253|最低血量|生命差/);
 assert.equal(out.innerHTML,'');
}
function reveal(id){
 const b=actions.children.find(x=>x.value===id);
 actions.onclick({target:{closest:()=>b}});
 assert.equal(b['aria-pressed'],'true');
 assert.match(out.innerHTML,/不能当作胜率/);
 assert.doesNotMatch(out.innerHTML,/答对|答错|正确答案|undefined/);
 return out.innerHTML;
}
prepare(43);
context.window.practiceInit();
for(const [step,h,change,expected,limit] of [[314,43,2,'篝火','不能判定哪条路线更省血'],
 [593,75,2,'壁垒','没有测试叠加'],[940,27,1,'跳过选牌','继续降低生命又回到跳过']]){
 blind();
 const note=payload.notes[step],base=note.evidence.sweep.base;
 assert.ok(get('practice').innerHTML.includes('value="'+h+'"'));
 actions.children=[...base.order.map(String),'pass'].map(button);
 for(const b of actions.children){
  const html=reveal(b.value);
  assert.ok(html.includes(note.outcomes)&&html.includes(note.transfer)&&html.includes(limit));
  assert.ok(html.includes('仅原局 '+base.state.hp+' 血'));
  if(step===314){
   assert.ok(html.includes('下表独立于滑块'));
   assert.match(html,/留出 7253 · 3<\/td><td>1幕 9层<\/td><td>不同节点<\/td><td>异路<\/td><td>不匹配<\/td><td>-17<\/td><td>\+2<\/td><td>\+2/);
  }
 }
 variant.value=variant.selectedIndex=change;
 variant.onchange();
 blind();
 assert.ok(actions.children.every(b=>b['aria-pressed']==='false'));
 const changed=reveal('pass');
 assert.ok(changed.match(/<tr><td>[^<]*<\/td><td>([^<]+)/)[1].startsWith(expected));
 assert.ok(changed.includes('变成'+expected));
 life.value=1;
 life.oninput();
 blind();
 assert.ok(reveal('pass').includes('首选仍是'));
 prepare(step===314?75:step===593?27:43);
 get('quizNext').onclick();
}
blind();
console.log('3 blind prompts, all choices, abstention, changed conditions and evidence boundaries verified');
context.window.replayInit();
assert.match(get('replay').innerHTML,/把结论放到更远/);
assert.match(get('replay').innerHTML,/各类决策的证据覆盖/);
assert.match(get('replay').innerHTML,/8645 · 1<\/td><td>酸液史莱姆[^<]*<\/td><td>2 \/ 1<\/td><td>74<\/td><td>71/);
for(const [kind,count] of [['power',99],['priority',106],['uncertain',114],['deferred',651],
 ['even-changed',240],['even-identical',303],['even-other',76],['even-mismatch',11]]){
 get('kind').value=kind;
 get('kind').onchange();
 assert.equal(get('hits').textContent,count+' 项');
}
get('kind').value='notes';
get('kind').onchange();
assert.equal(get('hits').textContent,'28 项');
for(const [step,phrase] of [[4,'即时伤害'],[15,'2/3 次击心胜利'],[15,'第三战从第 1 回合开始'],
 [19,'各剩 124 金'],[193,'篝火后续选择'],[1111,'这批战后读数全部持平'],[1293,'能力药水提供临时选择'],
 [1308,'各 8 次模拟击心胜利'],[1229,'最多补 0 血'],[314,'终点不齐'],
 [550,'敌阵已经不同'],[1203,'28 对 86'],[1291,'胜利 / 胜利'],[970,'至战后未见同名操作'],
 [9,'上一张牌类型'],[30,'观察表相同'],[15,'此处换选另一项'],
 [314,'11 / 32</td><td>64/75 对 60/75'],[303,'第 31 层'],[363,'四张共 36'],[363,'回合5撞击前格挡']]){
 get('step').value=step;
 get('go').onclick();
 assert.ok(get('decision').innerHTML.includes(phrase));
}
for(const [step,hp,expected] of [[314,43,['精英','精英','篝火','篝火']],[593,75,['恶魔之焰','恶魔之焰','壁垒']],
 [940,27,['金属化+','跳过选牌']],[940,14,['跳过选牌','跳过选牌']],[71,75,['顺劈斩','顺劈斩']]]){
 get('step').value=step;
 get('go').onclick();
 get('tryHP').value=hp;
 get('tryHP').oninput();
 const winners=[...get('tryChoices').innerHTML.matchAll(/<tr><td>[^<]*<\/td><td>([^<]+)/g)].map(m=>m[1].split(' ')[0]);
 assert.deepEqual(winners,expected);
}
get('kind').value='strong';
get('kind').onchange();
assert.equal(get('hits').textContent,'0 项');
get('kind').value='notes';
get('lookup').value='诅咒的处理成本';
get('lookup').oninput();
assert.equal(get('hits').textContent,'1 项');
context.window.replayInit();
assert.match(get('replay').innerHTML,/把结论放到更远/);
console.log('28 notes, linked steps, evidence filter, lesson search and return navigation verified');
