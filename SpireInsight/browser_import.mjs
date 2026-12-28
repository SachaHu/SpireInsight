// Run against a dedicated --review-dir server containing the nine-step regression log.
import assert from 'node:assert/strict';
import {chromium} from 'playwright-core';
const browser=await chromium.launch({channel:process.env.CHANNEL||'chrome',headless:true});
try {
 const url='http://127.0.0.1:8766';
 const page=await browser.newPage({viewport:{width:390,height:844}});
 page.setDefaultTimeout(15000);
 await page.goto(url+'/#replay');
 await page.locator('#decision').waitFor();
 assert.match(await page.locator('#replay .hero').innerText(),/导入动作.*9 步/);
 await page.selectOption('#kind','different');
 const i=await page.inputValue('#step');
 assert.equal(i,'4');
 assert.equal(await page.inputValue('#a'),'0');
 assert.equal(await page.inputValue('#b'),'9');
 await page.click('#verify');
 await page.getByText(/已核对观察/).waitFor();
 await page.click('#branch');
 await page.locator('#comparison table').first().waitFor({timeout:90000});
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 const stale=await page.request.post(url+'/review-verify',{data:{index:4,trace_sha256:'wrong'}});
 assert.equal(stale.status(),422);
 console.log('Imported action log, deviation, replay, branch and stale trace rejection OK');
} finally {await browser.close()}
