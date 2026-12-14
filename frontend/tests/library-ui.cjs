// 在构建的单页中复现 GitHub 首图，确保入口、清空和送审没有断开。
const assert = require('node:assert/strict');
const { readFile } = require('node:fs/promises');
const path = require('node:path');
const { chromium } = require('playwright');

// Reproduce the engineering note directly from an offline copy of the public demo.
async function checkEntryPoints(page) {
  const go = hash=>page.goto('https://example.org/demo/#'+hash);
  const button = name=>page.getByRole('button',{name,exact:true}).first();
  const click = name=>button(name).click();
  const wait = selector=>page.locator(selector).first().waitFor();
  const nav = async name=>{
    if (!await button(name).isVisible()) await click('打开导航');
    await click(name);
  };
  await go('sources');
  await click('采集样例');
  await wait('.toast.ok');
  assert.equal(await page.getByRole('button',{name:'查看来稿'}).count(),11);
  await go('voice');
  await wait('.view-voice');
  await click('查看原始来稿');
  await wait('.library-preview h2');
  await go('source');
  await wait('.source-copy');
  assert.match(await page.locator('.source-copy').innerText(),/第三季度.*12 家门店/);
  assert.equal(await button('原文').getAttribute('aria-pressed'),'true');
  await click('编辑标题');
  const input=page.locator('dialog input');
  await input.fill((await input.inputValue())+'！');
  await click('保存编辑');
  await wait('.proof-note .solid');
  assert(await button('审核通过').isDisabled());
  await click('采用建议');
  await wait('.done');
  await click('编辑标题');
  await input.fill('槟城家具商第三季度新开 120 家店');
  await page.locator('dialog textarea').fill('营收增长 12%，原材料成本上涨 9%。');
  await click('保存编辑');
  await wait('.draft-check dd');
  assert.deepEqual(await page.locator('.draft-check dd').allTextContents(),['120','12%']);
  assert.match(await page.locator('.draft-check').innerText(),/12、18%/);
  await click('审核通过');
  await wait('dialog .draft-check dd');
  await click('取消');
  await click('撤销修改');
  await page.locator('.draft-check').filter({hasText:'未发现原文以外的数字'}).waitFor();
  await go('review');
  const title=page.locator('.ed-headline textarea');
  await title.fill('第三季度新开 120 家店');
  await page.locator('.ed-filter button').filter({hasText:'已通过'}).click();
  await page.locator('.ed-filter button').filter({hasText:'全部'}).click();
  assert.equal(await title.inputValue(),'第三季度新开 120 家店');
  let warned=false;
  page.once('dialog',async dialog=>{warned=dialog.type()==='confirm';await dialog.dismiss();});
  await nav('来源管理');
  assert(warned);
  assert.equal(await title.inputValue(),'第三季度新开 120 家店');
  await click('保存编辑');
  await wait('.ed-paper .draft-check dd');
  assert.equal(await page.locator('.ed-paper .draft-check dd').innerText(),'120');
  await click('通过');
  await wait('dialog .draft-check dd');
  await click('确定');
  await button('生成下载文件').waitFor();
  await nav('设置');
  await click('恢复初始数据');
  await wait('.write-main');
  await nav('审稿台');
  await button('采用建议').waitFor();
  assert.equal(await page.locator('.draft-check').count(),0);
  assert(await button('审核通过').isDisabled());
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
}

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
      await click('设置改写');
      await click('送到审稿台');
      await page.locator('.story-heading').filter({hasText:'木椅'}).waitFor();
      assert.equal(new URL(page.url()).hash,'');
      await page.goto('https://example.org/demo/#filter');
      await rows.first().waitFor();
      assert.equal(await rows.count(),2);
      await checkEntryPoints(page);
      assert.deepEqual(errors,[]);
      await page.close();
    }
    console.log('3 passed');
  } finally { await browser.close(); }
}
test().catch(err=>{console.error(err);process.exitCode=1;});
