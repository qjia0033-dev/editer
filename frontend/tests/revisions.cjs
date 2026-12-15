// 真实 React / FastAPI 界面，测试服务使用独立数据库和固定回复，不调用外部模型。
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const checkRewriteForm = require("./write.cjs");

async function main() {
  const browser = await chromium.launch({ executablePath: process.env.BROWSER_EXECUTABLE });
  try {
    await checkRewriteForm(browser, process.argv[2]);
    const [editor, reviewer] = await Promise.all([1, 2].map(() =>
      browser.newPage({ viewport: { width: 1440, height: 960 }, locale: "zh-CN" })
    ));
    const button = (page, name) => page.getByRole("button", { name, exact: true }).first();
    const visible = (page, selector, hasText) => page.locator(selector).filter({ hasText }).first().waitFor();
    const open = async page => {
      page.setDefaultTimeout(8000);
      await page.goto(process.argv[2]);
    };
    const starts = [];
    editor.on("request", req => {
      if (req.method() === "POST" && new URL(req.url()).pathname === "/workflow/runs") {
        starts.push(req.postDataJSON().article_id);
      }
    });
    await open(editor);
    await button(editor, "文章库").click();
    await editor.locator(".library-more summary").click();
    const topic = editor.getByLabel("按主题筛选");
    await topic.fill("不存在的主题");
    await button(editor, "按相关度排序").click();
    await visible(editor, ".library-results", "没有符合条件的文章");
    await topic.fill("家具");
    const [response] = await Promise.all([
      editor.waitForResponse(r => new URL(r.url()).pathname === "/filter"),
      button(editor, "按相关度排序").click(),
    ]);
    const {candidates} = await response.json();
    assert.equal(candidates.length, 1);
    await button(editor, "清除智能筛选").waitFor();
    await visible(editor, ".library-preview h2", candidates[0].title);
    await button(editor, "设置改写").click();
    await editor.locator("select").first().locator("option:checked").filter({hasText: candidates[0].title}).waitFor({state:"attached"});
    assert.equal(await editor.locator("select").first().inputValue(), candidates[0].id);
    assert.deepEqual(starts, []);
    await button(editor, "查看匹配范文").click();
    await visible(editor, ".rewrite-match", "没有相近的范文");
    assert.deepEqual(starts, []);
    const instructions = "先写门店数，再写营收变化。";
    await editor.getByLabel("写作要求").fill(instructions);
    const [start] = await Promise.all([
      editor.waitForResponse(r => r.request().method() === "POST" && new URL(r.url()).pathname === "/workflow/runs"),
      button(editor, "生成初稿").click(),
    ]);
    assert.equal(start.status(), 200);
    const started = await start.json();
    assert.equal(started.options.instruction, instructions);
    assert.equal(started.options.output_language, "zh");
    assert.equal(started.options.use_style, true);
    assert.equal(started.options.style_library, null);
    await editor.locator('.view-pipeline .desk').waitFor();
    await visible(editor, ".proof-note", "请核对稿件");
    assert.deepEqual(starts, [candidates[0].id]);
    await open(reviewer);
    await button(reviewer, "审稿台").click();
    await visible(reviewer, ".proof-note", "请核对稿件");
    await button(reviewer, "审核通过").click();

    await button(editor, "编辑标题").click();
    await editor.locator("dialog input").fill("槟城家具商第三季度新开 120 家店");
    await editor.locator("dialog textarea").fill("营收同比增长 12%，原材料成本上涨 9%。");
    await button(editor, "保存编辑").click();
    await visible(editor, ".draft-check dl", "120");
    await visible(editor, ".draft-check dl", "12%");

    const [decision] = await Promise.all([
      reviewer.waitForResponse(r => r.url().endsWith("/decision")),
      reviewer.locator("dialog .solid").click(),
    ]);
    assert.equal(decision.status(), 409);
    await visible(reviewer, "dialog .revision-notice", "稿件已更新");
    await reviewer.locator("dialog .revision-notice button").click();
    await visible(reviewer, ".story-heading", "120");
    await visible(reviewer, ".draft-check dl", "120");

    await button(editor, "撤销修改").click();
    await visible(editor, ".draft-check", "未发现原文以外的数字");
    await button(reviewer, "编辑标题").click();
    await reviewer.locator("dialog input").fill("旧窗口改稿");
    const [edit] = await Promise.all([
      reviewer.waitForResponse(r => r.request().method() === "PATCH"),
      button(reviewer, "保存编辑").click(),
    ]);
    assert.equal(edit.status(), 409);
    assert.equal(await reviewer.locator("dialog input").inputValue(), "旧窗口改稿");
    await reviewer.locator("dialog .revision-notice button").click();
    await visible(reviewer, ".draft-check", "未发现原文以外的数字");
    await visible(reviewer, ".story-heading", "12 家门店");
    await button(reviewer, "审核通过").click();
    await reviewer.locator("dialog .solid").click();
    await visible(reviewer, ".proof-note", "审核通过");

    // The approved revision still points to both original occurrences after undo.
    await button(reviewer, "数字出处").click();
    await button(reviewer, "12").click();
    const quotes=reviewer.locator(".figure-evidence");
    assert.equal(await quotes.locator('[data-quote="headline"] mark').innerText(),"12");
    assert.deepEqual(await quotes.locator('[data-quote="source"] mark').allInnerTexts(), ["12","12"]);
    const [file]=await Promise.all([
      reviewer.waitForEvent("download"),quotes.locator("footer button").click()
    ]);
    const record=JSON.parse(await require("node:fs/promises").readFile(await file.path(),"utf8"));
    assert.equal(record.article_id,candidates[0].id);
    assert.equal(record.revision,2);
    assert.deepEqual(record.new,[]);
    assert.match(record.text.source,/12 家门店/);
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
