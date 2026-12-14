const assert = require("node:assert/strict");
const { resolve } = require("node:path");
const { pathToFileURL } = require("node:url");
const { chromium } = require("playwright");

const cover = pathToFileURL(resolve(__dirname, "../../site/dist/index.html")).href;
const demo = pathToFileURL(resolve(__dirname, "../dist-demo/index.html")).href;

async function check() {
  const browser = await chromium.launch({ executablePath: process.env.BROWSER_EXECUTABLE });
  try {
    for (const width of [1440, 390, 320]) {
      const page = await browser.newPage({ viewport: { width, height: 890 }, reducedMotion: "reduce" });
      const desk = await browser.newPage();
      const errors = [];
      for (const tab of [page, desk]) {
        tab.setDefaultTimeout(5000);
        tab.on("pageerror", error => errors.push(error.message));
      }
      await page.goto(cover);
      const height = () => page.locator(".paper").evaluate(el => el.offsetHeight);
      const initial = await height();
      assert.equal(await page.locator("#play-edition").getAttribute("aria-label"), "播放演示");
      for (const article of ["night", "repair"]) {
        for (const style of ["brief", "business", "faq"]) {
          await page.locator('[data-style="' + style + '"]').click();
          const url = new URL(await page.locator(".cover-link").getAttribute("href"));
          assert.equal(url.href, await page.locator(".cover .read").getAttribute("href"));
          assert.equal(await height(), initial);
          assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
          await desk.goto(demo + url.hash);
          const headline = await page.locator(".format-copy h2:visible").innerText();
          await desk.locator(".draft-output h2").filter({ hasText: headline }).waitFor();
          assert.equal(await desk.getByLabel("选择来稿").inputValue(), article);
          assert.equal(await desk.locator(".style-switch [aria-pressed=true]").innerText(),
            await page.locator(".format-tabs [aria-pressed=true]").innerText());
          assert.ok(await desk.locator(".match-explain summary").isVisible());
        }
        await page.locator("#change-story").click();
        assert.equal(await page.locator("#paper-style").innerText(), "沿用「读者问答」");
      }
      await page.locator('.exercise a[href="#evidence"]').click();
      await page.locator("#evidence").waitFor();
      assert.deepEqual(errors, []);
      await Promise.all([desk.close(), page.close()]);
    }

    const page = await browser.newPage({ reducedMotion: "no-preference" });
    await page.goto(cover);
    const play = page.locator("#play-edition");
    await play.click();
    assert.equal(await play.getAttribute("aria-label"), "播放演示");
    await play.click();
    for (const id of ["biz-copy", "ask-copy", "repair-faq"]) {
      await page.locator("#" + id).waitFor({ state: "visible", timeout: 8000 });
    }
    await page.locator(".outgoing").waitFor({ state: "detached" });
    assert.equal(await play.getAttribute("aria-label"), "播放演示");
    assert.equal(await page.locator("#paper-style").innerText(), "沿用「读者问答」");
    console.log("封面改写、演示入口和自动翻页检查通过");
  } finally {
    await browser.close();
  }
}
check().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
