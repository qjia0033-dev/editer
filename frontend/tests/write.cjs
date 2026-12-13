// 独立浏览器页验证绑定、覆盖和乱序响应，不写入双窗口用例的数据库。
const assert = require("node:assert/strict");

async function checkRewriteForm(browser, url) {
  const page = await browser.newPage({ viewport: { width: 1366, height: 940 } });
  page.setDefaultTimeout(6000);
  try {
    const source = "测试周刊";
    const note = "先写业绩，最后写门店。";
    const articles = [
      { id: "feed", title: "家具厂扩张", source_kind: "rss" },
      { id: "wire", title: "其他来源的消息", source_kind: "external" },
    ].map(a => ({ ...a, source, status: "saved", summary: "第三季度新开了 12 家门店，营收同比增长 18%。" }));
    const voices = [{ id: "__all__", name: "全部样本" }, { id: "retail-news", name: "零售快讯" }];
    await page.route("**/articles", r => r.fulfill({ json: { articles, count: articles.length } }));
    await page.route("**/articles/feed", r => r.fulfill({ json: { ...articles[0], full_text: "来稿全文" } }));
    await page.route("**/sources", r => r.fulfill({ json: {
      sources: [{ name: source, style_library: "retail-news", instruction: note }],
    } }));
    await page.route("**/brand-voices?*", r => r.fulfill({ json: { voices } }));

    let release;
    const delayed = new Promise(resolve => { release = resolve; });
    const requests = [];
    await page.route("**/brand-voices/test", async r => {
      const payload = r.request().postDataJSON();
      requests.push(payload);
      if (payload.voice_id) await delayed;
      await r.fulfill({ json: { matched_examples: [
        { title: payload.voice_id ? "迟到的范文" : "新范文", snippet: "范文片段", score: 0.18 },
        { title: "低分样本", snippet: "", score: 0.17 },
      ] } });
    });
    // 记录请求但拒绝生成，避免虚构文章混入真实工作流验收。
    await page.route("**/workflow/runs", r => r.fulfill({ status: 409, json: { detail: "测试拦截" } }));
    const button = name => page.getByRole("button", { name, exact: true });
    const generate = async () => {
      const [response] = await Promise.all([
        page.waitForResponse(r => r.url().endsWith("/workflow/runs")),
        button("生成初稿").click(),
      ]);
      await page.locator(".rewrite-fields:enabled").waitFor();
      return response.request().postDataJSON();
    };
    await page.goto(url + "#write");
    const story = page.getByLabel("文章", { exact: true });
    const library = page.getByLabel("写作风格");
    const instruction = page.getByLabel("写作要求");
    await story.selectOption("feed");
    await library.locator("option:checked").filter({ hasText: "零售快讯" }).waitFor({ state: "attached" });
    assert.equal(await library.locator("option").count(), 4);
    assert.equal(await instruction.inputValue(), note);
    const inherited = await generate();
    assert.equal("style_library" in inherited, false);
    assert.equal("instruction" in inherited, false);
    await instruction.fill("");
    assert.equal((await generate()).instruction, null);
    await button("恢复默认要求").click();
    assert.equal(await instruction.inputValue(), note);

    const first = page.waitForRequest("**/brand-voices/test");
    await button("查看匹配范文").click();
    assert.deepEqual((await first).postDataJSON(), { text: "来稿全文", voice_id: "retail-news", top_k: 3, lang: "zh" });
    await library.selectOption("all");
    assert.equal(await instruction.inputValue(), "");
    await button("查看匹配范文").click();
    const matches = page.locator(".rewrite-match b");
    await matches.filter({ hasText: "新范文" }).waitFor();
    const previousResponse = page.waitForResponse("**/brand-voices/test");
    release();
    await previousResponse;
    assert.equal(requests[1].voice_id, null);
    assert.equal((await generate()).style_library, null);
    assert.deepEqual(await matches.allTextContents(), ["新范文"]);
    await library.selectOption("none");
    assert.equal(await matches.count(), 0);
    assert.equal(await button("查看匹配范文").count(), 0);
    const disabled = await generate();
    assert.equal(disabled.use_style, false);
    assert.equal(disabled.style_library, null);
    await library.selectOption({ label: "零售快讯" });
    await instruction.fill("本篇只写门店");
    const specific = await generate();
    assert.equal(specific.style_library, "retail-news");
    assert.equal(specific.instruction, "本篇只写门店");
    await story.selectOption("wire");
    assert.equal(await library.inputValue(), "");
    assert.equal(await instruction.inputValue(), "");
    await story.selectOption("feed");
    assert.equal(await instruction.inputValue(), note);

    await button("粘贴来稿").click();
    assert.equal(await instruction.inputValue(), "");
    const text = page.getByLabel("正文", { exact: true });
    await text.fill("稿".repeat(39));
    assert.equal(await button("生成初稿").isEnabled(), false);
    await text.fill("稿".repeat(40));
    await button("查看匹配范文").click();
    await matches.waitFor();
    await text.fill("改".repeat(40));
    assert.equal(await matches.count(), 0);
    await page.locator(".mast-language").click();
    await page.getByLabel("Writing style").waitFor();
    await button("From library").click();
    await page.getByLabel("Writing instructions").waitFor();
    for (const width of [1366, 390]) {
      await page.setViewportSize({ width, height: 890 });
      assert.equal(await page.locator("main.content").evaluate(el => el.scrollWidth <= el.clientWidth), true);
    }
  } finally {
    await page.close();
  }
}

module.exports = checkRewriteForm;
