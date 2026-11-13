# 真实模型批量运行 20261113-151542

模型 `deepseek-chat`（deepseek），30 篇英文财经新闻（本机语料，马来西亚媒体为主）→ 英文稿，3 路并发，随机种子 20261113。每篇停在人工审核，没有自动通过。

| 指标 | 数值 |
|---|---|
| reached_review | 30 |
| failed | 0 |
| first_pass | 29 |
| reasked_once | 1 |
| first_pass_rate | 0.967 |
| valid_after_reask_rate | 1.0 |
| rewrite_calls | 31 |
| rewrite_calls_failed | 0 |
| call_seconds_p50 | 6.6 |
| call_seconds_p95 | 9.6 |
| to_review_seconds_p50 | 7.0 |
| to_review_seconds_p95 | 9.5 |
| tokens_in_mean | 4205 |
| tokens_out_mean | 1513 |
| cache_hit_share | 0.954 |
| cost_usd_per_article | 0.0019 |
| cost_usd_total | 0.057 |
| drafts_with_dropped_figures | 2 |
| seconds_total | 74.8 |
| humanize_mode | auto |
| ai_tone_mean | 0.4 |
| ai_tone_max | 4 |
| ai_tone_at_or_above_32 | 0 |
| humanize_ran | 0 |
| humanize_ok | 0 |
| humanize_score_before_mean | None |
| humanize_score_after_mean | None |
| humanize_model_calls | 0 |
| humanize_cost_usd | 0 |

风格检索状态：{'matched': 30}

审核提示：{'3 figure': 1, '1 figure': 1}

单价（美元 / 百万 Token）：{'currency': 'USD', 'input_cache_miss_per_m': 0.3, 'input_cache_hit_per_m': 0.006, 'output_per_m': 1.2}

运行 id：run-7d5d3eb60f59、run-50eafca1cb66、run-7dff023f6875、run-ac976be75172、run-4fcc984f11d6、run-51b81b5c1c57、run-b4b3bbeb7324、run-65587e6721a0、run-b3f1f9eb0026、run-362ba7e213d7、run-85442160d681、run-cc62aaad6bf2、run-5f7913bea76e、run-c13cb212da8b、run-84f976cfd443、run-8d88d8ab4552、run-bbec7ffd5b36、run-fc24b447e26f、run-c35575afebd4、run-81d7bd6d20d1、run-c131ed5b1c3a、run-d74beb8759bf、run-a688315f871b、run-afa82a4ab03e、run-11d5ad09fc09、run-e5d3f13daec4、run-039763af210d、run-8ac490159c2e、run-3d23bec3185a、run-57e008126085

第一次输出被打回的原因：
- 改写稿里出现了转述/总结口吻「key takeaways」——要求写成文章本身，不是对文章的转述或总结
