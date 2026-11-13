# 平台规则表（文案矩阵）

调研日期 2026-11-12。每个限制都带出处和可信度；**硬上限**会让生成结果被检查、超了会让模型重写，**建议值**只写进提示词。
可信度：高=官方原文；中=二手但多源一致；低=查不到官方依据，上线前请在平台后台实测（界面显示“规则待核实”）。
数字单位：字=一个汉字算 1；“汉字算 2”=淘宝/京东/拼多多/抖店的“60 字节=30 汉字”口径；“加权”=X 的算法。

## 总览

| 平台 key | 名称 | 分类 | 输出字段 | 默认语言 | 规则可信度 | 能否官方接口发布 |
|---|---|---|---|---|---|---|
| wechat | 微信公众号文章 | 长文 | title, digest, body | zh | 高 | 有：草稿箱 draft/add + 发布 freepublish/submit；需 access_token 和 IP 白名单，未认证/个人号可能无权限（2026-11-12 查） |
| xiaohongshu | 小红书笔记 | 社交 | title, body, hashtags | zh | 中 | 没找到面向普通商家号的公开发布接口；开放平台面向电商/营销且需企业认证；第三方工具是模拟浏览器（2026-11-12 查） |
| website | 官网博客 | 长文 | title, digest, body | zh | 高 | 自有站点，不适用 |
| linkedin | LinkedIn 帖子 | 社交 | body, hashtags | en | 高 | 有：Posts API，个人 w_member_social / 公司主页 w_organization_social（需管理员角色）（2026-11-12 查） |
| facebook | Facebook 帖子 | 社交 | body, hashtags | zh | 中 | 有：Graph API Page /feed，Page token + pages_manage_posts，且在主页有 CREATE_CONTENT 任务（2026-11-12 查） |
| instagram | Instagram 帖子文案 | 社交 | body, hashtags | zh | 中 | 有：Instagram Graph API 内容发布，仅专业账号；24 小时最多 100 条（同页另写 50 条，文档自相矛盾）（2026-11-12 查） |
| tiktok | TikTok 视频文案 | 视频 | body, hashtags | zh | 高 | 有：Content Posting API（Direct Post）；未过审的应用只能发私密可见；每 token 每分钟 6 次（2026-11-12 查） |
| youtube | YouTube 视频标题+描述 | 视频 | title, body, hashtags | zh | 高 | 有：videos.insert，每次 1 单位，每天约 100 次调用；未验证项目上传不再强制私密（2026-11-12 查） |
| youtube_shorts | YouTube Shorts 短视频 | 视频 | title, body, hashtags | zh | 高 | 有：同 videos.insert，竖屏 ≤3 分钟自动识别为 Shorts（2026-11-12 查） |
| x | X（推特）帖子 | 社交 | body, hashtags | zh | 高 | 有但收费：X API v2 按量付费，每条 US$0.015、带链接 US$0.20，需预充值（2026-11-12 查） |
| threads | Threads 帖子 | 社交 | body, hashtags | zh | 高 | 有：Threads API，每账号 24 小时最多 250 条（轮播算 1 条）（2026-11-12 查） |
| douyin | 抖音视频 | 视频 | title, body, hashtags | zh | 中 | 有官方接口但普通商家用不上：『创建抖音视频』需在控制台申请 video.create.bind 并用户授权，实际靠手动发布或分享 SDK（2026-11-12 查） |
| weibo | 微博（普通微博） | 社交 | body, hashtags | zh | 高 | 有开放平台 statuses/share，但仅 140 汉字、不能带话题、需安全域名链接，普通商家基本手动发（2026-11-12 查） |
| weibo_article | 微博头条文章（长文） | 长文 | title, digest, body | zh | 低 | 没找到面向普通账号的发布接口，只能网页/App 手动发布（2026-11-12 查） |
| wechat_channels | 微信视频号 | 视频 | title, body, hashtags | zh | 中 | 没找到面向普通账号的官方发布接口，只能 App 或视频号助手手动发；第三方工具是模拟浏览器（2026-11-12 查） |
| bilibili | B站视频 | 视频 | title, body, hashtags | zh | 中 | 有：开放平台稿件提交 arcopen/fn/archive/add-by-utoken，需开发者接入+UP 主授权；非正式会员每天最多 5 稿（2026-11-12 查） |
| shopee_my | Shopee 商品（马来西亚） | 电商 | title, body, hashtags | en | 低 | 有：Shopee Open Platform v2.product.add_item，需自研或授权 ISV 接入（文档页需登录，未直接读到） |
| lazada_my | Lazada 商品（马来西亚） | 电商 | title, bullets, body | en | 中 | 有：Lazada Open Platform /product/create，自研或授权 ISV 接入（2026-11-12 查） |
| tiktok_shop_my | TikTok Shop 商品（马来西亚） | 电商 | title, body | en | 高 | 有：Partner Center Products API（Create Product 202309），注册应用并授权店铺（2026-11-12 查） |
| amazon | 亚马逊 Listing | 电商 | title, digest, bullets, body | en | 低 | 有：Selling Partner API Listings Items API（putListingsItem/patchListingsItem），私有开发者应用即可（2026-11-12 查） |
| shopify | Shopify 商品页（独立站） | 电商 | title, body, seo_title, seo_description | en | 中 | 有：Admin GraphQL productCreate/productSet，后台建自定义应用即可（2026-11-12 查） |
| taobao_tmall | 淘宝/天猫宝贝 | 电商 | title, bullets, body | zh | 中 | 有 TOP 接口（taobao.item.add 等），需 ISV/自研应用并过审，普通小卖家通常只能在千牛后台手动发布（官方页需登录） |
| jd | 京东商品 | 电商 | title, bullets, body | zh | 低 | 有：京东开放平台（宙斯 jos.jd.com）商品发布编辑接口，需自研/ISV 应用；本次未逐页核实接口文档 |
| pdd | 拼多多商品 | 电商 | title, bullets, body | zh | 中 | 有：pdd.goods.add（配合 pdd.goods.img.upload、pdd.goods.cat.rule.get），商家授权应用调用（2026-11-12 查） |
| douyin_shop | 抖店商品 | 电商 | title, bullets, body | zh | 高 | 有：抖店开放平台商品创建接口（如 product.addV2），需自研/服务商应用；本次未逐页核实。后台手动路径：商品管理-商品创建 |

## 逐平台明细

### 微信公众号文章（`wechat`）

- 分类：长文；输出字段：title, digest, body；规则可信度：高
- 能否官方接口发布：有：草稿箱 draft/add + 发布 freepublish/submit；需 access_token 和 IP 白名单，未认证/个人号可能无权限（2026-11-12 查）

| 字段 | 硬/软 | 限制 | 建议 | 可信度 | 出处 | 说明 |
|---|---|---|---|---|---|---|
| 标题 | 硬 | 标题 ≤32 字 | 14–26 字，过长会被信息流截断 | 高 | [链接](https://developers.weixin.qq.com/doc/subscription/api/draftbox/draftmanage/api_draft_add.html) | 调研修正：原值 64。官方草稿接口写『title 总长度不超过 32 个字』；后台编辑器计数器可到 64（经验，无官方页面）。取 32，手动粘贴和走接口都不会被拦 |
| 摘要 | 硬 | 摘要 ≤120 字 | 40–60 字，作为分享卡片钩子；不填默认抓正文前 54 字 | 高 | [链接](https://developers.weixin.qq.com/doc/subscription/api/draftbox/draftmanage/api_draft_add.html) | — |
| 正文 | 硬 | 正文 ≤20000 字 | 1500–3000 字 | 高 | [链接](https://developers.weixin.qq.com/doc/subscription/api/draftbox/draftmanage/api_draft_add.html) | 正文支持 HTML，须少于 2 万字符、1MB；图片须先传到微信，外链图片会被过滤 |

禁忌（来自平台规则/法规）：

- 《广告法》第九条第三项：不能用『国家级』『最高级』『最佳』及第一、顶级、最便宜、100%、全网最低等绝对化用语（可信度：高） [出处](https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/ggjgs/art/2023/art_64279265c896452f8f638f2de12b8003.html)
- 《广告法》第十七条：普通商品不能涉及疾病治疗功能，不能用治疗、消炎、降血压、根治等医疗用语（可信度：高） [出处](https://www.wipo.int/wipolex/zh/text/370802)
- 带购物链接的种草/测评要显著标明『广告』（《互联网广告管理办法》2023-05-01 起施行）（可信度：中） [出处](https://zh.wikisource.org/wiki/%E4%BA%92%E8%81%94%E7%BD%91%E5%B9%BF%E5%91%8A%E7%AE%A1%E7%90%86%E5%8A%9E%E6%B3%95)
- 不要诱导分享/关注（『转发朋友圈才能领』）；正文不能放外部可点击链接，『阅读原文』可放一个外链（可信度：中） [出处](https://developers.weixin.qq.com/doc/subscription/api/draftbox/draftmanage/api_draft_add.html)

自动处理：绝对化用语换软；仅检查不改：医疗用语

### 小红书笔记（`xiaohongshu`）

- 分类：社交；输出字段：title, body, hashtags；规则可信度：中
- 能否官方接口发布：没找到面向普通商家号的公开发布接口；开放平台面向电商/营销且需企业认证；第三方工具是模拟浏览器（2026-11-12 查）

| 字段 | 硬/软 | 限制 | 建议 | 可信度 | 出处 | 说明 |
|---|---|---|---|---|---|---|
| 标题 | 硬 | 标题 ≤20 字 | 14–18 字，给 emoji 留余量 | 中 | [链接](https://raw.githubusercontent.com/dreammis/social-auto-upload/main/uploader/xiaohongshu_uploader/main.py) | 创作服务平台标题框 20 字，emoji 和标点都算；无官方公开页面 |
| 正文 | 硬 | 正文 ≤1000 字 | 300–600 字 | 中 | [链接](https://smithery.ai/skills/byheaven/xhs-publisher) | #话题、空格、换行都计入；第三方建议 950 以内留余量 |
| 话题标签 | 硬 | 话题标签 3–5 个 | 3–5 个，最多 10 个 | 低 | [链接](https://raw.githubusercontent.com/dreammis/social-auto-upload/main/uploader/xiaohongshu_uploader/main.py) | 按产品既有口径保留 3–5 个（推荐值）。调研：平台侧硬上限疑似 10 个，仅来自开源工具注释，未核实 |

禁忌（来自平台规则/法规）：

- 不能放联系方式（微信号、手机号、二维码、谐音拆字微信）、外链、『私信领取』；逐级处罚：警告→限流禁言 7 天→30 天（可信度：中） [出处](https://www.woshipm.com/share/6285593.html)
- 《广告法》第九条第三项：不能用『国家级』『最高级』『最佳』及第一、顶级、最便宜、100%、全网最低等绝对化用语（可信度：高） [出处](https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/ggjgs/art/2023/art_64279265c896452f8f638f2de12b8003.html)
- 《广告法》第十七条：普通商品不能涉及疾病治疗功能，不能用治疗、消炎、降血压、根治等医疗用语（可信度：高） [出处](https://www.wipo.int/wipolex/zh/text/370802)
- 商业合作笔记要走蒲公英报备；虚假种草、代写、虚假测评是治理对象（可信度：中） [出处](https://www.digitaling.com/articles/1312380.html)
- 不要写竞品品牌名，不要拉踩对比（可信度：中） [出处](https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/ggjgs/art/2023/art_64279265c896452f8f638f2de12b8003.html)

自动处理：删联系方式、删链接、绝对化用语换软；仅检查不改：医疗用语

### 官网博客（`website`）

- 分类：长文；输出字段：title, digest, body；规则可信度：高
- 能否官方接口发布：自有站点，不适用

| 字段 | 硬/软 | 限制 | 建议 | 可信度 | 出处 | 说明 |
|---|---|---|---|---|---|---|
| 标题 | 硬 | 标题 ≤60 字 | 含读者会搜的关键词 | 高 | — | 自定义经验值（非调研平台） |
| 摘要 | 硬 | 摘要 ≤150 字 | meta description | 高 | — | 自定义经验值 |
| 正文 | 硬 | 正文 ≤20000 字 | 600–1500 字 | 高 | — | 自定义经验值 |

禁忌（来自平台规则/法规）：


自动处理：无（仅检查长度）

### LinkedIn 帖子（`linkedin`）

- 分类：社交；输出字段：body, hashtags；规则可信度：高
- 能否官方接口发布：有：Posts API，个人 w_member_social / 公司主页 w_organization_social（需管理员角色）（2026-11-12 查）

| 字段 | 硬/软 | 限制 | 建议 | 可信度 | 出处 | 说明 |
|---|---|---|---|---|---|---|
| 正文 | 硬 | 正文 ≤3000 字 | 中文 150–600 字；前 2–3 行在『…更多』之前 | 高 | [链接](https://www.linkedin.com/help/learning/answer/a528176) | 官方：Posts can contain up to 3,000 characters，hashtag 算在内；超出 API 报 FIELD_LENGTH_TOO_LONG |
| 话题标签 | 硬 | 话题标签 3–5 个 | 3–5 个 | 低 | [链接](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/posts-api) | 官方没有 hashtag 数量规定，3–5 只是流传建议；按产品既有口径保留 3–5 |

禁忌（来自平台规则/法规）：

- 互动诱饵、刷 hashtag、与职业无关的标题党（可信度：低） [出处](https://www.linkedin.com/legal/professional-community-policies)
- 马来西亚：保健品/药品/医疗服务广告要有药物广告委员会（MAB）批准并标 KKLIU 编号；不能写『治愈』『根治』等疗效（可信度：高） [出处](https://pharmacy.moh.gov.my/sites/default/files/document-upload/15.5.2025-mab-policy-and-decision-services.pdf)

自动处理：无（仅检查长度）；仅检查不改：马来西亚疗效/Halal

### Facebook 帖子（`facebook`）

- 分类：社交；输出字段：body, hashtags；规则可信度：中
- 能否官方接口发布：有：Graph API Page /feed，Page token + pages_manage_posts，且在主页有 CREATE_CONTENT 任务（2026-11-12 查）

| 字段 | 硬/软 | 限制 | 建议 | 可信度 | 出处 | 说明 |
|---|---|---|---|---|---|---|
| 正文 | 硬 | 正文 ≤63206 字 | 中文 80–300 字；前 1–3 行（约 40–80 字）放钩子，后面折叠成『查看更多』 | 中 | [链接](https://www.digitaltrends.com/mobile/facebook-increases-limit-for-status-updates-to-63206-characters/) | 63,206 来自 2011 年报道+口头确认；Meta 现行文档未写长度上限，当非官方硬上限。折叠位置无官方出处，只当建议 |
| 话题标签 | 软 | 话题标签 ≤3 个 | 0–3 个 | 低 | [链接](https://metricool.com/blog/how-many-hashtags-to-use/) | Facebook 没有官方 hashtag 上限，3 只是实践建议（原引用的 Meta Transparency 页没提 hashtag，已不采用） |

禁忌（来自平台规则/法规）：

- 互动诱饵（『点赞就…』『留言 1 抽奖』『分享给 3 个朋友』『@好友』），Meta 会降权（可信度：高） [出处](https://transparency.meta.com/features/approach-to-ranking/types-of-content-we-demote/)
- 标题党/夸大点击诱饵，会被降权（可信度：高） [出处](https://transparency.meta.com/features/approach-to-ranking/types-of-content-we-demote/)
- 马来西亚：保健品/药品/医疗服务广告要有药物广告委员会（MAB）批准并标 KKLIU 编号；不能写『治愈』『根治』等疗效（可信度：高） [出处](https://pharmacy.moh.gov.my/sites/default/files/document-upload/15.5.2025-mab-policy-and-decision-services.pdf)
- 马来西亚：没有 JAKIM/州宗教局认证不能写『Halal』『清真』或用清真标志（可信度：高） [出处](https://www.kpdn.gov.my/en/component/content/article/827-trade-description?catid=20)
- 马来西亚 Trade Descriptions Act 2011 / 消费者保护法 1999：禁止虚假或误导性价格、折扣、产地、功效说法（可信度：高） [出处](https://www.kpdn.gov.my/images/2024/awam/akta/ttpm/Act%20599.pdf)
- 与第三方合作的内容要用『品牌合作内容（Paid partnership）』标签（可信度：中） [出处](https://www.facebook.com/business/help/221149188908254)

自动处理：无（仅检查长度）；仅检查不改：马来西亚疗效/Halal

### Instagram 帖子文案（`instagram`）

- 分类：社交；输出字段：body, hashtags；规则可信度：中
- 能否官方接口发布：有：Instagram Graph API 内容发布，仅专业账号；24 小时最多 100 条（同页另写 50 条，文档自相矛盾）（2026-11-12 查）

| 字段 | 硬/软 | 限制 | 建议 | 可信度 | 出处 | 说明 |
|---|---|---|---|---|---|---|
| 正文 | 硬 | 正文 ≤2200 字 | 前约 125 字符（40–60 个中文字）在『更多』前，钩子放这里 | 中 | [链接](https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media) | 官方 API：caption 最多 2200 字符，hashtag 也算在内。125 折叠位置无官方出处，只当参考 |
| 话题标签 | 硬 | 话题标签 ≤5 个 | 3–5 个，具体且相关 | 中 | [链接](https://www.socialmediatoday.com/news/instagram-implements-new-limits-on-hashtag-use/808309/) | 2025-12 Instagram 官方 @creators 宣布逐步改为 5 个；Graph API 文档仍写 30。按 5 算最安全（含评论里的 tag） |
| @ 个数 | 软 | @ 个数 ≤20 个 | — | 高 | [链接](https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media) | — |

禁忌（来自平台规则/法规）：

- 超过 5 个 hashtag；不相关的热门/被封禁标签（可信度：中） [出处](https://www.socialmediatoday.com/news/instagram-implements-new-limits-on-hashtag-use/808309/)
- 文案里放可点击外链没用，引导写『点主页链接』（可信度：高） [出处](https://help.instagram.com/)
- 互动诱饵（『@3 个朋友』『留言 YES』），Meta 会降权（可信度：中） [出处](https://transparency.meta.com/features/approach-to-ranking/types-of-content-we-demote/)
- 马来西亚：保健品/药品/医疗服务广告要有药物广告委员会（MAB）批准并标 KKLIU 编号；不能写『治愈』『根治』等疗效（可信度：高） [出处](https://pharmacy.moh.gov.my/sites/default/files/document-upload/15.5.2025-mab-policy-and-decision-services.pdf)
- 马来西亚：没有 JAKIM/州宗教局认证不能写『Halal』『清真』或用清真标志（可信度：高） [出处](https://www.kpdn.gov.my/en/component/content/article/827-trade-description?catid=20)
- 品牌合作要打『Paid partnership』标签（可信度：中） [出处](https://www.facebook.com/business/help/221149188908254)

自动处理：删链接；仅检查不改：马来西亚疗效/Halal

### TikTok 视频文案（`tiktok`）

- 分类：视频；输出字段：body, hashtags；规则可信度：高
- 能否官方接口发布：有：Content Posting API（Direct Post）；未过审的应用只能发私密可见；每 token 每分钟 6 次（2026-11-12 查）

| 字段 | 硬/软 | 限制 | 建议 | 可信度 | 出处 | 说明 |
|---|---|---|---|---|---|---|
| 正文 | 硬 | 正文 ≤2200 字 | 中文 50–150 字；最前面一句约 15–25 字最重要 | 高 | [链接](https://developers.tiktok.com/doc/content-posting-api-reference-direct-post) | 官方 API：post_info.title 最多 2200 UTF-16 runes，hashtag 和 @ 算在内。App 内疑似可到 4000（仅第三方），工具按 2200 最安全 |
| App 内正文 | 软 | App 内正文 ≤4000 字 | — | 低 | [链接](https://onlinemarketing.de/social-media-marketing/tiktok-captions-limit-4000-zeichen) | App 内上限，多家第三方称 4000，无官方页面；只当软参考 |
| 图文标题 | 软 | 图文标题 ≤90 字 | — | 高 | [链接](https://developers.tiktok.com/doc/content-posting-api-reference-photo-post) | 图文帖标题 90；图文帖 description 最多 4000 |
| 话题标签 | 软 | 话题标签 ≤5 个 | 3–5 个 | 中 | [链接](https://planoly.com/blog/tiktok-5-hashtag-limit) | MediaPost/Planoly 报道 App 已限 5 个 hashtag（2025 底起），无官方公告；API 文档无数量上限 |

禁忌（来自平台规则/法规）：

- 商业内容必须打开『内容披露』开关，否则算违规，反复违规限制发帖或封号（可信度：高） [出处](https://www.tiktok.com/community-guidelines/en/accounts-features)
- 有 TikTok Shop 的市场（含马来西亚）引导站外购买会降可见度；别留 WhatsApp/电话/外部商城链接（可信度：中） [出处](https://www.tiktok.com/community-guidelines/en/accounts-features)
- 违规链接会被删除，多次违规暂停发链接（可信度：高） [出处](https://www.tiktok.com/community-guidelines/en/accounts-features)
- 马来西亚：保健品/药品/医疗服务广告要有药物广告委员会（MAB）批准并标 KKLIU 编号；不能写『治愈』『根治』等疗效（可信度：高） [出处](https://pharmacy.moh.gov.my/sites/default/files/document-upload/15.5.2025-mab-policy-and-decision-services.pdf)
- 马来西亚：没有 JAKIM/州宗教局认证不能写『Halal』『清真』或用清真标志（可信度：高） [出处](https://www.kpdn.gov.my/en/component/content/article/827-trade-description?catid=20)
- 假互动、刷量话术（『互关』『求赞』）会被当垃圾内容（可信度：中） [出处](https://www.tiktok.com/community-guidelines/en/accounts-features)

自动处理：删联系方式、删链接；仅检查不改：马来西亚疗效/Halal

### YouTube 视频标题+描述（`youtube`）

- 分类：视频；输出字段：title, body, hashtags；规则可信度：高
- 能否官方接口发布：有：videos.insert，每次 1 单位，每天约 100 次调用；未验证项目上传不再强制私密（2026-11-12 查）

| 字段 | 硬/软 | 限制 | 建议 | 可信度 | 出处 | 说明 |
|---|---|---|---|---|---|---|
| 标题 | 硬 | 标题 ≤100 字 | 中文 20–35 字；关键词放前面 | 高 | [链接](https://support.google.com/youtube/answer/57404?hl=en) | 官方：100 characters；API 同为 100，且不能含 < > |
| 正文 | 硬 | 正文 ≤5000 字 | 前 2–3 行（约 100–150 字符）在『更多』前，放核心信息和链接 | 高 | [链接](https://support.google.com/youtube/answer/57404?hl=en) | 帮助中心写 5000 字符 |
| 描述(API) | 软 | 描述(API) ≤5000 字节 | 走 API 发布时中文描述 1600 字以内 | 高 | [链接](https://developers.google.com/youtube/v3/docs/videos) | Data API 按 UTF-8 字节算：中文 3 字节/字，纯中文约 1666 字；与帮助中心口径不一致 |
| 话题标签 | 硬 | 话题标签 ≤60 个 | 3–5 个；只有前 3 个显示在标题上方 | 高 | [链接](https://support.google.com/youtube/answer/6390658?hl=en) | 超过 60 个，YouTube 忽略全部 hashtag |
| 后台标签 | 软 | 后台标签 ≤500 字 | — | 高 | [链接](https://developers.google.com/youtube/v3/docs/videos) | 后台『标签』字段合计 500 字符，逗号算在内 |

禁忌（来自平台规则/法规）：

- 标题和描述里不能有 < >（API 会拒绝）（可信度：高） [出处](https://developers.google.com/youtube/v3/docs/videos)
- 超过 60 个 hashtag、无关 hashtag、hashtag 里带空格（可信度：高） [出处](https://support.google.com/youtube/answer/6390658?hl=en)
- 描述里堆关键词或重复句子属于垃圾内容政策（可信度：高） [出处](https://support.google.com/youtube/answer/6390658?hl=en)
- 标题/缩略图与内容不符的误导性元数据（可信度：高） [出处](https://support.google.com/youtube/answer/2801973)
- 付费推广/植入要在上传时勾选『包含付费推广』（可信度：中） [出处](https://support.google.com/youtube/answer/154235)
- 马来西亚：保健品/药品/医疗服务广告要有药物广告委员会（MAB）批准并标 KKLIU 编号；不能写『治愈』『根治』等疗效（可信度：高） [出处](https://pharmacy.moh.gov.my/sites/default/files/document-upload/15.5.2025-mab-policy-and-decision-services.pdf)
- 马来西亚：没有 JAKIM/州宗教局认证不能写『Halal』『清真』或用清真标志（可信度：高） [出处](https://www.kpdn.gov.my/en/component/content/article/827-trade-description?catid=20)

自动处理：去非法字符；仅检查不改：马来西亚疗效/Halal

### YouTube Shorts 短视频（`youtube_shorts`）

- 分类：视频；输出字段：title, body, hashtags；规则可信度：高
- 能否官方接口发布：有：同 videos.insert，竖屏 ≤3 分钟自动识别为 Shorts（2026-11-12 查）

| 字段 | 硬/软 | 限制 | 建议 | 可信度 | 出处 | 说明 |
|---|---|---|---|---|---|---|
| 标题 | 硬 | 标题 ≤100 字 | 中文 10–20 字；Shorts 里标题只露一两行 | 高 | [链接](https://support.google.com/youtube/answer/57404?hl=en) | 与普通视频同一字段 |
| 正文 | 硬 | 正文 ≤5000 字 | 1–3 句即可，观众很少展开 | 高 | [链接](https://support.google.com/youtube/answer/57404?hl=en) | 官方没单独给 Shorts 上限；API 按 5000 字节（中文约 1666 字） |
| 话题标签 | 硬 | 话题标签 ≤60 个 | 2–3 个，可含 #Shorts | 高 | [链接](https://support.google.com/youtube/answer/6390658?hl=en) | 60 是失效阈值，不是推荐值 |

禁忌（来自平台规则/法规）：

- 标题/描述不能有 < >；超过 60 个 hashtag 全部失效（可信度：高） [出处](https://developers.google.com/youtube/v3/docs/videos)
- 误导性标题、与内容无关的 hashtag（可信度：高） [出处](https://support.google.com/youtube/answer/6390658?hl=en)
- 马来西亚：保健品/药品/医疗服务广告要有药物广告委员会（MAB）批准并标 KKLIU 编号；不能写『治愈』『根治』等疗效（可信度：高） [出处](https://pharmacy.moh.gov.my/sites/default/files/document-upload/15.5.2025-mab-policy-and-decision-services.pdf)
- 马来西亚：没有 JAKIM/州宗教局认证不能写『Halal』『清真』或用清真标志（可信度：高） [出处](https://www.kpdn.gov.my/en/component/content/article/827-trade-description?catid=20)

自动处理：去非法字符；仅检查不改：马来西亚疗效/Halal

### X（推特）帖子（`x`）

- 分类：社交；输出字段：body, hashtags；规则可信度：高
- 能否官方接口发布：有但收费：X API v2 按量付费，每条 US$0.015、带链接 US$0.20，需预充值（2026-11-12 查）

| 字段 | 硬/软 | 限制 | 建议 | 可信度 | 出处 | 说明 |
|---|---|---|---|---|---|---|
| 正文 | 硬 | 正文 ≤280 加权字符（中文算 2） | 中文 60–120 字，留位置给链接（算 23）和 hashtag | 高 | [链接](https://docs.x.com/fundamentals/counting-characters) | 按加权计：英文/标点 1，中日韩字符和 emoji 2，链接固定 23。免费账号 280；Premium 长帖可到 25000（不按此写） |
| 正文(纯中文) | 软 | 正文(纯中文) ≤140 字 | — | 高 | [链接](https://docs.x.com/fundamentals/counting-characters) | 纯中文约 140 字 |
| 话题标签 | 软 | 话题标签 ≤2 个 | 1–2 个 | 中 | [链接](https://help.x.com/en/using-x/how-to-use-hashtags) | 帮助中心建议不超过 2 个，不是硬限制（本次抓取 403，靠搜索摘要） |

禁忌（来自平台规则/法规）：

- 超过 280 加权字符（中文按 2）发不出去（可信度：高） [出处](https://docs.x.com/fundamentals/counting-characters)
- hashtag 刷屏、蹭无关热门标签（可信度：中） [出处](https://help.x.com/en/using-x/how-to-use-hashtags)
- 多账号/自动化发重复或近似内容（X 自动化规则禁止）（可信度：中） [出处](https://help.x.com/en/rules-and-policies/x-automation)
- 马来西亚：保健品/药品/医疗服务广告要有药物广告委员会（MAB）批准并标 KKLIU 编号；不能写『治愈』『根治』等疗效（可信度：高） [出处](https://pharmacy.moh.gov.my/sites/default/files/document-upload/15.5.2025-mab-policy-and-decision-services.pdf)
- 马来西亚：没有 JAKIM/州宗教局认证不能写『Halal』『清真』或用清真标志（可信度：高） [出处](https://www.kpdn.gov.my/en/component/content/article/827-trade-description?catid=20)

自动处理：无（仅检查长度）；仅检查不改：马来西亚疗效/Halal

### Threads 帖子（`threads`）

- 分类：社交；输出字段：body, hashtags；规则可信度：高
- 能否官方接口发布：有：Threads API，每账号 24 小时最多 250 条（轮播算 1 条）（2026-11-12 查）

| 字段 | 硬/软 | 限制 | 建议 | 可信度 | 出处 | 说明 |
|---|---|---|---|---|---|---|
| 正文 | 硬 | 正文 ≤500 字 | 中文 50–200 字，像聊天不像公告 | 高 | [链接](https://developers.facebook.com/docs/threads/posts/) | 官方文字帖 500 字符，emoji 按 UTF-8 字节算；另有『文字附件』可附 10000 字长文 |
| 话题标签 | 硬 | 话题标签 ≤1 个 | — | 高 | [链接](https://developers.facebook.com/docs/threads/posts/) | 每帖只有 1 个话题标签，多写的不生效 |
| 链接数 | 硬 | 链接数 ≤5 个 | — | 高 | [链接](https://developers.facebook.com/docs/threads/posts/) | 每帖最多 5 个不同链接；超出 API 报 THREADS_API__LINK_LIMIT_EXCEEDED |

禁忌（来自平台规则/法规）：

- 多于 1 个话题标签（多写的不生效）（可信度：高） [出处](https://developers.facebook.com/docs/threads/posts/)
- 超过 5 个链接（API 发布失败）（可信度：高） [出处](https://developers.facebook.com/docs/threads/posts/)
- 互动诱饵（Meta 通用降权规则）（可信度：中） [出处](https://transparency.meta.com/features/approach-to-ranking/types-of-content-we-demote/)
- 马来西亚：保健品/药品/医疗服务广告要有药物广告委员会（MAB）批准并标 KKLIU 编号；不能写『治愈』『根治』等疗效（可信度：高） [出处](https://pharmacy.moh.gov.my/sites/default/files/document-upload/15.5.2025-mab-policy-and-decision-services.pdf)
- 马来西亚：没有 JAKIM/州宗教局认证不能写『Halal』『清真』或用清真标志（可信度：高） [出处](https://www.kpdn.gov.my/en/component/content/article/827-trade-description?catid=20)

自动处理：无（仅检查长度）；仅检查不改：马来西亚疗效/Halal

### 抖音视频（`douyin`）

- 分类：视频；输出字段：title, body, hashtags；规则可信度：中
- 能否官方接口发布：有官方接口但普通商家用不上：『创建抖音视频』需在控制台申请 video.create.bind 并用户授权，实际靠手动发布或分享 SDK（2026-11-12 查）

| 字段 | 硬/软 | 限制 | 建议 | 可信度 | 出处 | 说明 |
|---|---|---|---|---|---|---|
| 标题 | 硬 | 标题 ≤30 字 | 15–25 字，信息前置 | 中 | [链接](https://raw.githubusercontent.com/dreammis/social-auto-upload/main/uploader/douyin_uploader/main.py) | 网页创作者中心『作品标题』单独输入框；30 来自开源工具 title[:30] 截断，官方无公开数字，上线前实测。图文作品标题 20 字 |
| 正文 | 硬 | 正文 ≤1000 字 | 100–300 字；前 30 字放钩子和关键信息 | 高 | [链接](https://developer.open-douyin.com/docs/resource/zh-CN/dop/develop/openapi/video-management/douyin/create-video/video-create) | 开放平台 text 字段『总字数不能超过 1000』（错误码 2100005），描述、#话题、@昵称全部计入 |
| 话题标签 | 软 | 话题标签 ≤5 个 | 3–5 个：行业词+细分词+热门词+品牌词 | 低 | [链接](https://developer.open-douyin.com/docs/resource/zh-CN/dop/develop/openapi/video-management/douyin/create-video/video-create) | 没有官方话题数量上限；5 只是建议（TikTok 的 5 个上限不能套用到抖音） |

禁忌（来自平台规则/法规）：

- 《广告法》第九条第三项：不能用『国家级』『最高级』『最佳』及第一、顶级、最便宜、100%、全网最低等绝对化用语（可信度：高） [出处](https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/ggjgs/art/2023/art_64279265c896452f8f638f2de12b8003.html)
- 《广告法》第十七条：普通商品不能涉及疾病治疗功能，不能用治疗、消炎、降血压、根治等医疗用语（可信度：高） [出处](https://www.wipo.int/wipolex/zh/text/370802)
- 带购物链接的种草/测评要显著标明『广告』（《互联网广告管理办法》2023-05-01 起施行）（可信度：中） [出处](https://zh.wikisource.org/wiki/%E4%BA%92%E8%81%94%E7%BD%91%E5%B9%BF%E5%91%8A%E7%AE%A1%E7%90%86%E5%8A%9E%E6%B3%95)
- 不要放微信号、手机号、二维码、外链，不写『私信加V』；财经、医疗类目一律禁止站外引流（可信度：中） [出处](https://www.ithome.com/0/533/336.htm)
- 开放平台发布时话题名不能有强制导流嫌疑（可信度：高） [出处](https://developer.open-douyin.com/docs/resource/zh-CN/dop/develop/openapi/video-management/douyin/create-video/video-create)
- 没有资质不能发财经专业内容或推荐理财/承诺收益（《抖音社区财经行业公约（试行）》2025-12）（可信度：中） [出处](https://finance.sina.com.cn/tech/digi/2025-12-16/doc-inhaymzi3266679.shtml)
- 不写竞品品牌名，不做贬低性对比（可信度：中） [出处](https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/ggjgs/art/2023/art_64279265c896452f8f638f2de12b8003.html)

自动处理：删联系方式、删链接、绝对化用语换软；仅检查不改：医疗用语

### 微博（普通微博）（`weibo`）

- 分类：社交；输出字段：body, hashtags；规则可信度：高
- 能否官方接口发布：有开放平台 statuses/share，但仅 140 汉字、不能带话题、需安全域名链接，普通商家基本手动发（2026-11-12 查）

| 字段 | 硬/软 | 限制 | 建议 | 可信度 | 出处 | 说明 |
|---|---|---|---|---|---|---|
| 正文 | 硬 | 正文 ≤5000 字 | 140–300 字；核心信息放前 140 字 | 高 | [链接](https://kefu.weibo.com/faqdetail?id=21510) | 客服 FAQ（2024-09）：最多 5000 汉字；转发 500、评论 140。2016 年旧报道的 2000 字是旧规则；开放平台 share 接口仍限 140 汉字 |
| 信息流预览 | 软 | 信息流预览 ≤140 字 | — | 低 | [链接](https://www.36kr.com/p/1721016827905) | 只是 API 截断点，App/网页信息流折叠位置无官方说法，当经验做法 |
| 话题标签 | 软 | 话题标签 ≤3 个 | 1–3 个，用 #话题词# 双井号 | 低 | [链接](https://open.weibo.com/wiki/2/statuses/share) | 无官方数量上限；格式前后各一个 #；通过 share 接口发的微博不能带话题 |

禁忌（来自平台规则/法规）：

- 《广告法》第九条第三项：不能用『国家级』『最高级』『最佳』及第一、顶级、最便宜、100%、全网最低等绝对化用语（可信度：高） [出处](https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/ggjgs/art/2023/art_64279265c896452f8f638f2de12b8003.html)
- 《广告法》第十七条：普通商品不能涉及疾病治疗功能，不能用治疗、消炎、降血压、根治等医疗用语（可信度：高） [出处](https://www.wipo.int/wipolex/zh/text/370802)
- 带购物链接的种草/测评要显著标明『广告』（《互联网广告管理办法》2023-05-01 起施行）（可信度：中） [出处](https://zh.wikisource.org/wiki/%E4%BA%92%E8%81%94%E7%BD%91%E5%B9%BF%E5%91%8A%E7%AE%A1%E7%90%86%E5%8A%9E%E6%B3%95)
- 用 statuses/share 接口发博：正文 ≤140 汉字、不能带 #话题#、必须带安全域名链接（可信度：高） [出处](https://open.weibo.com/wiki/2/statuses/share)
- 不要用无关热搜话题硬蹭、刷屏或批量发重复营销博文（可信度：低） [出处](https://kefu.weibo.com/faqclassifylist?id=2793&typename=%E5%8A%9F%E8%83%BD%E4%BD%BF%E7%94%A8)

自动处理：绝对化用语换软；仅检查不改：医疗用语

### 微博头条文章（长文）（`weibo_article`）

- 分类：长文；输出字段：title, digest, body；规则可信度：低
- 能否官方接口发布：没找到面向普通账号的发布接口，只能网页/App 手动发布（2026-11-12 查）

| 字段 | 硬/软 | 限制 | 建议 | 可信度 | 出处 | 说明 |
|---|---|---|---|---|---|---|
| 标题 | 硬 | 标题 ≤32 字 | 15–25 字 | 低 | [链接](https://www.weiq.com/owner/ownerhelp/noteToutiao/ownerid/13618.html) | 仅 WEIQ（新浪旗下投放平台）一处来源，官方 FAQ 没写标题上限；该页正文规则已与官方不一致，需实测 |
| 摘要 | 硬 | 摘要 ≤44 字 | 30–44 字，一句话说清文章讲什么 | 低 | [链接](https://www.weiq.com/owner/ownerhelp/noteToutiao/ownerid/13618.html) | 导语选填；仅 WEIQ 一处来源 |
| 正文 | 硬 | 正文 ≤100000 字 | 1000–3000 字 | 高 | [链接](https://kefu.weibo.com/faqdetail?id=21488) | 客服 FAQ（2024-11）：头条文章字数上限 10 万字；WEIQ 写的 2000 字是旧规则 |

禁忌（来自平台规则/法规）：

- 《广告法》第九条第三项：不能用『国家级』『最高级』『最佳』及第一、顶级、最便宜、100%、全网最低等绝对化用语（可信度：高） [出处](https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/ggjgs/art/2023/art_64279265c896452f8f638f2de12b8003.html)
- 《广告法》第十七条：普通商品不能涉及疾病治疗功能，不能用治疗、消炎、降血压、根治等医疗用语（可信度：高） [出处](https://www.wipo.int/wipolex/zh/text/370802)
- 带购物链接的种草/测评要显著标明『广告』（《互联网广告管理办法》2023-05-01 起施行）（可信度：中） [出处](https://zh.wikisource.org/wiki/%E4%BA%92%E8%81%94%E7%BD%91%E5%B9%BF%E5%91%8A%E7%AE%A1%E7%90%86%E5%8A%9E%E6%B3%95)

自动处理：绝对化用语换软；仅检查不改：医疗用语

### 微信视频号（`wechat_channels`）

- 分类：视频；输出字段：title, body, hashtags；规则可信度：中
- 能否官方接口发布：没找到面向普通账号的官方发布接口，只能 App 或视频号助手手动发；第三方工具是模拟浏览器（2026-11-12 查）

| 字段 | 硬/软 | 限制 | 建议 | 可信度 | 出处 | 说明 |
|---|---|---|---|---|---|---|
| 标题 | 软 | 标题 6–16 字 | 8–14 字，少用标点 | 低 | [链接](https://raw.githubusercontent.com/dreammis/social-auto-upload/main/uploader/tencent_uploader/main.py) | 指『短标题』（选填）：6–16 字，来自开源工具注释，无官方页面；该工具只保留字母数字和《》“”:+?%° 这些符号。当软限制 |
| 正文 | 硬 | 正文 ≤1000 字 | 50–150 字；全屏只显示前两行，重点放开头 | 中 | [链接](https://baijiahao.baidu.com/s?id=1774344332599904038) | 多家第三方一致写 1000 字，话题和 @ 计入；无微信官方页面。旧说法『长视频描述 100 字』疑似过时，未核实 |
| 话题标签 | 软 | 话题标签 ≤3 个 | 1–3 个 | 低 | [链接](https://www.growthhk.cn/mcn/34871.html) | 查不到任何数量上限（搜到的『5 个』是 TikTok/Instagram 的）；只作建议 |

禁忌（来自平台规则/法规）：

- 《广告法》第九条第三项：不能用『国家级』『最高级』『最佳』及第一、顶级、最便宜、100%、全网最低等绝对化用语（可信度：高） [出处](https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/ggjgs/art/2023/art_64279265c896452f8f638f2de12b8003.html)
- 《广告法》第十七条：普通商品不能涉及疾病治疗功能，不能用治疗、消炎、降血压、根治等医疗用语（可信度：高） [出处](https://www.wipo.int/wipolex/zh/text/370802)
- 不要引流到微信生态以外（淘宝链接、抖音号、外部网址、外部二维码）；诱导分享/关注话术也不要（可信度：低） [出处](https://www.growthhk.cn/mcn/34871.html)
- 带购物链接的种草/测评要显著标明『广告』（《互联网广告管理办法》2023-05-01 起施行）（可信度：中） [出处](https://zh.wikisource.org/wiki/%E4%BA%92%E8%81%94%E7%BD%91%E5%B9%BF%E5%91%8A%E7%AE%A1%E7%90%86%E5%8A%9E%E6%B3%95)

自动处理：绝对化用语换软；仅检查不改：医疗用语

### B站视频（`bilibili`）

- 分类：视频；输出字段：title, body, hashtags；规则可信度：中
- 能否官方接口发布：有：开放平台稿件提交 arcopen/fn/archive/add-by-utoken，需开发者接入+UP 主授权；非正式会员每天最多 5 稿（2026-11-12 查）

| 字段 | 硬/软 | 限制 | 建议 | 可信度 | 出处 | 说明 |
|---|---|---|---|---|---|---|
| 标题 | 硬 | 标题 ≤79 字 | 20–40 字；首页卡片约显示 30 字，关键词放前 | 中 | [链接](https://bilibili.apifox.cn/api-23706538) | 开放平台文档镜像写『长度小于 80』，严格是 ≤79；官方站 JS 渲染读不到。短时间内标题不能重复 |
| 正文 | 硬 | 正文 ≤249 字 | 100–250 字；长内容放动态/专栏，简介放时间轴 | 中 | [链接](https://bilibili.apifox.cn/api-23706538) | 接口 desc『小于 250』取 ≤249；部分分区网页投稿可到 2000 字，未找到官方依据 |
| 话题标签 | 软 | 话题标签 ≤10 个 | 5–10 个，不带 # | 低 | [链接](https://jas000n.github.io/jekyll/2023-02-08-biliup.html) | 接口 tag 英文逗号分隔总长 <200；个数 10–12 说法冲突，无官方页面。B 站标签不写 # 号 |

禁忌（来自平台规则/法规）：

- 《广告法》第九条第三项：不能用『国家级』『最高级』『最佳』及第一、顶级、最便宜、100%、全网最低等绝对化用语（可信度：高） [出处](https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/ggjgs/art/2023/art_64279265c896452f8f638f2de12b8003.html)
- 《广告法》第十七条：普通商品不能涉及疾病治疗功能，不能用治疗、消炎、降血压、根治等医疗用语（可信度：高） [出处](https://www.wipo.int/wipolex/zh/text/370802)
- 商业推广（恰饭）要走花火平台报备并标注广告；附购物链接的测评要标『广告』（可信度：中） [出处](https://www.36kr.com/p/790646059818881)
- 标题、简介、标签、封面、分区任一项违规都会被打回：标题党、标签与内容无关、蹭无关热门（可信度：中） [出处](https://www.bilibili.com/read/cv4714795/)
- 简介里不要放微信号、QQ 群等联系方式或引流链接（可信度：低） [出处](https://bilibili.apifox.cn/api-23706538)

自动处理：绝对化用语换软；仅检查不改：医疗用语

### Shopee 商品（马来西亚）（`shopee_my`）

- 分类：电商；输出字段：title, body, hashtags；规则可信度：低
- 能否官方接口发布：有：Shopee Open Platform v2.product.add_item，需自研或授权 ISV 接入（文档页需登录，未直接读到）

| 字段 | 硬/软 | 限制 | 建议 | 可信度 | 出处 | 说明 |
|---|---|---|---|---|---|---|
| 标题 | 硬 | 标题 ≤120 字 | 60–100 字符；品牌 + 商品名 + 型号/规格 + [促销词] | 中 | [链接](https://cdngarenanow-a.akamaihd.net/shopee/seller/seller_cms/f92e0cabf4fe7ed588e80c6988c90932/%5BMY%5D%20Shopee%20Uni%20Basic%20-%20ENG.pdf) | 官方 MY 卖家课件原文『A character limit of 120』，且不用 emoji。最少 10 无官方出处（SG 对接文档写 20），不强制；通用教程写的 150 与官方课件矛盾，不采用 |
| 正文 | 硬 | 正文 50–3000 字 | 300–1500 字符；纯文本分段，写尺寸、颜色、材质、包装内容 | 低 | [链接](https://cdngarenanow-a.akamaihd.net/shopee/seller/seller_cms/f92e0cabf4fe7ed588e80c6988c90932/%5BMY%5D%20Shopee%20Uni%20Basic%20-%20ENG.pdf) | 最少 50 字符/15 词有官方课件依据；上限 3000 只有二手来源（Scribd、台湾开店指南），OneCart 写 5000，冲突。取保守 3000。描述不支持 HTML |
| 话题标签 | 软 | 话题标签 ≤18 个 | 3–8 个，放描述末尾 | 低 | [链接](https://flybear.com.my/shopee-hastags-boost-sales/) | 无官方上限；二手来源 18 或 20，保守建议 3–10 个 |

禁忌（来自平台规则/法规）：

- 描述和图片里不能出现站外联系方式或引流（WhatsApp、LINE、Facebook、电话、外部网址）（可信度：高） [出处](https://cdngarenanow-a.akamaihd.net/shopee/seller/seller_cms/36dc0889da6953d419c5e63c65b16853/Listing%20violations%20guide.pdf)
- 关键词/品牌堆砌：标题里放多个或不相关品牌，或借比较带出竞品词（可信度：高） [出处](https://cdngarenanow-a.akamaihd.net/shopee/seller/seller_cms/36dc0889da6953d419c5e63c65b16853/Listing%20violations%20guide.pdf)
- 不能把商品页当广告位（招聘、服务、公司宣传），不能换品保留销量评价（可信度：高） [出处](https://cdngarenanow-a.akamaihd.net/shopee/seller/seller_cms/36dc0889da6953d419c5e63c65b16853/Listing%20violations%20guide.pdf)
- 虚假折扣：先抬高原价再打折（可信度：高） [出处](https://cdngarenanow-a.akamaihd.net/shopee/seller/seller_cms/36dc0889da6953d419c5e63c65b16853/Listing%20violations%20guide.pdf)
- 标题不用 emoji，不全大写，不堆感叹号（可信度：中） [出处](https://cdngarenanow-a.akamaihd.net/shopee/seller/seller_cms/f92e0cabf4fe7ed588e80c6988c90932/%5BMY%5D%20Shopee%20Uni%20Basic%20-%20ENG.pdf)
- 15 天免费退货政策后，不能写『no return no refund / 不退不换 / Tiada pemulangan』（可信度：中） [出处](https://www.bigseller.pro/blog/articleDetails/4205/shopee-malaysia-listing-guidelines.htm)
- 食品类不能写医疗功效；不能卖标签错误的商品（可信度：高） [出处](https://help.shopee.com.my/portal/article/77220)
- 马来西亚：保健品/药品/医疗服务广告要有药物广告委员会（MAB）批准并标 KKLIU 编号；不能写『治愈』『根治』等疗效（可信度：高） [出处](https://pharmacy.moh.gov.my/sites/default/files/document-upload/15.5.2025-mab-policy-and-decision-services.pdf)
- 马来西亚 Trade Descriptions Act 2011 / 消费者保护法 1999：禁止虚假或误导性价格、折扣、产地、功效说法（可信度：高） [出处](https://www.kpdn.gov.my/images/2024/awam/akta/ttpm/Act%20599.pdf)
- 马来西亚：没有 JAKIM/州宗教局认证不能写『Halal』『清真』或用清真标志（可信度：高） [出处](https://www.kpdn.gov.my/en/component/content/article/827-trade-description?catid=20)

自动处理：删联系方式、删链接、删促销最高级英文词、去 emoji；仅检查不改：马来西亚疗效/Halal

### Lazada 商品（马来西亚）（`lazada_my`）

- 分类：电商；输出字段：title, bullets, body；规则可信度：中
- 能否官方接口发布：有：Lazada Open Platform /product/create，自研或授权 ISV 接入（2026-11-12 查）

| 字段 | 硬/软 | 限制 | 建议 | 可信度 | 出处 | 说明 |
|---|---|---|---|---|---|---|
| 标题 | 硬 | 标题 ≤255 字 | 60–100 字符：品牌 + 商品名 + 关键属性 | 中 | [链接](https://community.lazada.com.my/article/inappropriate-and-misleading-content-policy-886600-hc) | 硬限制来自旧版 API 文档『2 to 255 characters』；60–100 是经验建议 |
| 卖点条数 | 软 | 卖点条数 ≤6 个 | 3–6 条 Highlights | 低 | [链接](https://lazada-sellercenter.readme.io/docs/createproduct) | 即 short_description，官方只写 Mandatory，无长度上限；图片和网址会被过滤。条数是我们的建议 |
| 单条卖点 | 软 | 单条卖点 ≤100 字 | 每条 ≤100 字符 | 低 | [链接](https://lazada-sellercenter.readme.io/docs/createproduct) | — |
| 正文 | 硬 | 正文 ≤25000 字 | 500–2000 字符，配图文模块 | 中 | [链接](https://lazada-sellercenter.readme.io/docs/createproduct) | 官方 API：6 to 25000 字符，支持部分 HTML；富文本编辑器可能另有限制 |

禁忌（来自平台规则/法规）：

- 标题只写事实，只放相关关键词，不用比较级/最高级（best、cheapest、No.1）（可信度：中） [出处](https://community.lazada.com.my/article/inappropriate-and-misleading-content-policy-886600-hc)
- 描述要准确清楚；上架前核实产地、功能和监管批文（可信度：中） [出处](https://community.lazada.com.my/article/inappropriate-and-misleading-content-policy-886600-hc)
- 不能放电话、邮箱、二维码或外部链接（条款出自 Lazada 菲律宾站，马来西亚站推断相同）（可信度：中） [出处](https://community.lazada.com.ph/article/inappropriate-and-misleading-content-policy-970200-hc)
- Highlights 里的图片和网址会被系统过滤（可信度：中） [出处](https://open.lazada.com/apps/doc/doc?nodeId=30715&docId=120949)
- 未经授权不能在标题/描述里用其他品牌名（可信度：中） [出处](https://www.bigseller.pro/blog/articleDetails/4045/lazada-malaysia-counterfeit-policy.htm)
- 马来西亚：保健品/药品/医疗服务广告要有药物广告委员会（MAB）批准并标 KKLIU 编号；不能写『治愈』『根治』等疗效（可信度：高） [出处](https://pharmacy.moh.gov.my/sites/default/files/document-upload/15.5.2025-mab-policy-and-decision-services.pdf)
- 马来西亚 Trade Descriptions Act 2011 / 消费者保护法 1999：禁止虚假或误导性价格、折扣、产地、功效说法（可信度：高） [出处](https://www.kpdn.gov.my/images/2024/awam/akta/ttpm/Act%20599.pdf)

自动处理：删联系方式、删链接、删促销最高级英文词；仅检查不改：马来西亚疗效/Halal

### TikTok Shop 商品（马来西亚）（`tiktok_shop_my`）

- 分类：电商；输出字段：title, body；规则可信度：高
- 能否官方接口发布：有：Partner Center Products API（Create Product 202309），注册应用并授权店铺（2026-11-12 查）

| 字段 | 硬/软 | 限制 | 建议 | 可信度 | 出处 | 说明 |
|---|---|---|---|---|---|---|
| 标题 | 硬 | 标题 25–255 字 | 40–100 字符 | 高 | [链接](https://partner.tiktokshop.com/docv2/page/create-product-202309) | Partner Center Create Product：其他地区（含 MY）25–255；MY 卖家大学也写最少 25。闪购商品不受最少限制。第三方说的 34、60 不采用（已核对来源页应为 create-product-202309） |
| 正文 | 硬 | 正文 ≤10000 字 | ≥300 字符，3–5 个卖点，每个 <250 字符 | 高 | [链接](https://partner.tiktokshop.com/docv2/page/create-product-202309) | 官方：Max length 10,000 字符（HTML），最多 30 张图。『30 词』最少值只有第三方说法，不强制。描述不能含中文（错误码 12052346） |

禁忌（来自平台规则/法规）：

- 商品名和描述必须以马来文或英文为主；中文只能作辅助放在原语言之后（'Black Shoes 黑鞋'），否则按商品违规（可信度：高） [出处](https://seller-my.tiktok.com/university/essay?knowledge_id=7753778887919361&default_language=en)
- 不能引导顾客离开 TikTok Shop：二维码、网址、邮箱、卖家名、其他平台名都不能出现（可信度：中） [出处](https://seller-br.tiktok.com/university/essay?knowledge_id=6483182812759824)
- 标题不写营销/促销（'20% off'、'Best Seller'、'Trending'），不写主观评价（可信度：中） [出处](https://seller-br.tiktok.com/university/essay?knowledge_id=6483182812759824)
- 标题里不能放无关或误导的关键词、品牌；尺码颜色放规格（可信度：中） [出处](https://seller-br.tiktok.com/university/essay?knowledge_id=6483182812759824)
- 整份商品信息不能全大写；不能用符号数字替代字母（'N!KE'）（可信度：中） [出处](https://seller-br.tiktok.com/university/essay?knowledge_id=6483182812759824)
- 不能恶意比较竞品；不能含糊空话、夸大功效；产地要真实（可信度：中） [出处](https://seller-br.tiktok.com/university/essay?knowledge_id=6483182812759824)
- 马来西亚：保健品/药品/医疗服务广告要有药物广告委员会（MAB）批准并标 KKLIU 编号；不能写『治愈』『根治』等疗效（可信度：高） [出处](https://pharmacy.moh.gov.my/sites/default/files/document-upload/15.5.2025-mab-policy-and-decision-services.pdf)
- 马来西亚 Trade Descriptions Act 2011 / 消费者保护法 1999：禁止虚假或误导性价格、折扣、产地、功效说法（可信度：高） [出处](https://www.kpdn.gov.my/images/2024/awam/akta/ttpm/Act%20599.pdf)

自动处理：删联系方式、删链接、删促销最高级英文词；仅检查不改：马来西亚疗效/Halal

### 亚马逊 Listing（`amazon`）

- 分类：电商；输出字段：title, digest, bullets, body；规则可信度：低
- 能否官方接口发布：有：Selling Partner API Listings Items API（putListingsItem/patchListingsItem），私有开发者应用即可（2026-11-12 查）

| 字段 | 硬/软 | 限制 | 建议 | 可信度 | 出处 | 说明 |
|---|---|---|---|---|---|---|
| 标题 | 硬 | 标题 ≤75 字 | ≤75 字符（含空格）：品牌 + 核心品名 + 1–2 个关键属性 | 高 | [链接](https://sellercentral.amazon.com/seller-forums/discussions/t/145b6d0f-999c-4555-896c-c694bda2e470) | 官方卖家论坛公告：2026-07-27 起除媒体类外所有品类标题 ≤75 字符，超长由 AI 改写；之前是 200。覆盖站点不确定（第三方称含 EU/UK/CA/SG/ZA）；服饰鞋珠宝父 ASIN 保留 125 的说法未核实 |
| 摘要 | 硬 | 摘要 ≤125 字 | Item Highlights：写标题放不下的规格、数量、适用场景 | 高 | [链接](https://sellercentral.amazon.com/seller-forums/discussions/t/302aaac6-6f2b-4d86-bcd2-36fe24f0e6cd) | 官方 Q&A：200 字符拆成 Item name 75 + Item highlights 125；2026-08-10 起显示在标题下方。『不要用 \|』『标题 ≤75 才显示』只是建议 |
| 卖点条数 | 硬 | 卖点条数 ≤5 个 | 写满 5 条，至少 3 条 | 低 | [链接](https://sellercentral.amazon.co.uk/seller-forums/discussions/t/e3751190-8911-4795-a572-36c4b2768a1b) | Seller Central 通常最多 5 条（Vendor 可更多），无公开官方页面 |
| 单条卖点 | 硬 | 单条卖点 ≤255 字 | 每条 10–255 字符 | 低 | [链接](https://sellercentral.amazon.co.uk/seller-forums/discussions/t/e3751190-8911-4795-a572-36c4b2768a1b) | 2024-08 起的五点新规建议 10–255；表单硬上限按品类 500/1000，以后台为准，生成按 255 控制 |
| 正文 | 硬 | 正文 ≤2000 字 | 1000–2000 字符纯文本；有品牌备案的用 A+ 内容 | 低 | [链接](https://typecount.com/blog/amazon-product-character-limit) | 多个第三方一致 2000 字符（含空格）；官方页面需登录，未能直接确认；不要 HTML/JS |
| 后台搜索词 | 软 | 后台搜索词 ≤250 字节 | 后台 Search Terms ≤249 字节，空格分隔、不用逗号 | 中 | [链接](https://sellercentral.amazon.ca/seller-forums/discussions/t/0283121e-841c-49f8-a8c8-5f112a1a0715) | 本工具不输出该字段（需手工填后台）；中文 3 字节/字；各站点不同 |

禁忌（来自平台规则/法规）：

- 标题不能用特殊字符 ! $ ? _ { } ^ ¬ ¦；同一个词最多出现两次（可信度：高） [出处](https://sellercentral.amazon.com/gp/help/external/GYTR6SYGFA5E3EQC)
- 标题不写促销语和主观评价（free shipping、100% quality guaranteed、best seller、hot sale），不写价格（可信度：高） [出处](https://sellercentral.amazon.com/gp/help/external/GYTR6SYGFA5E3EQC)
- 详情页不能有卖家/公司信息、联系方式、外部网址、HTML/JS，不能求评价，不能写价格促销（可信度：高） [出处](https://sellercentral.amazon.com/help/hub/reference/external/G202024200)
- 五点描述不能有 emoji 和特殊符号、ASIN、N/A、保证/退款承诺；未经证实的 eco-friendly、anti-bacterial 受限（可信度：中） [出处](https://iweaver.ai/blog/amazon-5-point-description-guidelines-key-updates-effective-august-15-2024)
- 疾病治疗/预防说法、未经批准的农药功效属受限内容，会被下架（可信度：中） [出处](https://sellercentral.amazon.com/help/hub/reference/external/G202024200)

自动处理：删联系方式、删链接、删促销最高级英文词、去 emoji、去非法字符；仅检查不改：马来西亚疗效/Halal

### Shopify 商品页（独立站）（`shopify`）

- 分类：电商；输出字段：title, body, seo_title, seo_description；规则可信度：中
- 能否官方接口发布：有：Admin GraphQL productCreate/productSet，后台建自定义应用即可（2026-11-12 查）

| 字段 | 硬/软 | 限制 | 建议 | 可信度 | 出处 | 说明 |
|---|---|---|---|---|---|---|
| 标题 | 硬 | 标题 ≤255 字 | ≤60 字符，搜索结果和卡片能完整显示 | 中 | [链接](https://matrixify.app/documentation/shopify-limits/) | 超 255 校验报错（Matrixify/社区帖有记录），官方页面没找到；60 是 SEO 建议 |
| 正文 | 软 | 正文 250–800 词 | 250–800 个英文词（中文约 400–1200 字） | 中 | [链接](https://help.shopify.com/en/manual/promoting-marketing/seo/adding-keywords) | 官方建议每页至少 250 词；800 是我们自己的建议，平台无正文上限（body_html 支持 HTML） |
| SEO 标题 | 硬 | SEO 标题 ≤70 字 | ≤60 字符 | 高 | [链接](https://help.shopify.com/en/manual/promoting-marketing/seo/adding-keywords) | 官方：You can enter up to 70 characters in the title |
| SEO 描述 | 硬 | SEO 描述 ≤160 字 | ≤160 字符（手机约 120 截断） | 中 | [链接](https://help.shopify.com/en/manual/promoting-marketing/seo/adding-keywords) | 官方只建议 160；后台计数器/社区帖说可到 320 未证实。生成按 160 控 |

禁忌（来自平台规则/法规）：

- SEO 标题和描述不能堆关键词或隐藏文字（可信度：高） [出处](https://developers.google.com/search/docs/essentials/spam-policies)
- 不要照抄厂商或其他网站的商品描述（重复内容）（可信度：中） [出处](https://help.shopify.com/en/manual/promoting-marketing/seo/adding-keywords)
- 马来西亚 Trade Descriptions Act 2011 / 消费者保护法 1999：禁止虚假或误导性价格、折扣、产地、功效说法（可信度：高） [出处](https://www.kpdn.gov.my/images/2024/awam/akta/ttpm/Act%20599.pdf)
- 马来西亚：保健品/药品/医疗服务广告要有药物广告委员会（MAB）批准并标 KKLIU 编号；不能写『治愈』『根治』等疗效（可信度：高） [出处](https://pharmacy.moh.gov.my/sites/default/files/document-upload/15.5.2025-mab-policy-and-decision-services.pdf)
- 与平台相反：马来西亚 CPETTR 要求自营网站公示商家名称、注册号、地址和联系方式，独立站不能删联系方式（可信度：中） [出处](https://oneasia.legal/en/6479)

自动处理：无（仅检查长度）；仅检查不改：马来西亚疗效/Halal

### 淘宝/天猫宝贝（`taobao_tmall`）

- 分类：电商；输出字段：title, bullets, body；规则可信度：中
- 能否官方接口发布：有 TOP 接口（taobao.item.add 等），需 ISV/自研应用并过审，普通小卖家通常只能在千牛后台手动发布（官方页需登录）

| 字段 | 硬/软 | 限制 | 建议 | 可信度 | 出处 | 说明 |
|---|---|---|---|---|---|---|
| 标题 | 硬 | 标题 ≤60 字符（汉字算 2） | 写满 28–30 个汉字；核心词放前 10–15 字 | 中 | [链接](https://github.com/bububa/opentaobao/blob/main/model/tbitem/Item.go) | 开放平台 Item 结构原文『不能超过60字节』，汉字算 2、英文数字空格算 1，即 30 汉字；官方页需登录，取自 SDK 镜像；未见 2025–26 扩容公告 |
| 卖点条数 | 软 | 卖点条数 ≤2 个 | 1–2 句卖点 | 低 | [链接](https://github.com/bububa/opentaobao/blob/main/model/tbitem/Item.go) | sell_point 是单个字段，条数是建议 |
| 单条卖点 | 硬 | 单条卖点 ≤150 字 | 40–60 字以内，只写可证实的事实 | 中 | [链接](https://github.com/bububa/opentaobao/blob/main/model/tbitem/Item.go) | sell_point『天猫商家使用字段，最长 150 个字符』；淘宝 C 店卖点框长度无来源 |
| 正文 | 硬 | 正文 ≤25000 字 | 文字部分 300–800 字，分模块写 | 中 | [链接](https://github.com/bububa/opentaobao/blob/main/model/tbitem/Item.go) | desc『大于 5、小于 25000 个字符』；详情页以图片为主 |

禁忌（来自平台规则/法规）：

- 《广告法》第九条第三项：不能用『国家级』『最高级』『最佳』及第一、顶级、最便宜、100%、全网最低等绝对化用语（可信度：高） [出处](https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/ggjgs/art/2023/art_64279265c896452f8f638f2de12b8003.html)
- 《广告法》第十七条：普通商品不能涉及疾病治疗功能，不能用治疗、消炎、降血压、根治等医疗用语（可信度：高） [出处](https://www.wipo.int/wipolex/zh/text/370802)
- 虚假或引人误解的宣传：编造销量、好评、获奖、功效；引用数据须真实并注明出处（《广告法》第四、十一、十二、二十八条）（可信度：高） [出处](https://zh.wikisource.org/wiki/%E4%B8%AD%E5%8D%8E%E4%BA%BA%E6%B0%91%E5%85%B1%E5%92%8C%E5%9B%BD%E5%B9%BF%E5%91%8A%E6%B3%95)
- 贬低竞品，或标题里用他人品牌、写『XX同款』『媲美XX』（《广告法》第十三条）（可信度：中） [出处](https://rulechannel.taobao.com/)
- 价格欺诈：虚构原价、虚假划线价、『仅此一天』无依据限时承诺（可信度：中）
- 导流站外：标题和描述不得出现微信号、电话、外站链接、二维码（可信度：中） [出处](https://rulechannel.taobao.com/)

自动处理：删联系方式、删链接、绝对化用语换软、去 emoji；仅检查不改：医疗用语

### 京东商品（`jd`）

- 分类：电商；输出字段：title, bullets, body；规则可信度：低
- 能否官方接口发布：有：京东开放平台（宙斯 jos.jd.com）商品发布编辑接口，需自研/ISV 应用；本次未逐页核实接口文档

| 字段 | 硬/软 | 限制 | 建议 | 可信度 | 出处 | 说明 |
|---|---|---|---|---|---|---|
| 标题 | 硬 | 标题 ≤60 字符（汉字算 2） | 品牌放第一位；用空格断句，品名、规格、包装写准确 | 高 | [链接](https://rule.jd.com/b/rule/ruleDetail.action?ruleId=1088351010591739904&btype=11) | 京东规则中心《京喜通商品信息合规发布指导规范》（2025-12 修订）原文『60 个字符（30 个汉字）以内』；注意这是万商/京喜通适用自营 POP 的规则，主站 POP 同为 60 但部分类目更低 |
| 卖点条数 | 硬 | 卖点条数 ≤3 个 | 3 组，每组 4–6 字的事实型卖点（『316不锈钢』『24小时保温』） | 中 | [链接](http://m.maijiaw.com/article/563991) | 营销卖点分 2–3 组，每组 3–7 字，合计 9–21 字（汉字算 1）；只有第三方转述，无京东原文；分隔符由系统加 |
| 单条卖点 | 硬 | 单条卖点 ≤7 字 | — | 中 | [链接](http://m.maijiaw.com/article/563991) | 每组 3–7 个字，不得出现品牌信息 |
| 正文 | 硬 | 正文 ≤80 字 | 广告词一句，40 字以内，不写促销 | 低 | [链接](https://www.hotbak.net/key/京东APP商品详情页广告词规范要求是什么开淘网.html) | 这是商详『广告词』（标题下那行），不是完整详情页；80 字符、汉字算 1，只有第三方转述。详情页以图片为主，总高 ≤15000px |
| 短标题 | 软 | 短标题 8–16 字符（汉字算 2） | — | 低 | [链接](http://m.maijiaw.com/article/563991) | 营销短标题 8–16 字符（4–8 汉字），第三方转述 |

禁忌（来自平台规则/法规）：

- 标题中禁止营销词：导购、微商、代理、满199-100、买一赠一、打折、热卖、疯抢、直降、清仓、推荐、爆款、首发、让利、特价；不得写自营、京东物流、包邮、货到付款（可信度：高） [出处](https://rule.jd.com/b/rule/ruleDetail.action?ruleId=1088351010591739904&btype=11)
- 不得用谐音/变形使用他人品牌，不得堆砌多个品牌（配件写『适用于XX』除外），不得写『XX同款』或借明星/节目（可信度：高） [出处](https://rule.jd.com/b/rule/ruleDetail.action?ruleId=1088351010591739904&btype=11)
- 无资质不得暗示授权：『官方』『官方授权』『特约经销商』『专供』『特供』『专用』；不得与其他商品比较或贬损第三方（可信度：高） [出处](https://rule.jd.com/b/rule/ruleDetail.action?ruleId=1088351010591739904&btype=11)
- 堆砌关键词、无关词、堆砌规格数量属性、添加热搜词均属违规（可信度：高） [出处](https://rule.jd.com/b/rule/ruleDetail.action?ruleId=1088351010591739904&btype=11)
- 不得放联系方式、店铺介绍、外网链接、批发招商代购；详情页不得出现京东以外的链接和水印（可信度：高） [出处](https://rule.jd.com/b/rule/ruleDetail.action?ruleId=1088351010591739904&btype=11)
- 《广告法》第九条第三项：不能用『国家级』『最高级』『最佳』及第一、顶级、最便宜、100%、全网最低等绝对化用语（可信度：高） [出处](https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/ggjgs/art/2023/art_64279265c896452f8f638f2de12b8003.html)
- 《广告法》第十七条：普通商品不能涉及疾病治疗功能，不能用治疗、消炎、降血压、根治等医疗用语（可信度：高） [出处](https://www.wipo.int/wipolex/zh/text/370802)

自动处理：删联系方式、删链接、绝对化用语换软、去 emoji；仅检查不改：医疗用语

### 拼多多商品（`pdd`）

- 分类：电商；输出字段：title, bullets, body；规则可信度：中
- 能否官方接口发布：有：pdd.goods.add（配合 pdd.goods.img.upload、pdd.goods.cat.rule.get），商家授权应用调用（2026-11-12 查）

| 字段 | 硬/软 | 限制 | 建议 | 可信度 | 出处 | 说明 |
|---|---|---|---|---|---|---|
| 标题 | 硬 | 标题 ≤60 字符（汉字算 2） | 核心词放前 12–14 个汉字；写满 28–30 个汉字 | 中 | [链接](https://open.pinduoduo.com/application/document/browse?idStr=EF2DB30A2A9C8FD7) | 开放平台《商品发布说明》：中文按 2 个字符，最多 30 汉字（60 字符）；官方页面本次抓不到，靠多篇第三方一致印证，故降为 medium。『前 14 字显示』只是经验 |
| 短标题 | 软 | 短标题 6–20 字 | — | 低 | [链接](https://cdn.jsdelivr.net/npm/@pin-duo-duo/pdd-origin-api@1.0.1-alpha.2/shangPin/PddGoodsAdd.d.ts) | tiny_name 6–20 字符无法核实（镜像里没写字数，单位也不明），当软参考 |
| 卖点条数 | 软 | 卖点条数 无已知上限 个 | 每条 10–20 汉字，写进 goods_desc 前 1–2 句 | 低 | [链接](https://cdn.jsdelivr.net/npm/@pin-duo-duo/pdd-origin-api@1.0.1-alpha.2/shangPin/PddGoodsAdd.d.ts) | 发布页没有独立卖点字段（推断）；本工具把卖点作为建议输出，保存时并入正文 |
| 正文 | 硬 | 正文 20–500 字 | 80–200 字，直接讲卖点、规格、发货和售后 | 中 | [链接](https://cdn.jsdelivr.net/npm/@pin-duo-duo/pdd-origin-api@1.0.1-alpha.2/shangPin/PddGoodsAdd.d.ts) | pdd.goods.add goods_desc『字数限制 20-500』；来自接口类型镜像 |

禁忌（来自平台规则/法规）：

- 《广告法》第九条第三项：不能用『国家级』『最高级』『最佳』及第一、顶级、最便宜、100%、全网最低等绝对化用语（可信度：高） [出处](https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/ggjgs/art/2023/art_64279265c896452f8f638f2de12b8003.html)
- 《广告法》第十七条：普通商品不能涉及疾病治疗功能，不能用治疗、消炎、降血压、根治等医疗用语（可信度：高） [出处](https://www.wipo.int/wipolex/zh/text/370802)
- 标题与类目、属性不一致或填错（虚标规格、低价引流款与 SKU 不符），会导致流量减少甚至下架（可信度：高） [出处](https://open.pinduoduo.com/application/document/browse?idStr=EF2DB30A2A9C8FD7)
- 描述不符（标题、详情、推广页、客服话术与实物不符），平台可暂停推广、下架或屏蔽（第三方解读，条款原文需登录）（可信度：中） [出处](https://zhuanlan.zhihu.com/p/258725080)
- 使用他人品牌或变形词（错别字、拼音、特殊符号）蹭流量按侵权处理（推断适用商品标题）（可信度：中） [出处](https://www.ithome.com/0/788/647.htm)
- 站外导流：禁止写微信号、电话、外部链接（可信度：中）

自动处理：删联系方式、删链接、绝对化用语换软、去 emoji；仅检查不改：医疗用语

### 抖店商品（`douyin_shop`）

- 分类：电商；输出字段：title, bullets, body；规则可信度：高
- 能否官方接口发布：有：抖店开放平台商品创建接口（如 product.addV2），需自研/服务商应用；本次未逐页核实。后台手动路径：商品管理-商品创建

| 字段 | 硬/软 | 限制 | 建议 | 可信度 | 出处 | 说明 |
|---|---|---|---|---|---|---|
| 标题 | 硬 | 标题 ≤60 字符（汉字算 2） | 前 10 个字体现商品核心主体；含品牌、品名、基本属性、规格参数 | 高 | [链接](https://school.jinritemai.com/doudian/web/articlev0/101669) | 官方《商品创建操作指南》（2026-04-13）：最多 30 个字（60 字符）；下限无官方依据（第三方说 8） |
| 短标题 | 软 | 短标题 8–20 字符（汉字算 2） | 4–10 汉字：品牌/品名 + 2 个核心卖点 | 中 | [链接](https://school.jinritemai.com/doudian/web/articlev0/aHUW2MCvHqF3) | 官方《短标题创建指南》（2022-05）：4–10 汉字（8–20 字符）；算法替代短标题只是 2022 年的内测 |
| 卖点条数 | 软 | 卖点条数 3–5 个 | 3–5 条，每条 8–15 汉字，可复用到短视频口播 | 低 | [链接](https://school.jinritemai.com/doudian/web/article/aHW44bMTscvj) | 官方没写卖点字段长度上限，条数字数是我们的经验 |
| 正文 | 软 | 正文 无已知上限 字 | 商详以图片为主，每屏只讲一个卖点；文字精简 | 低 | [链接](https://school.jinritemai.com/doudian/web/articlev0/101669) | 官方没写文字长度上限；主图 1–5 张 1:1 ≥600×600；单张详情图宽 620–1290px 是建议 |

禁忌（来自平台规则/法规）：

- 标题中不得含无关品牌及无关信息，不得堆砌，不得在一个标题里写多个不同品类（可信度：高） [出处](https://school.jinritemai.com/doudian/web/articlev0/101669)
- 标题避免【】？。~！= 等符号；不得含反斜杠、emoji、『-------』；短标题不得有标点、长串数字、网址（可信度：高） [出处](https://school.jinritemai.com/doudian/web/articlev0/101669)
- 禁止『国家级』『最高级』『最佳』『第一』等绝对化用语；禁止诱导私下交易或导流站外；超范围使用『官方』『授权』『专卖』（可信度：高） [出处](https://school.jinritemai.com/doudian/web/article/aHcnmbhqSdeo)
- 《广告法》第九条第三项：不能用『国家级』『最高级』『最佳』及第一、顶级、最便宜、100%、全网最低等绝对化用语（可信度：高） [出处](https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/ggjgs/art/2023/art_64279265c896452f8f638f2de12b8003.html)
- 价格宣传：虚构原价、对比价无依据、价保宣传不实（《抖音电商创作者价格宣传行为规范》）（可信度：中） [出处](https://school.jinritemai.com/doudian/web/articlev0/101669)
- 主图、标题、详情、规格必须一致，描述不符属虚假宣传（可信度：高） [出处](https://school.jinritemai.com/doudian/web/articlev0/101669)

自动处理：删联系方式、删链接、绝对化用语换软、去 emoji；仅检查不改：医疗用语

## 与调研结果不一致、已做调整的地方

- 公众号标题：原 64 → 32（官方草稿接口口径；后台编辑器 64 无官方页面）。
- 小红书、LinkedIn 的话题数量：保留产品原有“3–5 个”要求（调研显示平台侧并无硬上限，只是建议），可信度标低。
- Facebook/TikTok/X/微博/抖音/视频号/B站/Shopee 的话题个数：调研里是推荐值或无官方依据，设为软限制，只提示不拦截。
- B站标题/简介：文档写“小于 80/250”，按严格小于取 79/249。
- Shopee 标题最少 10 字符、TikTok Shop 描述最少 30 词、Lazada 的 Highlights 条数：无官方依据，不强制。
- Shopify 正文 250–800 词：官方只建议 ≥250 词，800 是我们的建议，不强制。
- 亚马逊后台搜索词（250 字节）：本工具不输出这个字段，需手工填。
- 微信视频号短标题 6–16 字：无官方出处，当软限制。

## 发布前人工复核建议

- 可信度为“低”的平台（见总览）：请在对应后台实测一次字数上限再大规模使用。
- 马来西亚相关的 MAB/KKLIU、清真（Halal）规则：本工具只做检查提示，不能代替合规审核。
