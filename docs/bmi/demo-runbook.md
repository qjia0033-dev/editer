# 录屏操作手册

给面试视频用。按页面从上到下、按点击顺序写。每一幕写了点哪里、会看到什么、想让面试官看到什么。不含讲稿。

2026-11-13 用真实 DeepSeek 和真实新闻源按这个顺序走过一遍，下面写的现象都是那次看到的。

## 录之前（约 10 分钟）

1. `backend/.env` 里有 `DEEPSEEK_API_KEY`，并加一行 `WORKFLOW_FAULTS=on`（第四幕要用，录完改回 `off`）。
2. 想从空白开始录：先停后端，把 `backend/data/` 整个改名备份（比如 `data.bak-日期`），不要直接删。
3. 放风格库范文（后端停着的时候跑）：

   ```bash
   backend/.venv/bin/python scripts/seed_demo.py --corpus 语料路径/corpus.jsonl
   ```

   会从 Malay Mail、Free Malaysia Today 等马来西亚英文媒体里挑 6 篇，放进名为 `house-style` 的风格库。

4. 启动：

   ```bash
   scripts/dev.sh
   ```

   浏览器打开 http://localhost:5173 。窗口宽度至少 1440，界面默认英文（左下角能切中文）。

5. 先在「Sources」页点一次「Ingest all」，确认 4 个源都是 Healthy，再开始录。采集约 30 秒，第二次采集只抓新文章，会快很多。

## 第一幕：新闻从哪来（Sources）

- 点左侧「Sources」。
- 看到 4 个马来西亚英文商业新闻源：Malay Mail Money、Free Malaysia Today Business、The Sun Business、Business Today。
- 点「Ingest all」。顶部出现进度卡片，完成后每个源显示 Healthy 和抓到几篇。

想让面试官看到：系统替代了「编辑上网手动找新闻」这一步；每个源单独记成败，一个源挂了不影响别的。

## 第二幕：一篇稿子走完全程（Editorial Pipeline）

- 点左侧「Editorial Pipeline」。最上面一排是概览：流程数、平均多久进审核、一次通过率、自动重试次数、模型费用。
- 左边「Start an article」：
  - Article：选一篇**前面没有 ⚠** 的 Malay Mail 或 Free Malaysia Today 文章。Business Today 和 The Sun 只抓到 RSS 摘要，没有全文，别选。试过效果好的一篇：「RM2,000 minimum wage on the way, but productivity is the real fix, say experts」。
  - Draft language：English。After approval：Stop at approval。Demo fault：No fault。
  - 点「Start pipeline」。
- 右边流程图从左到右一格一格变成打勾：Load article → Dedup → House-style examples → Rewrite → Checks，最后停在「Human review」（深蓝、闪动）。真实模型约 6–10 秒。
- 往下看：
  - 「Review this draft」：要重点看的地方（没有就写 Nothing flagged）。
  - 「Source vs draft」：左边原文、右边稿子，所有数字都标成浅蓝。稿子里出现原文没有的数字会标红；校验已经保证这种稿子出不来，所以正常情况下看不到红色。
  - 四张证据卡：Dedup（库里有没有相似文章）、Style examples（用了哪几篇范文、相似度）、Checks（原文和稿子各有几个数字、事实锚点、第一次输出有没有被打回）、Cost（Token、模型耗时、这篇花了多少钱）。
  - 「Steps」：每一步的时间线。
- 回到审核卡片，打个星，点「Approve」。状态变成 Approved，流程图全部打勾。

想让面试官看到：机器出初稿、人拍板；每一步都看得到证据；稿子不许编数字；一篇的成本和时间都记着。

## 第二幕（续）：AI 腔检测和去 AI 腔

- 再选一篇没有 ⚠ 的文章。「Humanize」选「Always」（新闻稿的 AI 腔分一般是 0–4，选自动模式不会触发）。
- 点「Start pipeline」。流程图多了两格：「AI-tone check」（下面写分数）、「Humanize」。比第二幕多等约 25 秒。
- 审核卡上多了「Use humanized / Use model draft」二选一；「Source vs draft」右上角也能切两版看。
- 证据卡「AI tone」：模型初稿和去 AI 腔版各几分，命中了哪些句子。
- 选一版，点「Approve」。

想让面试官看到：自研检测接进了流程，分数决定要不要多花钱去 AI 腔（条件分支）；人话改写有自己的数字锁，改丢或改多数字就整版作废，初稿照样进审核。

去 AI 腔有时会被数字锁拦下（真实运行 10 篇里 4 篇），这时审核卡只有模型初稿一版，审核提示里会写原因。录的时候如果碰上，可以换一篇再录，或者直接讲这个保护。

## 第二幕（再续）：粘贴来稿

- 「Start an article」上方切到「Paste copy」，填标题和正文（一篇新闻稿），点「Start pipeline」。
- 后面和第二幕一样走完全程。

想让面试官看到：新闻源以外的来稿（新闻稿、邮件）也走同一套查重、核对、审核，不用再贴进公网 ChatGPT。

## 第二幕（番外）：AI Rewrite 页

- 点左侧「AI Rewrite」。四个标签：Article rewrite、Human-voice rewrite、Translation pass、Self Detector。
- 「Self Detector」：贴一段模板化的英文营销文案，点检测，看到分数和逐句标出的问题（模板开头、套话、空洞总结）。
- 切到「Human-voice rewrite」，同一段文字点改写，看前后分数。试过的一段从 46 分降到 32 分，约 6 秒。

想让面试官看到：编辑手边的小工具；和流程里用的是同一套检测和改写。

## 第三幕：疑似重复先问人（省模型费用）

- Article 下拉里选一篇**前面有 ⚠** 的。试过效果好的一篇：「⚠ Trump calls for Apple's Cook to replace Huang at Nvidia」。Malay Mail 和 FMT 都发了这篇，相似度 0.97。
- 点「Start pipeline」。流程停在「Duplicate check」，卡片里写着库里那篇的标题和相似度。
- 点「Duplicate, skip」。状态变成 Skipped as duplicate；概览里的模型费用没有变。

想让面试官看到：条件路由；疑似重复在花模型费用之前就交给人判断。

## 第四幕：模型出故障，系统怎么办

- 再选一篇没有 ⚠ 的文章。Demo fault 选「Model times out 5 times (retries run out, waits for a human)」。
- 点「Start pipeline」。Rewrite 那一格先是深蓝（正在跑），重试用完后变红，下面写「3 failed tries」；红框里写「Failed after 3 attempts: model timed out」。
- 往下看「Steps」：能看到 3 次超时。
- 点「Retry from checkpoint」。Rewrite 接着跑（这次注入的超时还剩 2 次，所以先再失败 2 次，第 3 次成功），然后停在 Human review。
- 看「Steps」：「Load article」「House-style examples」只出现一次，没有重做。

想让面试官看到：临时故障自动重试；重试用完就停下来交给人；人点一下，从断点接着跑，不重复花钱。

Demo fault 下拉里还有：模型乱回 1 次（后端把错误原因发回给模型重做，然后通过）、模型连续乱回 2 次（不当临时故障，直接停下等人）、风格样例检索为空（照常改写，审核时提示）、发布失败 1 次（自动重试，只发一次）。

## 第五幕（可选）：多人用、分角色

要先按 [deployment-guide.md](deployment-guide.md) 用 Docker Compose 起服务，并建一个编辑账号、一个审稿人账号。

- 用编辑账号登录，开始一条流程，等它停在 Human review，点「Approve」：右下角提示「This action needs the “reviewer” role; you are “editor”」。
- 退出，用审稿人账号登录，再点「Approve」：通过。
- 左下角显示当前账号和角色。

想让面试官看到：审核权限和编辑权限分开；每个操作都进审计日志（`GET /audit`，管理员可看）。

## 录完

- `backend/.env` 里改回 `WORKFLOW_FAULTS=off`。
- 想恢复录之前的数据：停后端，把备份的 `data.bak-日期` 改回 `data`。

## 录的时候可以引用的数字

来自 [evaluation-report.md](evaluation-report.md) 第二节的真实模型批量运行（30 篇英文财经新闻，DeepSeek）：

- 第一次输出就通过结构和数字校验：修复前 25 / 30，5 次打回都是数字核对把新闻电头里的日期当成了编造；修复后同一批跑三次是 30 / 30、30 / 30、29 / 30。
- 从开始到进审核队列（修复后三批）：P50 6.5–7.0 秒，P95 9.0–9.5 秒。
- 每篇约 0.002–0.003 美元（第一次处理、没有缓存时约 0.003）。
- 真实运行中有 1 次请求卡住 600 秒超时，工作流自动重试后恢复。
- AI 腔：新闻稿 AI 腔分 0–4；总是去 AI 腔时 10 篇里 6 篇成功、4 篇被数字锁拦下，每篇多花约 0.007 美元、多等约 25 秒。
