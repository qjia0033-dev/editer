// 真实 React / FastAPI 界面，测试服务使用独立数据库和固定回复，不调用外部模型。
const { chromium } = require("playwright");
const assert = require("node:assert/strict");

async function main() {
  const browser = await chromium.launch({ executablePath: process.env.BROWSER_EXECUTABLE });
  try {
    const [editor, reviewer] = await Promise.all([1, 2].map(() =>
      browser.newPage({ viewport: { width: 1440, height: 960 }, locale: "zh-CN" })
    ));
    const button = (page, name) => page.getByRole("button", { name, exact: true }).first();
    const visible = (page, selector, hasText) => page.locator(selector).filter({ hasText }).first().waitFor();
    const open = async page => {
      page.setDefaultTimeout(8000);
      await page.goto(process.argv[2]);
    };
    await open(editor);
    await editor.locator("select").first().selectOption({ index: 1 });
    await button(editor, "开始流程").click();
    await visible(editor, ".proof-note", "请核对稿件");
    await open(reviewer);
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
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
