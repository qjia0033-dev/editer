# 真实模型批量运行 20261113-145314

模型 `deepseek-chat`（deepseek），30 篇英文财经新闻（本机语料，马来西亚媒体为主）→ 英文稿，3 路并发，随机种子 20261113。每篇停在人工审核，没有自动通过。

| 指标 | 数值 |
|---|---|
| reached_review | 30 |
| failed | 0 |
| first_pass | 30 |
| reasked_once | 0 |
| first_pass_rate | 1.0 |
| valid_after_reask_rate | 1.0 |
| rewrite_calls | 30 |
| rewrite_calls_failed | 0 |
| call_seconds_p50 | 6.6 |
| call_seconds_p95 | 9.3 |
| to_review_seconds_p50 | 7.0 |
| to_review_seconds_p95 | 9.5 |
| tokens_in_mean | 4034 |
| tokens_out_mean | 1480 |
| cache_hit_share | 0.954 |
| cost_usd_per_article | 0.00185 |
| cost_usd_total | 0.0556 |
| drafts_with_dropped_figures | 28 |
| seconds_total | 71.2 |

风格检索状态：{'matched': 30}

审核提示：{'1 figure': 13, '3 figure': 6, '2 figure': 9}

单价（美元 / 百万 Token）：{'currency': 'USD', 'input_cache_miss_per_m': 0.3, 'input_cache_hit_per_m': 0.006, 'output_per_m': 1.2}

运行 id：run-20e3e9a3682e、run-464351bbf2d3、run-3ec1866b967b、run-d78a2bc0ec6b、run-4307c62de6d9、run-de48c3ab7f50、run-3e761bac2ce4、run-9448f78696c3、run-1705e8ce0cd9、run-1f9f4c7706d5、run-69cba4293939、run-d8412398fd47、run-5bd7a8268fd9、run-00266e3cb93c、run-14bd17bffd6e、run-35db79854c16、run-1382123283e3、run-7fc44d044680、run-e0ca6655a04f、run-819b6649954d、run-8df4e4c20208、run-23d7bf902535、run-eb7105c6bca1、run-82fc7b984988、run-08d031094ea3、run-e2ec9bf94480、run-2323c06034c3、run-34a8b08fd2c2、run-745dc16bf77d、run-9aa76bfb64e9
