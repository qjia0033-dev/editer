# 真实模型批量运行 20261113-145523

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
| call_seconds_p50 | 6.4 |
| call_seconds_p95 | 9.1 |
| to_review_seconds_p50 | 6.5 |
| to_review_seconds_p95 | 9.0 |
| tokens_in_mean | 4034 |
| tokens_out_mean | 1437 |
| cache_hit_share | 0.954 |
| cost_usd_per_article | 0.0018 |
| cost_usd_total | 0.0541 |
| drafts_with_dropped_figures | 1 |
| seconds_total | 69.1 |

风格检索状态：{'matched': 30}

审核提示：{'4 figure': 1}

单价（美元 / 百万 Token）：{'currency': 'USD', 'input_cache_miss_per_m': 0.3, 'input_cache_hit_per_m': 0.006, 'output_per_m': 1.2}

运行 id：run-47e7dbae77f9、run-1e2f69156e22、run-e9b2a8cc7244、run-5e490dd2df17、run-913f8a7689e2、run-2074e3beb141、run-94d7c4b827d6、run-e1617486a2ae、run-d2b3b22745d8、run-28aacdff0bec、run-945f56f5c4f8、run-5e72324fa56c、run-bb3e866b4a9a、run-9f70c6698fd1、run-4ac84b1aa500、run-0baac0186fd7、run-58e1a4e3ee08、run-bb35ed5facd6、run-ef5c26838a52、run-1d3bacc04725、run-427c76b0e8ae、run-57f715e51301、run-93d217b70c21、run-7c032589e24e、run-ff4af713eb0e、run-e9f60a5a387f、run-2d125f7b8289、run-e4719a1d8edc、run-444ac197b54c、run-8c4e3d6957bf
