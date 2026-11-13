"""离线自检：文案矩阵的平台规则（不调用任何模型）。

    python3 tests/test_platforms.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _isolation import isolate  # noqa: E402

isolate()  # 导入 app 前先把落盘路径指到临时目录，不碰真实 data/

from app import platforms as P

failures = []


def check(name, cond, detail=""):
    print(("  ✓ " if cond else "  ✗ ") + name + (f" — {detail}" if detail and not cond else ""))
    if not cond:
        failures.append(name)


def fix(key, body, title="", tags=None):
    return P.autofix(key, title, body, tags or [])


print("A) autofix：绝对化用词")
KEEP = "第一季度营收增长，最近发布了最新版本，第一次尝试后最终选了最少的配置。第一步先装好，最后一章看结果。"
_, b, _, fx = fix("xiaohongshu", KEEP)
check("合法用法一个字不改", b == KEEP and not fx, b)
_, b, _, _ = fix("xiaohongshu", "全网最低价，而且最好用。")
check("全网最低价/最好用被软化", "全网最低" not in b and "最好用" not in b and "价格实惠" in b and "很好用" in b, b)
_, b, _, _ = fix("xiaohongshu", "你最好带伞出门。")
check("建议语气的“最好”不动", b == "你最好带伞出门。", b)
_, b, _, _ = fix("wechat", "增长 100% 来自老客户，但不能 100%保证效果，绝对安全，唯一的选择。")
check("真实统计的 100% 保留，100%保证被软化", "增长 100% 来自" in b and "100%保证" not in b and "尽量保证" in b, b)
check("绝对/唯一的被软化", "绝对" not in b and "很安全" in b and "少有的选择" in b, b)
_, b, _, _ = fix("website", "全网最低价")
check("官网不检查绝对化，不改", b == "全网最低价", b)

print("B) autofix：引流与链接（小红书）")
_, b, _, fx = fix("xiaohongshu", "这款面霜很好用。想了解的加我微信abc123。周末再更新。")
check("删掉微信引流句", "微信" not in b and "abc123" not in b and "周末再更新" in b, b)
check("fixes 记录 contact", any(f["type"] == "contact" for f in fx))
_, b, _, _ = fix("xiaohongshu", "有问题打 13812345678 找我，实测一周有效。")
check("删手机号小句", "13812345678" not in b and "实测一周有效" in b, b)
_, b, _, _ = fix("xiaohongshu", "合作请联系 012-3456789。正文继续。")
check("删马来西亚号码", "3456789" not in b and "正文继续" in b, b)
_, b, _, _ = fix("xiaohongshu", "合作邮箱 hi@example.com。正文继续。")
check("删邮箱", "@" not in b and "正文继续" in b, b)
_, b, _, _ = fix("xiaohongshu", "详情见 https://example.com/a。正文继续。")
check("删链接（只剩引导语整句删）", "http" not in b and "详情见" not in b and "正文继续" in b, b)
_, b, _, _ = fix("xiaohongshu", "根据官方发布的年度数据报告 https://example.com/r 可以看到增长明显。")
check("链接抠掉，其余内容保留", "http" not in b and "年度数据报告" in b and "增长明显" in b, b)
_, b, _, _ = fix("xiaohongshu", "vx：abc123，其他的都写在文里。")
check("删 vx：xxx", "vx" not in b and "abc123" not in b and "其他的都写在文里" in b, b)
_, b, _, _ = fix("wechat", "想了解的加我微信abc123。")
check("公众号保留联系方式", "abc123" in b, b)

print("C) autofix：话题标签")
_, _, tags, _ = fix("xiaohongshu", "x", tags=["护肤", "#好物 ", "护肤", "a", "b", "c", "d"])
check("补 # 去重并裁到 5 个", tags == ["#护肤", "#好物", "#a", "#b", "#c"], str(tags))
_, _, tags, _ = fix("wechat", "x", tags=["a"])
check("公众号不带标签", tags == [])

print("D) check：长度与标签")
r = P.check("xiaohongshu", "字" * 21, "好" * 400, ["#a", "#b", "#c"])
check("小红书标题 21 字被标", any(i["type"] == "length" and "标题" in i["message"] for i in r["issues"]) and not r["ok"])
r = P.check("xiaohongshu", "字" * 20, "好" * 1000, ["#a", "#b", "#c"])
check("标题 20 字/正文 1000 字刚好通过", r["ok"], str(r["issues"]))
r = P.check("xiaohongshu", "标题", "好" * 1001, ["#a", "#b", "#c"])
body_lim = [x for x in r["limits"] if x["field"] == "body"][0]
check("正文 1001 字被标", not body_lim["ok"] and body_lim["value"] == 1001 and body_lim["max"] == 1000)
check("标签 2 个有问题", any(i["type"] == "hashtags" for i in P.check("xiaohongshu", "t", "b", ["#a", "#b"])["issues"]))
check("标签 4 个通过", not any(i["type"] == "hashtags" for i in P.check("xiaohongshu", "t", "b", list("abcd"))["issues"]))
r = P.check("xiaohongshu", "t", "加我微信abc123，全网最低价 https://a.com", ["#a", "#b", "#c"])
kinds = {i["type"] for i in r["issues"]}
check("check 能报出 contact/link/absolute", {"contact", "link", "absolute"} <= kinds, str(kinds))
r = P.check("linkedin", "", "a" * 3001, ["#a", "#b", "#c"])
check("LinkedIn 3001 字被标", not r["ok"] and any(i["type"] == "length" for i in r["issues"]))
check("LinkedIn 无标题限制", not any(x["field"] == "title" for x in r["limits"]))
r = P.check("wechat", "t", "b", None, digest="摘" * 121)
check("公众号摘要 121 字被标", not r["ok"])
check("公众号标签不检查", not any(x["field"] == "hashtags" for x in r["limits"]))
check("public_specs 前 4 个键不变", [s["key"] for s in P.public_specs()][:4] == ["wechat", "xiaohongshu", "website", "linkedin"])
check("共 25 个平台", len(P.PLATFORMS) == 25, str(len(P.PLATFORMS)))

print("E2) 新平台规格 / 单位 / 电商规则")
CATS = {"article", "social", "video", "ecommerce"}
check("每个平台都有 category/fields/limits/sources",
      all(sp["category"] in CATS and sp["fields"] and sp["limits"] and "body" in sp["fields"] for sp in P.PLATFORMS.values()))
check("每条限制都有 confidence，来源可追溯（自定义的官网除外）",
      all(x["confidence"] in ("high", "medium", "low") and (x["source_url"] or sp["key"] == "website" or not x["hard"] or x["field"] in ("hashtags",))
          for sp in P.PLATFORMS.values() for x in sp["limits"]))
check("4 类都有平台", {sp["category"] for sp in P.PLATFORMS.values()} == CATS)
ps = {s["key"]: s for s in P.public_specs()}
check("public_specs 暴露 category/fields/sources/limits_confidence",
      all({"category", "fields", "sources", "limits_confidence", "limits"} <= set(s) for s in ps.values())
      and ps["amazon"]["sources"] and ps["amazon"]["limits_confidence"] == "low" and ps["tiktok"]["limits_confidence"] == "high")
check("sources 项有 field/url/confidence", all({"field", "url", "confidence"} <= set(x) for x in ps["jd"]["sources"]))
check("wechat 标题上限按官方修正为 32", P.PLATFORMS["wechat"]["title_max"] == 32)

# bullets 平台（Amazon）：条数与单条长度
r = P.check("amazon", "Brand Bottle 500ml", "desc", None, digest="ok", bullets=["a" * 20] * 6)
check("Amazon 6 条五点被标", any(i["type"] == "length" and "卖点条数" in i["message"] for i in r["issues"]), str(r["issues"]))
r = P.check("amazon", "Brand Bottle 500ml", "desc", None, digest="ok", bullets=["a" * 20] * 5)
check("Amazon 5 条 20 字符通过", r["ok"], str(r["issues"]))
r = P.check("amazon", "Brand Bottle 500ml", "desc", None, digest="ok", bullets=["a" * 20, "b" * 256])
check("Amazon 单条 256 字符被标", any("单条卖点" in i["message"] for i in r["issues"]))
r = P.check("amazon", "t" * 76, "desc")
check("Amazon 标题 76 字符被标（75 上限）", any("标题" in i["message"] for i in r["issues"]))
r = P.check("amazon", "Brand Bottle!", "d", None)
check("Amazon 标题含 ! 被标", any(i["type"] == "chars" for i in r["issues"]))
r = P.check("jd", "红牛 饮料", "广告词", None, bullets=["316不锈钢", "24小时保温", "一键开盖", "再来一条"])
check("京东卖点最多 3 组", any("卖点条数" in i["message"] for i in r["issues"]))
r = P.check("jd", "红牛 饮料", "广告词", None, bullets=["316不锈钢", "二十四小时超长保温"])
check("京东单组卖点超 7 字被标", any("单条卖点" in i["message"] for i in r["issues"]))

# 单位：淘宝标题 60 字节 = 30 汉字（汉字 2、英文 1）
check("measure cjk2", P.measure("cjk2", "汉字ab") == 6 and P.measure("cjk2", "字" * 30) == 60)
check("measure bytes/cjk_chars", P.measure("bytes", "汉a") == 4 and P.measure("cjk_chars", "汉字ab") == 3)
check("measure x_weighted：中文 2、链接 23", P.measure("x_weighted", "中文 https://example.com/abc") == 4 + 1 + 23
      and P.measure("x_weighted", "a" * 280) == 280)
r = P.check("taobao_tmall", "字" * 30, "详情文字描述")
check("淘宝 30 汉字标题刚好通过", r["ok"], str(r["issues"]))
r = P.check("taobao_tmall", "字" * 30 + "a", "详情文字描述")
tl = [x for x in r["limits"] if x["field"] == "title"][0]
check("淘宝 30 汉字 + 1 字母超 60 字节", not tl["ok"] and tl["value"] == 61 and tl["unit"] == "cjk2")
r = P.check("x", "", "字" * 141)
check("X 141 个中文字超 280 加权", not r["ok"])
r = P.check("x", "", "字" * 140)
check("X 140 个中文字刚好 280", r["ok"], str(r["issues"]))
r = P.check("threads", "", "hi", ["#a", "#b"])
check("Threads 只能 1 个话题标签", any(i["type"] == "hashtags" for i in r["issues"]))
r = P.check("instagram", "", "hi", list("abcdef"))
check("Instagram 6 个不同标签被标", any(i["type"] == "hashtags" for i in r["issues"]))
r = P.check("facebook", "", "hi", list("abcdef"))
check("Facebook 标签超 3 只是建议，不报问题", not any(i["type"] == "hashtags" for i in r["issues"]))
r = P.check("tiktok_shop_my", "short title", "x" * 40)
check("TikTok Shop 标题少于 25 字符被标", any("低于" in i["message"] for i in r["issues"]))
r = P.check("tiktok_shop_my", "Brand Water Bottle 500ml Steel", "这个杯子很好 durable")
check("TikTok Shop 描述含中文被标", any(i["type"] == "language" for i in r["issues"]))
r = P.check("youtube", "a<b", "body")
check("YouTube 标题含 < 被标", any(i["type"] == "chars" for i in r["issues"]))
check("微博标签用 #话题# 格式", P._clean_tags(["好物", "#探店#"], "double") == ["#好物#", "#探店#"])
check("B 站标签不带 #", P._clean_tags(["#好物", "探店"], "plain") == ["好物", "探店"])

# autofix：广告法绝对化用语（中文电商）
r = P.autofix_all("taobao_tmall", "全网最低价 顶级保温杯", "最佳选择，极致体验，销量第一，微信号abc123 联系。第一季度最新款。",
                  bullets=["最好用的杯子", "第一次使用很方便"])
check("淘宝标题绝对化被软化", "全网最低" not in r["title"] and "顶级" not in r["title"], r["title"])
check("淘宝正文最佳/极致/销量第一被软化，合法词不动",
      "最佳" not in r["body"] and "极致" not in r["body"] and "销量第一" not in r["body"] and "第一季度最新款" in r["body"], r["body"])
check("淘宝正文微信号被删", "abc123" not in r["body"], r["body"])
check("淘宝卖点软化且“第一次”不动", r["bullets"] == ["很好用的杯子", "第一次使用很方便"], str(r["bullets"]))
check("淘宝不把“淘宝”当引流", P.autofix_all("taobao_tmall", "", "淘宝店铺现货")["body"] == "淘宝店铺现货")
r = P.autofix_all("douyin_shop", "保温杯😀 316不锈钢", "x")
check("抖店标题去 emoji", "😀" not in r["title"], r["title"])
r = P.autofix_all("amazon", "Cup! Best Seller 500ml", "Free shipping today. Chat on WhatsApp 0123456789. Great cup.",
                  bullets=["• Keeps drinks hot 😀", "- Leakproof lid"])
check("Amazon 标题去 ! 与 Best Seller", "!" not in r["title"] and "Best Seller" not in r["title"], r["title"])
check("Amazon 正文去 WhatsApp 引流与 free shipping", "WhatsApp" not in r["body"] and "Free shipping" not in r["body"] and "Great cup" in r["body"], r["body"])
check("Amazon 卖点去符号与 emoji", r["bullets"] == ["Keeps drinks hot", "Leakproof lid"], str(r["bullets"]))
check("autofix 兼容旧四元组", len(P.autofix("wechat", "t", "b", [])) == 4)
r = P.check("shopee_my", "Brand Cup", "Cures diabetes, halal certified. " * 3)
check("Shopee 疗效/Halal 被标 my_legal", sum(1 for i in r["issues"] if i["type"] == "my_legal") == 2, str(r["issues"]))
r = P.check("taobao_tmall", "杯子", "这款杯子可以根治失眠。")
check("淘宝医疗用语被标", any(i["type"] == "medical" for i in r["issues"]))

print("E) MatrixReq 校验（不调用模型）")
import json as _json_early
_json_loads = _json_early.loads
from fastapi.testclient import TestClient
from app import main

client = TestClient(main.app)
LONG = "这是一段足够长的素材，用来测试文案矩阵的校验逻辑，里面有 120 人和 3.5 亿元的数据，不会被发给模型。"
r = client.post("/jobs/matrix", json={"text": "太短了", "platforms": ["wechat"]})
check("素材太短 → 400", r.status_code == 400 and "太短" in r.json()["detail"], r.text)
r = client.post("/jobs/matrix", json={"text": LONG, "platforms": ["nope_platform"]})
check("未知平台 → 400", r.status_code == 400 and "nope_platform" in r.json()["detail"], r.text)
r = client.post("/jobs/matrix", json={"text": LONG, "platforms": []})
check("没选平台 → 400", r.status_code == 400, r.text)
r = client.post("/jobs/matrix", json={"text": "字" * 8001, "platforms": ["wechat"]})
check("素材超 8000 → 400", r.status_code == 400, r.text)
r = client.post("/jobs/matrix", json={"text": LONG, "platforms": ["wechat"], "requirements": "x" * 501})
check("额外要求超 500 → 400", r.status_code == 400, r.text)
r = client.post("/jobs/matrix", json={"text": LONG, "platforms": list(P.PLATFORMS)[:13]})
check("13 个平台 → 400 中文提示", r.status_code == 400 and "最多选 12" in r.json()["detail"], r.text)
try:
    main._validate_matrix_req(main.MatrixReq(text=LONG, platforms=list(P.PLATFORMS)[:12]))
    ok12 = True
except Exception as e:  # noqa
    ok12 = False
check("12 个平台通过校验", ok12)
r = client.post("/jobs/matrix", json={"text": LONG, "platforms": ["wechat"], "output_language": {"wechat": "fr"}})
check("output_language 只接受 zh/en/ms", r.status_code == 400, r.text)
req = main.MatrixReq(text=LONG, platforms=["wechat", "xiaohongshu", "wechat"])
main._validate_matrix_req(req)
check("平台去重保序", req.platforms == ["wechat", "xiaohongshu"])
r = client.get("/platforms")
check("GET /platforms 返回全部平台", r.status_code == 200 and len(r.json()["platforms"]) == len(P.PLATFORMS))
r = client.post("/platforms/check", json={"platform": "xiaohongshu", "title": "字" * 21, "body": "x", "hashtags": []})
check("POST /platforms/check", r.status_code == 200 and not r.json()["ok"])
msgs = main._build_matrix_messages(req, "xiaohongshu", "zh", LONG)
check("提示词含限制数字与事实锁", "20" in msgs[1]["content"] and "不得编造" in msgs[1]["content"])
m = main._build_matrix_messages(main.MatrixReq(text=LONG, platforms=["amazon"]), "amazon", "en", LONG)
mc = _json_loads(m[1]["content"])
check("Amazon 提示词：要求 bullets/digest、不要 hashtags，含 75/125/硬上限",
      list(mc["json_schema"]) == ["title", "digest", "bullets", "body"]
      and "75" in m[1]["content"] and "125" in m[1]["content"] and "硬上限" in m[1]["content"] and "不得编造" in m[1]["content"])
check("电商提示词有虚假折扣锁", "虚假折扣" in m[1]["content"])
m = main._build_matrix_messages(main.MatrixReq(text=LONG, platforms=["shopify"]), "shopify", "en", LONG)
check("Shopify 提示词要求 seo_title/seo_description", {"seo_title", "seo_description"} <= set(_json_loads(m[1]["content"])["json_schema"]))
m = main._build_matrix_messages(main.MatrixReq(text=LONG, platforms=["weibo"]), "weibo", "zh", LONG)
check("微博提示词用 #话题# 格式", "#话题#" in m[1]["content"])
m = main._build_matrix_messages(main.MatrixReq(text=LONG, platforms=["tiktok_shop_my"]), "tiktok_shop_my", "ms", LONG)
check("ms 语言写成马来文", "马来文" in m[0]["content"] and "不得出现中文字符" in m[1]["content"])

print("F) 生成流程（模型调用打桩）")
import json as _json
_json_loads = _json.loads
calls = []


def fake_api(messages, usage_type="rewrite"):
    calls.append(usage_type)
    if len(messages) > 2:  # 修复轮：给个合规版本
        return _json.dumps({"title": "短标题", "body": "实测 120 人参与。", "hashtags": ["#a", "#b", "#c"], "digest": ""})
    return _json.dumps({"title": "字" * 30, "body": "全网最低价，加我微信abc123。共 120 人和 999 人。",
                        "hashtags": ["a", "b"], "digest": ""})


_orig = main._call_rewrite_api
main._call_rewrite_api = fake_api
try:
    v = main._generate_platform_version(req, "xiaohongshu", LONG)
    check("超长标题/缺标签触发一次修复", v["repaired"] and calls == ["matrix", "matrix"] and v["error"] is None, str(v["error"]))
    check("修复后通过检查且无新增数字", v["check"]["ok"] and not v["numbers"]["new"], str(v["check"]["issues"]))

    class Ctx:
        def __init__(self):
            self.log = []

        def progress(self, d, t, m):
            self.log.append((d, t, m))
    ctx = Ctx()
    out = main._job_matrix(main.MatrixReq(text=LONG, platforms=["linkedin", "wechat"]).model_dump(), ctx)
    check("job 结果按请求顺序", [x["platform"] for x in out["versions"]] == ["linkedin", "wechat"])
    check("进度回调到 2/2", ctx.log[-1][:2] == (2, 2))
    def fake_amz(messages, usage_type="rewrite"):
        return _json.dumps({"title": "Brand Cup 500ml!", "digest": "Steel, 500ml", "body": "Keeps drinks hot. Bonus 120 people.",
                            "bullets": ["• HOT 24H", "LEAKPROOF", "EASY CLEAN", "BPA FREE", "GIFT BOX"], "hashtags": ["x"],
                            "seo_title": "多余"})
    main._call_rewrite_api = fake_amz
    v = main._generate_platform_version(main.MatrixReq(text=LONG, platforms=["amazon"]), "amazon", LONG)
    check("Amazon 版本带 bullets/category，多余字段清空",
          v["error"] is None and v["category"] == "ecommerce" and len(v["bullets"]) == 5 and v["seo_title"] == ""
          and v["hashtags"] == [] and "!" not in v["title"], str(v))
    check("Amazon 版本带 seo 键与 numbers", "seo_description" in v and v["numbers"] is not None)
    main._call_rewrite_api = lambda m, usage_type="x": "不是 JSON"
    v = main._generate_platform_version(req, "wechat", LONG)
    check("解析失败只返回 error，不抛异常", v["error"] and v["body"] == "")
finally:
    main._call_rewrite_api = _orig

print()
if failures:
    print(f"✗ {len(failures)} 项未通过：" + "、".join(failures))
    sys.exit(1)
print("✓ 全部通过")
