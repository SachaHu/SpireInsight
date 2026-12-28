// Exercise the actual replay submit handler with an in-memory DOM and no network.
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import assert from 'node:assert/strict';

const parts = new Map();
function element() {
  return {
    hidden:true, events:{}, children:[],
    append(...items) { this.children.push(...items); },
    replaceChildren() { this.children=[]; },
    focus() {}, setAttribute() {},
    addEventListener(name, fn) { this.events[name]=fn; },
    querySelector(name) {
      if (!parts.has(name)) parts.set(name,element());
      return parts.get(name);
    }
  };
}
const panel=element(), replay=element(), button=element(), window={};
const template={content:{firstElementChild:{cloneNode:()=>panel}}};
const document={createElement:element,getElementById:id=>id==='replay'?replay:template};
const sent=[];
async function fetch(url, options) {
  if (url==='/coach-status') return {ok:true,json:async()=>({ready:true})};
  assert.equal(url,'/ask-coach');
  sent.push(JSON.parse(options.body));
  const answer=sent.length===2 ? {answer:'输出不完整',invalid:true,tools:[{name:'probe_hp',result:{error:'测试'}}]}
                              : {answer:'已核对'};
  return {ok:true,json:async()=>answer};
}
runInNewContext(readFileSync(new URL('coach-panel.js',import.meta.url),'utf8'),{
  window,document,AbortController,fetch,location:{protocol:'http:'},MutationObserver:class {observe() {}}
});
window.spireCoach.select(1,'trace','当前',button,[]);
button.events.click();
await new Promise(resolve=>setImmediate(resolve));
for (const text of ['首问','截断','再问']) {
  parts.get('textarea').value=text;
  await parts.get('form').events.submit({preventDefault() {}});
}
assert.equal(sent.length,3);
assert.deepEqual(sent[2].history,[{role:'user',content:'首问'},{role:'assistant',content:'已核对'}]);
assert.equal(parts.get('.coach-chat').children[3].children[2].children[0].textContent,'查看 1 项工具结果');
console.log('Replay coach preserved evidence and excluded invalid replies from history.');
