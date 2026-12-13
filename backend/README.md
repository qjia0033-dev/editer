# Newsroom AI 后端

FastAPI 提供新闻采集、草稿审核和 WordPress 发布接口，LangGraph 保存每篇稿件的处理进度。工作台、接口服务和本机启动方式见[项目首页](../README.md)。

## 跟踪一篇稿件

| 操作 | 接口 | 结果 |
| --- | --- | --- |
| 接入 RSS | `POST /sources`、`POST /jobs/ingest` | 保存订阅并采集来稿 |
| 选择稿件 | `POST /filter`、`POST /confirm` | 先筛选，确认要写的文章。也可用 `POST /articles/paste` 粘贴正文 |
| 设置来源风格 | `PUT /sources/style` | 给指定来源保存默认风格库和写作要求 |
| 启动编辑流程 | `POST /workflow/runs` | 返回运行编号，开始查重、检索范文和生成草稿 |
| 查看处理进度 | `GET /workflow/runs/{run_id}` | 查看当前步骤、草稿编号、核对提示、模型用量和事件 |
| 确认重复或审核稿件 | `POST /workflow/runs/{run_id}/decision` | 记录编辑或审稿人的决定 |
| 从中断处继续 | `POST /workflow/runs/{run_id}/retry` | 从检查点恢复运行 |
| 查看接口定义 | `GET /openapi.json` | 返回当前服务的参数和响应格式 |

流程支持停在审核通过，也支持通过后写入 WordPress。使用真实站点前，管理员需要配置发布账号。已完成的发布验证使用模拟接口。[编辑操作手册](../docs/bmi/user-manual.md)

## 给一个来源绑定风格

从 `GET /sources` 和 `GET /style/libraries` 取名称。假设已添加「槟城商报」和「业绩报道」范文库，向 `PUT /sources/style` 提交以下内容。

```json
{"source": "槟城商报", "style_library": "业绩报道", "instruction": "先写门店变动，再写营收。"}
```

两项都传 `null` 即可解绑。绑定保存在来源配置中。已启动的稿件继续沿用原先的选择。

| 启动 `POST /workflow/runs` 时的选项 | 这篇稿件的写法 |
| --- | --- |
| 只传 `article_id` | 沿用来源设置。未绑定库时跨库检索 |
| 只另传 `instruction` | 保留来源风格库，替换本篇要求。传 `null` 清空要求 |
| 指定 `style_library` | 只查所选库。传 `null` 改为跨库检索 |
| `use_style: false` | 跳过范文检索和品牌声音 |

单篇换库或关闭风格时，写作要求也改用这次传入的内容。`/rewrite/brief`、`/rewrite`、`/rewrite/batch` 和对应后台任务遵循同样的规则，批量改写逐篇匹配。

- RSS 只按配置里的来源全名匹配。两个来源同名时，需先改成不同名称。节目名和文章标题不参与匹配。
- 新粘贴的稿件和外部搜索导入的稿件不继承 RSS 规则。旧稿若未记录导入方式，系统只能按来源名判断。外部稿与 RSS 同名时，请为该篇显式选库。
- 同一范文在原库重导会更新全部片段，跨库重导会提示冲突。若有人在后台直接改了来源配置，请刷新核对后再保存。

[查看离线测试](tests/test_source_style.py)

## SME Magazine 原刊选读

工作台「风格库」展示可按页查证的原刊文章。清单记录署名、刊期、页码和编排观察，版本日期按刊本月份或数字版上架日期标注。清单随项目安装，联网时可点篇名打开原刊。

点「用于改写」，编辑流程会带入所选观察。编辑可以修改或清除提示，选一篇来稿后开始流程。工作台将保留的提示放在 `POST /workflow/runs` 的 `instruction` 字段，模型从来稿取用事实。

目录由 `GET /style/bmi-sources` 读取，全文范文的检索与计数继续使用本机导入的样本。[原刊索引](app/resources/bmi-style-sources.json)

## 开发与验证

在仓库根目录执行 `scripts/setup.sh`，填写 `backend/.env` 的模型配置后运行 `scripts/dev.sh`。接口服务默认监听本机 8000 端口。

`scripts/test.sh` 运行离线后端测试并构建工作台。模型实测、检索评估与故障恢复的历史记录见[评测报告](../docs/bmi/evaluation-report.md)。

## 服务结构

| 位置 | 职责 |
| --- | --- |
| `app/agents/` | 运行状态、人工审核、重试和检查点 |
| `app/routers/`、`app/schemas/` | HTTP 接口、请求与响应 |
| `app/services/`、`app/llm/` | 草稿生成、风格参考和模型调用 |
| `app/retrieval/` | 重复稿识别、风格样例检索 |
| `app/fact_check.py` | 对照原文检查稿件中的数字 |
| `app/publishers/website.py`、`app/review_gate.py` | WordPress 接口、审核状态检查和重复发布保护 |

本机默认使用 SQLite。Docker Compose 使用 PostgreSQL 存储流程状态、检查点、用户和审计记录，文章、风格样本和草稿保存在独立的数据卷中。文件库存储要求后端使用单一实例。[系统架构](../docs/bmi/architecture.md) · [部署手册](../docs/bmi/deployment-guide.md)
