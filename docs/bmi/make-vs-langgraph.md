# Make.com 原型和 LangGraph 版怎么选

同一条 RSS 来源，可以默认写成快讯，也能为一篇选定的稿子换种写法。[在改写台比较写法](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/#write)

[看来源绑定测试](../../backend/tests/test_source_style.py) · [从 10 篇里挑 1 篇](https://qjia0033-dev.github.io/newsroom-ai-portfolio/demo/#filter) · [看筛选测试](../../backend/tests/test_before_rewrite.py) · [看系统架构](architecture.md)

## 两个版本分别是什么

我在 2026 年 4–5 月的 Monash FIT5233 项目里，用 Make.com 搭了采编原型。答辩时我演示了一条来稿怎样经过查重、匹配写法和改写，最后出现在编辑的复核表里。

答辩时，BMI 提出要在 AI 改写前筛稿。课后我独立开发工作台，让编辑在不同环节做决定。筛稿在改写前，核对在改写后，遇到疑似重复的报道还需要中途停下来。

## 逐项对比

| 编辑的操作 | 答辩原型 | 课后工作台 |
| --- | --- | --- |
| 选一篇来稿 | 提交一条新闻，查看结果 | 先按来源、改写状态或主题筛稿，再启动选中稿件的流程 |
| 按要求改写 | 从 Pinecone 找写作样例 | 给 RSS 来源绑定默认风格和写作要求，也可以只调整一篇 |
| 核对初稿 | 在 Google Sheets 看复核记录 | 原文与初稿并排，标题和正文分别核对数字 |
| 处理重复报道 | 查看 Pinecone 查重结果 | 流程暂停，编辑判断是否继续 |
| 改写中断 | 查看 Make.com 模块的执行记录 | 自动重试后仍失败，编辑可从失败的步骤继续 |
| 签发 | 在表格里人工复核 | 服务器核对稿件版本，旧窗口不能批准新稿 |

## 什么时候用哪个

**演示一条新闻能不能走通**，我选 Make.com。现场能看到每个模块的输入、输出，也能直接调整模块之间的连接。

**让编辑接着昨天的稿子工作**，我选 LangGraph。每篇稿子有运行编号和检查点。遇到超时，编辑可以保留前面的查重和风格样例，单独重试改写。[看故障回放](https://qjia0033-dev.github.io/newsroom-ai-portfolio/#replay)

## 换过来时保留了什么

| 原型里的环节 | 现在的实现 |
| --- | --- |
| RSS / Feedly 取稿 | [来源采集](../../backend/app/services/ingest.py)，支持从工作台粘贴来稿 |
| Pinecone `sme-source-news` 查重，8 条样例 | [采集时标记](../../backend/app/retrieval/dedup.py)，改写前请编辑判断 |
| Pinecone `sme-style` 检索，5 条样例 | [本地检索](../../backend/app/retrieval/engine.py)支持哈希向量、BM25、向量模型和混合模式 |
| Kimi 起草，解析 JSON | [模型调用](../../backend/app/services/rewrite.py)默认用 DeepSeek，可配置 Kimi。校验失败时附原因重写一次 |
| Google Sheets 复核 | [人工审核节点](../../backend/app/agents/editorial_graph.py)等待通过或退回，可导出 CSV 和 JSON |

## 换过来之后多出来的

- **协作**。React 保留冲突时的未提交内容，FastAPI 核对版本，LangGraph 在写入前再检查一次。[双窗口实测](https://github.com/qjia0033-dev/newsroom-ai-portfolio/blob/main/ENGINEERING.md)
- **恢复**。本机用 SQLite 保存运行和检查点。我也在 PostgreSQL 16 上换连接池重测了恢复流程。[恢复测试](../../backend/tests/test_postgres.py)
- **发布**。模拟 WordPress 接口验证了审核权限，以及同一草稿按同一方式重复发送时复用成功记录的行为。[发布测试](../../backend/tests/test_publish.py)
- **运行记录**。每篇记录模型请求、耗时、Token 和估算费用。五轮测试的单篇模型费约 0.0018–0.0031 美元。课程方案中每月 40–100 美元是包含平台服务的试点预算。[费用明细](evaluation-report.md)

## 两个版本都没解决的

编辑省下多少时间，需要把选稿、改稿和审核分开计时。我先把[选稿做成两轮练习](editor-pilot.md)。至于推荐的范文是否合适，需要编辑逐条判断体裁和语气。[检索评测方法](evaluation-report.md#三检索评测)

[项目背景](business-context.md) · [返回项目](../../README.md)
