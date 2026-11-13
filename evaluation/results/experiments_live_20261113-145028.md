# 真实模型批量运行 20261113-145028

模型 `deepseek-chat`（deepseek），30 篇英文财经新闻（本机语料，马来西亚媒体为主）→ 英文稿，3 路并发，随机种子 20261113。每篇停在人工审核，没有自动通过。

| 指标 | 数值 |
|---|---|
| reached_review | 30 |
| failed | 0 |
| first_pass | 25 |
| reasked_once | 5 |
| first_pass_rate | 0.833 |
| valid_after_reask_rate | 1.0 |
| rewrite_calls | 36 |
| rewrite_calls_failed | 1 |
| call_seconds_p50 | 6.8 |
| call_seconds_p95 | 14.2 |
| to_review_seconds_p50 | 8.0 |
| to_review_seconds_p95 | 20.2 |
| tokens_in_mean | 4882 |
| tokens_out_mean | 1713 |
| cache_hit_share | 0.953 |
| cost_usd_per_article | 0.00215 |
| cost_usd_total | 0.0646 |
| drafts_with_dropped_figures | 1 |
| seconds_total | 694.7 |

风格检索状态：{'matched': 30}

审核提示：{'3 figure': 1}

单价（美元 / 百万 Token）：{'currency': 'USD', 'input_cache_miss_per_m': 0.3, 'input_cache_hit_per_m': 0.006, 'output_per_m': 1.2}

运行 id：run-8b9fea9ed97f、run-96d45a99649c、run-710ce7d71f9b、run-b34682684cb1、run-511959df40ef、run-19015de398bb、run-73438c564d1d、run-a5ef6c61a166、run-1623f7a7ec4d、run-445ea6303244、run-9bfcd448f612、run-b8f0c01bf5f2、run-001c8dd7a228、run-19d2b8f6a75e、run-a9d65ff228ef、run-80d23b5b5c5c、run-8c58a727a9de、run-7b3d2d9b4e14、run-7725c60f459a、run-c84d3a840144、run-0377fefc2169、run-63c5654145b4、run-876091203702、run-1269b17864d9、run-63517b02ce40、run-af8679e4a0a7、run-1b839356d820、run-8aeeca403cbd、run-144bbda40abe、run-a9ce096cc71e

第一次输出被打回的原因：
- 改写稿出现了原文没有的数字（疑似编造数据）：19
- 改写稿出现了原文没有的数字（疑似编造数据）：Nov
- 改写稿出现了原文没有的数字（疑似编造数据）：12
- 改写稿出现了原文没有的数字（疑似编造数据）：Nov
- 改写稿出现了原文没有的数字（疑似编造数据）：Nov
