# 检索评测（第二期）

这里放评测脚本和配置。语料和标注在 `evaluation/data/`，只留本机，不进仓库（已写进 `.gitignore`）。评测结果在 `evaluation/results/`，其中只有实验表 `experiments_*.md` 可以提交，其余都只留本机（见第 5 节）。

## 1. 建语料：`build_corpus.py`

```bash
backend/.venv/bin/python evaluation/build_corpus.py             # 导入旧库 + 抓新文章
backend/.venv/bin/python evaluation/build_corpus.py --no-fetch  # 不联网，只导入旧库
backend/.venv/bin/python evaluation/build_corpus.py --only malaymail-money --max-per-feed 10
```

做三件事：

1. **导入旧选文库**：读 rss-curator 的 `store.json`（只读；路径用 `--store` 或环境变量 `EVAL_STORE_PATH` 给，都没给就跳过导入）。只收产品 RSS 源抓来的文章；「粘贴导入」「AI 写作」这类用户自己的稿子不收。
2. **抓新文章**：`feeds.yaml` 里的源，加上 `backend/config/clients.yaml` 里产品自己订阅的源。拉 RSS 和抓正文都用后端自己的代码（`app.ingest`、`app.fetch`）。每个源最多 60 条，抓不到正文就用 RSS 摘要。
3. **清洗入库**：去掉「阅读更多 / 订阅 / 版权」这类行，判语种（zh / en / ms），按规范地址去重，写进 `evaluation/data/corpus.jsonl`。每个源的结果写进 `evaluation/data/feeds_report.json`。

重跑是合并：已有记录和它们的 id 不变，只追加新文章。标注引用的 id 不会失效。

### 抓取规矩

- 请求 robots.txt、RSS、正文都用本工具自己的 UA `newsroom-eval-corpus/1.0`，不冒充浏览器。（产品自己的「采集更新」仍用 `app.ingest` 里的浏览器 UA，和这里无关。）
- robots.txt 里，通配规则、本工具的 UA、`ClaudeBot` / `anthropic-ai` / `Claude-User` 任何一个禁止该地址，就不抓。
- robots.txt 写明禁止数据挖掘的整站不抓。读不到 robots.txt（超时、5xx、403）也不抓。
- 不自动跟跳转：每一跳都重新过一遍上面的判断和节流，跳到别的域名也一样。
- 同一域名两次请求至少隔 1 秒；robots.txt 写了 Crawl-delay（通配、本工具、Claude 系里取最大）就按它。
- 返回 403 的源直接跳过，不换 UA 重试。

### 一条记录长什么样

| 字段 | 说明 |
|---|---|
| `id` | `doc-` + 规范地址的 sha1 前 16 位；标注就引用它 |
| `url` / `title` / `text` | 原文地址、标题、清洗后的正文（段落用换行分开） |
| `language` | `zh` / `en` / `ms` / `unknown`，按汉字占比和高频虚词粗判 |
| `outlet` / `feed` | 媒体名、源名 |
| `source_tag` | `rss-curator-store`（旧库导入）或 `rss-fresh`（这次新抓） |
| `published_at` / `fetched_at` | 发布时间（RSS 给的）、抓取时间 |
| `text_kind` | `full`（抓到正文）或 `summary`（只有 RSS 摘要）；去重、召回评测可按它分开看 |
| `store_id` | 只有旧库导入的有：它在旧库里的 id |

### 新闻源现状（2026-11-13 实测）

能用：Malay Mail（Money）、Free Malaysia Today（Business）、The Sun（Business）、Business Today、东方日报（财经、国内）、Utusan Malaysia（马来文综合）、Entrepreneur。

RSS 能打开、但脚本按 robots.txt 自动跳过：CNBC、Forbes、The Malaysian Reserve、The Borneo Post、Bernama、New Straits Times（禁 ClaudeBot）；MarketWatch（robots.txt 返回 403）。CNBC、Forbes、MarketWatch 的旧文章（145 篇）是产品以前自己的「采集更新」抓进旧库的，不是这个脚本抓的；它们照常导入，只留本机、不进仓库。

每个源这次抓了多少、语料里一共有多少、为什么跳过，看 `evaluation/data/feeds_report.json`。

没有可用 RSS：The Star（robots.txt 还明文禁止数据挖掘）、The Edge Malaysia、星洲日报、光华日报、南洋商报、中国报、光明日报。

## 2. 建待标注池子：`make_pools.py`

```bash
backend/.venv/bin/python evaluation/make_pools.py
```

每种检索方法（hash、bm25、本机每个向量模型、hybrid、hybrid+重排）各出前几名，合并后轮流收，谁也不偏袒（TREC 式池化）。写进 `evaluation/data/pools.json`。只决定“标哪些”，不产生答案。固定随机种子，重跑结果一样。已经有人标过时要加 `--force` 才会重建。

只用本机已下载的模型（`backend/data/models/`），不联网下载。本机没有的模型会跳过，并写进 `pools.json` 的 `models_skipped`。要下模型：`backend/.venv/bin/python scripts/download_models.py --eval`（先装 `backend/requirements-retrieval.txt`）。这个目录和服务的 `EMBED_MODEL_DIR` 是同一个；服务默认 `hash` 模式，下了模型也不会加载，只有 `dense` / `hybrid` / 重排 / `DEDUP_EMBED=auto|dense` 才会用。

## 3. 怎么标

```bash
backend/.venv/bin/python evaluation/label_server.py      # 打开 http://127.0.0.1:8765
```

三项一共 233 条，估计 35–40 分钟：去重 85 对约 18 分钟，主题 100 条约 10 分钟，写法 48 条约 8 分钟。页面上方会按你的实际速度重新估剩余时间。

1. **是不是同一件事**：两篇文章并排。按 `1` 是同一件事，`2` 不是，`3` 说不准。
2. **搜索结果相不相关**：上面是编辑打的搜索词，下面是一篇文章。`1` 相关，`2` 不相关，`3` 说不准。
3. **写法像不像**：左边范文，右边是要比的文章。只看体裁和语气，不看话题。`1` 写法相近，`2` 不相近，`3` 说不准。

`←` `→` 翻上一条 / 下一条。每点一次就存进 `evaluation/data/labels.json`，关掉再开会接着上次的地方；点错了回到那一条重新选就行。拿不准就按「说不准」，它不算进分数，只单独计数。保存成功、保存失败都显示在底部按钮栏上；一次保存还没回来时，再点不会生效，不会把上一条的答案盖掉。

建议在电脑上标（两篇文章能并排看）。手机也能用：正文先收起一部分，点「展开更多」看全文。

想先试试页面怎么用：`label_server.py --synthetic` 打开合成演练池子，答案写到 `evaluation/results/synthetic/labels_demo.json`，不碰真的 `labels.json`。

标注只由人来做：脚本不生成、不预填、不猜任何答案。

## 4. 标完跑什么

```bash
backend/.venv/bin/python evaluation/run_eval.py         # 跑全部配置，出实验表
backend/.venv/bin/python evaluation/failure_cases.py    # 列失败案例，按类归堆
```

标注不够数时这两个脚本会拒绝运行：去重至少 40 对（不算「说不准」），主题检索至少 6 个查询标完。

想先确认流程能跑通，不用等标注：加 `--synthetic`。它用 `evaluation/tests/fixtures/` 里的合成玩具数据，输出全部标着 SYNTHETIC，数字没有意义。

## 5. 结果在哪

- `evaluation/results/experiments_<时间>.md`：实验表（只有配置名、id 和标题）。以后可以提交。
- `evaluation/results/<时间>.json`：全部数字、每个查询的排名。只留本机。
- `evaluation/results/failure_cases_<时间>.md`：失败案例。只留本机。
- `evaluation/results/synthetic/`：合成演练的输出。只留本机。

实验表最后一节「选型说明」留给人写。没有真实标注之前，文档里不写任何评测数字。
