# 真实模型批量运行 20261113-151754

模型 `deepseek-chat`（deepseek），10 篇英文财经新闻（本机语料，马来西亚媒体为主）→ 英文稿，3 路并发，随机种子 20261113。每篇停在人工审核，没有自动通过。

| 指标 | 数值 |
|---|---|
| reached_review | 10 |
| failed | 0 |
| first_pass | 10 |
| reasked_once | 0 |
| first_pass_rate | 1.0 |
| valid_after_reask_rate | 1.0 |
| rewrite_calls | 10 |
| rewrite_calls_failed | 0 |
| call_seconds_p50 | 6.2 |
| call_seconds_p95 | 9.5 |
| to_review_seconds_p50 | 31.0 |
| to_review_seconds_p95 | 42.2 |
| tokens_in_mean | 9539 |
| tokens_out_mean | 6207 |
| cache_hit_share | 0.145 |
| cost_usd_per_article | 0.00982 |
| cost_usd_total | 0.0982 |
| drafts_with_dropped_figures | 0 |
| seconds_total | 118.6 |
| humanize_mode | always |
| ai_tone_mean | 0.3 |
| ai_tone_max | 2 |
| ai_tone_at_or_above_32 | 0 |
| humanize_ran | 10 |
| humanize_ok | 6 |
| humanize_score_before_mean | 0.3 |
| humanize_score_after_mean | 0.8 |
| humanize_model_calls | 44 |
| humanize_cost_usd | 0.0705 |

风格检索状态：{'matched': 10}

审核提示：{'Two versions: humanized': 6, 'Humanize failed; only the model draft is available': 4}

单价（美元 / 百万 Token）：{'currency': 'USD', 'input_cache_miss_per_m': 0.3, 'input_cache_hit_per_m': 0.006, 'output_per_m': 1.2}

运行 id：run-987a7bd1b2ee、run-3204e44e847d、run-08c362a37b62、run-c14805c58852、run-ded0f054b97a、run-9b81513a249e、run-163e760dcd3b、run-73db7f7ef51e、run-b48d680814b4、run-9f635fb3b47b

去 AI 腔没成功的原因：
- 改写结果校验失败（已自动重试一次）：原文数字被改丢：13
- 改写结果校验失败（已自动重试一次）：原文数字被改丢：8
- 改写结果校验失败（已自动重试一次）：改写稿新增了原文没有的数字：1、8、6、4
- 改写结果校验失败（已自动重试一次）：原文数字被改丢：90
