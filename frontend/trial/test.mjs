// 对打包后的 HTML 做离线回归。随机序列只在测试页内控制，导出文件只读入内存。
import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import {chromium} from "playwright";
import {sets, articles} from "./articles.js";

for (const [key, expected] of [["A",[2,10]],["B",[3,9]]]) {
  const {source,rows} = sets[key];
  const all = articles(rows);
  assert.equal(all.length,12);
  assert.deepEqual(all.filter(a=>a.source===source && !a.has_rewrite).map(a=>a.id), expected);
  for (const media of new Set(all.map(a=>a.source))) {
    for (const status of [true,false])
      assert.equal(all.filter(a=>a.source===media && a.has_rewrite===status).length,2);
  }
}
const browser = await chromium.launch({executablePath:process.env.BROWSER_EXECUTABLE});
try {
  for (const [flags,width] of [[0,1440],[1,390],[2,320],[3,800]]) {
    const p=await browser.newPage({viewport:{width,height:840}});
    p.setDefaultTimeout(5000);
    const errors=[];
    p.on("pageerror",e=>errors.push(e.message));
    p.on("request",r=>{if(r.url().startsWith("http")) errors.push(r.url());});
    await p.goto(new URL("./dist/index.html",import.meta.url).href);
    await p.evaluate(flag=>{
      const fill=crypto.getRandomValues.bind(crypto);
      crypto.getRandomValues=a=>{fill(a);a[0]=flag;return a};
    },flags);
    const fits=async()=>assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await fits();
    const home=p.getByRole("link",{name:"作品集",exact:true});
    assert(await home.isVisible());
    assert.equal(await home.getAttribute("href"),"https://qjia0033-dev.github.io/newsroom-ai-portfolio/");
    await p.locator('#examples input[value="2"]').check();
    assert.match(await p.innerText("#hint"),/选对了/);
    await p.click("#start");
    for (let r=0;r<2;r++) {
      const filtered=(flags&1)===r;
      const source=(flags>>1)!==r?"槟城商报":"海峡商讯";
      const answer=source==="槟城商报"?[2,10]:[3,9];
      assert((await p.innerText("#prompt")).includes(source), JSON.stringify([flags, r, source, await p.innerText("#prompt"), errors]));
      assert.equal(await p.isVisible("#filters"),filtered);
      assert.equal(await p.isDisabled("#submit"),true);
      await fits();
      if (filtered && flags!==2) {
        await p.selectOption("#source",{label:source});
        await p.selectOption("#rewritten","no");
        assert.equal(await p.locator("#list .row:visible").count(),2);
        await p.click("#clear");
        assert.equal(await p.locator("#list .row:visible").count(),12);
      }
      if (r===1 && flags===1) {
        await p.evaluate(()=>{
          Object.defineProperty(document,"hidden",{value:true,configurable:true});
          document.dispatchEvent(new Event("visibilitychange"));
          delete document.hidden;
        });
      }
      // 计时题目和提交区固定时，键盘聚焦的每个选框仍应可以操作。
      if (width===320) {
        await p.locator("#list input").first().focus();
        for (let i=0; i<12; i++) {
          if (i) await p.keyboard.press("Tab");
          const visible=await p.locator("#list input").nth(i).evaluate(box=>{
            const rect=box.getBoundingClientRect();
            return document.activeElement===box && document.elementFromPoint(rect.x+rect.width/2,rect.y+rect.height/2)===box;
          });
          assert(visible, "键盘聚焦时第 "+(i+1)+" 个选框被遮挡");
        }
      }
      const chosen=flags===3?[answer[0],5]:answer;
      for(const i of chosen) await p.locator('#list input[value="'+i+'"]').check();
      await p.click("#submit");
      if(!r) await p.click("#resume");
    }
    await fits();
    assert.equal((await p.innerText("#comparison")).includes("不比较快慢"),flags!==0);
    const [download]=await Promise.all([p.waitForEvent("download"),p.click("#download")]);
    const data=JSON.parse(await readFile(await download.path(),"utf8"));
    assert.match(data.trial_id,/^[0-9a-f]{32}$/);
    assert.equal(data.schema,"newsroom-selection-v1");
    assert.equal(data.self_report_editor,false);
    assert.equal(data.first_attempt,false);
    assert.equal(data.rounds.length,2);
    data.rounds.forEach((row,i)=>{
      assert.equal(row.mode,(flags&1)===i?"filter":"manual");
      assert.equal(row.set,(flags>>1)!==i?"A":"B");
      assert(row.elapsed_ms>0);
      assert.equal(row.correct,flags===3?1:2);
      assert.equal(row.missed,flags===3?1:0);
      assert.equal(row.incorrect,flags===3?1:0);
      assert.equal(row.filter_used,row.mode==="filter"&&flags!==2);
      assert.equal(row.hidden_count,flags===1&&i===1?1:0);
    });
    await p.click("#restart");
    await p.waitForSelector("#start");
    assert.deepEqual(errors,[]);
    await p.close();
  }
  console.log("4 passed");
} finally { await browser.close(); }
