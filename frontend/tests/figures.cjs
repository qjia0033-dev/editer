const assert=require("node:assert/strict");
const {chromium}=require("playwright");
const {pathToFileURL}=require("node:url");
const {resolve}=require("node:path");
const {readFile}=require("node:fs/promises");

async function exercise(browser,width){
  const page=await browser.newPage({viewport:{width,height:900},locale:"zh-CN",offline:true,reducedMotion:"reduce"});
  page.setDefaultTimeout(5000);
  const errors=[];
  page.on("pageerror",e=>errors.push(e.message));
  page.on("request",r=>{if(!r.url().startsWith("file:")&&!r.url().startsWith("blob:")) errors.push(r.url().slice(0,50));});
  const click=name=>page.getByRole("button",{name,exact:true}).click();
  const at=key=>page.locator('[data-quote="'+key+'"]');
  try{
    await page.goto(pathToFileURL(resolve(__dirname,"../dist-demo/index.html")).href+"#figures");
    await page.locator(".figure-evidence").waitFor();
    assert.equal(await at("headline").locator("mark").innerText(),"12");
    assert.match(await at("source").innerText(),/第三季度.*12 家门店/);
    assert.match(await at("headline").innerText(),/明年再开/);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    if(process.env.NEWS_SHOTS)await page.screenshot({path:process.env.NEWS_SHOTS+"/figures-"+width+".png",fullPage:true});
    await click("18%");
    assert.equal(await at("body").locator("mark").innerText(),"18%");
    assert.match(await at("source").innerText(),/营收同比增长 18%/);
    await click("9%");
    assert.equal(await at("source").locator("mark").innerText(),"9%");
    await click("编辑标题");
    await page.locator("dialog input").fill("第三季度新开 120 家店");
    await click("保存编辑");
    await page.locator(".draft-check dd").waitFor();
    await click("数字出处");
    assert.match(await page.locator(".figure-gap").innerText(),/来稿里没有/);
    assert.equal(await at("headline").locator("mark").innerText(),"120");
    const [download]=await Promise.all([page.waitForEvent("download"),page.locator(".figure-evidence footer button").click()]);
    const saved=JSON.parse(await readFile(await download.path(),"utf8"));
    assert.equal(saved.revision,1);
    assert.deepEqual(saved.new,["120"]);
    assert.match(saved.text.headline,/120/);
    assert.match(saved.text.source,/12 家门店/);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await page.locator(".desk-tabs button").first().click();
    await click("撤销修改");
    await page.locator(".draft-check").filter({hasText:"修订 2 次"}).waitFor();
    await click("数字出处");
    assert.equal(await at("headline").locator("mark").innerText(),"12");
    assert.deepEqual(errors,[]);
  }finally{await page.close();}
}
(async()=>{
  const browser=await chromium.launch({executablePath:process.env.BROWSER_EXECUTABLE});
  try{for(const width of [1440,390,320])await exercise(browser,width)}
  finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1;});
