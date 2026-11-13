# 人话 Renhua — 文章采集 + AI 改写 + 人话改写 + 自研检测工作台

把采集来的文章重写成可发布的稿件，并用自研的文本质量检测把 AI 腔逐句挑出来。

> **诚实性红线**：本项目不接 GPTZero / ZeroGPT / Originality 这类第三方检测器，
> 也不承诺"保证过检测器"——那是有数学证明的不可能任务。这里做的是**自研文本质量检测**：
> 分数和证据全部由我们自己的规则引擎在本地算出，每条判断都落到具体句子上，
> 说清为什么像 AI，并给出可以直接替换的改法。

## 八个功能页

| 页面 | 做什么 |
|---|---|
| **写作工作台** | 输入来源（粘贴 / 文章库 / 主题）→ 文章编辑器 → 品牌声音 → 文章改写 / 人话处理 / 自研检测 → 保存草稿 / 送审 |
| **文章库** | 所有采集、搜索、粘贴进来的文章。点开看全文；按来源、状态、是否已改写、是否已入草稿筛选；可按主题做向量召回排序 |
| **AI 改写** | 粘贴即用的单篇处理：文章改写 / 人话改写 / 翻译打散 / 自研检测 |
| **自研检测** | 九维规则引擎 + 可选的编辑模型建议层 |
| **品牌声音** | 用代表作蒸馏写作身份（do/don't 规则、高频词、语气画像） |
| **来源管理** | RSS 订阅源健康状态 + 全网搜索（Tavily / Brave / Feedsearch） |
| **审核发布** | 草稿箱 → 待审核 → 通过 / 驳回 → 发布并导出 CSV/JSON |
| **设置** | 写作模型 Base URL / API Key / 模型名 / Temperature / 超时；外部搜索 API；真实用量统计 |

## 1. 自研检测（`app/self_detector.py`）

规则层零依赖、零外部调用，**没配模型也能跑**，毫秒级返回。九个维度：

| 维度 | 判什么 |
|---|---|
| `uniform_rhythm` | 句长是否太均匀（连续 3 句以上长度几乎一致） |
| `template_opening` | 万能开头（"在当今…""随着…的发展""近年来"…） |
| `hollow_summary` | 空洞总结（有总结词但整句没有任何事实） |
| `triadic` | 三段式 / 排比（三项并列、"不仅…更…"、"首先/其次/最后"） |
| `buzzword` | 套话（彰显、赋能、推动、生态、闭环、总体而言…） |
| `prophecy` | 未卜先知（"必将""势必""可以预见"且句中无出处） |
| `wheel_spinning` | 车轱辘话（同一判断换个说法再说一遍） |
| `no_facts` | 只有总结没有具体事实（带事实的句子占比过低） |
| `unfounded_elevation` | 无依据升华（"标志着""意味着"但无事实支撑） |

输出：**AI 腔指纹分**、**自然度**、**风险等级**、**可信度**（含降级理由）、
**命中的具体句子**、**为什么这句话像 AI**、**可直接替换的修改建议**。

### 权重是标定出来的，不是拍脑袋定的

```bash
python3 tests/calibrate_detector.py             # 用项目现有语料出标定报告
python3 tests/calibrate_detector.py --generate  # 先让模型补一批 AI 语料（慢）
```

语料全部来自项目自身：**人写英文** = `data/store.json` 里采集到的真实新闻正文；
**AI 英文** = 草稿库里模型生成的稿子 + `--generate` 现写的商业短文（构造标签，
我们确知它出自模型）。

2026-08 标定结果（83 篇人写 vs 15 篇 AI）：

| 规则 | AI 触发 | 人写触发 | 判别力 | 英文权重 |
|---|---|---|---|---|
| 只有总结没有具体事实 | 87% | 14% | **+72** | 30 |
| 三段式 / 排比结构 | 87% | 39% | +48 | 18 |
| 空洞总结 | 33% | 5% | +29 | 16 |
| 万能开头 | 13% | 2% | +11 | 14 |
| 无依据升华 | 7% | 2% | +4 | 10 |
| 套话堆砌 | 0% | 2% | −2 | 4 |
| 车轱辘话 | 0% | 7% | −7 | 3 |
| 句长过于均匀 | 7% | 19% | −13 | 2 |

判别力为负的三条在英文里只会灌噪音，权重压低；它们仍作为编辑提示展示。
改完后：均值差 **31.5 分**，阈值 32 上 **AI 命中 80% / 人写误报 5%**。

### 边界（继承 `research/ai-humanizer-tests/claude-basic-ai-risk-logic.md`）

这个分数衡量的是**读起来多模板化**，不是**是不是 AI 写的**。标定里直接可见：

- 模型写的**事实密集稿**（公司名、数字、引述齐全）得 0–8 分 —— 这是正确行为，不是漏检。
- 人写的**清单体 / 建议体专栏**（"Use These 5 Steps…"）会被判中风险 —— 它确实
  写在和 AI 一样的模板化语域里。

AI 侧样本只有十几条且出自同一个模型，**阈值是临时的**，语料变多要重标，
不能当检测准确率宣传。

编辑模型只做建议层：给命中句写可直接粘贴的替换句、补规则漏掉的句子。
**分数不交给模型**，所以同一段文本跑两次分数不会漂。模型层不可用时如实写进
`model_layer.status`，不会伪装成检测成功。

## 2. 文章改写（不是摘要）

`/rewrite` 的提示词只做一件事：**把这篇文章重新写一遍**。提示词里明确封死
摘要、点评、分析报告、商业机会分析四种跑偏输出，后端再做硬校验：

- 必须是合法 JSON 对象
- 必须有非空 `rewritten_text`
- 必须有非空 `fact_anchors`
- 必须有 `strict_self_check`，六项（`is_full_article_not_summary` / `no_new_facts` /
  `no_new_numbers` / `no_added_analysis` / `no_hollow_conclusions` / `length_not_padded`）
  **全为 true 才放行**，任一项不过直接报错并让模型重做一次
- 出现"本文指出""文章认为""综上所述"等转述口吻 → 打回
- **数字按数值比对**（`app/fact_check.py`）：改写稿里出现原文没有的数字 → 判为编造数据，拦下；
  因篇幅取舍掉的数字如实列进 `dropped_numbers` 交编辑判断
- 长度校验会先跟原文信息量取小值：素材撑不住目标篇幅时允许写短并给出说明，
  **不会逼模型凑字数**

数值比对是跨语言的：`1 billion` ≡ `10 亿` ≡ `1,000,000,000`，`Nov` ≡ `11 月`，
所以正常的跨语言改写不会被误判成"新增数字"。

## 3. 人话改写管线

大前提不变——**先把文章翻译成另一种语言再翻译回来，用翻译过程打散 AI 味**。
但翻译只是其中一步，`/humanize` 的完整管线是：

```
逐句翻译（中英往返 / 中→英 / 英→中，英文专有名词保留）
  → 轻度顺句（只修时态、语病、翻译腔，不重组句式、不改事实）
  → 人话改写（删模板开头 / 删空泛结尾 / 减少三项排比 / 制造真实句长变化 /
              去车轱辘话 / 保留事实锚点）
```

- 往返方向按文本真实语言判定：中文稿走 zh→en→zh，英文稿走 en→zh→en。
- 人话改写这一步会先跑一遍自研检测，把命中的句子直接喂进提示词——照着靶子改，
  不是泛泛"写得像人一点"。
- 每一步的输入输出都记进 `steps` 返回给前端，逐步可见，不做黑箱。
- `mode`：`full`（默认，全流程）/ `deai`（只做人话改写）/ `translate`（只做翻译+顺句）。
- 校验同样是硬的：`strict_self_check` 十项全通过、数字一个不能增减、事实锚点非空。

## 4. 没实现的东西不放按钮

文案矩阵里有官方接口的 10 个平台可以自动发布（见下一节）；小红书没有发布接口，抖音/TikTok 没连账号时，可以「发到手机」扫码复制；其余平台只能复制后手动发。
套餐 / 团队 / 账单都**没有实现**，所以界面上没有对应按钮。

## 自动发布

只走各平台官方接口。在「设置 → 发布账号」填账号、测试连接；文案矩阵每张卡片底部有「发到 …」按钮，点了才发。
**没有定时发、也不会生成完自动发**——发布只在点按钮（即调 `POST /publish`）时发生。

账号信息存在 `data/publish_accounts.json`（权限 600），接口只返回脱敏值；
发布记录追加到 `data/publish_log.jsonl`，带 `draft_id` 时同时记进草稿的 `published_to`。
发之前先在本地查长度（X 按 twitter-text v3 加权、Threads emoji 按字节、LinkedIn 算上话题模板、公众号标题/作者/摘要/正文），超了直接拒绝，不发请求。

| 平台 | 要先准备 | 要填 | 发布方式 | 限制 |
|---|---|---|---|---|
| 微信公众号 | 公众平台「设置与开发 → 基本配置」：AppID、AppSecret，本机出口 IP 加进白名单 | AppID、AppSecret、作者（可选，≤16 字）；保存后在设置页上传封面图，素材 ID 自动填 | 默认进草稿箱；选「发布」会再调发布接口，结果是「已提交」，点「查结果」用 `freepublish/get` 查是否发表 | 发布接口要认证号，没权限（48001）自动退回草稿；开了「API 调用确认」的号会报 89503，要管理员点确认 |
| 官网（WordPress） | 后台「用户 → 个人资料 → 应用密码」生成一个 | 网站地址（https）、登录用户名、应用密码 | 默认 `draft`，可选 `publish` | 地址必须 https 且是公网；固定链接是「朴素」时自动改走 `?rest_route=`；测试连接会查账号有没有写/发文章权限 |
| LinkedIn | 开发者应用 + OAuth 口令；个人号 `w_member_social`（加 `openid profile` 可自动识别身份），公司页 `w_organization_social` | 访问口令；个人号 URN 可留空（测试连接时从口令取），公司页填 `urn:li:organization:…` | 只能直接发 | 口令约 60 天过期；正文 + 话题模板 ≤3000 字；公司页测试会查发帖角色（缺 `r_organization_admin` 时只提示没验证） |
| Facebook | Meta 开发者应用，**长期** Page 口令（先 `fb_exchange_token` 换长期用户口令，再从 `/me/accounts` 取），权限 `pages_manage_posts` + `pages_read_engagement` | 主页 ID、主页访问口令、Graph 版本（可选，如 v24.0） | 只能直接发 | 测试连接会核对口令是不是这个主页的（个人口令测不过） |
| X | 开发者后台应用权限设成 Read and write，再在 Keys and tokens 生成 | API Key、API Key Secret、Access Token、Access Token Secret（OAuth 1.0a，不过期） | 只能直接发 | 写入要付费档；超 280 加权字符直接拒绝；重复内容、应用口令、额度用完分别提示 |
| Threads | Meta 开发者应用开 Threads API，长期口令，权限 `threads_basic` + `threads_content_publish` | 访问口令、用户 ID（可选，默认 me） | 只能直接发（等容器 FINISHED 再发，最多等 30 秒） | 只带第一个话题标签；≤500 字、≤5 个链接；每账号 24 小时 250 条 |
| Shopify | Dev Dashboard 建应用、开 `write_products`、装到店铺（应用和店铺要在同一组织）；2026 年前在后台建的旧自定义应用也能用 | 店铺地址（xxx.myshopify.com）+ Client ID/Secret（口令 24 小时，自动换）或旧应用的 `shpat_` 口令 | 默认建 DRAFT 商品；可选「设为在售」（ACTIVE） | 「设为在售」不会加销售渠道，要到后台加才在网店出现；价格、图片、库存不在这里填 |
| TikTok | developers.tiktok.com 建应用、开 Content Posting API，用户 OAuth 授权（收件箱要 `video.upload`，直接发布要 `video.publish`）；**媒体链接的域名或前缀要在开发者后台「URL properties」验证**；直接发布要应用过审 | 访问口令；可选：Client Key/Secret + refresh_token（口令 24 小时过期，填了自动续） | **不能发纯文字**，卡片上要填视频或图片链接（TikTok 自己来拉，**不跟随跳转、3xx 算失败，链接要 1 小时内一直能打开**）。默认「发到收件箱」（MEDIA_UPLOAD，用户在 App 里点开完成）。选「直接发布」会弹 TikTok 发布框（按 Content Sharing Guidelines）：显示要发到的账号昵称和内容预览；可见范围**没有默认值**、要自己选；评论/合拍/拼接默认不勾，账号关掉的置灰；商业内容披露（自己的品牌 / 合作推广）；发布前给出音乐使用确认声明。发完轮询状态最多 30 秒，没好或查状态出错都返回「已提交」，点「查结果」，别重发 | **未过审的应用只能发 SELF_ONLY（仅自己可见），账号还要设成私密**；**合作推广内容不能仅自己可见，所以未过审发不了合作推广**；发成仅自己可见不会有公开链接，要去 App 里改可见范围；收件箱视频接口不收文案，要在 App 里粘贴；图片只能 JPG / WebP（链接扩展名是 .png 等直接拒）、≤1080p、每张 ≤20MB、最多 35 张；视频 MP4 / MOV / WebM、23–60 fps、边长 360–4096 px、≤4GB，时长上限看账号（发布框里会显示，这里查不了实际时长）；图文标题 ≤90、描述 ≤4000；视频文案 ≤2200（UTF-16 计）；每个口令每分钟 6 次 |
| 抖音 | 抖音开放平台应用（需企业资质），控制台「能力实验室 → 代替用户发布内容到抖音」申请 `video.create.bind` 并过审；应用里登记一个**你自己的**回调地址 | Client Key + Client Secret，保存后点「生成授权链接」让账号主人扫码，把回调地址里的 `code` 填回来，「测试连接」时换成 open_id / access_token（15 天）/ refresh_token（30 天，自动续）；也可以直接手动填 open_id + access_token | **不能发纯文字**，卡片上要填视频或图片链接：后端先下载（只允许 https 公网地址、每一跳都查、不自动跟随跳转、连上后按对端 IP 再查一遍防 DNS 重绑定，视频 ≤50MB、图片每张 ≤20MB）再传到抖音，然后建作品。视频默认「仅自己可见」，可选公开；**图文只能公开发布** | 作品要审核，审核期间只有自己能看；文案（标题+描述+#话题）≤1000 字；>50MB 的视频官方建议分片上传，这里没做，所以直接拒；**图文接口（upload_image / create_image_text）只在第三方 SDK 里见到，没找到官方文档**：不确定支不支持「仅自己可见」，所以不发这个参数、也不让选，20MB / 30 张这两个数待核实；每用户每应用每天 75 条；这里不接收授权回调，code 要手动填回来；走代理（HTTPS_PROXY 等）时下载的内网检查只能查到第一层 |
| Shopee 马来西亚 | open.shopee.com 建应用（Live、有 Product 权限）；在设置页填回调地址生成授权链接，卖家授权后把回调里的 `code` 和 `shop_id` 填回来，点「测试连接」换口令 | Partner ID、Partner Key、店铺 ID、授权码（或已有 access_token / refresh_token）、接口域名（可选，测试环境用 test-stable） | **只改已有商品的标题和描述**：卡片上填商品 ID，可先「查看商品」看原商品名；先 `get_item_base_info` 再 `update_item`。每个请求按 HMAC-SHA256 签名。图文描述（extended）的商品只换文字段，**描述里原有的图片按原位置保留**（读不到原描述就不改） | 不能新建商品（要类目、图片、价格、库存、物流、属性，远超文案）；商品名 ≤120；描述（含卖点和话题）50–3000 字符、话题 ≤18 个，超了本地直接拒；描述是纯文本（Markdown 会去掉）；access_token 约 4 小时，refresh_token 一次性，续完立刻存；同一平台的请求排队，不会两个请求拿同一个 refresh_token 去续；**重新授权**：填新 `code` 保存就会清掉旧口令并重新换，换店铺 ID / Partner ID / 域名也会清掉旧口令；店铺授权一年后要重新授权 |
| 小红书（发到手机） | 没有公开发帖接口 | 不用填 | 卡片上点「发到手机」：文案存 24 小时，生成二维码；手机扫开是标题/正文/话题各一个大「复制」按钮，最后「打开小红书」（安卓用 `intent://` 指定包名、打不开退到官网；iOS 用 scheme；都没有官方文档，打不开就自己切到 App）。抖音、TikTok 没连账号时也能用 | 手机和电脑要连同一个 Wi-Fi，后端要用 `--host 0.0.0.0` 启动；**这时局域网设备只能打开 `/m/{token}` 文案页，其他接口（发帖、改口令、界面）只有本机能用，返回 403**（`TRUSTED_CLIENTS` 可加信任的 IP/网段，`*` = 全部信任）；二维码里的地址默认是电脑的局域网 IP，可用 `HANDOFF_BASE_URL` 指定；Docker 里查不到局域网 IP，要设 `HANDOFF_BASE_URL`（见 Docker 一节）；只存文案（`data/handoff.json`），不存密钥 |

接口：

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/publish/channels` | 所有平台：能自动发的带 `fields/modes/mode_labels/default_mode/connected/account/values`（密钥脱敏）；其余 `supported:false` |
| PUT | `/publish/channels/{key}` | `{creds:{...}}` 保存账号；密钥留空 = 沿用旧值 |
| DELETE | `/publish/channels/{key}` | 断开 |
| POST | `/publish/channels/{key}/test` | 测试连接 → `{ok, account, note?}`；LinkedIn 会把识别出的 URN 存回账号 |
| POST | `/publish/channels/wechat/cover` | `{filename, data_b64}` 传公众号封面 → 永久素材，`thumb_media_id` 自动存进账号 |
| POST | `/publish` | `{platform, mode?, version:{title, body, hashtags, digest, bullets, seo_title, seo_description}, draft_id?, media?:{type: video\|photos, urls:[https…], cover_index?}, target?:{item_id}, options?:{privacy_level, allow_comment, allow_duet, allow_stitch, brand_organic, brand_content, music_confirmed}}` → `{ok, platform, mode, remote_id, url, note}`；TikTok/抖音必须带 `media`，Shopee 必须带 `target.item_id`，TikTok 直接发布必须带 `options`（可见范围自己选、`music_confirmed:true`），缺了直接 400、不发请求；公众号、TikTok 处理中时 `mode` 是 `submitted` |
| POST | `/publish/status` | `{platform, remote_id, draft_id?}` 查公众号 / TikTok 发布结果 → `{mode: submitted/published/draft/failed, url, note}`，有结果时记进草稿和日志 |
| POST | `/publish/preview` | `{platform:"shopee_my", target:{item_id}}` → `{item_name, description_type, desc_images?}`，覆盖前看原商品名和图文描述里有几张图 |
| GET | `/publish/channels/{key}/auth-link?redirect=` | 生成授权链接（只拼链接/签名、不发请求）：`shopee_my` 店铺授权（5 分钟有效）、`douyin` 用户扫码授权 |
| POST | `/publish/channels/tiktok/creator-info` | TikTok 发布框用：`{nickname, username, privacy_level_options, comment_disabled, duet_disabled, stitch_disabled, max_video_post_duration_sec}` |
| POST | `/publish/handoff` | `{platform, version}` → `{token, path:"/m/{token}", expires_at}`，文案存 24 小时 |
| GET | `/publish/lan-url` | `{url, note}`，二维码用这个地址：先用 `HANDOFF_BASE_URL`；Docker 里没设就返回空 `url` 和提示；否则 `http://<局域网 IPv4>:<端口>` |
| GET | `/m/{token}` | 手机页：标题/正文/话题 + 复制按钮 + 打开 App；过期或不存在 404 |

平台接口里自动续出来的口令（TikTok、抖音、Shopee）不管这次发布成没成功都会立刻存回账号——Shopee 的 refresh_token 只能用一次，不存就丢了。同一平台的接口调用会排队（在锁里读最新口令），TikTok 直接发布最多等 30 秒、抖音上传最多 5 分钟，这期间同平台的其他请求要等。

离线自检：`python3 tests/test_publish.py`（平台请求全部替换成假响应，不联网）。

## 训练数据采集

编辑在审核页每改一次稿，**改前改后的全文**都会写进 `data/edit_log.jsonl`（只追加）。
草稿库里仍然只留 160 字摘要给 UI 显示历史——全文塞进 `draft_store.json` 会让这个
热路径文件迅速膨胀到读不动，所以两边分开存。

通过 / 驳回也会记成偏好信号（含评分与备注）。设置页有「训练数据积累」面板显示进度。

为什么值得存：**这是训练模型唯一的对齐信号**。老师模型的输出只能教模型模仿那个
模型的口味，教不了「什么算好」。详见 `train/README.md`——那里记录了一次真实的
微调实验：135 条老师配对训出来的学生只会复读原句。

```bash
python3 train/build_dataset.py --human   # 从修订日志按句子对齐出配对
```

`app/edit_log.py` 写失败不会影响编辑保存——攒数据不该拖累用户操作。

## 自检

```bash
.venv/bin/python -m pytest        # 全部（含下面三份脚本）；仓库根目录的 scripts/test.sh 会再加一次前端构建
.venv/bin/python tests/test_offline.py     # 不调模型，33 项：规则引擎 + 数字校验 + 改写硬校验
.venv/bin/python tests/test_publish.py     # 自动发布：10 个平台的请求格式、错误提示、脱敏、防内网地址（含 DNS 重绑定）、并发续口令、发到手机、局域网只开放文案页
```

这套自检不需要 API key、不联网、秒级返回，落盘全在临时目录，改完提示词或规则表先跑它。
要真实模型 key 的测试标了 `live`，默认跳过：`RUN_LIVE=1 .venv/bin/python -m pytest -m live`。

## 前端（React + Vite）

前端是 React 单页应用，源码在 `frontend/`，构建产物落到 `web/`——FastAPI 已经把
`web/` 挂在 `/` 上，所以构建完直接刷新浏览器就行，不需要另起服务。

```bash
cd frontend
npm install
npm run build          # 产物写入 ../web/，刷新 http://localhost:8000 即可
npm run dev            # 开发模式：前端 5173，API 自动反代到 8000
```

目录：

```
frontend/src/
  App.jsx              导航（八项）、全局数据、后台任务进度条、页面级错误边界
  api.js               后端接口封装 + 后台任务轮询
  styles.css           设计 token（与旧版视觉一致）
  components/ui.jsx    Panel / Btn / Pill / Field / Switch / Toast / Modal…
  components/detector.jsx  检测结果组件（指标卡、九维表、命中句、建议应用）
  i18n.js              中英切换：t("中文") 查字典，缺条目回落中文不编造译文
  pages/               八个页面，一页一个文件
```

**中英切换**在侧栏底部。`t()` 是模块级函数不是 hook，所以模块常量（NAV/TABS…）
也能翻译；语言变化经 `useLang()` 触发整棵树重渲染。

两条硬规则：
- **发给后端的值不翻译**。比如篇幅选项 `600-900 中文字符` 是后端要解析的参数，
  只有显示标签走 `t()`，`<option value>` 永远是中文。
- **模块级常量存中文原文，渲染时才 `t()`**。写成 `const X = t("…")` 会在加载时
  求值一次，切语言不更新。

旧的单文件前端保留在 `frontend/legacy/index.html`，仅作参考，不再被服务。
设计稿（写作工作台 / 自研检测 / 文章库 / 设计系统四张画板）见项目交付说明里的
Artifact 链接。

## 快速开始（本地，零配置）
```bash
cp .env.example .env          # 默认 VECTOR_BACKEND=local，无需任何密钥
pip install -r requirements.txt   # 开发和测试再加 requirements-dev.txt；稠密检索 / 重排加 requirements-retrieval.txt；一键装好见根目录 scripts/setup.sh
# 在 .env 填入 DEEPSEEK_API_KEY（默认 DeepSeek；用 Kimi 就设 LLM_PROVIDER=moonshot + MOONSHOT_API_KEY），人话改写/检测才可用
uvicorn app.main:app --reload --port 8000
# 浏览器打开 http://localhost:8000
```
默认进入**人话工作台**：粘贴一段文本 →「检测」看 AI 腔 →「改写成人话」或「逐句翻译」→ 看改写前后自然度对比 →「存为草稿」。

**可选：本地 AI 检测器（Fast-DetectGPT）**——需要额外装 torch（约 200MB）+ 首次下载参考模型：
```bash
pip install torch transformers        # 不装也能用，检测器会自动降级为"不可用"
```
> 说明：英文检测有效（AI 腔 vs 人写区分明显），中文因参考模型分布不匹配**不可靠**，界面已明确标注。这是刻意保留的诚实结论，不是 bug。

## 本地稳定运行（防关窗口 / 熄屏中断）
`uvicorn --reload` 适合开发调试，但**关闭终端窗口、电脑熄屏或睡眠都会中断服务**。
需要在本机长时间挂着（如对外试用、客户演示）时，用 `screen` 把服务放进独立会话，
再用 `caffeinate` 阻止系统休眠：
```bash
# 用虚拟环境里的 uvicorn（按实际路径替换 .venv）
# 1) 后台新建名为 rss 的 screen 会话运行服务，caffeinate 防止熄屏/休眠打断
screen -dmS rss caffeinate -dimsu .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
# 2) 查看 / 进入会话（进入后按 Ctrl-A 再按 D 可退出但不关服务）
screen -ls
screen -r rss
# 3) 需要停止时
screen -S rss -X quit
```
- `screen -dmS rss …` 在后台建会话，关掉当前终端窗口不影响它。
- `caffeinate -dimsu` 在服务运行期间阻止显示器休眠与系统睡眠。
- 端口被占用时（`address already in use`）换一个端口，或先 `lsof -iTCP:8000 -sTCP:LISTEN` 找到旧进程。
- 正式部署建议用 Docker（见下）或进程管理器（systemd / supervisor / pm2）常驻。

## Docker
用 Docker Compose 起 PostgreSQL + API + nginx 三个服务，带登录和角色权限。步骤见 `docs/bmi/deployment-guide.md`。

## 切换到 Pinecone（语义质量更好）
1. **先在 Pinecone 后台重置/新建 API key**（旧项目里的 key 已泄露，务必作废）。
2. 创建一个带「集成 embedding」的索引，拿到索引 host。
3. 编辑 `.env`：
   ```
   VECTOR_BACKEND=pinecone
   PINECONE_API_KEY=你的新key
   PINECONE_INDEX_HOST=https://xxx.svc.xxx.pinecone.io
   ```
4. 重启服务。

## 换主题 / 换客户
只改 `config/clients.yaml`：`sources`（RSS 源）、`match.min_score`（相关分下限）、
`match.keyword_boost` 等，**不动代码**。

## API
### 自研检测 / 改写（核心）
| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/self-detector/scan` | 自研检测：`{text, lang, use_model?, voice_id?}` → AI 腔指纹分、自然度、风险等级、可信度、九维命中、逐句证据与替换建议。`use_model=false` 时完全本地、毫秒级 |
| POST | `/humanize` | 人话改写管线：`{text, lang, mode: full\|deai\|translate, translate_direction, keep_terms, polish}` → `rewritten_text`、`steps`、`fact_anchors`、`strict_self_check`、改写前后指纹分 |
| POST | `/rewrite` · `/jobs/rewrite` | 文章改写（完整改写，非摘要）：返回 `rewritten_text`、`fact_anchors`、`omitted_facts`、`strict_self_check`、`number_check` |
| POST | `/translate` | 逐句翻译：`{text, direction: roundtrip\|zh2en\|en2zh, keep_terms}` → 逐句对照 + 合并结果 |
| POST | `/polish` | 顺句：只修时态/语病/翻译腔，不重组句式（翻译后收尾用） |
| POST | `/check` | 编辑模型的整体人话评估（自研检测之外的独立接口，前端不再使用） |
| POST | `/naturalness` | 本地启发式自然度信号（零依赖、秒级） |
| POST | `/humanize/save` | 存草稿：`{original, rewritten, title, submit, article_id?}`，`submit=false` 进草稿箱、`true` 直接送审 |
| POST | `/drafts/{id}/submit` | 送审：把草稿箱里的稿子推进审核队列 |
| POST | `/compose` · `/jobs/compose` | 主题写作：主题 + 素材 → 草稿 |
| POST | `/articles/paste` | 粘贴文章入池并标记已确认，走标准改写管线 |

### RSS 采集 / 选题 / 写作
| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/ingest` | 采集 → 抓全文 → 入候选池。`{sources:[名称/URL...]}` 按所选来源采集（兼容旧 `{source}`）；都为空=全部来源。返回 `selected_sources` 与每个来源 `fetched/ingested/skipped/error/health` |
| POST | `/jobs/ingest` | 同上，后台任务版（带进度，前端默认走这个） |
| GET | `/sources` | 已添加来源列表（含健康状态） |
| POST | `/sources/search` | `{query, limit, max_results}` → 智能推荐来源：优先查找公开 RSS，并补充常用行业来源，返回 `search_mode`/`web_error` |
| POST | `/sources` | `{url, name?, max_results}` → 添加来源（URL 可为 RSS 或暴露 RSS 的网站） |
| GET / PUT | `/settings/search` | 读取 / 保存外部搜索配置（provider + Tavily/Brave key）；返回脱敏，空 key 保持旧值，原子写 `.env` 立即生效 |
| POST | `/external/search` | `{query, topic, time_range?, max_results}` → 用 Tavily/Brave 搜外部文章；未配置 provider/key 返回 400 |
| POST | `/external/feedsearch` | `{url}` → 用 Feedsearch 按网站找 RSS/Atom/JSON feed（免 key） |
| POST | `/external/import` | `{items:[{url,title,snippet,...}]}` → 抓全文 enrich 后导入候选池，去重，返回 `imported/skipped` |
| POST | `/external/add-feed` | `{url, name?, max_results}` → 把 feedsearch 找到的 feed 加入来源 |
| POST | `/filter` | 主题筛选今日候选 |
| POST | `/confirm` | `{article_ids:[...]}` → 进入选题池 |
| POST | `/ignore` | `{article_ids:[...]}` → 负反馈 |
| POST | `/rewrite/brief` | 返回真实草稿摘要（重写工坊预览用） |
| POST | `/rewrite` | 单篇重写并落草稿；支持 `output_language`、`use_style`、`style_min_score` |
| POST | `/rewrite/batch` | 选题池一键重写 |
| GET / PATCH | `/drafts`, `/drafts/{id}` | 草稿列表 / 编辑 |
| POST | `/drafts/{id}/approve` | 审核通过 |
| POST | `/drafts/{id}/publish` | 导出审定稿到 `exports/` |
| GET | `/style/libraries` | 风格库列表 |
| POST | `/style/ingest` | 导入风格样本 |
| GET | `/health` | 状态（含编辑部数据库是否连得上） |

### 编辑部流程（LangGraph，`app/agents/`）
| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/workflow/runs` | 开始一次运行：`article_id`，可选 `output_language`（默认 en）、`humanize`（auto / always / never）、`publish_platform=website` + `publish_mode`、`faults`（只在 `WORKFLOW_FAULTS=on` 时生效） |
| GET | `/workflow/runs`, `/workflow/runs/{id}` | 运行列表 / 详情（状态、停在哪一步、证据、每一步事件） |
| POST | `/workflow/runs/{id}/decision` | 人工节点拍板：`continue` / `stop`（重复确认），`approve` / `reject`（审核，要审稿人）；有去 AI 腔版时可带 `version`（model / humanized） |
| POST | `/workflow/runs/{id}/retry` | 失败或被打断的运行从断点重试 |
| POST | `/workflow/runs/{id}/stop` | 停止 |
| GET | `/workflow/graph` | 状态图（Mermaid）和节点名 |

### 登录和审计（`app/auth.py`，`AUTH_MODE=on` 时生效）
| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/auth/status` | 要不要登录 |
| POST | `/auth/login`, `/auth/logout` | 登录换 token / 退出 |
| GET | `/auth/me` | 当前账号和角色 |
| GET / POST / PATCH | `/auth/users`, `/auth/users/{name}` | 账号管理（管理员） |
| GET | `/audit` | 审计日志（管理员） |

## 重写配置
所有模型调用都走 `app/llm` 的 Provider 层（总时限、重试、并发上限、用量记录），换厂商不用改业务代码。
一次调用的总时限是 `REWRITE_TIMEOUT_SECONDS`，排队、重试、退避都算在里面。只重试请求肯定没被处理的情况（429、连不上、带 Retry-After 的 503）；其余 5xx、408、读到一半断开可能已经生成并计费，默认不重发（`LLM_RETRY_SERVER_ERRORS=true` 才重发）。
默认 DeepSeek，`.env` 里至少需要：
```bash
LLM_PROVIDER=deepseek          # 或 moonshot / openai_compat
DEEPSEEK_API_KEY=你的key        # moonshot 填 MOONSHOT_API_KEY
MODEL_CONCURRENCY=4            # Kimi 免费档改成 1
```
`REWRITE_API_BASE_URL` / `REWRITE_API_KEY` / `REWRITE_MODEL` 填了就覆盖厂商默认值（「设置」页保存的也是这三项），例如用 Kimi：
```bash
REWRITE_API_BASE_URL=https://api.moonshot.cn/v1
REWRITE_API_KEY=你的key
REWRITE_MODEL=kimi-k2.7-code
REWRITE_TIMEOUT_SECONDS=240
REWRITE_MAX_TOKENS=0
```
`REWRITE_MAX_TOKENS=0` 表示不传这个参数；实测 Kimi 当前模型传 `max_tokens` 可能返回空内容。

## 日志、请求 ID 与错误格式
- 每个请求都有 `X-Request-ID`：请求头里带了合法的（8–128 位字母数字和 `._:-`）就沿用，否则生成一个；响应头原样带回。后台任务记下创建它的请求 ID（任务详情里的 `request_id`），任务里的日志和用量记录也带这个 ID。
- 日志一行一条 JSON 打到 stdout：`ts / level / request_id / logger / msg`，再加 `route / status / latency_ms / provider / model / usage_type` 等字段；每个请求一条访问日志（`/m/{token}` 和查询参数里像密钥的值会打码）。级别用 `LOG_LEVEL`。密钥形态（`sk-…`、`Bearer …`、`key=…`）和环境变量里的密钥原文输出前一律打码。
- 出错时返回 `{"detail": "中文提示", "error": {"type": "service_error", "request_id": "…"}}`。`detail` 和以前一样（前端只读它）；`type` 有 `service_error / publish_error / validation_error / llm_timeout / llm_rate_limited / llm_auth / llm_bad_response / llm_unavailable / llm_error / not_found / bad_request / forbidden / internal_error` 等。请求参数校验失败（422）的 `detail` 仍是 FastAPI 原来的列表，`error.message` 给一句中文。未知异常统一 500，只回通用中文提示，堆栈带 request_id 进日志。
- 所有出站请求都有显式超时：模型（`REWRITE_TIMEOUT_SECONDS`，连接最多 10 秒）、RSS 采集（`INGEST_TIMEOUT_SECONDS`）、全文抓取（`config/clients.yaml` 的 `fetch.timeout_seconds`）、外部搜索 / Feedsearch（20 秒）、各发布平台（30 秒）。RSS 和全文抓取的超时是整次下载的总时长，单个响应最多 20 MB。
- 相对旧版新增的响应字段（只加不改）：`/settings/status` 的 `rewrite.provider`、`/settings/rewrite` 的 `provider`、任务对象的 `request_id`、文案矩阵任务结果的 `failed`、用量记录的 `attempts`、所有错误体旁边的 `error`。文案矩阵任务所有平台都失败时任务状态为 `failed`，`error` 是友好提示。

## 检索层（第二期：可评测的检索）
`/search`、`/filter` 的主题召回、重写前的风格样本召回、品牌声音贴合度（`/brand-voices/test` 和检测里的声音贴合度）都走 `app/retrieval/`，接口字段不变。

| 模块 | 作用 |
| --- | --- |
| `base.py` | `Retriever` 协议：`index(docs)`、`search(query, k, filters) -> [Hit{id, score, components{bm25, dense, hash, rerank, fusion}}]`；`Filters`（来源 / 语言 / 日期范围） |
| `hash.py` | 本地哈希向量余弦（今天的行为，默认） |
| `bm25.py` | 纯 Python BM25，分词同 `embedding._tokenize`（中文字 bigram + 拉丁词） |
| `dense.py` | fastembed 稠密向量；懒加载，向量按（模型, 文本哈希）缓存在 sqlite；没装 / 本机没有模型就退回哈希并打警告，离线也能启动 |
| `hybrid.py` | BM25 + 向量融合：RRF（默认 k=60）或加权求和 |
| `rerank.py` | 可选交叉编码器重排：只排前 `RERANK_TOP_N` 篇，其余保持原顺序排在后面；不可用就保持原排序 |
| `chunking.py` | 分块策略（整篇 / 定长 800+100 重叠 / 句子窗口）和块分数聚合（max / 前两块平均） |
| `dedup.py` | 入库语义去重：只给文章加 `possible_duplicate_of=[{id, score, title_score, method}]`，不丢文章 |
| `engine.py` | 检索入口：索引缓存、模型预热、补齐阈值用的余弦、重排 |
| `log.py` | 检索日志 |

稠密向量和重排是可选依赖，默认的 `hash` 模式用不到：
```bash
pip install -r requirements-retrieval.txt                  # fastembed + onnxruntime（不要 torch）
.venv/bin/python ../scripts/download_models.py             # 显式下载 EMBED_MODEL（加 --rerank / --eval 下更多）
```
服务默认 `EMBED_LOCAL_ONLY=1`：请求里绝不联网下载模型，本机没有就退回哈希。`RETRIEVAL_MODE≠hash` 或 `RERANK=on` 时，启动后在后台先加载模型、建索引；建好之前的请求先用上一版索引，没有上一版就临时用哈希检索（日志里 `index=stale / warming`），不会排队等模型。

`.env` 相关键（默认值保持今天的结果）：
```bash
RETRIEVAL_MODE=hash        # hash | bm25 | dense | hybrid；评测定下来之前保持 hash
RERANK=off                 # on = 对前 RERANK_TOP_N 篇做交叉编码器重排
RERANK_MODEL=BAAI/bge-reranker-base   # 英文可用更小的 jinaai/jina-reranker-v1-tiny-en
RERANK_TOP_N=20            # 只重排这么多篇（和评测脚本一致），不随 top_n 变大
EMBED_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2
# 也支持 BAAI/bge-small-en-v1.5（只英文）、intfloat/multilingual-e5-small（自动加 query:/passage: 前缀）
EMBED_LOCAL_ONLY=1         # 默认 1：只用本机已下载的模型；模型用 scripts/download_models.py 下
EMBED_MODEL_DIR=data/models   # 和评测脚本共用（evaluation/ 也读 backend/data/models）
EMBED_CACHE_PATH=data/embed_cache.sqlite3
HYBRID_FUSION=rrf          # rrf | weighted
RRF_K=60
HYBRID_DENSE_WEIGHT=0.5    # 只在 weighted 时用
RETRIEVAL_AGG=max          # max | mean_top2：块分数怎么聚合成文章分
RETRIEVAL_LOG=on
RETRIEVAL_LOG_PATH=data/retrieval_log.jsonl
RETRIEVAL_LOG_MAX_BYTES=20971520   # 超过就滚动成 .1 .2 .3
RETRIEVAL_LOG_BACKUPS=3
DEDUP_EMBED=follow         # 去重用哪种向量，见下
DEDUP_THRESHOLD_HASH=0.85  # 哈希余弦阈值（临时值；旧名 DEDUP_THRESHOLD 仍认）
DEDUP_THRESHOLD_DENSE=0.9  # 稠密余弦阈值（临时值，两种余弦刻度不同所以分开）
DEDUP_TITLE_THRESHOLD=0.9  # 标题词 Jaccard 阈值（标题少于 3 个词不算）
```
- **分数刻度**：排序和阈值用两种分。`Hit.score` / 候选的 `score` 是本模式的排序分：`hash`、`dense` 是余弦；`bm25` 是除以本次最高分后的 0-1（最高那篇永远是 1.0）；`hybrid` 是 RRF 除以满分后的 0-1（只看名次，向量那路给每个块都排了名，不相干的文章也有不小的分）；开重排后池子里是 sigmoid(重排分)。`bm25`、`hybrid`、重排分都没有绝对刻度，**不拿来和阈值比**。`match.min_score`、风格样本阈值、风格 / 声音贴合度一律用余弦：`dense` 和 `hybrid` 用稠密余弦（退回时哈希余弦），`hash` 和 `bm25` 用哈希余弦（`bm25` 由检索入口用已存的哈希向量补上）。日志 `extra.threshold_on` 记的是比的哪一路。`hash` 模式下排序分就是哈希余弦，结果和以前逐位一致。`config/clients.yaml` 的阈值是按哈希余弦标定的，换成 `dense` / `hybrid` 时稠密余弦刻度不同，要按评测结果重调。
- `/search`、`/filter` 返回的 `score` 是排序分加字面命中加成，封顶 1.0。开重排时，重排池子里的文章排在没进池子的前面。
- **去重用哪种向量**（`DEDUP_EMBED`）：`follow`（默认）跟着检索模式——`hash` / `bm25` 用哈希向量，根本不加载 fastembed；`dense` / `hybrid` 用 `auto`。`auto` = 本机缓存了稠密模型就用它（**哪怕 `RETRIEVAL_MODE=hash` 也会加载约 220MB 的模型**），否则哈希；`dense` / `hash` 强制。每条 `possible_duplicate_of` 都带 `method`，评测去重阈值时按它分开看。库里文章的向量缓存在内存里，每次入库只给新文章编码。
- 检索日志一行一次检索：`ts / request_id / endpoint / corpus / mode / effective_mode / degraded / rerank / query（截断 500 字）/ filters / k / candidates（前 50 篇：id、chunk、score、components）/ final（最终交出去的文章 id）/ extra（阈值、threshold_on 等）`，索引不是最新时多一个 `index`。`/filter` 的 `final` 是按来源、状态、排除词筛完后真正返回的文章，`extra.post_filter` 记筛掉了多少、为什么。query 写入前过一遍密钥打码。日志在 `data/` 下，不进 git。
- `components` 固定五个键 `bm25 / dense / hash / rerank / fusion`，没算的为 `null`；`fusion` 只有 `hybrid` 有（原始 RRF / 加权分）。
- 默认的 `hash` 模式（去重也是 `follow`）不会加载 fastembed。fastembed 自己往 stderr 打的日志已关掉，失败原因进我们的 JSON 日志。
- 文章 JSON 新增 `possible_duplicate_of`（列表，可能为空），`/ingest` 返回新增 `possible_duplicates`（这次被标记的篇数）。URL / ID 精确去重不变。

## 外部搜索配置（按主题搜外部文章 / 按网站找 RSS）
「外部搜索」页有两块能力：

- **搜外部文章**（需 key）：选 `tavily` 或 `brave`，在设置页填对应 API key。
  - **Tavily** — 面向 AI/RAG 的实时搜索，支持 `topic=general/news/finance` 与 `time_range`，适合按主题找外部文章。
  - **Brave Search** — 独立全网索引，支持网页与新闻搜索。
  - 搜索结果可勾选「导入候选池」：用 URL/title/snippet 建文章并抓全文 enrich（失败回退 snippet）、去重入池，导入后即可在选题筛选 / 作战室处理。
- **按网站找 RSS**（免 key）：输入网站地址，用 **Feedsearch**（`https://feedsearch.dev/api/v1/search?url=...`）找出该站暴露的 RSS/Atom/JSON feed，一键加入来源。

`.env` 相关键（也可在设置页保存，写入后立即生效、返回脱敏）：
```bash
# 外部搜索服务：tavily | brave，留空=停用
SEARCH_PROVIDER=
TAVILY_API_KEY=
BRAVE_SEARCH_API_KEY=
```
未配置 provider/key 时 `/external/search` 返回 400 并提示去设置页配置，不会假装搜索成功。Feedsearch 免 key，但其上游偶尔会被人机校验（Cloudflare）拦截，此时返回明确失败信息，可稍后再试或直接在「来源管理」粘贴 RSS 地址。

重写请求里的风格参数：
```json
{
  "use_style": true,
  "style_top_k": 3,
  "style_min_score": 0.18,
  "structured": { "output_language": "zh" }
}
```
`style_status` 会返回 `matched`、`low_match`、`no_style_samples` 或 `disabled`。只有 `matched` 才会把风格样本放进提示词。

## 说明 / 已知限制
- `config/clients.yaml` 里的商业/财经源**未在沙箱里联网核实**（沙箱网络受限）。
  请在你本机点一次「采集更新」确认；若某源失效，换 URL 即可。
- `local` 后端默认是哈希词向量，已支持中文 token；`RETRIEVAL_MODE=dense / hybrid` 可在本地换成稠密向量（见「检索层」），也可以切 Pinecone。
- 风格库是增强项，不是硬前置；空库或低匹配时会生成无风格草稿。

## 目录
```
app/        采集 / 抓取 / 向量 / 选文 / 改写 / 检测 / 草稿 / API
  self_detector.py   自研检测规则引擎（九维，零依赖）
  fact_check.py      数字事实校验（跨语言按数值比对）
frontend/   React 前端源码（Vite）
web/        前端构建产物（FastAPI 直接服务）
config/     clients.yaml 业务配置
exports/    审定稿导出
```
