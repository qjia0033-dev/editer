"""平台规格数据（只放数据，不放逻辑）。逻辑见 platforms.py。

每个限制都带出处与可信度（调研日期 2026-11-12）：
- hard=True 的限制参与 check()；hard=False 只写进提示词/界面当建议。
- conf：high 官方原文；medium 二手但多源一致；low 查不到官方依据，需要上线前实测。
- 单位 unit：chars=len；cjk_chars=汉字 1、其他 0.5；cjk2=汉字 2、其他 1（淘宝/京东“60 字节/字符”口径）；
  bytes=UTF-8 字节；x_weighted=X 加权（twitter-text v3：中日韩、emoji、• → … 等符号 2，链接 23）；words=词；items=个数。
"""
from __future__ import annotations


def L(field, mx=None, mn=None, unit="chars", conf="medium", url="", rec="", note="",
      hard=True, enforce_min=False):
    return {"field": field, "max": mx, "min": mn, "unit": unit, "confidence": conf,
            "source_url": url, "recommended": rec, "note": note, "hard": hard,
            "enforce_min": enforce_min}


def F(rule, conf, url=""):
    return {"rule": rule, "confidence": conf, "source_url": url}


def S(key, name, category, fields, limits, *, lang="zh", tags_style="hash", contact=False,
      links=False, absolute=False, promo=False, medical=False, my_legal=False, no_emoji=False,
      no_cjk_body=False, bad_chars=None, contact_skip=(), hook_chars=0, body_target=(0, 0),
      style=(), forbid=(), publish=""):
    return {
        "key": key, "name": name, "category": category, "fields": list(fields),
        "limits": list(limits), "lang_default": lang, "tags_style": tags_style,
        "forbid_contact": contact, "forbid_links": links, "forbid_absolute": absolute,
        "forbid_promo": promo, "forbid_medical": medical, "forbid_my_legal": my_legal,
        "no_emoji": no_emoji, "no_cjk_body": no_cjk_body, "bad_chars": bad_chars or {},
        "contact_skip": tuple(contact_skip), "hook_chars": hook_chars,
        "body_target": body_target, "style": list(style), "forbid_rules": list(forbid),
        "publish": publish,
    }


# 马来西亚通用法规禁忌（社交/电商平台共用）
MY_MAB = F("马来西亚：保健品/药品/医疗服务广告要有药物广告委员会（MAB）批准并标 KKLIU 编号；不能写『治愈』『根治』等疗效", "high",
           "https://pharmacy.moh.gov.my/sites/default/files/document-upload/15.5.2025-mab-policy-and-decision-services.pdf")
MY_HALAL = F("马来西亚：没有 JAKIM/州宗教局认证不能写『Halal』『清真』或用清真标志", "high",
             "https://www.kpdn.gov.my/en/component/content/article/827-trade-description?catid=20")
MY_TDA = F("马来西亚 Trade Descriptions Act 2011 / 消费者保护法 1999：禁止虚假或误导性价格、折扣、产地、功效说法", "high",
           "https://www.kpdn.gov.my/images/2024/awam/akta/ttpm/Act%20599.pdf")
CN_ABS = F("《广告法》第九条第三项：不能用『国家级』『最高级』『最佳』及第一、顶级、最便宜、100%、全网最低等绝对化用语", "high",
           "https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/ggjgs/art/2023/art_64279265c896452f8f638f2de12b8003.html")
CN_MED = F("《广告法》第十七条：普通商品不能涉及疾病治疗功能，不能用治疗、消炎、降血压、根治等医疗用语", "high",
           "https://www.wipo.int/wipolex/zh/text/370802")
CN_AD = F("带购物链接的种草/测评要显著标明『广告』（《互联网广告管理办法》2023-05-01 起施行）", "medium",
          "https://zh.wikisource.org/wiki/%E4%BA%92%E8%81%94%E7%BD%91%E5%B9%BF%E5%91%8A%E7%AE%A1%E7%90%86%E5%8A%9E%E6%B3%95")
ZH_ECOM_STYLE_NOTE = "马来西亚商家做跨境时，要写清产地、发货地、时效和税费，避免描述不符"

_FB = "https://developers.facebook.com/docs/pages-api/posts/"
_META_DEMOTE = "https://transparency.meta.com/features/approach-to-ranking/types-of-content-we-demote/"
_YT_DESC = "https://support.google.com/youtube/answer/57404?hl=en"
_YT_TAG = "https://support.google.com/youtube/answer/6390658?hl=en"
_YT_API = "https://developers.google.com/youtube/v3/docs/videos"
_DOUYIN_API = "https://developer.open-douyin.com/docs/resource/zh-CN/dop/develop/openapi/video-management/douyin/create-video/video-create"
_SAU = "https://raw.githubusercontent.com/dreammis/social-auto-upload/main/uploader/"
_WX_DRAFT = "https://developers.weixin.qq.com/doc/subscription/api/draftbox/draftmanage/api_draft_add.html"
_SHOPEE_PDF = "https://cdngarenanow-a.akamaihd.net/shopee/seller/seller_cms/f92e0cabf4fe7ed588e80c6988c90932/%5BMY%5D%20Shopee%20Uni%20Basic%20-%20ENG.pdf"
_SHOPEE_VIOL = "https://cdngarenanow-a.akamaihd.net/shopee/seller/seller_cms/36dc0889da6953d419c5e63c65b16853/Listing%20violations%20guide.pdf"
_TTS_CREATE = "https://partner.tiktokshop.com/docv2/page/create-product-202309"
_TB_ITEM = "https://github.com/bububa/opentaobao/blob/main/model/tbitem/Item.go"
_JD_RULE = "https://rule.jd.com/b/rule/ruleDetail.action?ruleId=1088351010591739904&btype=11"
_PDD_API = "https://open.pinduoduo.com/application/document/browse?idStr=EF2DB30A2A9C8FD7"
_DS_GUIDE = "https://school.jinritemai.com/doudian/web/articlev0/101669"

_MY_SOCIAL_FORBID = [MY_MAB, MY_HALAL]

SPECS: list[dict] = [
    # ===================== 原有 4 个（key 不变） =====================
    S("wechat", "微信公众号文章", "article", ["title", "digest", "body"], [
        L("title", 32, unit="cjk_chars", conf="high", url=_WX_DRAFT, rec="14–26 字，过长会被信息流截断",
          note="调研修正：原值 64。官方草稿接口写『title 总长度不超过 32 个字』；后台编辑器计数器可到 64（经验，无官方页面）。取 32，手动粘贴和走接口都不会被拦"),
        L("digest", 120, unit="cjk_chars", conf="high", url=_WX_DRAFT, rec="40–60 字，作为分享卡片钩子；不填默认抓正文前 54 字"),
        L("body", 20000, conf="high", url=_WX_DRAFT, rec="1500–3000 字",
          note="正文支持 HTML，须少于 2 万字符、1MB；图片须先传到微信，外链图片会被过滤"),
    ], absolute=True, medical=True, body_target=(800, 2500), style=[
        "开头直接给读者能拿走的东西（结论、做法或数字），不铺垫；开头 3 行交代这篇能帮读者什么",
        "3-5 个小标题，用 ## 标记，小标题说具体内容，不写“背景/总结”这类空标题",
        "段落要短，一段 2-4 句，适合手机阅读",
        "结尾不要空洞升华，停在最后一个有用的信息或下一步动作上，可用一句话引导（在看、留言、阅读原文）",
        "公众号正文外链不可点，尽量不放链接；联系方式可以保留",
        "digest（摘要）单独写一句钩子，不要复制正文开头",
    ], forbid=[CN_ABS, CN_MED, CN_AD,
               F("不要诱导分享/关注（『转发朋友圈才能领』）；正文不能放外部可点击链接，『阅读原文』可放一个外链", "medium", _WX_DRAFT)],
      publish="有：草稿箱 draft/add + 发布 freepublish/submit；需 access_token 和 IP 白名单，未认证/个人号可能无权限（2026-11-12 查）"),

    S("xiaohongshu", "小红书笔记", "social", ["title", "body", "hashtags"], [
        L("title", 20, conf="medium", url=_SAU + "xiaohongshu_uploader/main.py", rec="14–18 字，给 emoji 留余量",
          note="创作服务平台标题框 20 字，emoji 和标点都算；无官方公开页面"),
        L("body", 1000, conf="medium", url="https://smithery.ai/skills/byheaven/xhs-publisher", rec="300–600 字",
          note="#话题、空格、换行都计入；第三方建议 950 以内留余量"),
        L("hashtags", 5, 3, unit="items", conf="low", url=_SAU + "xiaohongshu_uploader/main.py", rec="3–5 个，最多 10 个",
          enforce_min=True,
          note="按产品既有口径保留 3–5 个（推荐值）。调研：平台侧硬上限疑似 10 个，仅来自开源工具注释，未核实"),
    ], contact=True, links=True, absolute=True, medical=True, body_target=(300, 800), style=[
        "第一人称、口语，像编辑在跟朋友分享信息；不要编造个人亲身经历",
        "标题用「人群/场景 + 结果 + 情绪词」，可加 1–2 个 emoji",
        "写具体场景和细节，少讲道理；多分点、清单，适合收藏",
        "可少量 emoji，全文不超过 5 个",
        "分短段，一段 1-3 句，段间空行",
        "不要硬广口吻，不要“姐妹们冲”这类套话",
        "不写任何联系方式、站外导流、链接、二维码；可以写店铺地址，不能留联系方式",
        "话题标签 3-5 个，写成 #话题，放在 hashtags 字段，不要写进正文；马来西亚内容可带地名标签",
    ], forbid=[
        F("不能放联系方式（微信号、手机号、二维码、谐音拆字微信）、外链、『私信领取』；逐级处罚：警告→限流禁言 7 天→30 天", "medium", "https://www.woshipm.com/share/6285593.html"),
        CN_ABS, CN_MED,
        F("商业合作笔记要走蒲公英报备；虚假种草、代写、虚假测评是治理对象", "medium", "https://www.digitaling.com/articles/1312380.html"),
        F("不要写竞品品牌名，不要拉踩对比", "medium", CN_ABS["source_url"]),
    ], publish="没找到面向普通商家号的公开发布接口；开放平台面向电商/营销且需企业认证；第三方工具是模拟浏览器（2026-11-12 查）"),

    S("website", "官网博客", "article", ["title", "digest", "body"], [
        L("title", 60, conf="high", rec="含读者会搜的关键词", note="自定义经验值（非调研平台）"),
        L("digest", 150, conf="high", rec="meta description", note="自定义经验值"),
        L("body", 20000, conf="high", rec="600–1500 字", note="自定义经验值"),
    ], body_target=(600, 1500), style=[
        "搜索友好的清楚标题：把读者会搜的关键词放进标题，不玩悬念",
        "用 ## 小标题分段",
        "先结论后细节，第一段就把结论说完",
        "专业克制，不夸张，不喊口号",
        "另给一段 150 字以内的 meta description（digest）",
    ], publish="自有站点，不适用"),

    S("linkedin", "LinkedIn 帖子", "social", ["body", "hashtags"], [
        L("body", 3000, conf="high", url="https://www.linkedin.com/help/learning/answer/a528176", rec="中文 150–600 字；前 2–3 行在『…更多』之前",
          note="官方：Posts can contain up to 3,000 characters，hashtag 算在内；超出 API 报 FIELD_LENGTH_TOO_LONG"),
        L("hashtags", 5, 3, unit="items", conf="low", url="https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/posts-api",
          rec="3–5 个", enforce_min=True,
          note="官方没有 hashtag 数量规定，3–5 只是流传建议；按产品既有口径保留 3–5"),
    ], lang="en", hook_chars=210, my_legal=True, body_target=(600, 1800), style=[
        "专业但说人话：讲经验、数据、教训，不是硬广；第一人称或公司口吻，不装腔",
        "前 210 个字符必须是钩子：折叠后只显示这一段，要让人想点“展开”",
        "短段落，一行一个意思，段间空行；可用 • 或数字列要点",
        "不需要标题，title 留空字符串",
        "结尾抛一个行业问题邀请讨论；话题标签 3-5 个，写成 #Topic，放在 hashtags 字段",
        "马来西亚 B2B 读者多用英文",
    ], forbid=[F("互动诱饵、刷 hashtag、与职业无关的标题党", "low", "https://www.linkedin.com/legal/professional-community-policies"), MY_MAB],
      publish="有：Posts API，个人 w_member_social / 公司主页 w_organization_social（需管理员角色）（2026-11-12 查）"),

    # ===================== 社交 =====================
    S("facebook", "Facebook 帖子", "social", ["body", "hashtags"], [
        L("body", 63206, conf="medium", url="https://www.digitaltrends.com/mobile/facebook-increases-limit-for-status-updates-to-63206-characters/",
          rec="中文 80–300 字；前 1–3 行（约 40–80 字）放钩子，后面折叠成『查看更多』",
          note="63,206 来自 2011 年报道+口头确认；Meta 现行文档未写长度上限，当非官方硬上限。折叠位置无官方出处，只当建议"),
        L("hashtags", 3, 0, unit="items", conf="low", url="https://metricool.com/blog/how-many-hashtags-to-use/", rec="0–3 个", hard=False,
          note="Facebook 没有官方 hashtag 上限，3 只是实践建议（原引用的 Meta Transparency 页没提 hashtag，已不采用）"),
    ], my_legal=True, style=[
        "第一行就是钩子：痛点、反问或数字，别用『大家好』开头",
        "短段落，每段 1–2 句，中间空行；手机上不要一大坨字",
        "emoji 当项目符号用（✅📍⏰），一段最多 1–2 个",
        "写清楚门店位置/营业时间/怎么下单，马来西亚本地读者常看这些",
        "结尾一句行动号召（私信、点链接、来店），不要逼人点赞分享",
        "可中英或中马夹杂（RM、Jalan 名），但主体用中文",
    ], forbid=[
        F("互动诱饵（『点赞就…』『留言 1 抽奖』『分享给 3 个朋友』『@好友』），Meta 会降权", "high", _META_DEMOTE),
        F("标题党/夸大点击诱饵，会被降权", "high", _META_DEMOTE),
        *_MY_SOCIAL_FORBID, MY_TDA,
        F("与第三方合作的内容要用『品牌合作内容（Paid partnership）』标签", "medium", "https://www.facebook.com/business/help/221149188908254"),
    ], publish="有：Graph API Page /feed，Page token + pages_manage_posts，且在主页有 CREATE_CONTENT 任务（2026-11-12 查）"),

    S("instagram", "Instagram 帖子文案", "social", ["body", "hashtags"], [
        L("body", 2200, conf="medium", url="https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media",
          rec="前约 125 字符（40–60 个中文字）在『更多』前，钩子放这里",
          note="官方 API：caption 最多 2200 字符，hashtag 也算在内。125 折叠位置无官方出处，只当参考"),
        L("hashtags", 5, 0, unit="items", conf="medium", url="https://www.socialmediatoday.com/news/instagram-implements-new-limits-on-hashtag-use/808309/",
          rec="3–5 个，具体且相关",
          note="2025-12 Instagram 官方 @creators 宣布逐步改为 5 个；Graph API 文档仍写 30。按 5 算最安全（含评论里的 tag）"),
        L("mentions", 20, unit="items", conf="high", url="https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media", hard=False),
    ], links=True, my_legal=True, style=[
        "第一句（折叠前）必须抓人：结果、反差或一个问题",
        "正文像跟朋友聊天，短句，每 2–3 句空一行",
        "emoji 适度，做分段标记，不要每句都塞",
        "hashtag 放最后，3–5 个，混合大词和本地词（如 #吉隆坡美食 #KLfood）",
        "结尾行动号召：收藏、私信、点主页链接（文案里的链接不可点，不要放链接）",
        "配图说的事文案不要重复，补充背景和细节",
    ], forbid=[
        F("超过 5 个 hashtag；不相关的热门/被封禁标签", "medium", "https://www.socialmediatoday.com/news/instagram-implements-new-limits-on-hashtag-use/808309/"),
        F("文案里放可点击外链没用，引导写『点主页链接』", "high", "https://help.instagram.com/"),
        F("互动诱饵（『@3 个朋友』『留言 YES』），Meta 会降权", "medium", _META_DEMOTE),
        *_MY_SOCIAL_FORBID,
        F("品牌合作要打『Paid partnership』标签", "medium", "https://www.facebook.com/business/help/221149188908254"),
    ], publish="有：Instagram Graph API 内容发布，仅专业账号；24 小时最多 100 条（同页另写 50 条，文档自相矛盾）（2026-11-12 查）"),

    S("tiktok", "TikTok 视频文案", "video", ["body", "hashtags"], [
        L("body", 2200, conf="high", url="https://developers.tiktok.com/doc/content-posting-api-reference-direct-post", rec="中文 50–150 字；最前面一句约 15–25 字最重要",
          note="官方 API：post_info.title 最多 2200 UTF-16 runes，hashtag 和 @ 算在内。App 内疑似可到 4000（仅第三方），工具按 2200 最安全"),
        L("body_in_app", 4000, conf="low", url="https://onlinemarketing.de/social-media-marketing/tiktok-captions-limit-4000-zeichen", hard=False,
          note="App 内上限，多家第三方称 4000，无官方页面；只当软参考"),
        L("photo_title", 90, conf="high", url="https://developers.tiktok.com/doc/content-posting-api-reference-photo-post", hard=False,
          note="图文帖标题 90；图文帖 description 最多 4000"),
        L("hashtags", 5, 0, unit="items", conf="medium", url="https://planoly.com/blog/tiktok-5-hashtag-limit", rec="3–5 个", hard=False,
          note="MediaPost/Planoly 报道 App 已限 5 个 hashtag（2025 底起），无官方公告；API 文档无数量上限"),
    ], contact=True, links=True, my_legal=True, style=[
        "文案配合视频，不是复述；第一句给看下去的理由",
        "口语化、短，像弹幕不像广告",
        "放 2–3 个搜索关键词（TikTok 被当搜索引擎用），自然嵌进句子",
        "hashtag 3–5 个放最后，一个大类 + 一两个本地/细分",
        "结尾一个问题引导评论，比『点赞关注』效果好",
        "emoji 少量，用来断句",
    ], forbid=[
        F("商业内容必须打开『内容披露』开关，否则算违规，反复违规限制发帖或封号", "high", "https://www.tiktok.com/community-guidelines/en/accounts-features"),
        F("有 TikTok Shop 的市场（含马来西亚）引导站外购买会降可见度；别留 WhatsApp/电话/外部商城链接", "medium", "https://www.tiktok.com/community-guidelines/en/accounts-features"),
        F("违规链接会被删除，多次违规暂停发链接", "high", "https://www.tiktok.com/community-guidelines/en/accounts-features"),
        *_MY_SOCIAL_FORBID,
        F("假互动、刷量话术（『互关』『求赞』）会被当垃圾内容", "medium", "https://www.tiktok.com/community-guidelines/en/accounts-features"),
    ], publish="有：Content Posting API（Direct Post）；未过审的应用只能发私密可见；每 token 每分钟 6 次（2026-11-12 查）"),

    S("youtube", "YouTube 视频标题+描述", "video", ["title", "body", "hashtags"], [
        L("title", 100, conf="high", url=_YT_DESC, rec="中文 20–35 字；关键词放前面", note="官方：100 characters；API 同为 100，且不能含 < >"),
        L("body", 5000, conf="high", url=_YT_DESC, rec="前 2–3 行（约 100–150 字符）在『更多』前，放核心信息和链接",
          note="帮助中心写 5000 字符"),
        L("description_api", 5000, unit="bytes", conf="high", url=_YT_API, hard=False, rec="走 API 发布时中文描述 1600 字以内",
          note="Data API 按 UTF-8 字节算：中文 3 字节/字，纯中文约 1666 字；与帮助中心口径不一致"),
        L("hashtags", 60, 0, unit="items", conf="high", url=_YT_TAG, rec="3–5 个；只有前 3 个显示在标题上方",
          note="超过 60 个，YouTube 忽略全部 hashtag"),
        L("tags", 500, conf="high", url=_YT_API, hard=False, note="后台『标签』字段合计 500 字符，逗号算在内"),
    ], bad_chars={"title": "<>", "body": "<>"}, my_legal=True, style=[
        "标题：关键词 + 好处/结果，别用全大写和三个感叹号",
        "标题可中英双语（中文在前），方便中英文搜索",
        "描述第一段 1–2 句说清视频讲什么，再放链接（官网/店铺）",
        "长视频可加时间轴章节（00:00 开场）",
        "hashtag 放描述末尾 3 个左右，前 3 个会显示在标题上方",
        "结尾加订阅/评论引导，一句就够",
    ], forbid=[
        F("标题和描述里不能有 < >（API 会拒绝）", "high", _YT_API),
        F("超过 60 个 hashtag、无关 hashtag、hashtag 里带空格", "high", _YT_TAG),
        F("描述里堆关键词或重复句子属于垃圾内容政策", "high", _YT_TAG),
        F("标题/缩略图与内容不符的误导性元数据", "high", "https://support.google.com/youtube/answer/2801973"),
        F("付费推广/植入要在上传时勾选『包含付费推广』", "medium", "https://support.google.com/youtube/answer/154235"),
        *_MY_SOCIAL_FORBID,
    ], publish="有：videos.insert，每次 1 单位，每天约 100 次调用；未验证项目上传不再强制私密（2026-11-12 查）"),

    S("youtube_shorts", "YouTube Shorts 短视频", "video", ["title", "body", "hashtags"], [
        L("title", 100, conf="high", url=_YT_DESC, rec="中文 10–20 字；Shorts 里标题只露一两行", note="与普通视频同一字段"),
        L("body", 5000, conf="high", url=_YT_DESC, rec="1–3 句即可，观众很少展开", note="官方没单独给 Shorts 上限；API 按 5000 字节（中文约 1666 字）"),
        L("hashtags", 60, 0, unit="items", conf="high", url=_YT_TAG, rec="2–3 个，可含 #Shorts", note="60 是失效阈值，不是推荐值"),
    ], bad_chars={"title": "<>", "body": "<>"}, my_legal=True, style=[
        "标题像一句弹幕：短、口语、有悬念或结果",
        "不要在标题里塞一串 hashtag，1 个 #Shorts 足够",
        "描述一两句补充 + 链接，别写长文",
        "跟 TikTok 文案可以同一思路，但要单独改写，不要原封搬",
    ], forbid=[F("标题/描述不能有 < >；超过 60 个 hashtag 全部失效", "high", _YT_API),
               F("误导性标题、与内容无关的 hashtag", "high", _YT_TAG), MY_MAB, MY_HALAL],
      publish="有：同 videos.insert，竖屏 ≤3 分钟自动识别为 Shorts（2026-11-12 查）"),

    S("x", "X（推特）帖子", "social", ["body", "hashtags"], [
        L("body", 280, unit="x_weighted", conf="high", url="https://docs.x.com/fundamentals/counting-characters",
          rec="中文 60–120 字，留位置给链接（算 23）和 hashtag",
          note="按加权计：英文/ASCII 标点 1，中日韩字符、emoji 和 • → … 等符号 2，链接固定 23。免费账号 280；Premium 长帖可到 25000（不按此写）"),
        L("body_cjk", 140, unit="cjk_chars", conf="high", url="https://docs.x.com/fundamentals/counting-characters", hard=False, note="纯中文约 140 字"),
        L("hashtags", 2, 0, unit="items", conf="medium", url="https://help.x.com/en/using-x/how-to-use-hashtags", rec="1–2 个", hard=False,
          note="帮助中心建议不超过 2 个，不是硬限制（本次抓取 403，靠搜索摘要）"),
    ], my_legal=True, style=[
        "一条只说一件事，第一句就是重点",
        "中文很占字数（每字算 2），要比其他平台写得更精简",
        "语气偏观点/资讯，可带一点幽默",
        "链接放最后；hashtag 0–2 个，可直接嵌在句子里",
        "长内容拆成串推（thread），每条都能单独看懂",
    ], forbid=[
        F("超过 280 加权字符（中文按 2）发不出去", "high", "https://docs.x.com/fundamentals/counting-characters"),
        F("hashtag 刷屏、蹭无关热门标签", "medium", "https://help.x.com/en/using-x/how-to-use-hashtags"),
        F("多账号/自动化发重复或近似内容（X 自动化规则禁止）", "medium", "https://help.x.com/en/rules-and-policies/x-automation"),
        MY_MAB, MY_HALAL,
    ], publish="有但收费：X API v2 按量付费，每条 US$0.015、带链接 US$0.20，需预充值；发帖用 OAuth 1.0a 的 Access Token/Secret（2026-11-12 查）"),

    S("threads", "Threads 帖子", "social", ["body", "hashtags"], [
        L("body", 500, conf="high", url="https://developers.facebook.com/docs/threads/posts/", rec="中文 50–200 字，像聊天不像公告",
          note="官方文字帖 500 字符，emoji 按 UTF-8 字节算；另有『文字附件』可附 10000 字长文"),
        L("hashtags", 1, 0, unit="items", conf="high", url="https://developers.facebook.com/docs/threads/posts/", note="每帖只有 1 个话题标签，多写的不生效"),
        L("links", 5, unit="items", conf="high", url="https://developers.facebook.com/docs/threads/posts/", note="每帖最多 5 个不同链接；超出 API 报 THREADS_API__LINK_LIMIT_EXCEEDED"),
    ], my_legal=True, style=[
        "像发朋友圈/聊天：第一人称、口语、有观点",
        "开头抛一个问题或小故事，引人回复",
        "硬广味要淡，先给价值再提产品",
        "只放 1 个话题标签，选最贴近的那个",
        "结尾用提问收尾，鼓励回复（回复比点赞更重要）",
    ], forbid=[
        F("多于 1 个话题标签（多写的不生效）", "high", "https://developers.facebook.com/docs/threads/posts/"),
        F("超过 5 个链接（API 发布失败）", "high", "https://developers.facebook.com/docs/threads/posts/"),
        F("互动诱饵（Meta 通用降权规则）", "medium", _META_DEMOTE), MY_MAB, MY_HALAL,
    ], publish="有：Threads API，每账号 24 小时最多 250 条（轮播算 1 条）（2026-11-12 查）"),

    # ===================== 国内短视频 / 社交 =====================
    S("douyin", "抖音视频", "video", ["title", "body", "hashtags"], [
        L("title", 30, conf="medium", url=_SAU + "douyin_uploader/main.py", rec="15–25 字，信息前置",
          note="网页创作者中心『作品标题』单独输入框；30 来自开源工具 title[:30] 截断，官方无公开数字，上线前实测。图文作品标题 20 字"),
        L("body", 1000, conf="high", url=_DOUYIN_API, rec="100–300 字；前 30 字放钩子和关键信息",
          note="开放平台 text 字段『总字数不能超过 1000』（错误码 2100005），描述、#话题、@昵称全部计入"),
        L("hashtags", 5, 0, unit="items", conf="low", url=_DOUYIN_API, rec="3–5 个：行业词+细分词+热门词+品牌词", hard=False,
          note="没有官方话题数量上限；5 只是建议（TikTok 的 5 个上限不能套用到抖音）"),
    ], contact=True, contact_skip=("抖音",), links=True, absolute=True, medical=True, no_emoji=False, style=[
        "标题和描述分开写：标题 15–25 字直接点看点或痛点；描述第一句是钩子（全屏只露一两行）",
        "口语化、短句，像在跟人说话；可加 1–3 个 emoji 断句，不堆",
        "话题用「#词」写在描述末尾，3–5 个，搭配行业大词、细分词和品牌词",
        "结尾一个互动引导（『你们觉得呢？评论区说』）；不写「私信」「加微信」",
        "带货内容挂购物车；文案不写价格承诺和「最低价」，优惠写『限时活动价，以页面为准』",
        "马来西亚商家面向中国用户时用简体字和大陆说法，货币标明 RM 或人民币",
    ], forbid=[
        CN_ABS, CN_MED, CN_AD,
        F("不要放微信号、手机号、二维码、外链，不写『私信加V』；财经、医疗类目一律禁止站外引流", "medium", "https://www.ithome.com/0/533/336.htm"),
        F("开放平台发布时话题名不能有强制导流嫌疑", "high", _DOUYIN_API),
        F("没有资质不能发财经专业内容或推荐理财/承诺收益（《抖音社区财经行业公约（试行）》2025-12）", "medium", "https://finance.sina.com.cn/tech/digi/2025-12-16/doc-inhaymzi3266679.shtml"),
        F("不写竞品品牌名，不做贬低性对比", "medium", CN_ABS["source_url"]),
    ], publish="有官方接口但普通商家用不上：『创建抖音视频』需在控制台申请 video.create.bind 并用户授权，实际靠手动发布或分享 SDK（2026-11-12 查）"),

    S("weibo", "微博（普通微博）", "social", ["body", "hashtags"], [
        L("body", 5000, unit="cjk_chars", conf="high", url="https://kefu.weibo.com/faqdetail?id=21510", rec="140–300 字；核心信息放前 140 字",
          note="客服 FAQ（2024-09）：最多 5000 汉字；转发 500、评论 140。2016 年旧报道的 2000 字是旧规则；开放平台 share 接口仍限 140 汉字"),
        L("body_feed_preview", 140, unit="cjk_chars", conf="low", url="https://www.36kr.com/p/1721016827905", hard=False,
          note="只是 API 截断点，App/网页信息流折叠位置无官方说法，当经验做法"),
        L("hashtags", 3, 0, unit="items", conf="low", url="https://open.weibo.com/wiki/2/statuses/share", rec="1–3 个，用 #话题词# 双井号", hard=False,
          note="无官方数量上限；格式前后各一个 #；通过 share 接口发的微博不能带话题"),
    ], tags_style="double", absolute=True, medical=True, style=[
        "第一句就是结论或爆点，信息流里前 140 字之后会折叠",
        "话题用 #话题词# 双井号，可放句中或开头",
        "适合短平快加配图；长文单独发『头条文章』，再用普通微博转发导读",
        "语气比公众号随意，适合抽奖、转发互动",
        "每段一两句，emoji 适量分段",
        "马来西亚商家面向大陆用户用简体中文，价格写清币种",
    ], forbid=[
        CN_ABS, CN_MED, CN_AD,
        F("用 statuses/share 接口发博：正文 ≤140 汉字、不能带 #话题#、必须带安全域名链接", "high", "https://open.weibo.com/wiki/2/statuses/share"),
        F("不要用无关热搜话题硬蹭、刷屏或批量发重复营销博文", "low", "https://kefu.weibo.com/faqclassifylist?id=2793&typename=%E5%8A%9F%E8%83%BD%E4%BD%BF%E7%94%A8"),
    ], publish="有开放平台 statuses/share，但仅 140 汉字、不能带话题、需安全域名链接，普通商家基本手动发（2026-11-12 查）"),

    S("weibo_article", "微博头条文章（长文）", "article", ["title", "digest", "body"], [
        L("title", 32, unit="cjk_chars", conf="low", url="https://www.weiq.com/owner/ownerhelp/noteToutiao/ownerid/13618.html", rec="15–25 字",
          note="仅 WEIQ（新浪旗下投放平台）一处来源，官方 FAQ 没写标题上限；该页正文规则已与官方不一致，需实测"),
        L("digest", 44, unit="cjk_chars", conf="low", url="https://www.weiq.com/owner/ownerhelp/noteToutiao/ownerid/13618.html", rec="30–44 字，一句话说清文章讲什么",
          note="导语选填；仅 WEIQ 一处来源"),
        L("body", 100000, unit="cjk_chars", conf="high", url="https://kefu.weibo.com/faqdetail?id=21488", rec="1000–3000 字",
          note="客服 FAQ（2024-11）：头条文章字数上限 10 万字；WEIQ 写的 2000 字是旧规则"),
    ], absolute=True, medical=True, style=[
        "标题写清楚利益点或问题，不要做标题党",
        "导语一句话概括全文，会出现在信息流卡片上",
        "正文用小标题分段，配图穿插；封面建议 1000×562px",
        "发完后用一条普通微博加话题转发，引导阅读",
    ], forbid=[CN_ABS, CN_MED, CN_AD], publish="没找到面向普通账号的发布接口，只能网页/App 手动发布（2026-11-12 查）"),

    S("wechat_channels", "微信视频号", "video", ["title", "body", "hashtags"], [
        L("title", 16, 6, unit="chars", conf="low", url=_SAU + "tencent_uploader/main.py", rec="8–14 字，少用标点", hard=False,
          note="指『短标题』（选填）：6–16 字，来自开源工具注释，无官方页面；该工具只保留字母数字和《》“”:+?%° 这些符号。当软限制"),
        L("body", 1000, conf="medium", url="https://baijiahao.baidu.com/s?id=1774344332599904038", rec="50–150 字；全屏只显示前两行，重点放开头",
          note="多家第三方一致写 1000 字，话题和 @ 计入；无微信官方页面。旧说法『长视频描述 100 字』疑似过时，未核实"),
        L("hashtags", 3, 0, unit="items", conf="low", url="https://www.growthhk.cn/mcn/34871.html", rec="1–3 个", hard=False,
          note="查不到任何数量上限（搜到的『5 个』是 TikTok/Instagram 的）；只作建议"),
    ], absolute=True, medical=True, style=[
        "视频号靠熟人社交推荐，文案像朋友圈分享，真诚、实在，少用网感太重的梗",
        "描述第一行就是看点，全屏只显示两行",
        "title 写短标题 8–14 字（『产品/场景 + 好处』），不带标点，适合进搜索",
        "话题 1–3 个，放在描述末尾",
        "引导点『推荐』（大拇指）或转发给朋友，比引导点赞有效",
        "可挂公众号文章、视频号小店，文案提示『点下方链接』，不写外部网址",
    ], forbid=[
        CN_ABS, CN_MED,
        F("不要引流到微信生态以外（淘宝链接、抖音号、外部网址、外部二维码）；诱导分享/关注话术也不要", "low", "https://www.growthhk.cn/mcn/34871.html"),
        CN_AD,
    ], publish="没找到面向普通账号的官方发布接口，只能 App 或视频号助手手动发；第三方工具是模拟浏览器（2026-11-12 查）"),

    S("bilibili", "B站视频", "video", ["title", "body", "hashtags"], [
        L("title", 79, conf="medium", url="https://bilibili.apifox.cn/api-23706538", rec="20–40 字；首页卡片约显示 30 字，关键词放前",
          note="开放平台文档镜像写『长度小于 80』，严格是 ≤79；官方站 JS 渲染读不到。短时间内标题不能重复"),
        L("body", 249, conf="medium", url="https://bilibili.apifox.cn/api-23706538", rec="100–250 字；长内容放动态/专栏，简介放时间轴",
          note="接口 desc『小于 250』取 ≤249；部分分区网页投稿可到 2000 字，未找到官方依据"),
        L("hashtags", 10, 0, unit="items", conf="low", url="https://jas000n.github.io/jekyll/2023-02-08-biliup.html", rec="5–10 个，不带 #", hard=False,
          note="接口 tag 英文逗号分隔总长 <200；个数 10–12 说法冲突，无官方页面。B 站标签不写 # 号"),
    ], tags_style="plain", absolute=True, medical=True, style=[
        "B 站用户反感硬广：先讲干货或故事，再自然带出产品，被说『恰饭恰得好』是正面评价",
        "标题可用【】标出系列/类型，如【开箱】【测评】，关键词放前面",
        "简介写一两句内容概述，加时间轴（00:00 开头 01:23 实测），长视频尤其要有",
        "标签 5–10 个，不带 #；分区要选对",
        "结尾求三连是常见说法，但不要用诱导抽奖绑定三连",
        "马来西亚商家可把本地视角当卖点（『大马人实测』），用简体中文和大陆网络用语",
    ], forbid=[
        CN_ABS, CN_MED,
        F("商业推广（恰饭）要走花火平台报备并标注广告；附购物链接的测评要标『广告』", "medium", "https://www.36kr.com/p/790646059818881"),
        F("标题、简介、标签、封面、分区任一项违规都会被打回：标题党、标签与内容无关、蹭无关热门", "medium", "https://www.bilibili.com/read/cv4714795/"),
        F("简介里不要放微信号、QQ 群等联系方式或引流链接", "low", "https://bilibili.apifox.cn/api-23706538"),
    ], publish="有：开放平台稿件提交 arcopen/fn/archive/add-by-utoken，需开发者接入+UP 主授权；非正式会员每天最多 5 稿（2026-11-12 查）"),

    # ===================== 电商 =====================
    S("shopee_my", "Shopee 商品（马来西亚）", "ecommerce", ["title", "body", "hashtags"], [
        L("title", 120, 10, conf="medium", url=_SHOPEE_PDF, rec="60–100 字符；品牌 + 商品名 + 型号/规格 + [促销词]",
          note="官方 MY 卖家课件原文『A character limit of 120』，且不用 emoji。最少 10 无官方出处（SG 对接文档写 20），不强制；通用教程写的 150 与官方课件矛盾，不采用"),
        L("body", 3000, 50, conf="low", url=_SHOPEE_PDF, rec="300–1500 字符；纯文本分段，写尺寸、颜色、材质、包装内容", enforce_min=True,
          note="最少 50 字符/15 词有官方课件依据；上限 3000 只有二手来源（Scribd、台湾开店指南），OneCart 写 5000，冲突。取保守 3000。描述不支持 HTML"),
        L("hashtags", 18, 0, unit="items", conf="low", url="https://flybear.com.my/shopee-hastags-boost-sales/", rec="3–8 个，放描述末尾", hard=False,
          note="无官方上限；二手来源 18 或 20，保守建议 3–10 个"),
    ], lang="en", contact=True, links=True, promo=True, my_legal=True, no_emoji=True, style=[
        "标题按官方公式：品牌 + 商品名 + 型号/规格 + [促销词]；最重要的词放前 40 字符；不用 emoji、不全大写",
        "写给马来西亚买家用简单英文；华人客群可在英文后补中文",
        "CPETTR 2024 要求标题/描述有马来文版本，KPDN 2025-06 暂缓执行；稳妥做法是英文为主，加马来文关键词",
        "描述用短段落加「•」列表：卖点 → 规格（尺寸/颜色/材质/重量）→ 包装内容 → 使用方法 → 保修与售后",
        "描述是纯文本，不能用 HTML，emoji 少用，只作分隔",
        "#标签放描述最后，挑真实相关的品类词和场景词，不放别人的品牌",
    ], forbid=[
        F("描述和图片里不能出现站外联系方式或引流（WhatsApp、LINE、Facebook、电话、外部网址）", "high", _SHOPEE_VIOL),
        F("关键词/品牌堆砌：标题里放多个或不相关品牌，或借比较带出竞品词", "high", _SHOPEE_VIOL),
        F("不能把商品页当广告位（招聘、服务、公司宣传），不能换品保留销量评价", "high", _SHOPEE_VIOL),
        F("虚假折扣：先抬高原价再打折", "high", _SHOPEE_VIOL),
        F("标题不用 emoji，不全大写，不堆感叹号", "medium", _SHOPEE_PDF),
        F("15 天免费退货政策后，不能写『no return no refund / 不退不换 / Tiada pemulangan』", "medium", "https://www.bigseller.pro/blog/articleDetails/4205/shopee-malaysia-listing-guidelines.htm"),
        F("食品类不能写医疗功效；不能卖标签错误的商品", "high", "https://help.shopee.com.my/portal/article/77220"),
        MY_MAB, MY_TDA, MY_HALAL,
    ], publish="有：Shopee Open Platform v2.product.add_item，需自研或授权 ISV 接入（文档页需登录，未直接读到）"),

    S("lazada_my", "Lazada 商品（马来西亚）", "ecommerce", ["title", "bullets", "body"], [
        L("title", 255, 2, conf="medium", url="https://community.lazada.com.my/article/inappropriate-and-misleading-content-policy-886600-hc", rec="60–100 字符：品牌 + 商品名 + 关键属性",
          note="硬限制来自旧版 API 文档『2 to 255 characters』；60–100 是经验建议"),
        L("bullets", 6, unit="items", conf="low", url="https://lazada-sellercenter.readme.io/docs/createproduct", rec="3–6 条 Highlights", hard=False,
          note="即 short_description，官方只写 Mandatory，无长度上限；图片和网址会被过滤。条数是我们的建议"),
        L("bullets_each", 100, conf="low", url="https://lazada-sellercenter.readme.io/docs/createproduct", rec="每条 ≤100 字符", hard=False),
        L("body", 25000, 6, conf="medium", url="https://lazada-sellercenter.readme.io/docs/createproduct", rec="500–2000 字符，配图文模块",
          note="官方 API：6 to 25000 字符，支持部分 HTML；富文本编辑器可能另有限制"),
    ], lang="en", contact=True, links=True, promo=True, my_legal=True, style=[
        "标题：品牌 + 商品名 + 关键属性，不写促销口号，不写 best/No.1",
        "Highlights 写 3–6 条短句，每条一个卖点，开头是利益点（如 'Leak-proof lid — no spills in your bag'）",
        "长描述按图文模块写：卖点 → 规格表 → 包装内容 → 使用和保养 → 售后",
        "英文为主，可补马来文关键词",
        "不要逐字照搬 Shopee 版，至少改写标题和 Highlights",
    ], forbid=[
        F("标题只写事实，只放相关关键词，不用比较级/最高级（best、cheapest、No.1）", "medium", "https://community.lazada.com.my/article/inappropriate-and-misleading-content-policy-886600-hc"),
        F("描述要准确清楚；上架前核实产地、功能和监管批文", "medium", "https://community.lazada.com.my/article/inappropriate-and-misleading-content-policy-886600-hc"),
        F("不能放电话、邮箱、二维码或外部链接（条款出自 Lazada 菲律宾站，马来西亚站推断相同）", "medium", "https://community.lazada.com.ph/article/inappropriate-and-misleading-content-policy-970200-hc"),
        F("Highlights 里的图片和网址会被系统过滤", "medium", "https://open.lazada.com/apps/doc/doc?nodeId=30715&docId=120949"),
        F("未经授权不能在标题/描述里用其他品牌名", "medium", "https://www.bigseller.pro/blog/articleDetails/4045/lazada-malaysia-counterfeit-policy.htm"),
        MY_MAB, MY_TDA,
    ], publish="有：Lazada Open Platform /product/create，自研或授权 ISV 接入（2026-11-12 查）"),

    S("tiktok_shop_my", "TikTok Shop 商品（马来西亚）", "ecommerce", ["title", "body"], [
        L("title", 255, 25, conf="high", url=_TTS_CREATE, rec="40–100 字符", enforce_min=True,
          note="Partner Center Create Product：其他地区（含 MY）25–255；MY 卖家大学也写最少 25。闪购商品不受最少限制。第三方说的 34、60 不采用（已核对来源页应为 create-product-202309）"),
        L("body", 10000, 30, unit="chars", conf="high", url=_TTS_CREATE, rec="≥300 字符，3–5 个卖点，每个 <250 字符",
          note="官方：Max length 10,000 字符（HTML），最多 30 张图。『30 词』最少值只有第三方说法，不强制。描述不能含中文（错误码 12052346）"),
    ], lang="en", contact=True, links=True, promo=True, my_legal=True, no_cjk_body=True, style=[
        "标题先写品牌和核心品类词，再写 1–2 个关键属性，不写尺码颜色和促销词",
        "语言：英文或马来文为主，中文只能接在后面作辅助，这是 MY 站硬规定",
        "描述每个卖点单独一段（<250 字符），用列表；不要重复信息",
        "买家多半看了短视频进来，描述第一段直接回应视频里的卖点和使用场景",
        "规格写单位缩写（cm、ml、kg），写明产地",
    ], forbid=[
        F("商品名和描述必须以马来文或英文为主；中文只能作辅助放在原语言之后（'Black Shoes 黑鞋'），否则按商品违规", "high", "https://seller-my.tiktok.com/university/essay?knowledge_id=7753778887919361&default_language=en"),
        F("不能引导顾客离开 TikTok Shop：二维码、网址、邮箱、卖家名、其他平台名都不能出现", "medium", "https://seller-br.tiktok.com/university/essay?knowledge_id=6483182812759824"),
        F("标题不写营销/促销（'20% off'、'Best Seller'、'Trending'），不写主观评价", "medium", "https://seller-br.tiktok.com/university/essay?knowledge_id=6483182812759824"),
        F("标题里不能放无关或误导的关键词、品牌；尺码颜色放规格", "medium", "https://seller-br.tiktok.com/university/essay?knowledge_id=6483182812759824"),
        F("整份商品信息不能全大写；不能用符号数字替代字母（'N!KE'）", "medium", "https://seller-br.tiktok.com/university/essay?knowledge_id=6483182812759824"),
        F("不能恶意比较竞品；不能含糊空话、夸大功效；产地要真实", "medium", "https://seller-br.tiktok.com/university/essay?knowledge_id=6483182812759824"),
        MY_MAB, MY_TDA,
    ], publish="有：Partner Center Products API（Create Product 202309），注册应用并授权店铺（2026-11-12 查）"),

    S("amazon", "亚马逊 Listing", "ecommerce", ["title", "digest", "bullets", "body"], [
        L("title", 75, conf="high", url="https://sellercentral.amazon.com/seller-forums/discussions/t/145b6d0f-999c-4555-896c-c694bda2e470", rec="≤75 字符（含空格）：品牌 + 核心品名 + 1–2 个关键属性",
          note="官方卖家论坛公告：2026-07-27 起除媒体类外所有品类标题 ≤75 字符，超长由 AI 改写；之前是 200。覆盖站点不确定（第三方称含 EU/UK/CA/SG/ZA）；服饰鞋珠宝父 ASIN 保留 125 的说法未核实"),
        L("digest", 125, conf="high", url="https://sellercentral.amazon.com/seller-forums/discussions/t/302aaac6-6f2b-4d86-bcd2-36fe24f0e6cd", rec="Item Highlights：写标题放不下的规格、数量、适用场景",
          note="官方 Q&A：200 字符拆成 Item name 75 + Item highlights 125；2026-08-10 起显示在标题下方。『不要用 |』『标题 ≤75 才显示』只是建议"),
        L("bullets", 5, unit="items", conf="low", url="https://sellercentral.amazon.co.uk/seller-forums/discussions/t/e3751190-8911-4795-a572-36c4b2768a1b", rec="写满 5 条，至少 3 条",
          note="Seller Central 通常最多 5 条（Vendor 可更多），无公开官方页面"),
        L("bullets_each", 255, 10, conf="low", url="https://sellercentral.amazon.co.uk/seller-forums/discussions/t/e3751190-8911-4795-a572-36c4b2768a1b", rec="每条 10–255 字符",
          note="2024-08 起的五点新规建议 10–255；表单硬上限按品类 500/1000，以后台为准，生成按 255 控制"),
        L("body", 2000, conf="low", url="https://typecount.com/blog/amazon-product-character-limit", rec="1000–2000 字符纯文本；有品牌备案的用 A+ 内容",
          note="多个第三方一致 2000 字符（含空格）；官方页面需登录，未能直接确认；不要 HTML/JS"),
        L("search_terms", 250, unit="bytes", conf="medium", url="https://sellercentral.amazon.ca/seller-forums/discussions/t/0283121e-841c-49f8-a8c8-5f112a1a0715", hard=False,
          rec="后台 Search Terms ≤249 字节，空格分隔、不用逗号", note="本工具不输出该字段（需手工填后台）；中文 3 字节/字；各站点不同"),
    ], lang="en", contact=True, links=True, promo=True, no_emoji=True, my_legal=True,
      bad_chars={"title": "!$?_{}^¬¦"}, style=[
        "英文为主，按目标站点写，不要中式直译",
        "标题 ≤75 字符：品牌 + 品名 + 最关键的 1–2 个属性；其余放 Item Highlights（digest，≤125）",
        "五点描述每条开头用 2–4 个大写词的小标题（如 'LEAKPROOF DESIGN – ...'），后面写利益点加证据；首字母大写，不加句末标点",
        "描述写使用场景和规格补充，纯文本分段",
        "五点描述不用 emoji 和 ™ ® © 等符号",
    ], forbid=[
        F("标题不能用特殊字符 ! $ ? _ { } ^ ¬ ¦；同一个词最多出现两次", "high", "https://sellercentral.amazon.com/gp/help/external/GYTR6SYGFA5E3EQC"),
        F("标题不写促销语和主观评价（free shipping、100% quality guaranteed、best seller、hot sale），不写价格", "high", "https://sellercentral.amazon.com/gp/help/external/GYTR6SYGFA5E3EQC"),
        F("详情页不能有卖家/公司信息、联系方式、外部网址、HTML/JS，不能求评价，不能写价格促销", "high", "https://sellercentral.amazon.com/help/hub/reference/external/G202024200"),
        F("五点描述不能有 emoji 和特殊符号、ASIN、N/A、保证/退款承诺；未经证实的 eco-friendly、anti-bacterial 受限", "medium", "https://iweaver.ai/blog/amazon-5-point-description-guidelines-key-updates-effective-august-15-2024"),
        F("疾病治疗/预防说法、未经批准的农药功效属受限内容，会被下架", "medium", "https://sellercentral.amazon.com/help/hub/reference/external/G202024200"),
    ], publish="有：Selling Partner API Listings Items API（putListingsItem/patchListingsItem），私有开发者应用即可（2026-11-12 查）"),

    S("shopify", "Shopify 商品页（独立站）", "ecommerce", ["title", "body", "seo_title", "seo_description"], [
        L("title", 255, conf="medium", url="https://matrixify.app/documentation/shopify-limits/", rec="≤60 字符，搜索结果和卡片能完整显示",
          note="超 255 校验报错（Matrixify/社区帖有记录），官方页面没找到；60 是 SEO 建议"),
        L("body", 800, 250, unit="words", conf="medium", url="https://help.shopify.com/en/manual/promoting-marketing/seo/adding-keywords", rec="250–800 个英文词（中文约 400–1200 字）", hard=False,
          note="官方建议每页至少 250 词；800 是我们自己的建议，平台无正文上限（body_html 支持 HTML）"),
        L("seo_title", 70, conf="high", url="https://help.shopify.com/en/manual/promoting-marketing/seo/adding-keywords", rec="≤60 字符", note="官方：You can enter up to 70 characters in the title"),
        L("seo_description", 160, conf="medium", url="https://help.shopify.com/en/manual/promoting-marketing/seo/adding-keywords", rec="≤160 字符（手机约 120 截断）",
          note="官方只建议 160；后台计数器/社区帖说可到 320 未证实。生成按 160 控"),
    ], lang="en", my_legal=True, style=[
        "商品页是品牌自己的地盘，可以讲品牌故事，语气比平台更有个性",
        "正文结构：一句话价值主张 → 3–5 个卖点（小标题加短段落）→ 规格 → 使用和保养 → 运费、退货、FAQ",
        "可用 HTML 排版（<h2>、<ul>），手机端优先，每段 2–3 行",
        "seo_title 写「核心关键词 + 区分点 | 品牌名」；seo_description 写一句利益点加行动号召",
        "中文市场的店可出中英双语，用多语言功能，不要在同一字段混写",
    ], forbid=[
        F("SEO 标题和描述不能堆关键词或隐藏文字", "high", "https://developers.google.com/search/docs/essentials/spam-policies"),
        F("不要照抄厂商或其他网站的商品描述（重复内容）", "medium", "https://help.shopify.com/en/manual/promoting-marketing/seo/adding-keywords"),
        MY_TDA, MY_MAB,
        F("与平台相反：马来西亚 CPETTR 要求自营网站公示商家名称、注册号、地址和联系方式，独立站不能删联系方式", "medium", "https://oneasia.legal/en/6479"),
    ], publish="有：Admin GraphQL productCreate/productSet；2026 年起新应用要在 Dev Dashboard 建，装到店铺后用 Client ID/Secret 换 24 小时口令（旧的后台自定义应用仍可用）（2026-11-12 查）"),

    S("taobao_tmall", "淘宝/天猫宝贝", "ecommerce", ["title", "bullets", "body"], [
        L("title", 60, unit="cjk2", conf="medium", url=_TB_ITEM, rec="写满 28–30 个汉字；核心词放前 10–15 字",
          note="开放平台 Item 结构原文『不能超过60字节』，汉字算 2、英文数字空格算 1，即 30 汉字；官方页需登录，取自 SDK 镜像；未见 2025–26 扩容公告"),
        L("bullets", 2, unit="items", conf="low", url=_TB_ITEM, rec="1–2 句卖点", hard=False, note="sell_point 是单个字段，条数是建议"),
        L("bullets_each", 150, conf="medium", url=_TB_ITEM, rec="40–60 字以内，只写可证实的事实",
          note="sell_point『天猫商家使用字段，最长 150 个字符』；淘宝 C 店卖点框长度无来源"),
        L("body", 25000, 5, conf="medium", url=_TB_ITEM, rec="文字部分 300–800 字，分模块写",
          note="desc『大于 5、小于 25000 个字符』；详情页以图片为主"),
    ], contact=True, contact_skip=("淘宝",), links=True, absolute=True, medical=True, no_emoji=True, style=[
        "标题是搜索关键词的组合，不是广告语：品牌＋核心品名＋属性词（材质/功能/风格）＋规格＋适用人群/场景",
        "核心词放前面，同义词不要重复堆砌；空格占字数，少用",
        "不用 emoji、【】、！！之类符号，不写促销信息",
        "卖点写可核实的事实：数字、材质、认证、规格；用『优质』『精选』代替『最好』『顶级』",
        "详情文案按模块：痛点→卖点→参数→使用方法→售后保障，短句，每段只讲一件事",
        ZH_ECOM_STYLE_NOTE,
    ], forbid=[
        CN_ABS, CN_MED,
        F("虚假或引人误解的宣传：编造销量、好评、获奖、功效；引用数据须真实并注明出处（《广告法》第四、十一、十二、二十八条）", "high", "https://zh.wikisource.org/wiki/%E4%B8%AD%E5%8D%8E%E4%BA%BA%E6%B0%91%E5%85%B1%E5%92%8C%E5%9B%BD%E5%B9%BF%E5%91%8A%E6%B3%95"),
        F("贬低竞品，或标题里用他人品牌、写『XX同款』『媲美XX』（《广告法》第十三条）", "medium", "https://rulechannel.taobao.com/"),
        F("价格欺诈：虚构原价、虚假划线价、『仅此一天』无依据限时承诺", "medium"),
        F("导流站外：标题和描述不得出现微信号、电话、外站链接、二维码", "medium", "https://rulechannel.taobao.com/"),
    ], publish="有 TOP 接口（taobao.item.add 等），需 ISV/自研应用并过审，普通小卖家通常只能在千牛后台手动发布（官方页需登录）"),

    S("jd", "京东商品", "ecommerce", ["title", "bullets", "body"], [
        L("title", 60, unit="cjk2", conf="high", url=_JD_RULE, rec="品牌放第一位；用空格断句，品名、规格、包装写准确",
          note="京东规则中心《京喜通商品信息合规发布指导规范》（2025-12 修订）原文『60 个字符（30 个汉字）以内』；注意这是万商/京喜通适用自营 POP 的规则，主站 POP 同为 60 但部分类目更低"),
        L("bullets", 3, 2, unit="items", conf="medium", url="http://m.maijiaw.com/article/563991", rec="3 组，每组 4–6 字的事实型卖点（『316不锈钢』『24小时保温』）",
          note="营销卖点分 2–3 组，每组 3–7 字，合计 9–21 字（汉字算 1）；只有第三方转述，无京东原文；分隔符由系统加"),
        L("bullets_each", 7, 3, conf="medium", url="http://m.maijiaw.com/article/563991", note="每组 3–7 个字，不得出现品牌信息"),
        L("body", 80, conf="low", url="https://www.hotbak.net/key/京东APP商品详情页广告词规范要求是什么开淘网.html", rec="广告词一句，40 字以内，不写促销",
          note="这是商详『广告词』（标题下那行），不是完整详情页；80 字符、汉字算 1，只有第三方转述。详情页以图片为主，总高 ≤15000px"),
        L("short_title", 16, 8, unit="cjk2", conf="low", url="http://m.maijiaw.com/article/563991", hard=False, note="营销短标题 8–16 字符（4–8 汉字），第三方转述"),
    ], contact=True, links=True, absolute=True, medical=True, no_emoji=True, style=[
        "标题固定框架：品牌（首位）＋品名＋关键属性＋规格/包装，例：红牛 维生素功能饮料 250ml*24罐/箱",
        "风格偏理性、参数化，京东用户看重正品、规格、物流，少用情绪词",
        "用空格断句，不用【】和感叹号，不写任何促销语",
        "卖点写成短词组，一组只讲一个点，不含品牌",
        "食品展示配料表和营养成分，进口商品要有中文标签",
    ], forbid=[
        F("标题中禁止营销词：导购、微商、代理、满199-100、买一赠一、打折、热卖、疯抢、直降、清仓、推荐、爆款、首发、让利、特价；不得写自营、京东物流、包邮、货到付款", "high", _JD_RULE),
        F("不得用谐音/变形使用他人品牌，不得堆砌多个品牌（配件写『适用于XX』除外），不得写『XX同款』或借明星/节目", "high", _JD_RULE),
        F("无资质不得暗示授权：『官方』『官方授权』『特约经销商』『专供』『特供』『专用』；不得与其他商品比较或贬损第三方", "high", _JD_RULE),
        F("堆砌关键词、无关词、堆砌规格数量属性、添加热搜词均属违规", "high", _JD_RULE),
        F("不得放联系方式、店铺介绍、外网链接、批发招商代购；详情页不得出现京东以外的链接和水印", "high", _JD_RULE),
        CN_ABS, CN_MED,
    ], publish="有：京东开放平台（宙斯 jos.jd.com）商品发布编辑接口，需自研/ISV 应用；本次未逐页核实接口文档"),

    S("pdd", "拼多多商品", "ecommerce", ["title", "bullets", "body"], [
        L("title", 60, unit="cjk2", conf="medium", url=_PDD_API, rec="核心词放前 12–14 个汉字；写满 28–30 个汉字",
          note="开放平台《商品发布说明》：中文按 2 个字符，最多 30 汉字（60 字符）；官方页面本次抓不到，靠多篇第三方一致印证，故降为 medium。『前 14 字显示』只是经验"),
        L("short_title", 20, 6, unit="chars", conf="low", url="https://cdn.jsdelivr.net/npm/@pin-duo-duo/pdd-origin-api@1.0.1-alpha.2/shangPin/PddGoodsAdd.d.ts", hard=False,
          note="tiny_name 6–20 字符无法核实（镜像里没写字数，单位也不明），当软参考"),
        L("bullets", 0, unit="items", conf="low", url="https://cdn.jsdelivr.net/npm/@pin-duo-duo/pdd-origin-api@1.0.1-alpha.2/shangPin/PddGoodsAdd.d.ts", hard=False,
          rec="每条 10–20 汉字，写进 goods_desc 前 1–2 句", note="发布页没有独立卖点字段（推断）；本工具把卖点作为建议输出，保存时并入正文"),
        L("body", 500, 20, conf="medium", url="https://cdn.jsdelivr.net/npm/@pin-duo-duo/pdd-origin-api@1.0.1-alpha.2/shangPin/PddGoodsAdd.d.ts", rec="80–200 字，直接讲卖点、规格、发货和售后", enforce_min=True,
          note="pdd.goods.add goods_desc『字数限制 20-500』；来自接口类型镜像"),
    ], contact=True, links=True, absolute=True, medical=True, no_emoji=True, style=[
        "标题结构：核心品名＋卖点词＋规格/数量＋适用场景，偏口语化，下沉市场直接搜『品名＋规格』",
        "性价比和量感写清楚：『500g×2袋』『整箱24瓶』，数字比形容词有说服力",
        "前 12–14 个字决定点击，品牌不强就别把品牌塞开头",
        "不写『最低价』，改写具体规格优势，如『家庭装更划算』",
        "描述短句、分点，先说发货、售后、规格",
    ], forbid=[
        CN_ABS, CN_MED,
        F("标题与类目、属性不一致或填错（虚标规格、低价引流款与 SKU 不符），会导致流量减少甚至下架", "high", _PDD_API),
        F("描述不符（标题、详情、推广页、客服话术与实物不符），平台可暂停推广、下架或屏蔽（第三方解读，条款原文需登录）", "medium", "https://zhuanlan.zhihu.com/p/258725080"),
        F("使用他人品牌或变形词（错别字、拼音、特殊符号）蹭流量按侵权处理（推断适用商品标题）", "medium", "https://www.ithome.com/0/788/647.htm"),
        F("站外导流：禁止写微信号、电话、外部链接", "medium"),
    ], publish="有：pdd.goods.add（配合 pdd.goods.img.upload、pdd.goods.cat.rule.get），商家授权应用调用（2026-11-12 查）"),

    S("douyin_shop", "抖店商品", "ecommerce", ["title", "bullets", "body"], [
        L("title", 60, unit="cjk2", conf="high", url=_DS_GUIDE, rec="前 10 个字体现商品核心主体；含品牌、品名、基本属性、规格参数",
          note="官方《商品创建操作指南》（2026-04-13）：最多 30 个字（60 字符）；下限无官方依据（第三方说 8）"),
        L("short_title", 20, 8, unit="cjk2", conf="medium", url="https://school.jinritemai.com/doudian/web/articlev0/aHUW2MCvHqF3", hard=False,
          rec="4–10 汉字：品牌/品名 + 2 个核心卖点", note="官方《短标题创建指南》（2022-05）：4–10 汉字（8–20 字符）；算法替代短标题只是 2022 年的内测"),
        L("bullets", 5, 3, unit="items", conf="low", url="https://school.jinritemai.com/doudian/web/article/aHW44bMTscvj", rec="3–5 条，每条 8–15 汉字，可复用到短视频口播", hard=False,
          note="官方没写卖点字段长度上限，条数字数是我们的经验"),
        L("body", 0, conf="low", url=_DS_GUIDE, hard=False, rec="商详以图片为主，每屏只讲一个卖点；文字精简",
          note="官方没写文字长度上限；主图 1–5 张 1:1 ≥600×600；单张详情图宽 620–1290px 是建议"),
    ], contact=True, contact_skip=("抖音",), links=True, absolute=True, medical=True, no_emoji=True, style=[
        "长标题服务搜索：前 10 个字说清『这是什么』，后面补材质、功能、规格、场景",
        "短标题 4–10 个汉字，至少体现 2 个核心价值，语句通顺",
        "内容电商文案要能直接念出来：卖点短、口语化，能复用到短视频和直播",
        "不用 emoji 和装饰符号，标题看起来要干净",
        "功效类商品（防晒、护肤、保健）必须有资质才能写功效词，并写清适用人群和场景",
    ], forbid=[
        F("标题中不得含无关品牌及无关信息，不得堆砌，不得在一个标题里写多个不同品类", "high", _DS_GUIDE),
        F("标题避免【】？。~！= 等符号；不得含反斜杠、emoji、『-------』；短标题不得有标点、长串数字、网址", "high", _DS_GUIDE),
        F("禁止『国家级』『最高级』『最佳』『第一』等绝对化用语；禁止诱导私下交易或导流站外；超范围使用『官方』『授权』『专卖』", "high", "https://school.jinritemai.com/doudian/web/article/aHcnmbhqSdeo"),
        CN_ABS,
        F("价格宣传：虚构原价、对比价无依据、价保宣传不实（《抖音电商创作者价格宣传行为规范》）", "medium", _DS_GUIDE),
        F("主图、标题、详情、规格必须一致，描述不符属虚假宣传", "high", _DS_GUIDE),
    ], publish="有：抖店开放平台商品创建接口（如 product.addV2），需自研/服务商应用；本次未逐页核实。后台手动路径：商品管理-商品创建"),
]
