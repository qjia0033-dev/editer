# 真实模型批量运行 20261113-143803

模型 `deepseek-chat`（deepseek），30 篇英文财经新闻（本机语料，马来西亚媒体为主）→ 英文稿，3 路并发，随机种子 20261113。每篇停在人工审核，没有自动通过。

| 指标 | 数值 |
|---|---|
| reached_review | 30 |
| failed | 0 |
| first_pass | 25 |
| reasked_once | 5 |
| first_pass_rate | 0.833 |
| valid_after_reask_rate | 1.0 |
| rewrite_calls | 35 |
| rewrite_calls_failed | 0 |
| call_seconds_p50 | 6.2 |
| call_seconds_p95 | 8.8 |
| to_review_seconds_p50 | 7.0 |
| to_review_seconds_p95 | 14.6 |
| tokens_in_mean | 4882 |
| tokens_out_mean | 1714 |
| cache_hit_share | 0.309 |
| cost_usd_per_article | 0.00308 |
| cost_usd_total | 0.0923 |
| drafts_with_dropped_figures | 1 |
| seconds_total | 79.9 |

风格检索状态：{'matched': 30}

审核提示：{'3 figure': 1}

单价（美元 / 百万 Token）：{'currency': 'USD', 'input_cache_miss_per_m': 0.3, 'input_cache_hit_per_m': 0.006, 'output_per_m': 1.2}

运行 id：run-3fed91c7d5dd、run-957e74a1c70c、run-ff96a3fa2c3d、run-3f8e19829eab、run-f933cedf34a0、run-abb64c80fa54、run-67a39f8c9828、run-638532558eaf、run-15d473e46eeb、run-0b30f94ded3b、run-99f5fce6b8f7、run-e332b1a8acaa、run-ba0a09abebdb、run-07273799661f、run-cf51a3b61ab0、run-b8440a058c6f、run-bc85dac0f4b4、run-ff9eeb9de30a、run-83454f679706、run-9f7f0b03d70d、run-2731c303c30a、run-5383b5970ee6、run-6cf35c378c09、run-194572e47563、run-9ee6abc8ee32、run-1243ca5bf7fd、run-168f2cdd1b7e、run-594151f77862、run-4bf14d3bde09、run-f102ccd7e5a1
