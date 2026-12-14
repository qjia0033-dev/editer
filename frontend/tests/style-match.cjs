const assert=require("node:assert/strict");
const path=require("node:path");
const {pathToFileURL}=require("node:url");
const {chromium}=require("playwright");

async function check(){
  const {styles,formats}=await import("../src/demo/StyleBook.js");
  const {examples}=await import("../src/demo/data.js");
  const {matchStyle,vector,compose}=await import("../src/demo/StyleMatch.js");
  const {checkDraft}=await import("../src/demo/checks.js");
  // Test vector from backend/app/embedding.py. Check both parity and signed buckets.
  assert.deepEqual([...vector("RSS 2026 编辑部").entries()].filter(([,v])=>v),
    [[187,-0.5],[212,-0.5],[253,0.5],[327,0.5]]);
  for(const a of examples){
    for(const [index,style] of Object.keys(styles).entries()){
      const results=matchStyle(a.full_text,style);
      const parts=formats[a.id].headlineParts?.[style];
      if(parts) assert.equal(parts.join(""),formats[a.id][style][0]);
      assert.equal(results[0].text,formats[a.id].samples[index]);
      const draft=compose(a.id,style,formats[a.id].facts.map(([key])=>key));
      const {current_check:validation}=checkDraft({...draft,original:a.full_text,edit_count:0});
      assert.deepEqual(validation.new,[],a.id);
      assert.deepEqual(validation.dropped,[],a.id);
    }
  }

  const browser=await chromium.launch({executablePath:process.env.BROWSER_EXECUTABLE});
  try{
    for(const w of [1440,860,390,320]){
      const page=await browser.newPage({viewport:{width:w,height:890},colorScheme:w===390?"dark":"light",locale:"zh-CN"});
      page.setDefaultTimeout(5500);
      const failures=[];
      page.on("pageerror",e=>failures.push(e.message));
      const button=name=>page.getByRole("button",{name,exact:true}).first();
      const click=name=>button(name).click();
      const visible=async(selector,text)=>page.locator(selector).filter({hasText:text}).first().waitFor();
      const fits=async()=>assert(await page.evaluate(()=>[".content",".newsroom-head","body"].every(s=>{
        let el=document.querySelector(s);return el.scrollWidth<=el.clientWidth+1;
      })),"horizontal overflow at "+w);
      const nav=async name=>{if(!await button(name).isVisible())await click("打开导航");await click(name)};
      const demo=pathToFileURL(path.resolve(__dirname,"../dist-demo/index.html")).href;
      const selectArticle=article=>page.getByLabel("选择来稿").selectOption(article);
      const expectDraft=async(article,style,bound)=>{
        await visible(".draft-output h2",formats[article][style][0]);
        assert.equal(await page.getByLabel("选择来稿").inputValue(),article);
        assert.equal(await button(styles[style].label).getAttribute("aria-pressed"),"true");
        await button(bound?"解除绑定":"绑定到此来源").waitFor();
      };
      for(const [hash,style] of [["write","brief"],["write/business","business"],["write/faq","faq"],["write/repair/unknown","brief"]]){
        await page.goto(demo+"#"+hash);
        await expectDraft("night",style,false);
      }
      for(const style of ["brief","business","faq"]){
        await page.goto(demo+"#write/repair/"+style);
        await expectDraft("repair",style,true);
        await fits();
        await selectArticle("night");
        await expectDraft("night",style,true);
        await selectArticle("cargo");
        await expectDraft("cargo","brief",false);
        await selectArticle("repair");
        await expectDraft("repair",style,true);
      }
      await click("解除绑定");
      await selectArticle("night");
      await expectDraft("night","brief",false);
      await selectArticle("repair");
      await expectDraft("repair","brief",false);
      await page.reload();
      await expectDraft("repair","faq",true);
      await click("演示菜单");
      await Promise.all([page.waitForEvent("load"),click("重置演示")]);
      await expectDraft("night","brief",false);
      assert.equal(page.url(),demo);
      await visible(".draft-output","乔治市老书店本周五恢复夜读");
      await fits();
      await click("读者问答");
      await visible(".draft-output","几点能去");
      await page.getByLabel("试行期限").uncheck();
      assert(!/6 周/.test(await page.locator(".draft-output").innerText()));
      await page.locator(".match-explain summary").click();
      await visible(".match-explain blockquote","预约");
      await click("绑定到此来源");
      await visible("#binding-desc","默认用「读者问答」");
      await click("下一篇来稿");
      await expectDraft("repair","faq",true);
      await click("上一篇来稿");
      await expectDraft("night","faq",true);
      if(w<=960){
        await click("展开原文");
        await visible("#story-original","当天中午");
        await click("收起原文");
        assert(await page.locator("#story-original").isHidden());
      }
      await selectArticle("repair");
      await visible(".draft-output","旧木椅什么时候能送修");
      await click("商业报道");
      await selectArticle("night");
      await visible(".draft-output","几点能去");
      await click("RSS 来源");
      await page.getByLabel("槟城商业通讯绑定风格").selectOption("business");
      await fits();
      await nav("改写台");
      await visible(".draft-output","每晚 24 个座位");
      await click("解除绑定");
      await nav("风格库");
      await page.locator("#pick-article").selectOption("");
      await page.getByLabel("粘贴自己的文字").fill("周二收盘，1 美元兑 4.38 林吉特。");
      await visible(".matcher blockquote","林吉特");
      await fits();
      await page.locator("#pick-article").selectOption("night");
      await click("读者问答");
      await click("用这个风格改写");
      await visible(".draft-output","几点能去");
      await page.getByLabel("试行期限").uncheck();
      await click("送到审稿台");
      await visible(".story-heading","几点能去");
      assert(!/6 周/.test(await page.locator(".story-body").innerText()));
      await click("审核通过");
      await click("前往导出");
      await click("生成下载文件");
      await visible(".ed-review","CSV");
      await fits();
      assert.deepEqual(failures,[]);
      await page.close();
    }
  } finally {await browser.close();}
  console.log("4 passed");
}
check().catch(e=>{console.error(e);process.exitCode=1;});
