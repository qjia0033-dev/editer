// 在构建的单页中复现 GitHub 首图，确保入口、清空和送审没有断开。
const assert = require('node:assert/strict');
const { readFile } = require('node:fs/promises');
const path = require('node:path');
const { chromium } = require('playwright');

async function test() {
  const html = await readFile(path.join(__dirname, '../dist-demo/index.html'));
  const browser = await chromium.launch({ executablePath:process.env.BROWSER_EXECUTABLE });
  try {
    for (const width of [1440, 390, 320]) {
      const page = await browser.newPage({
        viewport: {width, height:900}, locale:'zh-CN',
        colorScheme:width===390 ? 'dark' : 'light', reducedMotion:'reduce'
      });
      page.setDefaultTimeout(6000);
      const errors = [];
      page.on('pageerror', err => errors.push(err.message));
      await page.route('**/*', route => {
        if (route.request().url()==='https://example.org/demo/') {
          return route.fulfill({status:200, contentType:'text/html',body:html});
        }
        errors.push(route.request().url());
        return route.abort();
      });
      await page.goto('https://example.org/demo/#filter');
      const rows = page.locator('.library-item');
      await rows.first().waitFor();
      assert.equal(await rows.count(),3);
      assert.match(await page.locator('.library-stage').innerText(),/先选稿，再交给 AI 改写/);
      assert.equal(await page.locator('.library-trial').evaluate(a => a.href),'https://example.org/trial/');
      assert.equal(await page.locator('.library-facet [aria-pressed=true]').count(),2);
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
      const click = name => page.getByRole('button',{name,exact:true}).first().click();
      await click('清空筛选');
      assert.equal(await rows.count(),10);
      await page.locator('[data-filter=source] button').filter({hasText:'槟城商业通讯'}).click();
      assert.equal(await rows.count(),4);
      await page.locator('[data-filter=rewritten] button').filter({hasText:'未改写'}).click();
      assert.equal(await rows.count(),3);
      assert((await rows.allTextContents()).every(t=>t.includes('槟城商业通讯')));
      await page.getByRole('searchbox').fill('旧木椅');
      assert.equal(await rows.count(),1);
      await rows.first().click();
      await page.locator('.library-preview h2').filter({hasText:'旧木椅'}).waitFor();
      await click('模拟 AI 改写这篇');
      await page.locator('.story-heading').filter({hasText:'木椅'}).waitFor();
      assert.equal(new URL(page.url()).hash,'');
      await page.goto('https://example.org/demo/#filter');
      await rows.first().waitFor();
      assert.equal(await rows.count(),2);
      assert.deepEqual(errors,[]);
      await page.close();
    }
    console.log('3 passed');
  } finally { await browser.close(); }
}
test().catch(err=>{console.error(err);process.exitCode=1;});
