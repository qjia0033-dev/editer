// Run after npm run build:demo with Playwright and its Chromium browser installed.
const {chromium}=require("playwright");
const assert=require("node:assert/strict");
const {pathToFileURL}=require('node:url');
const path=require('node:path');
const target=pathToFileURL(path.resolve(__dirname,"../dist-demo/index.html")).href+"#desk";
const near=(a,b,tolerance=1.5)=>Math.abs(a-b)<=tolerance;
let checks=0;
function check(value,msg){assert(value,msg);checks++}
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.BROWSER_EXECUTABLE});
 const p=await browser.newPage({viewport:{width:1440,height:920},locale:"zh-CN",colorScheme:"light"});
 p.setDefaultTimeout(3500);
 const errors=[];
 p.on("pageerror",e=>errors.push(e.message));
 p.on('request',r=>{if(!r.url().startsWith("file:"))errors.push(r.url())});
 const wait=ms=>p.waitForTimeout(ms);
 const s=selector=>p.locator(selector).first();
 const button=name=>p.getByRole("button",{name,exact:true}).first();
 const click=name=>button(name).click();
 const css=(sel,prop)=>s(sel).evaluate((el,prop)=>getComputedStyle(el)[prop],prop);
 const box=sel=>s(sel).boundingBox();
 const start=async()=>{
   await p.goto(target);await p.reload();
   await s(".proof-note .solid").waitFor();await p.evaluate(()=>document.fonts.ready);
 };
 const key=async k=>p.keyboard.press(k);
 const center=async(sel)=>{
   const b=await box(sel),i=await box(sel+" svg");
   check(near(b.y+b.height/2,i.y+i.height/2),sel+" icon");
 };
 const rings=async sel=>{
   const shadow=await css(sel,"boxShadow");
   check((shadow.match(/rgba?\(/g)||[]).length===2 && !shadow.includes("inset"),"two focus rings "+sel+" "+shadow);
 };
 const activeMotion=async()=>p.evaluate(()=>document.getAnimations().length);
 try{
 await p.context().setOffline(true);
 await start();
 const weights=async()=>Promise.all([".story-body",".story-heading",".desk-pager button",".proof-note .solid",".desk-nav button"].map(sel=>css(sel,"fontWeight")));
 const light=await weights();
 const layers=await p.evaluate(()=>["--sheet","--surface","--raised"].map(k=>getComputedStyle(document.documentElement).getPropertyValue(k).trim()));
 check(new Set(layers).size===3 && layers[0]==="#fff","three tones on white paper");
 await p.emulateMedia({colorScheme:"dark"}); await wait(240);
 check((await css(".desk","backgroundColor"))==="rgb(255, 255, 255)","white by default even on a dark device");
 await click("演示菜单");
 await p.getByLabel("外观").selectOption("system");
 await wait(220);
 const dark=await weights();
 light.forEach((w,i)=>check(Number(w)-Number(dark[i])===30,"dark text weight "+light+" -> "+dark));
 check((await css(".desk","backgroundColor"))!=="rgb(255, 255, 255)","dark paper");
 await p.emulateMedia({colorScheme:"light"});await wait(250);
 check((await css(".desk","backgroundColor"))==="rgb(255, 255, 255)","system mode follows light preference");
 await p.getByLabel("外观").selectOption("dark");
 await wait(220);
 check((await css(".desk","backgroundColor"))!=="rgb(255, 255, 255)","manual dark paper");
 await p.getByLabel("外观").selectOption("light");
 await key("Escape");
 await wait(220);
 await center(".proof-note .solid");
 await center(".desk-pager button:first-child");
 await center(".desk-options .outline");
 const before=await box(".proof-note .solid");
 await s(".proof-note .solid").hover();await wait(220);
 check(JSON.stringify(before)===JSON.stringify(await box(".proof-note .solid")),"hover shift");
 check((await css(".desk-pager span","fontVariantNumeric")).includes("tabular-nums"),"tabular numerals");
 check(["pretty","balance"].includes(await css(".story-body p","textWrapStyle")),"pretty wrap");
 await click("编辑标题");
 await s("dialog input").focus();await wait(230);await rings("dialog input");
 const outer=parseFloat(await css(".desk-sheet","borderRadius")),inner=parseFloat(await css(".desk-sheet .solid","borderRadius"));
 const pad=parseFloat(await css(".desk-sheet","paddingLeft"));
 check(near(outer,inner+pad,.1),"dialog radii "+[outer,inner,pad]);
 await key("Escape");
 // Sample real motion while it is playing, including an intermediate expansion frame.
 await p.evaluate(()=>{
   window.samples=[];
   const t=performance.now();
   const sample=()=>{
     const spans=document.querySelectorAll(".editor-feedback span");
     const height=document.querySelector(".event-fold")?.getBoundingClientRect().height;
     const icon=document.querySelector(".just-saved svg");
     window.samples.push({height,blur:spans.length && getComputedStyle(spans[0]).filter,
       delays:[...spans].map(x=>getComputedStyle(x).animationDelay),
       scale:icon?new DOMMatrix(getComputedStyle(icon).transform).a:1});
     if(performance.now()-t<1100)requestAnimationFrame(sample)
   };
   requestAnimationFrame(sample);
 });
 await click("采用建议");await s(".done").waitFor();await wait(630);
 const samples=await p.evaluate(()=>window.samples);
 check(samples.some(x=>x.blur && /blur\([1-9]|blur\(0\.[1-9]/.test(x.blur)),"new copy blur");
 check(samples.some(x=>new Set(x.delays).size>3),"staggered text");
 check(samples.some(x=>x.scale>1.01 && x.scale<1.2),"success bounce");
 const h=(await box(".event-fold")).height;
 check(h>50 && samples.some(x=>x.height>0&&x.height<h-1),"animated grid");
 check(await s(".editor-feedback").textContent()==="已采用建议，等待你审核。","copy preserved");
 const feed=s(".event-feed");
 const gap=()=>feed.evaluate(e=>e.scrollHeight-e.scrollTop-e.clientHeight);
 check(await gap()<2,"initial bottom");
 await feed.hover();await p.mouse.wheel(0,-400); await wait(190);
 check(await gap()>48 && await button("跳至最新 ↓").isVisible(),"wheel pause");
 const position=await feed.evaluate(e=>e.scrollTop);
 await click("撤销修改");await s(".problem").waitFor();await wait(300);
 check(near(await feed.evaluate(e=>e.scrollTop),position),"no stealing scroll");
 await button("跳至最新 ↓").focus();await key("Enter");
 check(await gap()<2&&await feed.evaluate(e=>e===document.activeElement),"jump and focus");
 await feed.evaluate(e=>{e.scrollTop=e.scrollHeight-e.clientHeight-40}); await wait(100);
 await click("采用建议");await wait(600);check(await gap()<2,"follow at 40px");
 await click("处理记录");await wait(380);check((await box(".event-fold")).height===0,"closed grid");
 await click("原文");await s(".desk-tabs button").click();
 check(await p.locator(".editor-feedback span").count()===0,"no animation replay");
 await click("撤销修改");
 await p.emulateMedia({reducedMotion:"reduce"});await click("采用建议");await s(".done").waitFor();
 check(await p.locator(".editor-feedback span").count()===0&&await activeMotion()===0,"reduced motion");
 await click("撤销修改");
 await click("编辑标题");
 const input=s("dialog input");
 await input.fill("本周"+"ABCD1234".repeat(45));
 const long=await input.inputValue();
 await click("保存编辑");await s(".done").waitFor();
 check(await s(".story-heading").textContent()===long,"full text");
 check(await s(".desk-article").evaluate(e=>e.scrollWidth<=e.clientWidth+1),"long title fits");
 await click("撤销修改");
 await p.emulateMedia({reducedMotion:"no-preference"});
 await click("审核发布");await s(".ed-search input").focus();await wait(210);
 await rings(".ed-search");check(await css(".ed-search input","boxShadow")==="none","only one surface");
 await p.emulateMedia({forcedColors:"active"});
 await key("Tab");
 check(await p.evaluate(()=>getComputedStyle(document.activeElement).outlineStyle!=="none"),"forced-colors keyboard focus");
 await p.emulateMedia({forcedColors:"none"});
 await start();
// Use native Enter and a controlled timer to distinguish both sides of the IME boundary.
 await click("编辑标题");
 const field=s("dialog input");
 await field.fill("测试输入法校对");
 await p.evaluate(()=>{
   const original=performance.now.bind(performance); let time=original();
   window.tickIME=dt=>{time+=dt};window.resetIME=()=>{delete performance.now};
   Object.defineProperty(performance,"now",{configurable:true,value:()=>time});
 });
 await field.dispatchEvent("compositionstart",{data:"校"});
 await key("Enter");check(await field.isVisible(),"composition Enter");
 await field.dispatchEvent("keydown",{key:"Enter",keyCode:229,isComposing:true});
 check(await field.isVisible(),"IME key 229");
 await field.dispatchEvent("compositionend",{data:"校"});
 await p.evaluate(()=>window.tickIME(499));await key("Enter");check(await field.isVisible(),"499ms guard");
 await p.evaluate(()=>window.tickIME(1));await key("Enter");await p.evaluate(()=>window.resetIME());
 await s(".done").waitFor();check(!await field.isVisible(),"500ms submit");
 await click("编辑标题");
 const body=s('dialog textarea');
 await body.fill("编辑第一段");await key("Shift+Enter");
 check(await body.inputValue()==="编辑第一段\n","Shift+Enter");
 await field.fill("已确认输入");
 await field.dispatchEvent("compositionend");await click("保存编辑");
 await s("dialog").waitFor({state:"detached"});
 check((await s(".story-heading").textContent())==="已确认输入","explicit save allowed");
 // All three ways to close a changed story must offer a way back to the editor.
 await start();
 await click("编辑标题");
 const originalTitle=await field.inputValue();
 const originalBody=await body.inputValue();
 await body.fill("尚未保存的正文\n\n第二段");
 await key("Escape");await p.getByRole("alertdialog").waitFor();
 check(await button("继续编辑").evaluate(el=>document.activeElement===el),"safe action focused");
 await click("继续编辑");
 check(await body.inputValue()==="尚未保存的正文\n\n第二段","Esc preserves paragraphs");
 await field.fill("正在改写的标题");
 await click("取消");await button("放弃修改").waitFor();await key("Escape");
 check(await field.inputValue()==="正在改写的标题" && await body.inputValue()==="尚未保存的正文\n\n第二段","cancel can return to unsaved edit");
 await click("关闭");await click("放弃修改");await click("编辑标题");
 check(await field.inputValue()===originalTitle && await body.inputValue()===originalBody,"explicit discard leaves saved version intact");
 await click("取消");
 // A canceled return must never be sent by the one-click approval path.
 const rating=s("dialog select");
 await click("采用建议");await s(".done").waitFor();
 await click("退回修改");await body.fill("待核实的退回意见");await rating.selectOption("1");await click("取消");
 await click("审核通过");await click("前往导出");
 const paper=s(".ed-paper");
 check(!/待核实的退回意见|1\/5/.test(await paper.innerText()),"approval excludes canceled reason and score");
 // Keeping an existing review and canceling a replacement are separate actions.
 await start();await click("采用建议");await s(".done").waitFor();
 await click("评分 / 备注");await body.fill("已核对开店时间");await rating.selectOption("4");await click("确定");
 await click("退回修改");
 check(await body.inputValue()==="","saved note is not a reason for return");
 await body.fill("不要提交");await rating.selectOption("1");await key("Escape");
 await click("评分 / 备注");
 check(await body.inputValue()==="已核对开店时间" && await rating.inputValue()==="4","reopen saved review after canceling return");
 await body.fill("不保存的新备注");await rating.selectOption("2");await click("取消");
 await click("审核通过");await click("前往导出");await click("生成下载文件");
 const approvedText=await paper.innerText();
 check(approvedText.includes("已核对开店时间") && approvedText.includes("4/5") && !/不要提交|不保存的新备注/.test(approvedText),"export retains submitted review only");
 // A number warning opens a confirmation sheet instead of one-click approval.
 await start();await click("编辑标题");await field.fill("本周新开 120 家门店");await click("保存编辑");
 await click("退回修改");await body.fill("未提交");await rating.selectOption("1");await click("取消");
 await click("审核通过");
 check(await body.inputValue()==="" && await rating.inputValue()==="","approval form does not inherit canceled return");
 await body.fill("已核实数字");await rating.selectOption("5");await s("dialog .solid").click();await click("前往导出");
 const checkedText=await paper.innerText();
 check(checkedText.includes("已核实数字") && checkedText.includes("5/5"),"approval records confirmed feedback");
 await start();
 const separator=s(".desk-splitter"), pane=s(".desk-columns");
 const x=async()=>{const b=await separator.boundingBox(); return b.x+b.width/2;};
 async function begin(){
   const b=await separator.boundingBox();
   const y=Math.max(170,Math.min(450,b.y+b.height/2));
   await p.mouse.move(b.x+b.width/2,y);await p.mouse.down();
   return y;
 }
 const width=(await pane.boundingBox()).width, original=await x();
 let y=await begin();
 await p.mouse.move(original-140,y);
 await s(".desk-split-mask").waitFor();
 check(near(await x(),original-140,2),"direct resize");
 check(await css(".desk-columns","transitionDuration")==="0s","instant drag");
 check(await css(".desk-split-mask","backgroundColor")==="rgba(0, 0, 0, 0)","transparent mask");
 await key("Escape");await p.mouse.up();await wait(80);
 check(near(await x(),original)&&!(await p.locator('.desk-split-mask').count()),"Esc restore");
 await p.mouse.dblclick(await x(),y);await wait(80);
 check(near(await x(),width/2),"half split "+await x());
 await separator.focus();await key("ArrowRight");await wait(40);
 check(near(await x(),width/2+16),"keyboard");
 const midpoint=await x();
 for(const event of ["blur","pointercancel","pagehide"]){
   y=await begin();await p.mouse.move(midpoint-65,y);
   await p.evaluate(event=>window.dispatchEvent(event==="pointercancel"?new PointerEvent(event,{pointerId:1}):new Event(event)),event);
   await wait(70);check(await p.locator(".desk-split-mask").count()===0,event+" cleanup");await p.mouse.up();
 }
 for(const [to,side] of [[130,"article"],[width-135,"notes"]]){
   const saved=await x();y=await begin();await p.mouse.move(to,y);await p.mouse.up();await wait(70);
   check(await pane.getAttribute("data-folded")===side,"fold "+side);
   await s(".desk-split-restore").click();await wait(50);
   check(near(await x(),saved,2),"restore "+side);
 }
 y=await begin();await p.mouse.move(width-190,y);await p.mouse.up();await wait(50);
 check(near(await x(),width-320,2),"constrain to minimum");
 await click("预览");check(!await separator.isVisible(),"preview split hidden");await click("退出预览");
 await click("采用建议");await s(".done").waitFor();
 await p.setViewportSize({width:390,height:844});await wait(150);
 check(!await separator.isVisible()&&await p.locator(".desk-split-mask").count()===0,"mobile cleanup");
 check((await s(".story-heading").textContent()).includes("第三季度"),"preserved on resize");
 await click("编辑标题");
 check(await css(".desk-sheet","borderRadius")==="24px","phone radius");
 await key("Escape");
 await p.setViewportSize({width:1440,height:920});await wait(100);
 await click("来源管理");await click("采集样例");await s(".toast.ok").waitFor();await wait(155);
 const scale=await s(".toast.ok > span:first-child").evaluate(el=>new DOMMatrix(getComputedStyle(el).transform).a);
 check(scale>1 && scale<1.25,"positive feedback "+scale);
 await wait(2100);check(await s(".toast.ok").isVisible(),"toast retained");
 await wait(400);check(!await s(".toast.ok").isVisible(),"toast expired");
 await start();await click("采用建议");await s(".done").waitFor();
 await click("审核通过");await click("前往导出");await click("生成下载文件");
 await s(".ed-files summary").click();
 await s(".ed-filename").waitFor();
 check(await s(".ed-filename").getAttribute("title")===await s(".ed-filename").textContent(),"full filename");
 check(await css(".ed-filename span","textOverflow")==="ellipsis" && (await s(".ed-filename span + span").textContent()).startsWith("."),"separate suffix");
 check(errors.length===0,JSON.stringify(errors));console.log(checks,"passed");
 } catch(err) {console.log("Passed before failure",checks,errors);throw err;}
 finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
