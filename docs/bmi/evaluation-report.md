# 评测报告

5 篇初稿被退回，原因都是发布日期。把发布日期纳入核对后，同一组 30 篇稿子连续两轮全部一次送审。

[查看五轮图表](https://qjia0033-dev.github.io/newsroom-ai-portfolio/#results) · [回放改写超时](https://qjia0033-dev.github.io/newsroom-ai-portfolio/#replay) · [试用筛选器](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/#filter)

## 一、总表

2026 年 11 月 13 日，我用 DeepSeek 重跑同一组英文财经新闻。每轮 30 篇，全部进入人工审核。点击轮次可查看原始记录。

| 轮次 | 本轮变化 | 首次送审 | 送审用时中位数 | 漏写提醒 |
| --- | --- | ---: | ---: | ---: |
| [第 1 轮](../../evaluation/results/experiments_live_20261113-143803.md) | 初测 | 25 篇 | 7.0 秒 | 1 篇 |
| [第 2 轮](../../evaluation/results/experiments_live_20261113-145028.md) | 记录退回原因 | 25 篇 | 8.0 秒 | 1 篇 |
| [第 3 轮](../../evaluation/results/experiments_live_20261113-145314.md) | 把发布日期纳入核对 | 30 篇 | 7.0 秒 | 28 篇 |
| [第 4 轮](../../evaluation/results/experiments_live_20261113-145523.md) | 把日期和业务数字分开核对 | 30 篇 | 6.5 秒 | 1 篇 |
| [第 5 轮](../../evaluation/results/experiments_live_20261113-151542.md) | 复测 | 29 篇 | 7.0 秒 | 2 篇 |

**首次送审**指模型返回的第一份初稿通过校验，进入人工审核队列。超时请求另计。**漏写提醒**交给编辑核对，不会触发重写。

## 二、真实模型批量运行

### 结果

第 2 轮的 5 篇初稿都在开头写了日期。比如「KUALA LUMPUR, Nov 12」里的日期来自来稿的发布日期。程序只查正文，找不到这个数字，就把稿子退了回去。

我把发布日期也交给程序核对。第 3 轮没有误退，却有 28 篇收到漏写提醒。原来稿子没写日期，系统就当它漏掉了一个数字。

第 4 轮，我让系统只在初稿写了日期时核对。原稿 15 日发布，可以解释「Nov 15」，不能用来证明「开了 15 家店」。漏写提醒降到 1 篇。[日期判定](../../backend/app/fact_check.py) · [回归用例](../../backend/tests/test_editor_numbers.py)

### 第五轮后续运行

复测中有 1 篇用了「key takeaways」这样的摘要措辞。系统要求模型重写，第二份初稿通过。其余 29 篇一次送审。

### 方法

[批量运行脚本](../../evaluation/run_live_batch.py)固定随机种子 `20261113`，同时处理 3 篇。从本机英文全文中抽 30 篇改写，另选 6 篇作风格参考。每篇从启动流程计时，到进入人工审核队列为止。所用模型名为 `deepseek-chat`，当日返回的模型标识为 `deepseek-flash`。

其中 19 篇来自马来西亚媒体，Malay Mail 10 篇、Free Malaysia Today 9 篇。其余 11 篇来自 Entrepreneur、Forbes 和 CNBC。原文长 220–1,179 词，中位数约 500 词。

<details>
<summary>五轮耗时、调用次数与费用</summary>

| 指标 | 第 1 轮 | 第 2 轮 | 第 3 轮 | 第 4 轮 | 第 5 轮 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 退回重写后送审（篇） | 5 | 5 | 0 | 0 | 1 |
| 改写请求（含失败） | 35 | 36 | 30 | 30 | 31 |
| 成功调用 P50 / P95（秒） | 6.2 / 8.8 | 6.8 / 14.2 | 6.6 / 9.3 | 6.4 / 9.1 | 6.6 / 9.6 |
| 进入审核 P50 / P95（秒） | 7.0 / 14.6 | 8.0 / 20.2 | 7.0 / 9.5 | 6.5 / 9.0 | 7.0 / 9.5 |
| 每篇平均输入 Token | 4,882 | 4,882 | 4,034 | 4,034 | 4,205 |
| 每篇平均输出 Token | 1,714 | 1,713 | 1,480 | 1,437 | 1,513 |
| 输入缓存命中率 | 30.9% | 95.3% | 95.4% | 95.4% | 95.4% |
| 每篇模型费用估算（美元） | 0.00308 | 0.00215 | 0.00185 | 0.00180 | 0.00190 |

P50 是中位数，P95 是第 95 百分位。第 2 轮有一次真实请求等待约 600 秒后超时。LangGraph 自动重试，单篇最长送审时间为 612 秒。超时计入整篇送审用时，成功调用耗时只统计收到回复的请求。

按当日[模型单价](../../backend/app/pricing.py)计算，每百万 Token 的输入缓存未命中、命中、输出分别为 0.30、0.006、1.20 美元。五轮合计约 0.33 美元。反复使用相同来稿会提高缓存命中率。

[每次运行的统计口径](../../backend/app/agents/runs.py) · [各轮原始汇总](../../evaluation/results/)

</details>

<details>
<summary>用自备语料复测</summary>

先按[部署手册](deployment-guide.md)安装依赖，配置模型密钥。按[语料说明](../../evaluation/README.md)准备 `evaluation/data/corpus.jsonl`，至少包含 36 篇 180–1,200 词、可发给模型的英文全文。在仓库根目录运行下列命令，会产生模型费用。

```bash
backend/.venv/bin/python evaluation/run_live_batch.py --corpus evaluation/data/corpus.jsonl --n 30 --style-n 6 --workers 3 --seed 20261113
```

脚本按当前代码和本机语料生成新一轮结果。汇总写入 `evaluation/results/experiments_live_<时间>.md`。逐篇明细保留在本机。

</details>

### 真实模型暴露的问题和修法

| 观察 | 修改 | 核对结果 |
| --- | --- | --- |
| 试跑时，639 词的原文写出 592 词，超出固定的 250–450 词范围 | [按原文长度调整同语种目标篇幅](../../backend/app/agents/editorial_graph.py) | 接下来的四轮没有因篇幅失败 |
| 168 词的英文来稿被要求至少写 250 词 | [英文原文和改写稿统一按词数计](../../backend/app/services/rewrite_parse.py) | [篇幅测试](../../backend/tests/test_transforms.py) |
| 日期被当作虚构数字 | 把发布日期作为日期依据 | 第 3、4 轮各 30 篇首次送审 |
| 没写日期也收到漏写提醒 | 发布日期与正文数字分开处理 | 第 4 轮只有 1 篇收到提醒 |

### 采集时看到的查重情况

同日从 4 个来源采集 80 篇，其中 10 篇被哈希向量算法标记为疑似重复。我抽查了三种情况。

- **同一条新闻**。Malay Mail 与 Free Malaysia Today 报道同一则英伟达人事新闻，相似度 0.97。
- **误报**。不同交易日的令吉汇率、股市收盘简讯，相似度也能达到 0.88–0.97。
- **漏报**。Malay Mail 和 Business Today 用不同标题报道同一则马航与亚航的消息，系统未标出。

所以相似稿件会先停下来，由编辑对照日期和内容决定是否继续。[试审汇率稿](demo-runbook.md#遇到疑似重复或超时)

## 三、检索评测

[试着匹配范文](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/#voice)。选同一篇来稿，换成不同写法，比较返回的范文。

[来源绑定测试](../../backend/tests/test_source_style.py)在两个风格库中放入相似范文，让另一个库里的样例更接近原稿。检查送给模拟模型的内容时，只能出现指定库里的范文，并且要保留本篇的写作要求。

### 数据

本机检索语料共 419 篇，英文 309 篇、中文 100 篇、马来文 10 篇。其中 294 篇有全文，125 篇只有 RSS 摘要。另行整理的 [6 篇 BMI 原刊笔记](business-context.md#数据)用于阅读参考。

马来西亚媒体贡献 240 篇，其中东方日报 100 篇、Malay Mail 50 篇、Free Malaysia Today 50 篇、Business Today 20 篇、The Sun 10 篇、Utusan Malaysia 10 篇。其余 179 篇来自已有选文库。[语料来源和抓取规则](../../evaluation/README.md)

### 方法

[候选池脚本](../../evaluation/make_pools.py)合并哈希向量、BM25、本机向量、混合检索和重排结果，供人工判断。[标注页](../../evaluation/label_server.py)把「说不准」单独记录。[评测脚本](../../evaluation/run_eval.py)只读取人工答案，[失败分析](../../evaluation/failure_cases.py)按错误类型归类。

### 进度

2026 年 11 月 13 日的候选池包含 85 对重复判断、100 条主题相关性判断和 48 条风格判断。当时记录了 1 对人工判断。检索脚本要求至少 40 对有效判断和 6 个完整主题查询，达到门槛后才计算去重精确率、召回率和检索排名指标。

用随仓库附带的合成语料可以直接检查评测流程。安装依赖后在根目录执行下列命令，结果写入 `evaluation/results/synthetic/`。

```bash
backend/.venv/bin/python evaluation/run_eval.py --synthetic
backend/.venv/bin/python evaluation/failure_cases.py --synthetic
```

[语料测试](../../backend/tests/test_eval_corpus.py) · [评测流程测试](../../backend/tests/test_eval_harness.py)

## 四、工作流可靠性（故障注入）

### 方法

[工作流测试](../../backend/tests/test_workflow.py)用固定的模型回复和模拟 WordPress 接口，沿实际工作流注入超时、无效 JSON、空检索和发布失败。每个临时故障默认最多尝试 3 次。手动演练可在本地打开 `WORKFLOW_FAULTS`，详见[演示手册](demo-runbook.md)。

### 结果

| 情况 | 观察到的行为 |
| --- | --- |
| 改写超时 2 次 | 第 3 次成功，等待审核 |
| 改写超时 4 次 | 第 3 次失败后暂停，人工重试从改写继续，前面的读稿和检索各执行一次 |
| 返回无效 JSON 1 次 | 把错误原因交给模型，第二次通过 |
| 连续返回无效 JSON 2 次 | 暂停并等待人工重试 |
| 检索为空 | 继续改写，提醒编辑没有用上风格样例 |
| 发布失败 1 次 | 自动恢复，模拟 WordPress 收到 1 次请求 |
| 发布失败 3 次 | 人工重试后恢复，模拟 WordPress 收到 1 次请求 |
| 服务中断 | 重启后标记「被打断」，重试时从检查点继续 |
| 判定重复 | 编辑点「重复了，不写」，改写调用为零 |
| 故障开关关闭 | 忽略注入参数 |

[PostgreSQL 16 测试](../../backend/tests/test_postgres.py)还更换了连接池并重新编译工作流，再从数据库保存的检查点恢复。

## 五、审核关卡和防重复发布

| 操作 | 结果 |
| --- | --- |
| [旧窗口批准已改过的稿件](../../backend/tests/test_draft_revisions.py) | 返回 409，保留待审状态 |
| 用未通过审核的草稿发布 | 返回 400，没有向平台发送请求 |
| 按默认配置直接提交 WordPress 发布内容，未带草稿编号 | 返回 400 |
| 同一草稿按同一方式再次发往同一平台 | 读取已有成功记录，返回 `duplicate: true` |

[发布测试](../../backend/tests/test_publish.py) · [双窗口演示](https://qjia0033-dev.github.io/newsroom-ai-portfolio/#versions)

## 六、登录和权限

[角色测试](../../backend/tests/test_auth.py)覆盖登录、失效会话、权限和审计。编辑尝试批准稿件时收到 403，审稿人可以批准。管理员可查审计记录。[Docker Compose 验证记录](deployment-guide.md#四验证记录)

## 七、下一步

把选稿和审核分开看。选稿时同一人各做一轮手选和筛选，比较漏选、误选与用时。审核时可从第 4 轮抽 20 篇，逐条回查原文中的核心事实，单独记录人工改动。

[选稿计时方法](editor-pilot.md) · [项目首页](../../README.md)
