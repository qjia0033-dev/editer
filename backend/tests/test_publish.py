"""离线自检：自动发布（不联网，所有平台请求都被替换成假响应）。

    python3 tests/test_publish.py
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 先把所有落盘路径指到临时目录，再导入 app，绝不碰真实 data/
TMP = tempfile.mkdtemp(prefix="publish-test-")
os.environ["PUBLISH_ACCOUNTS_PATH"] = os.path.join(TMP, "publish_accounts.json")
os.environ["PUBLISH_LOG_PATH"] = os.path.join(TMP, "publish_log.jsonl")
os.environ["DRAFT_STORE_PATH"] = os.path.join(TMP, "draft_store.json")
os.environ["HANDOFF_PATH"] = os.path.join(TMP, "handoff.json")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _isolation import isolate  # noqa: E402

isolate()  # 其余落盘路径（文章库、任务、用量……）也指到临时目录

from app.publishers import base as B  # noqa: E402
from app.publishers import PUBLISHERS, PublishError  # noqa: E402
from app.publish_accounts import PublishAccounts  # noqa: E402

failures = []


def check(name, cond, detail=""):
    print(("  ✓ " if cond else "  ✗ ") + name + (f" — {detail}" if detail and not cond else ""))
    if not cond:
        failures.append(name)


class Resp:
    def __init__(self, status=200, data=None, headers=None):
        self.status_code = status
        self._data = data
        self.headers = headers or {}

    def json(self):
        if self._data is None:
            raise ValueError("no json")
        return self._data


class Fake:
    """替换 SESSION.request：记录每次请求，按顺序返回预设响应。"""

    def __init__(self, *responses):
        self.calls = []
        self.responses = list(responses)

    def __call__(self, method, url, **kw):
        self.calls.append({"method": method, "url": url, **kw})
        if not self.responses:
            raise AssertionError("多出一次请求：" + url)
        return self.responses.pop(0)


def stub(*responses):
    fake = Fake(*responses)
    B.SESSION.request = fake
    return fake


def no_network(*a, **kw):
    raise AssertionError("测试里不准真联网")


B.SESSION.request = no_network
# 域名解析也替换掉：example.com 当公网，其他按字面 IP
B._getaddrinfo = lambda host, port: [(2, 1, 6, "", ("93.184.216.34", port))]


def err_of(fn):
    try:
        fn()
    except PublishError as e:
        return e
    return None


TOKEN = "SECRET-TOKEN-abcdef123456"
V = {"title": "春季新品", "body": "## 为什么\n第一段说明。\n\n- 轻\n- 快\n\n最后一段。",
     "hashtags": ["新品", "#夏天"], "digest": "一句话摘要", "bullets": ["防水", "三年保修"],
     "seo_title": "SEO 标题", "seo_description": "SEO 描述"}
SHORT = {"body": "Hello world", "hashtags": ["news"]}


def body_of(call):
    if "json" in call and call["json"] is not None:
        return call["json"]
    d = call.get("data")
    if isinstance(d, bytes):
        return json.loads(d.decode("utf-8"))
    return d


def no_token_in(e):
    return e is not None and TOKEN not in str(e) and "abcdef123456" not in str(e)


# ----------------------------------------------------------------- A
print("A) 内容转换")
html = B.md_to_html(V["body"])
check("## 转 h2、列表转 ul、段落转 p",
      "<h2>为什么</h2>" in html and "<ul><li>轻</li><li>快</li></ul>" in html and "<p>最后一段。</p>" in html, html)
check("HTML 特殊字符被转义", "&lt;b&gt;" in B.md_to_html("<b>x</b>"))
check("卖点转 ul", "<ul><li>防水</li><li>三年保修</li></ul>" in B.article_html(V))
txt = B.social_text(SHORT, "facebook")
check("社媒正文后面带 hashtag", txt == "Hello world\n\n#news", txt)

# ----------------------------------------------------------------- B
print("\nB) Facebook")
fb = PUBLISHERS["facebook"]
FB = {"page_id": "123456", "access_token": TOKEN, "api_version": ""}
f = stub(Resp(200, {"id": "123456_789"}))
r = fb.publish(V, FB, "publish")
c = f.calls[0]
check("POST /{page-id}/feed", c["method"] == "POST" and c["url"] == "https://graph.facebook.com/v24.0/123456/feed", c["url"])
check("message + access_token 在表单里", c["data"]["access_token"] == TOKEN and "#新品" in c["data"]["message"])
check("返回帖子 id 和链接", r["remote_id"] == "123456_789" and r["url"] == "https://www.facebook.com/123456_789", r)
f = stub(Resp(200, {"name": "我的主页", "id": "123456"}))
check("测试连接 GET /me?fields=id,name", fb.test(FB)["account"] == "我的主页"
      and f.calls[0]["url"] == "https://graph.facebook.com/v24.0/me" and f.calls[0]["params"]["fields"] == "id,name")
stub(Resp(200, {"name": "张三", "id": "999"}))
e = err_of(lambda: fb.test(FB))
check("个人口令（/me 不是这个主页）→ 测试不通过", e and e.status_code == 400 and "个人口令" in str(e), str(e))
check("版本号缺 v 自动补", fb.normalize({"page_id": "1", "access_token": "x", "api_version": "24.0"})["api_version"] == "v24.0")
e = err_of(lambda: fb.normalize({"page_id": "1", "access_token": "x", "api_version": "v24.0/"}))
check("版本号带 / 被拒", e and e.status_code == 400 and "v24.0" in str(e), str(e))
stub(Resp(400, {"error": {"code": 190, "message": f"Invalid token {TOKEN}"}}))
e = err_of(lambda: fb.publish(SHORT, FB, "publish"))
check("code 190 → 授权失效、提示长期口令，且不带 token", e and "授权失效" in str(e) and "长期" in str(e) and no_token_in(e), str(e))
stub(Resp(401, {}))
e = err_of(lambda: fb.publish(SHORT, FB, "publish"))
check("401 → 授权失效或权限不够", e and "授权失效或权限不够" in str(e), str(e))
stub(Resp(429, {}))
check("429 → 平台限流", "平台限流" in str(err_of(lambda: fb.publish(SHORT, FB, "publish"))))
stub(Resp(400, {"error": {"code": 32, "message": "rate"}}))
check("Graph 限流码 32 → 平台限流", "平台限流" in str(err_of(lambda: fb.publish(SHORT, FB, "publish"))))

# ----------------------------------------------------------------- C
print("\nC) LinkedIn")
li = PUBLISHERS["linkedin"]
LI = {"author_urn": "urn:li:organization:42", "access_token": TOKEN, "api_version": ""}
f = stub(Resp(201, None, {"x-restli-id": "urn:li:share:999"}))
r = li.publish({"body": "Q1 (beta) #1 done", "hashtags": ["AI"]}, LI, "publish")
c = f.calls[0]
h = c["headers"]
check("POST /rest/posts", c["method"] == "POST" and c["url"] == "https://api.linkedin.com/rest/posts")
check("请求头：Bearer + LinkedIn-Version + Restli 2.0.0",
      h["Authorization"] == "Bearer " + TOKEN and h["LinkedIn-Version"] == "202604"
      and h["X-Restli-Protocol-Version"] == "2.0.0", h)
j = c["json"]
check("body 结构正确",
      j["author"] == "urn:li:organization:42" and j["visibility"] == "PUBLIC"
      and j["lifecycleState"] == "PUBLISHED" and j["isReshareDisabledByAuthor"] is False
      and j["distribution"] == {"feedDistribution": "MAIN_FEED", "targetEntities": [],
                                "thirdPartyDistributionChannels": []}, j)
check("保留字符转义、hashtag 用模板",
      "Q1 \\(beta\\) \\#1 done" in j["commentary"] and "{hashtag|\\#|AI}" in j["commentary"], j["commentary"])
check("帖子 id 取 x-restli-id", r["remote_id"] == "urn:li:share:999"
      and r["url"] == "https://www.linkedin.com/feed/update/urn:li:share:999/", r)
f = stub()
e = err_of(lambda: li.publish({"body": "a" * 2950, "hashtags": ["one", "two", "three", "four", "five"]}, LI, "publish"))
check("正文+话题模板超 3000 → 本地拒绝、不发请求", e and e.status_code == 400 and "3000" in str(e) and not f.calls, str(e))
from app import platforms as P  # noqa: E402
r = P.check("linkedin", "", "a" * 2950, ["#one", "#two", "#three", "#four", "#five"])
check("platforms.check 的 LinkedIn 正文长度算上话题模板", not r["ok"]
      and [x for x in r["limits"] if x["field"] == "body"][0]["value"] > 3000, r["limits"])
stub(Resp(401, {"message": "Invalid access token"}))
check("401 → 授权失效", "授权失效" in str(err_of(lambda: li.publish(SHORT, LI, "publish"))))
stub(Resp(429, {}))
check("429 → 平台限流", "平台限流" in str(err_of(lambda: li.publish(SHORT, LI, "publish"))))
check("URN 格式不对被拒", err_of(lambda: li.normalize({"author_urn": "123", "access_token": "x"})) is not None)
check("URN 可留空", li.normalize({"author_urn": "", "access_token": "x"})["author_urn"] == "")
LIP = {"author_urn": "urn:li:person:WRONG", "access_token": TOKEN, "api_version": ""}
f = stub(Resp(200, {"sub": "abc123", "name": "Amy"}))
e = err_of(lambda: li.test(LIP))
check("个人 URN 和口令的 sub 对不上 → 报出正确 URN", e and e.status_code == 400 and "urn:li:person:abc123" in str(e)
      and f.calls[0]["url"] == "https://api.linkedin.com/v2/userinfo", str(e))
stub(Resp(200, {"sub": "abc123", "name": "Amy"}))
r = li.test({**LIP, "author_urn": ""})
check("URN 留空 → 测试连接自动填 sub", r["account"] == "Amy" and r["creds_update"] == {"author_urn": "urn:li:person:abc123"}, r)
f = stub(Resp(200, {"sub": "abc123"}), Resp(201, None, {"x-restli-id": "urn:li:share:1"}))
r = li.publish(SHORT, {**LIP, "author_urn": ""}, "publish")
check("URN 留空发帖：先取 sub 再发，并回写 URN", f.calls[1]["json"]["author"] == "urn:li:person:abc123"
      and r["creds_update"] == {"author_urn": "urn:li:person:abc123"}, r)
stub(Resp(403, {"message": "Not enough permissions"}))
e = err_of(lambda: li.test({**LIP, "author_urn": ""}))
check("没 openid 又没填 URN → 说清要加 openid/profile", e and "openid" in str(e), str(e))
f = stub(Resp(200, {"elements": [{"organization": "urn:li:organization:42", "role": "CONTENT_ADMIN", "state": "APPROVED"}]}),
         Resp(403, {}))
r = li.test(LI)
check("公司主页：查 organizationAcls，CONTENT_ADMIN 算能发", r["ok"] and r["account"] == "urn:li:organization:42"
      and f.calls[0]["url"] == "https://api.linkedin.com/rest/organizationAcls"
      and f.calls[0]["params"]["q"] == "roleAssignee", r)
stub(Resp(200, {"elements": [{"organization": "urn:li:organization:42", "role": "ANALYST"}]}))
e = err_of(lambda: li.test(LI))
check("公司主页没有发帖角色 → 测试不通过", e and "发帖角色" in str(e), str(e))
stub(Resp(403, {}))
r = li.test(LI)
check("查不了角色（403）→ 说明没验证发帖权限", r["ok"] and "测不出" in r.get("note", ""), r)

# ----------------------------------------------------------------- D
print("\nD) X")
import app.publishers.x as XM  # noqa: E402
xp = PUBLISHERS["x"]
XC = {"api_key": "CK", "api_secret": TOKEN, "access_token": "1-AT", "access_token_secret": "ATS"}
f = stub(Resp(201, {"data": {"id": "1850000000000000000", "text": "Hello world"}}))
r = xp.publish(SHORT, XC, "publish")
c = f.calls[0]
check("POST https://api.x.com/2/tweets {text}", c["method"] == "POST" and c["url"] == "https://api.x.com/2/tweets"
      and c["json"] == {"text": "Hello world\n\n#news"}, c)
auth = c["headers"]["Authorization"]
check("OAuth 1.0a 签名头（HMAC-SHA1，带 consumer key 和 token）", auth.startswith("OAuth ")
      and 'oauth_signature_method="HMAC-SHA1"' in auth and 'oauth_consumer_key="CK"' in auth
      and 'oauth_token="1-AT"' in auth and TOKEN not in auth, auth)
TW = {"api_key": "xvz1evFS4wEEPTGEFPHBog", "api_secret": "kAcSOqF21Fu85e7zjz7ZN2U4ZRhfV3WpwPAoE3Z7kBw",
      "access_token": "370773112-GmHxMAgYyLbNEtIKZeRNFsMKPR9EyMZeS9weJAEb",
      "access_token_secret": "LswwdoUaIvS8ltyTt5jkRh4J50vUPVVHtR2YPi5kE"}
sig = XM.oauth1_header("POST", "https://api.twitter.com/1.1/statuses/update.json", TW,
                       {"include_entities": "true", "status": "Hello Ladies + Gentlemen, a signed OAuth request!"},
                       nonce="kYjzVBB8Y0ZFabxSWbWovY3uYSQ2pTgmZeNu2VS4cg", timestamp="1318622958")
check("签名和 X 官方示例一致", 'oauth_signature="hCtSmYh%2BiHYCEqBWrE7C7hYmtUk%3D"' in sig, sig)
check("返回推文 id 和链接", r["remote_id"] == "1850000000000000000" and r["url"].endswith("/1850000000000000000"))
f = stub(Resp(200, {"data": {"id": "1", "username": "brand"}}))
check("测试连接 GET /2/users/me", xp.test(XC)["account"] == "@brand" and f.calls[0]["url"] == "https://api.x.com/2/users/me")
f = stub()
e = err_of(lambda: xp.publish({"body": "中" * 141}, XC, "publish"))
check("超 280 加权字符直接拒绝、不发请求", e and e.status_code == 400 and "280" in str(e) and not f.calls, str(e))
check("• → … € ™ 都按 2 算", all(P.measure("x_weighted", ch) == 2 for ch in "•→…€™"))
check("卖点前的 • 按 2 算（200a + 3 条卖点 = 216）",
      P.measure("x_weighted", B.social_text({"body": "a" * 200, "bullets": ["b", "b", "b"]}, "x")) == 216)
check("链接后面紧贴中文：链接在中文前结束", P.measure("x_weighted", "详情 https://a.com/x看这里" + "字" * 40) == 4 + 1 + 23 + 6 + 80)
check("emoji 序列整体算 2", P.measure("x_weighted", "👨‍👩‍👧") == 2 and P.measure("x_weighted", "👍🏽") == 2
      and P.measure("x_weighted", "1️⃣") == 2)
f = stub()
e = err_of(lambda: xp.publish({"body": "a" * 270, "bullets": ["b", "c", "d"]}, XC, "publish"))
check("算上 • 超 280 → 本地拒绝", e and e.status_code == 400 and not f.calls, str(e))
f = stub()
e = err_of(lambda: xp.publish(SHORT, {"api_key": "", "api_secret": "", "access_token": "x", "access_token_secret": ""}, "publish"))
check("缺 OAuth 1.0a 字段 → 说清缺什么、不发请求", e and e.status_code == 400 and "API Key" in str(e) and not f.calls, str(e))
stub(Resp(401, {"title": "Unauthorized"}))
check("401 → 授权失效", "授权失效" in str(err_of(lambda: xp.publish(SHORT, XC, "publish"))))
stub(Resp(429, {"title": "Too Many Requests"}))
check("429 → 平台限流", "平台限流" in str(err_of(lambda: xp.publish(SHORT, XC, "publish"))))
stub(Resp(403, {"type": "https://api.twitter.com/2/problems/client-not-enrolled", "detail": "no"}))
check("没开付费档 → 说清要付费", "付费" in str(err_of(lambda: xp.publish(SHORT, XC, "publish"))))
stub(Resp(403, {"title": "Forbidden", "detail": "You are not allowed to create a Tweet with duplicate content."}))
e = err_of(lambda: xp.publish(SHORT, XC, "publish"))
check("403 重复内容 → 说重复，不说重新授权", e and "重复" in str(e) and "授权" not in str(e), str(e))
stub(Resp(403, {"type": "https://api.twitter.com/2/problems/unsupported-authentication",
                "detail": "Authenticating with OAuth 2.0 Application-Only is forbidden for this endpoint."}))
check("403 应用口令 → 说填的是应用口令", "应用口令" in str(err_of(lambda: xp.publish(SHORT, XC, "publish"))))
stub(Resp(403, {"title": "CreditsDepleted", "detail": "Your enrolled account does not have any credits"}))
check("403 额度为负 → 额度用完", "额度用完" in str(err_of(lambda: xp.publish(SHORT, XC, "publish"))))
stub(Resp(402, {"title": "CreditsDepleted", "detail": "no credits"}))
check("402 → 额度用完", "额度用完" in str(err_of(lambda: xp.publish(SHORT, XC, "publish"))))

# ----------------------------------------------------------------- E
print("\nE) Threads")
import app.publishers.threads as THM  # noqa: E402
slept = []
THM._sleep = lambda s: slept.append(s)
th = PUBLISHERS["threads"]
TH = {"user_id": "", "access_token": TOKEN}
f = stub(Resp(200, {"id": "C1"}), Resp(200, {"status": "IN_PROGRESS"}), Resp(200, {"status": "FINISHED"}),
         Resp(200, {"id": "M1"}), Resp(200, {"permalink": "https://www.threads.net/@b/post/x"}))
r = th.publish({"body": "早上好", "hashtags": ["一", "二"]}, TH, "publish")
c0, c1, c2, c3 = f.calls[:4]
check("第一步建容器 media_type=TEXT", c0["method"] == "POST" and c0["url"] == "https://graph.threads.net/v1.0/me/threads"
      and c0["params"]["media_type"] == "TEXT" and c0["params"]["access_token"] == TOKEN)
check("只带第一个话题标签", c0["params"]["text"] == "早上好\n\n#一", c0["params"]["text"])
check("第二步查容器状态，FINISHED 前会等", c1["url"] == "https://graph.threads.net/v1.0/C1"
      and c1["params"]["fields"] == "status,error_message" and c2["url"].endswith("/C1") and slept == [3])
check("FINISHED 后 threads_publish 带 creation_id", c3["url"] == "https://graph.threads.net/v1.0/me/threads_publish"
      and c3["params"]["creation_id"] == "C1")
check("返回 media id 和链接", r["remote_id"] == "M1" and r["url"] == "https://www.threads.net/@b/post/x", r)
stub(Resp(200, {"id": "C1"}), Resp(200, {"status": "ERROR", "error_message": "bad text"}))
e = err_of(lambda: th.publish(SHORT, TH, "publish"))
check("容器 ERROR → 带原因报错", e and "ERROR" in str(e) and "bad text" in str(e), str(e))
stub(Resp(200, {"id": "C1"}), Resp(200, {"status": "FINISHED"}),
     Resp(400, {"error": {"code": 24, "message": "The media with id C1 cannot be found"}}), Resp(200, {"status": "PUBLISHED"}))
r = th.publish(SHORT, TH, "publish")
check("发布报错但容器已 PUBLISHED → 算成功、不重发", r["ok"] and r["remote_id"] == "C1", r)
f = stub()
e = err_of(lambda: th.publish({"body": "a" * 499 + "😀"}, TH, "publish"))
check("超 500（emoji 按字节）→ 本地拒绝", e and e.status_code == 400 and "500" in str(e) and not f.calls, str(e))
f = stub()
links = " ".join(f"https://a{i}.com" for i in range(6))
e = err_of(lambda: th.publish({"body": links}, TH, "publish"))
check("超过 5 个链接 → 本地拒绝", e and e.status_code == 400 and "链接" in str(e) and not f.calls, str(e))
f = stub(Resp(200, {"id": "9", "username": "brand"}))
check("测试连接 GET /me", th.test(TH)["account"] == "@brand" and f.calls[0]["params"]["fields"] == "id,username")
stub(Resp(401, {"error": {"code": 190, "message": "expired"}}))
check("401 → 授权失效", "授权失效" in str(err_of(lambda: th.publish(SHORT, TH, "publish"))))
stub(Resp(429, {}))
check("429 → 平台限流", "平台限流" in str(err_of(lambda: th.publish(SHORT, TH, "publish"))))

# ----------------------------------------------------------------- F
print("\nF) 微信公众号")
wx = PUBLISHERS["wechat"]
WX = {"appid": "wx1234567890abcd", "secret": TOKEN, "thumb_media_id": "THUMB1", "author": "小编"}
f = stub(Resp(200, {"access_token": "ACCESS1", "expires_in": 7200}), Resp(200, {"media_id": "MEDIA1"}))
r = wx.publish(V, WX, "draft")
c0, c1 = f.calls
check("第一步 stable_token", c0["method"] == "POST" and c0["url"] == "https://api.weixin.qq.com/cgi-bin/stable_token"
      and body_of(c0) == {"grant_type": "client_credential", "appid": WX["appid"], "secret": TOKEN, "force_refresh": False})
art = body_of(c1)["articles"][0]
check("第二步 draft/add 带口令", c1["url"] == "https://api.weixin.qq.com/cgi-bin/draft/add"
      and c1["params"] == {"access_token": "ACCESS1"})
check("文章字段齐全", art["title"] == "春季新品" and art["thumb_media_id"] == "THUMB1" and art["digest"] == "一句话摘要"
      and art["author"] == "小编" and "<h2>为什么</h2>" in art["content"] and "<li>防水</li>" in art["content"], art)
check("中文按 UTF-8 原样发（不 \\u 转义）", "春季新品".encode("utf-8") in c1["data"])
check("草稿模式只建草稿", r["mode"] == "draft" and r["remote_id"] == "MEDIA1" and len(f.calls) == 2)
f = stub(Resp(200, {"access_token": "ACCESS1"}), Resp(200, {"media_id": "MEDIA1"}),
         Resp(200, {"errcode": 48001, "errmsg": "api unauthorized"}))
r = wx.publish(V, WX, "publish")
check("freepublish/submit 带 media_id", f.calls[2]["url"] == "https://api.weixin.qq.com/cgi-bin/freepublish/submit"
      and body_of(f.calls[2]) == {"media_id": "MEDIA1"})
check("48001 → 退回草稿并说明", r["ok"] and r["mode"] == "draft" and r["remote_id"] == "MEDIA1"
      and "未认证" in r["note"] and "草稿箱" in r["note"], r)
stub(Resp(200, {"access_token": "ACCESS1"}), Resp(200, {"media_id": "MEDIA1"}),
     Resp(200, {"errcode": 0, "errmsg": "ok", "publish_id": "P1"}))
r = wx.publish(V, WX, "publish")
check("提交发布只记「已提交」，不记已发布", r["mode"] == "submitted" and r["remote_id"] == "P1", r)
f = stub(Resp(200, {"access_token": "ACCESS1"}),
         Resp(200, {"publish_id": "P1", "publish_status": 0,
                    "article_detail": {"count": 1, "item": [{"idx": 1, "article_url": "https://mp.weixin.qq.com/s/abc"}]}}))
r = wx.status(WX, "P1")
check("freepublish/get 查到已发表和文章链接", f.calls[1]["url"] == "https://api.weixin.qq.com/cgi-bin/freepublish/get"
      and body_of(f.calls[1]) == {"publish_id": "P1"} and r["mode"] == "published"
      and r["url"] == "https://mp.weixin.qq.com/s/abc", r)
stub(Resp(200, {"access_token": "ACCESS1"}), Resp(200, {"publish_id": "P1", "publish_status": 4}))
check("审核没通过 → failed", wx.status(WX, "P1")["mode"] == "failed")
f = stub()
e = err_of(lambda: wx.publish(V, {**WX, "thumb_media_id": ""}, "draft"))
check("没封面 → 本地拒绝、提示上传", e and e.status_code == 400 and "封面" in str(e) and not f.calls, str(e))
f = stub()
e = err_of(lambda: wx.publish({**V, "title": "标" * 33}, WX, "draft"))
check("标题超 32 字 → 本地拒绝", e and e.status_code == 400 and "32" in str(e) and not f.calls, str(e))
e = err_of(lambda: wx.publish({**V, "digest": "摘" * 121}, WX, "draft"))
check("摘要超 120 字 → 本地拒绝", e and e.status_code == 400 and "120" in str(e), str(e))
e = err_of(lambda: wx.publish({**V, "body": "字" * 20000}, WX, "draft"))
check("正文 ≥2 万字 → 本地拒绝", e and e.status_code == 400 and "2 万" in str(e), str(e))
check("作者超 16 字保存时就拒", err_of(lambda: wx.normalize({"appid": "a", "secret": "b", "author": "作" * 17})) is not None)
check("封面 ID 保存时可以先空着", wx.normalize({"appid": "a", "secret": "b"})["thumb_media_id"] == "")
f = stub(Resp(200, {"access_token": "ACCESS1"}), Resp(200, {"media_id": "COVER1", "url": "http://mmbiz/x"}))
r = wx.upload_cover(WX, "封面.PNG", b"\x89PNG....")
c = f.calls[1]
check("上传封面：add_material?type=image，multipart 字段 media", c["url"] == "https://api.weixin.qq.com/cgi-bin/material/add_material"
      and c["params"] == {"access_token": "ACCESS1", "type": "image"} and c["files"]["media"][2] == "image/png"
      and r["thumb_media_id"] == "COVER1", c)
check("封面格式不对被拒", err_of(lambda: wx.upload_cover(WX, "a.webp", b"x")) is not None)
f = stub(Resp(200, {"access_token": "ACCESS1"}), Resp(200, {"errcode": 40007, "errmsg": "invalid media_id"},
                                                     {"Content-Type": "application/json"}))
e = err_of(lambda: wx.test(WX))
check("测试连接用 get_material 核对封面 ID", f.calls[1]["url"].endswith("/material/get_material") and e and "封面" in str(e), str(e))
stub(Resp(200, {"errcode": 40164, "errmsg": f"invalid ip, not in whitelist {TOKEN}"}))
e = err_of(lambda: wx.publish(V, WX, "draft"))
check("40164 → 提示加 IP 白名单", e and "白名单" in str(e) and no_token_in(e), str(e))
stub(Resp(200, {"errcode": 89503, "errmsg": "need confirm"}))
check("89503 → 要管理员确认", "管理员确认" in str(err_of(lambda: wx.publish(V, WX, "draft"))))
stub(Resp(200, {"access_token": "ACCESS1"}), Resp(200, {"media_id": "MEDIA1"}), Resp(200, {"errcode": 53503}))
check("53503 → 草稿没通过发布检查", "发布检查" in str(err_of(lambda: wx.publish(V, WX, "publish"))))
stub(Resp(200, {"errcode": 99999, "errmsg": "strange"}))
e = err_of(lambda: wx.publish(V, WX, "draft"))
check("未知错误码 → 原样给错误码，不说 400", e and "错误码 99999" in str(e) and "400" not in str(e), str(e))
stub(Resp(401, {}))
check("401 → 授权失效", "授权失效" in str(err_of(lambda: wx.publish(V, WX, "draft"))))
stub(Resp(429, {}))
check("429 → 平台限流", "平台限流" in str(err_of(lambda: wx.publish(V, WX, "draft"))))
stub(Resp(200, {"errcode": 45009}))
check("errcode 45009 → 平台限流", "平台限流" in str(err_of(lambda: wx.publish(V, WX, "draft"))))

# ----------------------------------------------------------------- G
print("\nG) Shopify")
import app.publishers.shopify as SHM  # noqa: E402
sh = PUBLISHERS["shopify"]
SH = {"shop": "demo-shop.myshopify.com", "access_token": TOKEN, "api_version": "", "client_id": "", "client_secret": ""}
f = stub(Resp(200, {"data": {"productCreate": {"product": {"id": "gid://shopify/Product/777", "handle": "x",
                                                           "status": "DRAFT"}, "userErrors": []}}}))
r = sh.publish(V, SH, "draft")
c = f.calls[0]
check("POST /admin/api/{版本}/graphql.json", c["method"] == "POST"
      and c["url"] == "https://demo-shop.myshopify.com/admin/api/2026-07/graphql.json", c["url"])
check("X-Shopify-Access-Token 头", c["headers"]["X-Shopify-Access-Token"] == TOKEN)
p = c["json"]["variables"]["product"]
check("productCreate 变量：标题/描述/SEO/DRAFT", "productCreate(product: $product)" in c["json"]["query"]
      and p["title"] == "春季新品" and p["status"] == "DRAFT" and "<ul><li>防水</li>" in p["descriptionHtml"]
      and p["seo"] == {"title": "SEO 标题", "description": "SEO 描述"}, p)
check("返回商品 gid 和后台链接", r["remote_id"] == "gid://shopify/Product/777"
      and r["url"] == "https://admin.shopify.com/store/demo-shop/products/777" and r["mode"] == "draft", r)
stub(Resp(200, {"data": {"productCreate": {"product": {"id": "gid://shopify/Product/8", "status": "ACTIVE"},
                                           "userErrors": []}}}))
r = sh.publish(V, SH, "active")
check("在售模式叫 active 不叫 publish，并说明没上销售渠道", r["mode"] == "active" and "销售渠道" in r["note"]
      and sh.modes == ["draft", "active"], r)
f = stub(Resp(200, {"data": {"shop": {"name": "Demo"},
                             "currentAppInstallation": {"accessScopes": [{"handle": "write_products"}]}}}))
check("测试连接查 shop.name 和 accessScopes", sh.test(SH)["account"] == "Demo" and "shop { name }" in f.calls[0]["json"]["query"]
      and "accessScopes" in f.calls[0]["json"]["query"])
stub(Resp(200, {"data": {"shop": {"name": "Demo"},
                         "currentAppInstallation": {"accessScopes": [{"handle": "read_products"}]}}}))
e = err_of(lambda: sh.test(SH))
check("缺 write_products → 测试不通过", e and "write_products" in str(e), str(e))
SHC = {**SH, "access_token": "", "client_id": "CID", "client_secret": TOKEN}
SHM._TOKENS.clear()
clock = [1000.0]
SHM._now = lambda: clock[0]
f = stub(Resp(200, {"access_token": "shpat_new1", "scope": "write_products", "expires_in": 86399}),
         Resp(200, {"data": {"productCreate": {"product": {"id": "gid://shopify/Product/1"}, "userErrors": []}}}),
         Resp(200, {"data": {"productCreate": {"product": {"id": "gid://shopify/Product/2"}, "userErrors": []}}}))
sh.publish(V, SHC, "draft")
sh.publish(V, SHC, "draft")
c0 = f.calls[0]
check("client credentials 换口令（表单、无 scope）", c0["url"] == "https://demo-shop.myshopify.com/admin/oauth/access_token"
      and c0["data"] == {"grant_type": "client_credentials", "client_id": "CID", "client_secret": TOKEN}, c0)
check("换来的口令缓存复用", len(f.calls) == 3 and f.calls[1]["headers"]["X-Shopify-Access-Token"] == "shpat_new1"
      and f.calls[2]["headers"]["X-Shopify-Access-Token"] == "shpat_new1")
clock[0] += 86399
f = stub(Resp(200, {"access_token": "shpat_new2", "expires_in": 86399}),
         Resp(200, {"data": {"productCreate": {"product": {"id": "gid://shopify/Product/3"}, "userErrors": []}}}))
sh.publish(V, SHC, "draft")
check("24 小时后自动重新换口令", f.calls[0]["url"].endswith("/admin/oauth/access_token")
      and f.calls[1]["headers"]["X-Shopify-Access-Token"] == "shpat_new2")
SHM._TOKENS.clear()
stub(Resp(400, {"error": "shop_not_permitted", "error_description": "..."}))
check("shop_not_permitted → 说应用和店铺不在同一组织", "同一个组织" in str(err_of(lambda: sh.publish(V, SHC, "draft"))))
check("Client ID/Secret 和旧口令至少一种", err_of(lambda: sh.normalize({"shop": "a", "access_token": ""})) is not None
      and sh.normalize({"shop": "a", "client_id": "c", "client_secret": "s"})["shop"] == "a.myshopify.com")
stub(Resp(401, {"errors": "[API] Invalid API key or access token"}))
check("401 → 授权失效", "授权失效" in str(err_of(lambda: sh.publish(V, SH, "draft"))))
stub(Resp(429, {}))
check("429 → 平台限流", "平台限流" in str(err_of(lambda: sh.publish(V, SH, "draft"))))
stub(Resp(200, {"errors": [{"message": "Throttled", "extensions": {"code": "THROTTLED"}}]}))
check("GraphQL THROTTLED → 平台限流", "平台限流" in str(err_of(lambda: sh.publish(V, SH, "draft"))))
check("非 myshopify 域名被拒", err_of(lambda: sh.normalize({"shop": "evil.com", "access_token": "x"})) is not None)
check("店名自动补 .myshopify.com", sh.normalize({"shop": "https://Demo-Shop.myshopify.com/admin", "access_token": "x"})["shop"]
      == "demo-shop.myshopify.com")

# ----------------------------------------------------------------- H
print("\nH) 官网 WordPress")
import app.publishers.website as WPM  # noqa: E402
wp = PUBLISHERS["website"]
WP = {"site_url": "https://blog.example.com", "username": "editor", "app_password": TOKEN}
WPM._ROUTE_FORM.clear()
f = stub(Resp(201, {"id": 55, "link": "https://blog.example.com/?p=55", "status": "draft"}))
r = wp.publish(V, WP, "draft")
c = f.calls[0]
check("POST {site}/wp-json/wp/v2/posts", c["method"] == "POST" and c["url"] == "https://blog.example.com/wp-json/wp/v2/posts")
check("Basic 认证 + 不跟随跳转", c["auth"] == ("editor", TOKEN) and c["allow_redirects"] is False)
check("body：title/content/excerpt/status", c["json"]["title"] == "春季新品" and c["json"]["status"] == "draft"
      and c["json"]["excerpt"] == "一句话摘要" and "<h2>为什么</h2>" in c["json"]["content"], c["json"])
check("返回文章 id 和链接", r["remote_id"] == "55" and r["url"] == "https://blog.example.com/?p=55")
f = stub(Resp(200, {"id": 1, "name": "Editor", "capabilities": {"edit_posts": True, "publish_posts": True}}))
r = wp.test(WP)
check("测试连接 users/me?context=edit", r["account"] == "Editor" and "note" not in r
      and f.calls[0]["params"] == {"context": "edit"} and f.calls[0]["url"].endswith("/wp-json/wp/v2/users/me"))
stub(Resp(200, {"id": 2, "name": "Sub", "capabilities": {"read": True}}))
e = err_of(lambda: wp.test(WP))
check("订阅者（没 edit_posts）→ 测试不通过", e and "写文章权限" in str(e), str(e))
stub(Resp(200, {"id": 3, "name": "Con", "capabilities": {"edit_posts": True}}))
check("投稿者（没 publish_posts）→ 提示只能存草稿", "只能存草稿" in wp.test(WP).get("note", ""))
f = stub(Resp(200, None), Resp(201, {"id": 56, "link": "https://blog.example.com/?p=56", "status": "draft"}))
r = wp.publish(V, WP, "draft")
c1 = f.calls[1]
check("朴素固定链接：/wp-json/ 回 HTML → 改走 ?rest_route=", c1["url"] == "https://blog.example.com/"
      and c1["params"] == {"rest_route": "/wp/v2/posts"} and r["remote_id"] == "56", c1)
f = stub(Resp(200, {"id": 1, "name": "E"}))
wp.test(WP)
check("记住 ?rest_route= 形式，下次直接用", f.calls[0]["url"] == "https://blog.example.com/"
      and f.calls[0]["params"] == {"rest_route": "/wp/v2/users/me", "context": "edit"}, f.calls[0])
WPM._ROUTE_FORM.clear()
stub(Resp(200, None), Resp(200, None))
e = err_of(lambda: wp.publish(V, WP, "draft"))
check("两种地址都回 HTML → 报错，不当成功", e and "WordPress" in str(e), str(e))
stub(Resp(201, {"code": "ok"}))
e = err_of(lambda: wp.publish(V, WP, "draft"))
check("2xx 但没有文章 id → 报错，不当成功", e is not None and e.status_code == 502, str(e))
e = err_of(lambda: wp.normalize({"site_url": "https://blog.example.com", "username": "小明", "app_password": "x"}))
check("中文用户名保存时就拒（不会 500）", e and e.status_code == 400 and "登录用户名" in str(e), str(e))
B.SESSION.request = lambda *a, **k: (_ for _ in ()).throw(UnicodeEncodeError("latin-1", "小", 0, 1, "x"))
e = err_of(lambda: wp.publish(V, {**WP, "username": "小明"}, "draft"))
check("请求时编码出错 → 转成中文提示", e and e.status_code == 400, str(e))
stub(Resp(401, {"code": "incorrect_password", "message": "bad"}))
check("401 → 授权失效", "授权失效" in str(err_of(lambda: wp.publish(V, WP, "draft"))))
stub(Resp(429, {}))
check("429 → 平台限流", "平台限流" in str(err_of(lambda: wp.publish(V, WP, "draft"))))
check("SSRF：http://127.0.0.1 被拒", err_of(lambda: B.check_public_https("http://127.0.0.1")) is not None)
check("SSRF：https://127.0.0.1 被拒", err_of(lambda: B.check_public_https("https://127.0.0.1")) is not None)
check("SSRF：https://169.254.169.254 被拒", err_of(lambda: B.check_public_https("https://169.254.169.254")) is not None)
_orig = B._getaddrinfo
B._getaddrinfo = lambda host, port: [(2, 1, 6, "", ("10.0.0.5", port))]
check("SSRF：域名解析到内网被拒", err_of(lambda: B.check_public_https("https://intranet.example.com")) is not None)
B._getaddrinfo = _orig
check("公网 https 放行", B.check_public_https("https://blog.example.com/") == "https://blog.example.com")

# ----------------------------------------------------------------- I
print("\nI) 账号存储")
acc_path = os.path.join(TMP, "acc_unit.json")
acc = PublishAccounts(acc_path)
XFULL = {"api_key": "CK", "api_secret": "S1", "access_token": "1-AT", "access_token_secret": TOKEN}
acc.save("x", XFULL)
check("文件权限 600", (os.stat(acc_path).st_mode & 0o777) == 0o600, oct(os.stat(acc_path).st_mode & 0o777))
acc.save("x", {**XFULL, "access_token_secret": ""})
check("密钥留空 = 沿用旧值", acc.creds("x")["access_token_secret"] == TOKEN)
check("对外视图只露末 4 位", acc.public("x")["values"]["access_token_secret"] == "••••3456")
acc.set_account("x", "@brand")
acc.patch_creds("x", {"api_key": "CK2", "nope": "x"})
check("patch_creds 只改已有字段、不清测试状态", acc.creds("x")["api_key"] == "CK2" and "nope" not in acc.creds("x")
      and acc.public("x")["account"] == "@brand")
e = err_of(lambda: acc.save("facebook", {"page_id": "123"}))
check("缺必填项被拒", e and e.status_code == 400 and "主页访问口令" in str(e), str(e))
e = err_of(lambda: acc.save("website", {"site_url": "http://127.0.0.1", "username": "a", "app_password": "b"}))
check("保存时就挡掉内网地址", e is not None)

# ----------------------------------------------------------------- K
print("\nK) TikTok")
import app.publishers.tiktok as TTM  # noqa: E402
tt = PUBLISHERS["tiktok"]
TTM._sleep = lambda s: None
TT = {"access_token": TOKEN, "client_key": "", "client_secret": "", "refresh_token": ""}
# 直接发布：用户在发布框里选的
OPT = {"privacy_level": "SELF_ONLY", "allow_comment": True, "allow_duet": True, "allow_stitch": False,
       "brand_organic": False, "brand_content": False, "music_confirmed": True}
VID = {"type": "video", "urls": ["https://cdn.example.com/v/a.mp4"]}
PICS = {"type": "photos", "urls": ["https://cdn.example.com/p/1.jpg", "https://cdn.example.com/p/2.jpg"], "cover_index": 1}
TV = {**SHORT, "media": VID}
f = stub()
e = err_of(lambda: tt.publish(SHORT, TT, "draft"))
check("纯文字 → 400「不能发纯文字」，不发请求", e and e.status_code == 400 and "不能发纯文字" in str(e) and not f.calls, str(e))
e = err_of(lambda: tt.publish({**SHORT, "media": {"type": "video", "urls": ["http://x.com/a.mp4"]}}, TT, "draft"))
check("媒体链接不是 https → 400", e and e.status_code == 400 and not f.calls, str(e))
e = err_of(lambda: tt.publish({**SHORT, "media": {"type": "video", "urls": ["https://a/1.mp4", "https://a/2.mp4"]}}, TT, "draft"))
check("一条视频放两个链接 → 400", e and e.status_code == 400, str(e))
e = err_of(lambda: tt.publish({"body": "😀" * 1101, "media": VID}, TT, "publish"))
check("视频文案按 UTF-16 算超 2200 → 400", e and e.status_code == 400 and "2200" in str(e) and not f.calls, str(e))
e = err_of(lambda: tt.publish({**SHORT, "title": "t" * 91, "media": PICS}, TT, "draft"))
check("图文标题超 90 → 400", e and e.status_code == 400 and "90" in str(e), str(e))
e = err_of(lambda: tt.publish({**SHORT, "media": {"type": "photos", "urls": ["https://cdn.example.com/p/1.PNG"]}}, TT, "draft"))
check("图文用 PNG → 400「只支持 JPG / WebP」，不发请求", e and e.status_code == 400 and "JPG / WebP" in str(e) and not f.calls, str(e))
e = err_of(lambda: tt.publish({**SHORT, "media": {"type": "video", "urls": ["https://cdn.example.com/v/a.avi"]}}, TT, "draft"))
check("视频用 .avi → 400「只支持 MP4 / MOV / WebM」", e and e.status_code == 400 and "MP4" in str(e) and not f.calls, str(e))
check("没扩展名的签名链接放行（交给 TikTok 判断）", tt.validate({**SHORT, "media": {
    "type": "photos", "urls": ["https://cdn.example.com/img/abc?sig=1", "https://cdn.example.com/p/2.webp"]}}, "draft")["type"] == "photos")
e = err_of(lambda: tt.publish(TV, TT, "publish"))
check("直接发布没选可见范围 → 400（不能有默认值），不发请求", e and e.status_code == 400 and "自己选可见范围" in str(e)
      and not f.calls, str(e))
e = err_of(lambda: tt.publish({**TV, "options": {**OPT, "brand_content": True}}, TT, "publish"))
check("合作推广 + 仅自己可见 → 400「不能设成仅自己可见」，不发请求", e and e.status_code == 400
      and "合作推广内容不能设成仅自己可见" in str(e) and not f.calls, str(e))
e = err_of(lambda: tt.publish({**TV, "options": {**OPT, "music_confirmed": False}}, TT, "publish"))
check("没确认音乐使用声明 → 400", e and e.status_code == 400 and "Music Usage" in str(e) and not f.calls, str(e))
check("账号字段里不再有可见范围/商业披露（改成发布时选）",
      {x["name"] for x in tt.fields} == {"access_token", "client_key", "client_secret", "refresh_token"})

ok = {"code": "ok", "message": "", "log_id": "L1"}
f = stub(Resp(200, {"data": {"creator_username": "brand", "creator_nickname": "Brand", "comment_disabled": True,
                             "duet_disabled": False, "stitch_disabled": True,
                             "privacy_level_options": ["PUBLIC_TO_EVERYONE", "SELF_ONLY"]}, "error": ok}),
         Resp(200, {"data": {"publish_id": "v_pub_1"}, "error": ok}),
         Resp(200, {"data": {"status": "PROCESSING_DOWNLOAD"}, "error": ok}),
         Resp(200, {"data": {"status": "PUBLISH_COMPLETE", "publicaly_available_post_id": [7300000000001]}, "error": ok}))
r = tt.publish({**TV, "options": OPT}, TT, "publish")
c0, c1, c2 = f.calls[0], f.calls[1], f.calls[2]
check("直接发布：先 POST creator_info/query", c0["method"] == "POST"
      and c0["url"] == "https://open.tiktokapis.com/v2/post/publish/creator_info/query/"
      and c0["headers"]["Authorization"] == "Bearer " + TOKEN
      and c0["headers"]["Content-Type"] == "application/json; charset=UTF-8", c0)
j = c1["json"]
check("再 POST video/init：PULL_FROM_URL + 用户选的可见范围；账号关掉的评论不能打开，用户没勾的拼接关掉",
      c1["url"] == "https://open.tiktokapis.com/v2/post/publish/video/init/"
      and j["source_info"] == {"source": "PULL_FROM_URL", "video_url": VID["urls"][0]}
      and j["post_info"]["privacy_level"] == "SELF_ONLY" and j["post_info"]["title"] == "Hello world\n\n#news"
      and j["post_info"]["disable_comment"] is True and j["post_info"]["disable_duet"] is False
      and j["post_info"]["disable_stitch"] is True
      and j["post_info"]["brand_content_toggle"] is False and j["post_info"]["brand_organic_toggle"] is False, j)
check("轮询 status/fetch 带 publish_id", c2["url"] == "https://open.tiktokapis.com/v2/post/publish/status/fetch/"
      and c2["json"] == {"publish_id": "v_pub_1"} and len(f.calls) == 4)
check("PUBLISH_COMPLETE → 发布成功并给链接", r["mode"] == "publish" and r["remote_id"] == "v_pub_1"
      and r["url"] == "https://www.tiktok.com/@brand/video/7300000000001", r)

f = stub(Resp(200, {"data": {"privacy_level_options": ["PUBLIC_TO_EVERYONE", "FOLLOWER_OF_CREATOR"]}, "error": ok}))
e = err_of(lambda: tt.publish({**TV, "options": OPT}, TT, "publish"))
check("选的可见范围不在账号选项里 → 400 列出可选项，不调 init", e and e.status_code == 400
      and "PUBLIC_TO_EVERYONE" in str(e) and len(f.calls) == 1, str(e))
e = err_of(lambda: tt.publish({**TV, "options": {**OPT, "privacy_level": "public"}}, TT, "publish"))
check("可见范围只能是四个官方值", e and e.status_code == 400)
f = stub(Resp(200, {"data": {"privacy_level_options": ["PUBLIC_TO_EVERYONE", "SELF_ONLY"], "creator_username": "b"}, "error": ok}),
         Resp(200, {"data": {"publish_id": "v_2"}, "error": ok}),
         Resp(200, {"data": {"status": "PUBLISH_COMPLETE"}, "error": ok}))
r = tt.publish({**TV, "options": {**OPT, "privacy_level": "PUBLIC_TO_EVERYONE", "brand_content": True}}, TT, "publish")
check("合作推广 + 公开 → brand_content_toggle=true；公开但还没链接 → 提示审核后才有链接",
      f.calls[1]["json"]["post_info"]["brand_content_toggle"] is True and "审核通过" in r["note"], r)
f = stub(Resp(200, {"data": {"privacy_level_options": ["SELF_ONLY"], "creator_username": "b"}, "error": ok}),
         Resp(200, {"data": {"publish_id": "v_3"}, "error": ok}),
         Resp(200, {"data": {"status": "PUBLISH_COMPLETE"}, "error": ok}))
r = tt.publish({**TV, "options": OPT}, TT, "publish")
check("仅自己可见发完 → 明说「仅自己可见」，不说「审核后有链接」", "仅自己可见" in r["note"]
      and "审核通过" not in r["note"] and r["url"] is None, r)
f = stub(Resp(200, {"data": {"publish_id": "v_4"}, "error": ok}),
         Resp(500, {"error": {"code": "internal_error", "message": "boom"}}))
r = tt.publish(TV, TT, "draft")
check("init 成功后查状态出错 → submitted + UNKNOWN + 提示别重发（保住 publish_id）", r["mode"] == "submitted"
      and r["remote_id"] == "v_4" and r["raw_status"] == "UNKNOWN" and "别重发" in r["note"], r)
f = stub(Resp(200, {"data": {"creator_nickname": "Brand", "creator_username": "brand", "privacy_level_options": ["SELF_ONLY", "BAD"],
                             "comment_disabled": False, "duet_disabled": True, "stitch_disabled": False,
                             "max_video_post_duration_sec": 600}, "error": ok}))
ci = tt.creator_info(dict(TT))
check("creator_info：昵称、可选范围（只留官方值）、被关掉的互动、最长时长", ci["nickname"] == "Brand"
      and ci["privacy_level_options"] == ["SELF_ONLY"] and ci["duet_disabled"] is True
      and ci["max_video_post_duration_sec"] == 600, ci)

f = stub(Resp(200, {"data": {"publish_id": "p_1"}, "error": ok}),
         Resp(200, {"data": {"status": "SEND_TO_USER_INBOX"}, "error": ok}))
r = tt.publish({**SHORT, "title": "春季", "media": PICS}, TT, "draft")
j = f.calls[0]["json"]
check("图文草稿：content/init + MEDIA_UPLOAD + PHOTO，不调 creator_info",
      f.calls[0]["url"] == "https://open.tiktokapis.com/v2/post/publish/content/init/"
      and j["post_mode"] == "MEDIA_UPLOAD" and j["media_type"] == "PHOTO"
      and j["source_info"] == {"source": "PULL_FROM_URL", "photo_images": PICS["urls"], "photo_cover_index": 1}
      and j["post_info"] == {"title": "春季", "description": "Hello world\n\n#news"}, j)
check("SEND_TO_USER_INBOX → 草稿、提示去 App 完成", r["mode"] == "draft" and "收件箱" in r["note"], r)

f = stub(Resp(200, {"data": {"privacy_level_options": ["SELF_ONLY"], "creator_username": "b"}, "error": ok}),
         Resp(200, {"data": {"publish_id": "p_2"}, "error": ok}),
         Resp(200, {"data": {"status": "PUBLISH_COMPLETE"}, "error": ok}))
tt.publish({**SHORT, "media": PICS, "options": {**OPT, "brand_organic": True}}, TT, "publish")
pi = f.calls[1]["json"]["post_info"]
check("图文直发：DIRECT_POST + privacy + 商业披露 own；图文只有评论开关", f.calls[1]["json"]["post_mode"] == "DIRECT_POST"
      and pi["privacy_level"] == "SELF_ONLY" and pi["brand_organic_toggle"] is True and pi["brand_content_toggle"] is False
      and "auto_add_music" in pi and pi["disable_comment"] is False and "disable_duet" not in pi, pi)

f = stub(Resp(200, {"data": {"publish_id": "v_in_1"}, "error": ok}),
         Resp(200, {"data": {"status": "PROCESSING_DOWNLOAD"}, "error": ok}), *[Resp(200, {"data": {"status": "PROCESSING_DOWNLOAD"}, "error": ok}) for _ in range(10)])
r = tt.publish(TV, TT, "draft")
check("视频草稿走 inbox/video/init，只有 source_info", f.calls[0]["url"] == "https://open.tiktokapis.com/v2/post/publish/inbox/video/init/"
      and f.calls[0]["json"] == {"source_info": {"source": "PULL_FROM_URL", "video_url": VID["urls"][0]}}, f.calls[0])
check("30 秒还在处理 → submitted，提示查结果；收件箱视频提示粘贴文案", r["mode"] == "submitted" and "查结果" in r["note"]
      and "粘贴文案" in r["note"], r)
stub(Resp(200, {"data": {"status": "FAILED", "fail_reason": "video_pull_failed"}, "error": ok}))
s = tt.status(TT, "v_in_1")
check("status() 查到 FAILED → failed + 中文原因（含不能跳转、1 小时有效）", s["mode"] == "failed" and "拉不到视频" in s["note"]
      and "3xx" in s["note"] and "1 小时" in s["note"], s)
stub(Resp(403, {"data": {}, "error": {"code": "url_ownership_unverified", "message": "x"}}))
e = err_of(lambda: tt.publish(TV, TT, "draft"))
check("url_ownership_unverified → 提示去验证域名", e and "验证" in str(e) and "域名" in str(e), str(e))
stub(Resp(403, {"error": {"code": "unaudited_client_can_only_post_to_private_accounts", "message": ""}}))
e = err_of(lambda: tt.publish(TV, TT, "draft"))
check("未过审应用 → 提示只能 SELF_ONLY", e and "SELF_ONLY" in str(e), str(e))
TTR = {**TT, "client_key": "CK", "client_secret": "CS", "refresh_token": "rft.OLD"}
f = stub(Resp(401, {"error": {"code": "access_token_invalid", "message": TOKEN}}),
         Resp(200, {"access_token": "act.NEW", "refresh_token": "rft.NEW", "expires_in": 86400}),
         Resp(200, {"data": {"publish_id": "p_3"}, "error": ok}),
         Resp(200, {"data": {"status": "SEND_TO_USER_INBOX"}, "error": ok}))
creds_tt = dict(TTR)
tt.publish(TV, creds_tt, "draft")
check("口令过期 → POST /v2/oauth/token/ 续口令后重试，新口令写回 creds",
      f.calls[1]["url"] == "https://open.tiktokapis.com/v2/oauth/token/"
      and f.calls[1]["data"] == {"client_key": "CK", "client_secret": "CS", "grant_type": "refresh_token", "refresh_token": "rft.OLD"}
      and f.calls[2]["headers"]["Authorization"] == "Bearer act.NEW"
      and creds_tt["access_token"] == "act.NEW" and creds_tt["refresh_token"] == "rft.NEW", f.calls[1])

# ----------------------------------------------------------------- L
print("\nL) 抖音")
dy = PUBLISHERS["douyin"]
DY = {"client_key": "", "client_secret": "", "auth_code": "", "open_id": "OPEN1", "access_token": TOKEN, "refresh_token": ""}


class DResp(Resp):
    """可流式读的下载响应。"""

    def __init__(self, content=b"", headers=None, status=200):
        super().__init__(status, None, headers or {})
        self.content = content
        self.closed = False

    def iter_content(self, n):
        for i in range(0, len(self.content), 7):
            yield self.content[i:i + 7]

    def close(self):
        self.closed = True


f = stub()
e = err_of(lambda: dy.publish(SHORT, DY, "private"))
check("抖音纯文字 → 400「不能发纯文字」，不发请求", e and e.status_code == 400 and "不能发纯文字" in str(e) and not f.calls, str(e))
e = err_of(lambda: dy.publish({"body": "长" * 1001, "media": VID}, DY, "private"))
check("文案超 1000 → 400，不下载", e and e.status_code == 400 and "1000" in str(e) and not f.calls, str(e))

dl = DResp(b"VIDEOBYTES" * 3, {"Content-Type": "video/mp4", "Content-Length": "30"})
f = stub(dl, Resp(200, {"data": {"video": {"video_id": "v0200f", "width": 1, "height": 1}, "error_code": 0},
                        "extra": {"error_code": 0}}),
         Resp(200, {"data": {"item_id": "@9VxS1", "error_code": 0, "description": ""}, "extra": {"error_code": 0}}))
r = dy.publish({"title": "新品", **SHORT, "media": VID}, DY, "private")
c0, c1, c2 = f.calls
check("先流式下载视频（不自动跟随跳转）", c0["method"] == "GET" and c0["url"] == VID["urls"][0]
      and c0["stream"] is True and c0["allow_redirects"] is False and dl.closed)
check("upload_video：access-token 头 + open_id + multipart 字段 video + 长超时（10, 300）",
      c1["url"] == "https://open.douyin.com/api/douyin/v1/video/upload_video/"
      and c1["headers"]["access-token"] == TOKEN and c1["params"] == {"open_id": "OPEN1"} and c1["timeout"] == (10, 300)
      and c1["files"]["video"][1] == b"VIDEOBYTES" * 3 and c1["files"]["video"][2] == "video/mp4"
      and "Content-Type" not in c1["headers"], c1)
check("create_video：video_id + text（标题+正文+#话题）+ 仅自己可见",
      c2["url"] == "https://open.douyin.com/api/douyin/v1/video/create_video/"
      and c2["json"] == {"video_id": "v0200f", "text": "新品\nHello world\n\n#news", "private_status": 1}
      and c2["headers"]["Content-Type"] == "application/json", c2["json"])
check("返回 item_id", r["remote_id"] == "@9VxS1" and r["mode"] == "private", r)

img = lambda: DResp(b"\xff\xd8IMG", {"Content-Type": "image/jpeg"})
up = lambda i: Resp(200, {"data": {"image": {"image_id": f"img{i}"}, "error_code": 0}, "extra": {"error_code": 0}})
f = stub(img(), up(1), img(), up(2),
         Resp(200, {"data": {"item_id": "@pic", "error_code": 0}, "extra": {"error_code": 0}}))
dy.publish({**SHORT, "media": PICS}, DY, "publish")
check("图文：封面挪到第一张，逐张 upload_image（字段 image）",
      f.calls[0]["url"] == PICS["urls"][1] and f.calls[2]["url"] == PICS["urls"][0]
      and f.calls[1]["url"] == "https://open.douyin.com/api/douyin/v1/video/upload_image/" and "image" in f.calls[1]["files"])
check("create_image_text：image_list + text，不带没核实的 private_status", f.calls[4]["url"] == "https://open.douyin.com/api/douyin/v1/video/create_image_text/"
      and f.calls[4]["json"] == {"image_list": ["img1", "img2"], "text": "Hello world\n\n#news"}, f.calls[4])
f = stub()
e = err_of(lambda: dy.publish({**SHORT, "media": PICS}, DY, "private"))
check("图文 + 仅自己可见 → 400（没核实，怕误公开），不下载", e and e.status_code == 400 and "公开发布" in str(e) and not f.calls, str(e))

f = stub()
e = err_of(lambda: dy.publish({**SHORT, "media": {"type": "video", "urls": ["https://127.0.0.1/a.mp4"]}}, DY, "private"))
check("SSRF：视频链接指向本机 → 400，不发请求", e and e.status_code == 400 and not f.calls, str(e))
_orig = B._getaddrinfo
B._getaddrinfo = lambda host, port: [(2, 1, 6, "", ("192.168.1.9", port))]
e = err_of(lambda: dy.publish({**SHORT, "media": VID}, DY, "private"))
B._getaddrinfo = _orig
check("SSRF：域名解析到内网 → 400", e and e.status_code == 400 and "内网" in str(e) and not f.calls, str(e))
f = stub(DResp(b"", {"Location": "https://10.0.0.8/x.mp4"}, status=302))
e = err_of(lambda: dy.publish({**SHORT, "media": VID}, DY, "private"))
check("SSRF：跳转到内网地址 → 400（每一跳都检查）", e and e.status_code == 400 and len(f.calls) == 1, str(e))
import app.publishers.douyin as DYM  # noqa: E402
big = DResp(b"x" * 64, {"Content-Type": "video/mp4"})
_cap = DYM.VIDEO_MAX_BYTES
DYM.VIDEO_MAX_BYTES = 50
f = stub(big)
e = err_of(lambda: dy.publish({**SHORT, "media": VID}, DY, "private"))
check("流式下载超过上限立刻中断（没有 Content-Length 也拦得住）", e and e.status_code == 400 and "MB" in str(e)
      and big.closed and len(f.calls) == 1, str(e))
f = stub(DResp(b"x", {"Content-Type": "video/mp4", "Content-Length": "999"}))
e = err_of(lambda: dy.publish({**SHORT, "media": VID}, DY, "private"))
DYM.VIDEO_MAX_BYTES = _cap
check("Content-Length 超上限 → 不读正文直接拒", e and e.status_code == 400, str(e))
stub(DResp(b"<html>", {"Content-Type": "text/html"}))
e = err_of(lambda: dy.publish({**SHORT, "media": VID}, DY, "private"))
check("链接不是视频 → 400", e and e.status_code == 400 and "不是视频" in str(e), str(e))
check("媒体链接允许带 ?签名参数", B.check_public_https("https://cdn.example.com/a.mp4?sig=1", allow_query=True)
      == "https://cdn.example.com/a.mp4?sig=1")

stub(DResp(b"V", {"Content-Type": "video/mp4"}),
     Resp(200, {"data": {"error_code": 28001018, "description": "no cap"}, "extra": {"error_code": 28001018}}))
e = err_of(lambda: dy.publish({**SHORT, "media": VID}, DY, "private"))
check("28001018 → 提示申请 video.create.bind 能力", e and "video.create.bind" in str(e), str(e))
DYR = {**DY, "client_key": "CK", "refresh_token": "rft.D1"}
creds_dy = dict(DYR)
f = stub(DResp(b"V", {"Content-Type": "video/mp4"}),
         Resp(200, {"data": {"error_code": 28001008}, "extra": {"error_code": 28001008}}),
         Resp(200, {"data": {"access_token": "act.D2", "refresh_token": "rft.D2", "error_code": 0}, "message": "success"}),
         Resp(200, {"data": {"video": {"video_id": "v2"}, "error_code": 0}, "extra": {"error_code": 0}}),
         Resp(200, {"data": {"item_id": "@x", "error_code": 0}, "extra": {"error_code": 0}}))
dy.publish({**SHORT, "media": VID}, creds_dy, "private")
check("视频上限降到 50MB（官方建议 >50MB 分片）", DYM.VIDEO_MAX_BYTES == 50 * 1024 * 1024)
check("access_token 过期 → /oauth/refresh_token/ 续上并重传", f.calls[2]["url"] == "https://open.douyin.com/oauth/refresh_token/"
      and f.calls[2]["data"] == {"client_key": "CK", "grant_type": "refresh_token", "refresh_token": "rft.D1"}
      and f.calls[3]["headers"]["access-token"] == "act.D2" and creds_dy["access_token"] == "act.D2", f.calls[2])

for code in (2190008, 10008, 2190002):
    f = stub(Resp(200, {"data": {"error_code": code, "description": "expired"}}))
    e = err_of(lambda: dy.test(dict(DY)))
    check(f"测试连接 userinfo 返回 {code}（口令过期/无效）→ 502，不再误报「口令能用」",
          e and e.status_code == 502 and "access_token" in str(e) and len(f.calls) == 1, str(e))
creds_dy = dict(DYR)
f = stub(Resp(200, {"data": {"error_code": 2190008}}),
         Resp(200, {"data": {"access_token": "act.D3", "refresh_token": "rft.D3", "open_id": "OPEN1", "error_code": 0}}),
         Resp(200, {"data": {"nickname": "小店", "error_code": 0}}))
r = dy.test(creds_dy)
check("测试连接口令过期 + 有 refresh_token → 续一次再读昵称", r["account"] == "小店"
      and f.calls[1]["url"].endswith("/oauth/refresh_token/") and f.calls[2]["data"]["access_token"] == "act.D3"
      and creds_dy["access_token"] == "act.D3", r)
stub(Resp(200, {"data": {"error_code": 2190004, "description": "no scope"}}))
r = dy.test(dict(DY))
check("其他错误码（多半没 user_info 权限）→ 不算失败，但带错误码", r["ok"] and "2190004" in r["note"], r)

DYA = {**DY, "client_key": "CKD", "client_secret": "CSD", "open_id": "", "access_token": ""}
link = dy.auth_link(DYA, "https://example.com/dy/cb")
check("抖音授权链接：/platform/oauth/connect/ + client_key + scope + redirect_uri，不含 secret",
      link.startswith("https://open.douyin.com/platform/oauth/connect/?") and "client_key=CKD" in link
      and "scope=user_info,video.create.bind" in link and "redirect_uri=https%3A%2F%2Fexample.com%2Fdy%2Fcb" in link
      and "CSD" not in link, link)
check("只填 Client Key + Secret 也能保存（先去授权）", dy.normalize(DYA)["client_key"] == "CKD")
check("什么口令都没有 → 保存就拒", err_of(lambda: dy.normalize({**DYA, "client_secret": ""})) is not None)
creds_code = {**DYA, "auth_code": "DYCODE", "open_id": "OLD", "access_token": "act.OLD", "refresh_token": "rft.OLD"}
f = stub(Resp(200, {"data": {"access_token": "act.N", "open_id": "OPEN9", "refresh_token": "rft.N", "error_code": 0}}),
         Resp(200, {"data": {"nickname": "新号", "error_code": 0}}))
r = dy.test(creds_code)
check("填了授权码（哪怕有旧口令）→ 先 /oauth/access_token/ 换口令，code 用完清空，open_id 跟着换",
      f.calls[0]["url"] == "https://open.douyin.com/oauth/access_token/"
      and f.calls[0]["json"] == {"client_key": "CKD", "client_secret": "CSD", "code": "DYCODE", "grant_type": "authorization_code"}
      and creds_code["auth_code"] == "" and creds_code["open_id"] == "OPEN9" and creds_code["access_token"] == "act.N"
      and creds_code["refresh_token"] == "rft.N" and r["account"] == "新号", (f.calls[0], r))
f = stub()
e = err_of(lambda: dy.test(dict(DYA)))
check("没授权就测试 → 400 提示去授权，不发请求", e and e.status_code == 400 and "授权" in str(e) and not f.calls, str(e))

# DNS 重绑定：检查时解析成公网，真正连接时解析到本机 → 连上后按对端 IP 拦下，一个字节都不发
import socket as _socket  # noqa: E402
import threading as _threading  # noqa: E402
import requests as _requests  # noqa: E402
srv = _socket.socket()
srv.bind(("127.0.0.1", 0))
srv.listen(1)
port = srv.getsockname()[1]
got = []


def _accept():
    try:
        conn, _ = srv.accept()
        conn.settimeout(2)
        try:
            got.append(conn.recv(100))
        except OSError:
            got.append(b"")
        conn.close()
    except OSError:
        pass


th = _threading.Thread(target=_accept, daemon=True)
th.start()
_real_gai = _socket.getaddrinfo
_socket.getaddrinfo = lambda host, *a, **k: _real_gai("127.0.0.1" if host == "rebind.example" else host, *a, **k)
B.SESSION.request = _requests.Session.request.__get__(B.SESSION)
try:
    e = err_of(lambda: B.download_public("抖音", f"https://rebind.example:{port}/a.mp4", 100, "video"))
finally:
    _socket.getaddrinfo = _real_gai
    B.SESSION.request = no_network
th.join(3)
srv.close()
check("DNS 重绑定：检查时是公网、连接时变成本机 → 400 拦下，请求没发出去", e and e.status_code == 400 and "内网" in str(e)
      and got in ([b""], []), (str(e), got))

# ----------------------------------------------------------------- M
print("\nM) Shopee 马来西亚")
import app.publishers.shopee as SPM  # noqa: E402
sp = PUBLISHERS["shopee_my"]
SPM._now = lambda: 1700000000
SP = {"partner_id": "2001887", "partner_key": "KEYabc", "shop_id": "601234", "auth_code": "",
      "access_token": "SHOPEE-AT", "refresh_token": "SHOPEE-RT", "api_host": ""}
p = sp._shop_params(SP, "/api/v2/product/update_item")
check("签名 = HMAC-SHA256(partner_key, partner_id+path+timestamp+access_token+shop_id)（对照 openssl 手算）",
      p["sign"] == "991aed7df61314e01f6bd28574ffa60fba4b3086a2c5c095a8ebd9a20521d284"
      and p == {"partner_id": 2001887, "timestamp": 1700000000, "access_token": "SHOPEE-AT", "shop_id": 601234,
                "sign": p["sign"]}, p)
check("公共接口签名 = partner_id+path+timestamp", sp._public_params(SP, "/api/v2/auth/access_token/get")["sign"]
      == "15a472ba7db9cc9a95f502a3e92567a7b9577e4b303c10110c412bd67e73c42b")
SV = {"title": "Tumbler 500ml Stainless Steel", "body": "## Why\n**Keeps** cold 24h. Fits car cup holders.",
      "hashtags": ["tumbler"], "bullets": ["BPA free"], "target": {"item_id": "88001"}}
f = stub()
e = err_of(lambda: sp.publish({**SV, "target": {}}, SP, "update"))
check("没填商品 ID → 400，不发请求", e and e.status_code == 400 and "item_id" in str(e) and not f.calls, str(e))
e = err_of(lambda: sp.publish({**SV, "target": {"item_id": "abc"}}, SP, "update"))
check("商品 ID 不是数字 → 400", e and e.status_code == 400, str(e))
e = err_of(lambda: sp.publish({**SV, "title": "T" * 121}, SP, "update"))
check("商品名超 120 → 400", e and e.status_code == 400 and "120" in str(e) and not f.calls, str(e))
e = err_of(lambda: sp.validate({**SV, "body": "Too short.", "bullets": [], "hashtags": []}, "update"))
check("描述不到 50 字符 → 400（平台规格 50–3000）", e and e.status_code == 400 and "50" in str(e), str(e))
e = err_of(lambda: sp.validate({**SV, "body": "x" * 3001}, "update"))
check("描述（含卖点和话题）超 3000 → 400", e and e.status_code == 400 and "3000" in str(e), str(e))
e = err_of(lambda: sp.validate({**SV, "hashtags": [f"tag{i}" for i in range(19)]}, "update"))
check("话题超 18 个 → 400", e and e.status_code == 400 and "18" in str(e), str(e))
f = stub(Resp(200, {"error": "", "message": "", "response": {"item_list": [
            {"item_id": 88001, "item_name": "Old name", "description_type": "normal"}]}}),
         Resp(200, {"error": "", "message": "", "response": {"item_id": 88001}}))
r = sp.publish(SV, SP, "update")
c0, c1 = f.calls
check("先 GET get_item_base_info?item_id_list= 看原商品名", c0["method"] == "GET"
      and c0["url"] == "https://partner.shopeemobile.com/api/v2/product/get_item_base_info"
      and c0["params"]["item_id_list"] == "88001" and c0["params"]["shop_id"] == 601234 and len(c0["params"]["sign"]) == 64)
check("再 POST update_item：item_id(int) + item_name + 纯文本 description",
      c1["method"] == "POST" and c1["url"] == "https://partner.shopeemobile.com/api/v2/product/update_item"
      and c1["json"] == {"item_id": 88001, "item_name": "Tumbler 500ml Stainless Steel",
                         "description": "Why\nKeeps cold 24h. Fits car cup holders.\n\n• BPA free\n\n#tumbler"}
      and c1["params"]["sign"] == "991aed7df61314e01f6bd28574ffa60fba4b3086a2c5c095a8ebd9a20521d284", c1["json"])
check("返回商品链接和原商品名", r["url"] == "https://shopee.com.my/product/601234/88001" and "Old name" in r["note"]
      and r["mode"] == "update", r)
EXT = {"item_id": 88001, "item_name": "Old", "description_type": "extended", "description_info": {"extended_description": {
    "field_list": [{"field_type": "image", "image_info": {"image_id": "IMG_A", "image_url": "https://x/a.jpg"}},
                   {"field_type": "text", "text": "old text 1"},
                   {"field_type": "image", "image_info": {"image_id": "IMG_B"}},
                   {"field_type": "text", "text": "old text 2"}]}}}
f = stub(Resp(200, {"response": {"item_list": [EXT]}}), Resp(200, {"error": "", "response": {}}))
r = sp.publish(SV, SP, "update")
fl = f.calls[1]["json"]["description_info"]["extended_description"]["field_list"]
check("图文描述（extended）商品：只换文字，原来的描述图按原位置保留",
      f.calls[1]["json"]["description_type"] == "extended" and "description" not in f.calls[1]["json"]
      and fl == [{"field_type": "image", "image_info": {"image_id": "IMG_A"}},
                 {"field_type": "text", "text": "Why\nKeeps cold 24h. Fits car cup holders.\n\n• BPA free\n\n#tumbler"},
                 {"field_type": "image", "image_info": {"image_id": "IMG_B"}}]
      and "2 张图已保留" in r["note"], (fl, r))
stub(Resp(200, {"response": {"item_list": [EXT]}}))
pv = sp.preview(SP, {"item_id": "88001"})
check("预览告诉用户描述里有几张图", pv["desc_images"] == 2 and "field_list" not in str(pv), pv)
f = stub(Resp(200, {"response": {"item_list": [{"item_id": 88001, "item_name": "Old", "description_type": "extended"}]}}))
e = err_of(lambda: sp.publish(SV, SP, "update"))
check("extended 但读不到原描述 → 不改（免得删图），不调 update_item", e and "图片" in str(e) and len(f.calls) == 1, str(e))
creds_sp = dict(SP)
f = stub(Resp(200, {"error": "invalid_acceess_token", "message": "Invalid access_token."}),
         Resp(200, {"access_token": "SHOPEE-AT2", "refresh_token": "SHOPEE-RT2", "expire_in": 14400, "error": ""}),
         Resp(200, {"response": {"item_list": [{"item_id": 88001, "item_name": "Old"}]}}),
         Resp(200, {"error": "", "response": {}}))
sp.publish(SV, creds_sp, "update")
c1 = f.calls[1]
check("口令过期 → POST /api/v2/auth/access_token/get（公共签名，body 带 refresh_token/shop_id/partner_id）",
      c1["url"] == "https://partner.shopeemobile.com/api/v2/auth/access_token/get"
      and c1["json"] == {"refresh_token": "SHOPEE-RT", "shop_id": 601234, "partner_id": 2001887}
      and c1["params"]["sign"] == "15a472ba7db9cc9a95f502a3e92567a7b9577e4b303c10110c412bd67e73c42b"
      and "access_token" not in c1["params"], c1)
check("续完用新口令重试，新的 access/refresh token 写回 creds", f.calls[2]["params"]["access_token"] == "SHOPEE-AT2"
      and creds_sp["access_token"] == "SHOPEE-AT2" and creds_sp["refresh_token"] == "SHOPEE-RT2")
f = stub(Resp(200, {"error": "error_auth", "message": "Invalid access_token."}),
         Resp(200, {"error": "error_auth", "message": "refresh token expired"}))
e = err_of(lambda: sp.publish(SV, dict(SP), "update"))
check("续口令也失败 → 提示重新授权店铺", e and "重新授权" in str(e) and len(f.calls) == 2, str(e))
creds_code = {**SP, "access_token": "", "refresh_token": "", "auth_code": "CODE1"}
f = stub(Resp(200, {"access_token": "AT9", "refresh_token": "RT9", "expire_in": 14400, "error": ""}),
         Resp(200, {"error": "", "shop_name": "Demo MY", "region": "MY"}))
r = sp.test(creds_code)
check("测试连接：用授权码换口令（/auth/token/get），code 用完清空", f.calls[0]["url"].endswith("/api/v2/auth/token/get")
      and f.calls[0]["json"] == {"code": "CODE1", "shop_id": 601234, "partner_id": 2001887}
      and creds_code["auth_code"] == "" and creds_code["access_token"] == "AT9" and r["account"] == "Demo MY", r)
creds_re = {**SP, "auth_code": "CODE2"}
f = stub(Resp(200, {"access_token": "AT_NEW", "refresh_token": "RT_NEW", "error": ""}),
         Resp(200, {"error": "", "shop_name": "Shop 2"}))
sp.test(creds_re)
check("已有旧口令时填了新授权码 → 先 /auth/token/get 换口令（重新授权能生效）",
      f.calls[0]["url"].endswith("/api/v2/auth/token/get") and f.calls[1]["params"]["access_token"] == "AT_NEW"
      and creds_re["refresh_token"] == "RT_NEW" and creds_re["auth_code"] == "", f.calls[0]["url"])
acc_sp = PublishAccounts(os.path.join(TMP, "acc_sp.json"))
acc_sp.save("shopee_my", {**SP})
acc_sp.save("shopee_my", {**SP, "access_token": "", "refresh_token": "", "partner_key": "", "auth_code": "NEWCODE"})
saved = acc_sp.creds("shopee_my")
check("保存新授权码 → 清掉旧 access/refresh token", saved["auth_code"] == "NEWCODE" and saved["access_token"] == ""
      and saved["refresh_token"] == "" and saved["partner_key"] == "KEYabc", saved)
acc_sp.save("shopee_my", {**SP})
acc_sp.save("shopee_my", {**SP, "shop_id": "777", "access_token": "", "refresh_token": "", "partner_key": ""})
saved = acc_sp.creds("shopee_my")
check("换了店铺 ID → 清掉旧口令（不再拿旧口令签新店铺）", saved["shop_id"] == "777" and saved["access_token"] == ""
      and saved["refresh_token"] == "", saved)
acc_sp.save("shopee_my", {**SP, "shop_id": "777", "access_token": "", "refresh_token": "", "partner_key": ""})
check("什么都没换 → 口令留着（密钥留空 = 沿用）", acc_sp.creds("shopee_my")["shop_id"] == "777")
acc_dy = PublishAccounts(os.path.join(TMP, "acc_dy.json"))
acc_dy.save("douyin", {"client_key": "CKD", "client_secret": "CSD"})
acc_dy.patch_creds("douyin", {"open_id": "OPEN9", "access_token": "act.N"})
acc_dy.save("douyin", {"client_key": "CKD", "open_id": ""})
check("抖音 open_id 是自动填的：表单留空保存不会把它清掉", acc_dy.creds("douyin")["open_id"] == "OPEN9"
      and acc_dy.creds("douyin")["access_token"] == "act.N")
check("Partner ID / 店铺 ID 必须是数字", err_of(lambda: sp.normalize({**SP, "shop_id": "abc"})) is not None)
bare = sp.normalize({**SP, "access_token": "", "refresh_token": "", "shop_id": ""})
f = stub()
e = err_of(lambda: sp.test(bare))
check("只存 Partner ID/Key 也能保存（先生成授权链接）；没授权就测试 → 400 提示去授权，不发请求",
      bare["partner_id"] == "2001887" and e and e.status_code == 400 and "授权" in str(e) and not f.calls, str(e))
check("接口域名只能是正式或测试域名", err_of(lambda: sp.normalize({**SP, "api_host": "evil.com"})) is not None
      and sp.normalize({**SP, "api_host": "https://partner.test-stable.shopeemobile.com/"})["api_host"] == "partner.test-stable.shopeemobile.com")
link = sp.auth_link(SP, "https://example.com/cb")
check("授权链接：auth_partner + 公共签名 + redirect", link.startswith("https://partner.shopeemobile.com/api/v2/shop/auth_partner?")
      and "partner_id=2001887" in link and "redirect=https%3A%2F%2Fexample.com%2Fcb" in link and "KEYabc" not in link, link)
check("support(key) → api", __import__("app.publishers", fromlist=["support"]).support("tiktok") == "api"
      and __import__("app.publishers", fromlist=["support"]).support("shopee_my") == "api"
      and __import__("app.publishers", fromlist=["support"]).support("douyin") == "api"
      and __import__("app.publishers", fromlist=["support"]).support("xiaohongshu") == "copy")

# ----------------------------------------------------------------- J
print("\nJ) 接口（TestClient）")
from fastapi.testclient import TestClient  # noqa: E402
from app import main as M  # noqa: E402  (导入会连数据库)
from app.draft_store import DraftStore  # noqa: E402

M.publish_accounts = PublishAccounts(os.path.join(TMP, "acc_api.json"))
M.draft_store = DraftStore(os.path.join(TMP, "drafts_api.json"))
M.settings.publish_log_path = os.path.join(TMP, "log_api.jsonl")
client = TestClient(M.app)

r = client.put("/publish/channels/facebook", json={"creds": {"page_id": "123456", "access_token": TOKEN}})
check("PUT 保存成功、返回脱敏", r.status_code == 200 and r.json()["values"]["access_token"] == "••••3456"
      and TOKEN not in r.text, r.text)
r = client.put("/publish/channels/facebook", json={"creds": {"page_id": "123456", "access_token": ""}})
check("PUT 密钥留空保持旧值", r.status_code == 200 and M.publish_accounts.creds("facebook")["access_token"] == TOKEN)
r = client.get("/publish/channels")
items = {c["key"]: c for c in r.json()}
check("GET /publish/channels 不泄露 token", r.status_code == 200 and TOKEN not in r.text and "abcdef12" not in r.text)
check("已连接的平台标 connected", items["facebook"]["connected"] is True and items["x"]["connected"] is False)
check("能自动发的平台都 supported", all(items[k]["supported"] for k in PUBLISHERS))
check("其余平台标成只能复制", items["xiaohongshu"]["supported"] is False and "复制" in items["xiaohongshu"]["reason"])
r = client.put("/publish/channels/shopify", json={"creds": {"shop": "evil.com", "access_token": TOKEN}})
check("PUT 非 myshopify 店铺 400", r.status_code == 400 and TOKEN not in r.text)
r = client.put("/publish/channels/website", json={"creds": {"site_url": "http://127.0.0.1", "username": "a",
                                                            "app_password": TOKEN}})
check("PUT 内网 WordPress 地址 400", r.status_code == 400)
r = client.post("/publish/channels/xiaohongshu/test")
check("不支持的平台测试连接 400", r.status_code == 400)

stub(Resp(200, {"name": "我的主页", "id": "123456"}))
r = client.post("/publish/channels/facebook/test")
check("测试连接成功并记住账号名", r.status_code == 200 and r.json() == {"ok": True, "account": "我的主页"}
      and client.get("/publish/channels").json()[[c["key"] for c in client.get("/publish/channels").json()].index("facebook")]["account"] == "我的主页")
stub(Resp(401, {"error": {"code": 190, "message": TOKEN}}))
r = client.post("/publish/channels/facebook/test")
check("测试连接失败 502 且不带 token", r.status_code == 502 and TOKEN not in r.text and "授权失效" in r.text, r.text)

draft = M.draft_store.create({"id": "a1", "title": "t", "url": "", "source": "文案矩阵"}, "正文", "m", "", [])
r = client.post("/publish", json={"platform": "facebook", "version": {"body": "你好"}, "draft_id": draft["id"]})
check("没审核通过的草稿不能发（不先发出去）", r.status_code == 400 and "审核" in r.text, r.text)
M.draft_store.approve(draft["id"])
stub(Resp(200, {"id": "123456_1"}))
r = client.post("/publish", json={"platform": "facebook", "version": {"body": "你好", "hashtags": ["新品"]},
                                  "draft_id": draft["id"]})
j = r.json()
check("POST /publish 成功", r.status_code == 200 and j["ok"] and j["remote_id"] == "123456_1"
      and j["mode"] == "publish" and j["url"] == "https://www.facebook.com/123456_1", r.text)
pt = M.draft_store.get(draft["id"]).get("published_to") or []
check("草稿记下 published_to", len(pt) == 1 and pt[0]["platform"] == "facebook" and pt[0]["remote_id"] == "123456_1"
      and pt[0]["at"], pt)
r = client.post("/publish", json={"platform": "facebook", "version": {"body": "你好"}, "draft_id": draft["id"]})
check("同一草稿同一平台再发：返回上次结果，不再调接口", r.status_code == 200 and r.json()["duplicate"] is True
      and r.json()["remote_id"] == "123456_1"
      and len(M.draft_store.get(draft["id"]).get("published_to") or []) == 1, r.text)
r = client.post("/publish", json={"platform": "website", "version": {"title": "t", "body": "hi"}})
check("官网不带草稿不能发", r.status_code == 400 and "draft_id" in r.text, r.text)
with open(M.settings.publish_log_path, encoding="utf-8") as fh:
    log_text = fh.read()
check("发布日志追加一行且不含 token", log_text.count("\n") == 1 and TOKEN not in log_text and "123456_1" in log_text)
r = client.post("/publish", json={"platform": "x", "version": {"body": "hi"}})
check("没连接的平台 400", r.status_code == 400 and "还没连接" in r.text)
r = client.post("/publish", json={"platform": "facebook", "mode": "draft", "version": {"body": "hi"}})
check("不支持的发布方式 400", r.status_code == 400)
r = client.post("/publish", json={"platform": "facebook", "version": {"body": "hi"}, "draft_id": "nope"})
check("草稿不存在 404（不先发出去）", r.status_code == 404)
r = client.post("/publish", json={"platform": "xiaohongshu", "version": {"body": "hi"}})
check("没接口的平台 400", r.status_code == 400 and "复制" in r.text)
r = client.get("/publish/channels")
items = {c["key"]: c for c in r.json()}
check("返回模式中文名（Shopify 在售模式写清没上渠道）", items["shopify"]["mode_labels"]["active"].startswith("设为在售")
      and items["website"]["mode_labels"] == {"draft": "存草稿", "publish": "直接发布"})

client.put("/publish/channels/linkedin", json={"creds": {"author_urn": "", "access_token": TOKEN}})
stub(Resp(200, {"sub": "abc123", "name": "Amy"}))
r = client.post("/publish/channels/linkedin/test")
check("测试连接把自动取到的 URN 存回去", r.status_code == 200
      and M.publish_accounts.creds("linkedin")["author_urn"] == "urn:li:person:abc123", r.text)

r = client.post("/publish/channels/wechat/cover", json={"filename": "a.png", "data_b64": "aGk="})
check("没连公众号先传封面 400", r.status_code == 400 and "AppID" in r.text, r.text)
client.put("/publish/channels/wechat", json={"creds": {"appid": "wx1234567890abcd", "secret": TOKEN}})
stub(Resp(200, {"access_token": "ACCESS1"}), Resp(200, {"media_id": "COVER9", "url": "http://x"}))
r = client.post("/publish/channels/wechat/cover", json={"filename": "a.png", "data_b64": "data:image/png;base64,aGk="})
check("上传封面后 media_id 自动存进账号", r.status_code == 200 and r.json()["thumb_media_id"] == "COVER9"
      and M.publish_accounts.creds("wechat")["thumb_media_id"] == "COVER9", r.text)
r = client.post("/publish/channels/wechat/cover", json={"filename": "a.png", "data_b64": "@@@"})
check("封面 base64 坏了 400", r.status_code == 400)
d2 = M.draft_store.create({"id": "a2", "title": "t", "url": "", "source": "文案矩阵"}, "正文", "m", "", [])
stub(Resp(200, {"access_token": "ACCESS1"}),
     Resp(200, {"publish_id": "P1", "publish_status": 0,
                "article_detail": {"item": [{"article_url": "https://mp.weixin.qq.com/s/abc"}]}}))
r = client.post("/publish/status", json={"platform": "wechat", "remote_id": "P1", "draft_id": d2["id"]})
pt = M.draft_store.get(d2["id"]).get("published_to") or []
check("POST /publish/status 查到已发表并记进草稿", r.status_code == 200 and r.json()["mode"] == "published"
      and pt and pt[-1]["url"] == "https://mp.weixin.qq.com/s/abc", r.text)
r = client.post("/publish/status", json={"platform": "facebook", "remote_id": "1"})
check("同步平台不用查状态 400", r.status_code == 400)

r = client.delete("/publish/channels/facebook")
check("DELETE 断开连接", r.status_code == 200 and M.publish_accounts.creds("facebook") is None)

print("\nN) 新平台接口 + 发到手机")
r = client.post("/publish", json={"platform": "tiktok", "version": {"body": "hi"}})
check("POST /publish TikTok 纯文字 → 400 中文，且在检查账号之前", r.status_code == 400 and "不能发纯文字" in r.text, r.text)
r = client.post("/publish", json={"platform": "douyin", "version": {"body": "hi"},
                                  "media": {"type": "gif", "urls": ["https://a.com/x"]}})
check("媒体类型不对 → 400 中文", r.status_code == 400 and "视频" in r.text, r.text)
r = client.post("/publish", json={"platform": "shopee_my", "mode": "update", "version": {"body": "hi"}})
check("Shopee 没给 item_id → 400", r.status_code == 400 and "item_id" in r.text, r.text)
client.put("/publish/channels/shopee_my", json={"creds": {"partner_id": "2001887", "partner_key": "KEYabc",
                                                          "shop_id": "601234", "access_token": "OLD-AT",
                                                          "refresh_token": "OLD-RT"}})
stub(Resp(200, {"error": "invalid_acceess_token", "message": "Invalid access_token."}),
     Resp(200, {"access_token": "NEW-AT", "refresh_token": "NEW-RT", "error": ""}),
     Resp(500, {"error": "error_server", "message": "boom"}))
r = client.post("/publish", json={"platform": "shopee_my", "version": {"body": "Nice tumbler for daily use. Keeps drinks cold all day."},
                                  "target": {"item_id": "88001"}})
saved = M.publish_accounts.creds("shopee_my")
check("续口令后即使发布失败，新口令也已存进账号（refresh_token 一次性）", r.status_code == 502
      and saved["access_token"] == "NEW-AT" and saved["refresh_token"] == "NEW-RT", (r.text, saved))
check("接口返回里没有 Shopee 密钥", "NEW-AT" not in r.text and "KEYabc" not in client.get("/publish/channels").text)
stub(Resp(200, {"response": {"item_list": [{"item_id": 88001, "item_name": "Old tumbler"}]}}))
r = client.post("/publish/preview", json={"platform": "shopee_my", "target": {"item_id": "88001"}})
check("POST /publish/preview 返回原商品名", r.status_code == 200 and r.json()["item_name"] == "Old tumbler", r.text)
r = client.get("/publish/channels/shopee_my/auth-link", params={"redirect": "https://example.com/cb"})
check("GET auth-link 返回签名链接", r.status_code == 200 and "auth_partner" in r.json()["url"], r.text)
r = client.get("/publish/channels/shopee_my/auth-link", params={"redirect": "javascript:alert(1)"})
check("auth-link 回调地址不合法 → 400", r.status_code == 400)
items = {c["key"]: c for c in client.get("/publish/channels").json()}
check("频道列表：三个新平台 supported、小红书/抖音/TikTok 可发到手机",
      items["tiktok"]["supported"] and items["douyin"]["supported"] and items["shopee_my"]["supported"]
      and items["xiaohongshu"]["handoff"] and items["douyin"]["handoff"] and not items["facebook"]["handoff"]
      and items["tiktok"]["default_mode"] == "draft" and items["shopee_my"]["modes"] == ["update"])

# 并发：A 正在续口令时 B 进来，B 要等 A 存完、用新口令，不能拿旧 refresh_token 再续一次
import threading  # noqa: E402
import time as _time  # noqa: E402
client.put("/publish/channels/shopee_my", json={"creds": {"partner_id": "2001887", "partner_key": "KEYabc",
                                                          "shop_id": "601234", "access_token": "C-AT", "refresh_token": "C-RT"}})
in_refresh = threading.Event()
seen = []
seen_lock = threading.Lock()


def routed(method, url, **kw):
    with seen_lock:
        seen.append((url, dict(kw.get("params") or {}), kw.get("json")))
    if url.endswith("/auth/access_token/get"):
        in_refresh.set()
        _time.sleep(0.3)
        rt = (kw.get("json") or {}).get("refresh_token")
        if rt != "C-RT":
            return Resp(200, {"error": "error_auth", "message": "refresh token invalid"})
        return Resp(200, {"access_token": "C-AT2", "refresh_token": "C-RT2", "error": ""})
    if (kw.get("params") or {}).get("access_token") == "C-AT":
        return Resp(200, {"error": "invalid_acceess_token", "message": "Invalid access_token."})
    return Resp(200, {"error": "", "response": {"item_list": [{"item_id": 88001, "item_name": "Old tumbler"}]}})


B.SESSION.request = routed
res = {}


def run(name):
    res[name] = client.post("/publish/preview", json={"platform": "shopee_my", "target": {"item_id": "88001"}})


ta = threading.Thread(target=run, args=("a",))
ta.start()
in_refresh.wait(3)
tb = threading.Thread(target=run, args=("b",))
tb.start()
ta.join(10)
tb.join(10)
B.SESSION.request = no_network
refreshes = [x for x in seen if x[0].endswith("/auth/access_token/get")]
check("两个 Shopee 请求同时来：只续一次口令，两个都成功（不误报重新授权）",
      res["a"].status_code == 200 and res["b"].status_code == 200 and len(refreshes) == 1
      and M.publish_accounts.creds("shopee_my")["refresh_token"] == "C-RT2", (res["a"].text, res["b"].text, len(refreshes)))

client.put("/publish/channels/douyin", json={"creds": {"client_key": "CKD", "client_secret": "CSD"}})
r = client.get("/publish/channels/douyin/auth-link", params={"redirect": "https://example.com/dy"})
check("GET /publish/channels/douyin/auth-link → 抖音授权链接", r.status_code == 200
      and r.json()["url"].startswith("https://open.douyin.com/platform/oauth/connect/") and "CSD" not in r.text, r.text)
r = client.get("/publish/channels/facebook/auth-link", params={"redirect": "https://example.com/x"})
check("没有授权链接的平台 → 400", r.status_code == 400, r.text)
client.put("/publish/channels/tiktok", json={"creds": {"access_token": TOKEN}})
stub(Resp(200, {"data": {"creator_nickname": "Brand", "privacy_level_options": ["SELF_ONLY"]}, "error": {"code": "ok"}}))
r = client.post("/publish/channels/tiktok/creator-info")
check("POST /publish/channels/tiktok/creator-info → 昵称和可选范围，不带口令", r.status_code == 200
      and r.json()["nickname"] == "Brand" and r.json()["privacy_level_options"] == ["SELF_ONLY"] and TOKEN not in r.text, r.text)
r = client.post("/publish", json={"platform": "tiktok", "mode": "publish", "version": {"body": "hi"},
                                  "media": {"type": "video", "urls": ["https://cdn.example.com/a.mp4"]},
                                  "options": {"privacy_level": "SELF_ONLY", "brand_content": True, "music_confirmed": True}})
check("POST /publish TikTok 合作推广 + 仅自己可见 → 400，不发请求", r.status_code == 400 and "仅自己可见" in r.text, r.text)

M._lan_ipv4 = lambda: "192.168.1.23"
r = client.get("/publish/lan-url")
check("GET /publish/lan-url → http://局域网IP:端口", r.status_code == 200 and r.json()["url"].startswith("http://192.168.1.23:")
      and "Wi-Fi" in r.json()["note"], r.text)
_real_docker = M._in_docker
M._in_docker = lambda: True
r = client.get("/publish/lan-url")
check("Docker 里没设 HANDOFF_BASE_URL → url 为空并提示去设（不给手机连不上的网桥地址）", r.status_code == 200
      and r.json()["url"] == "" and "HANDOFF_BASE_URL" in r.json()["note"], r.text)
M.settings.handoff_base_url = "http://192.168.1.88:8000"
r = client.get("/publish/lan-url")
check("设了 HANDOFF_BASE_URL → 优先用它", r.json()["url"] == "http://192.168.1.88:8000", r.text)
M.settings.handoff_base_url = ""
M._in_docker = _real_docker
M.handoff_store = M.handoff_mod.HandoffStore(os.path.join(TMP, "handoff.json"))
r = client.post("/publish/handoff", json={"platform": "xiaohongshu", "version": {
    "title": "<script>alert(1)</script>标题", "body": "正文 & <b>粗</b>", "hashtags": ["春天", "#穿搭"], "bullets": ["轻"]}})
j = r.json()
check("POST /publish/handoff → 32 位随机 token 和 /m/ 路径", r.status_code == 200 and len(j["token"]) == 32
      and j["path"] == "/m/" + j["token"], r.text)
with open(os.path.join(TMP, "handoff.json"), encoding="utf-8") as fh:
    ho = fh.read()
check("handoff.json 只存文案、不含密钥", "正文 &" in ho and TOKEN not in ho and "KEYabc" not in ho)
r = client.get(j["path"])
t = r.text
check("GET /m/{token}：手机页含标题/正文/话题和复制按钮、打开小红书", r.status_code == 200 and "复制标题" in t
      and "复制正文" in t and "复制话题" in t and "#春天 #穿搭" in t and "xhsdiscover://" in t and "• 轻" in t, t[:300])
check("文案 HTML 被转义", "<script>alert(1)</script>" not in t and "&lt;script&gt;alert(1)&lt;/script&gt;" in t
      and "&lt;b&gt;粗&lt;/b&gt;" in t and "&amp;" in t)
check("手机页不缓存、不传 Referer", r.headers.get("cache-control") == "no-store" and r.headers.get("referrer-policy") == "no-referrer")
import app.handoff as HM  # noqa: E402
_real_now = HM._now
HM._now = lambda: _real_now() + 24 * 3600 + 5
r = client.get(j["path"])
HM._now = _real_now
check("过期 token → 404", r.status_code == 404 and "失效" in r.text)
r = client.get("/m/" + "0" * 32)
check("不存在的 token → 404", r.status_code == 404)
r = client.get("/m/..%2F..%2Fetc")
check("乱写的 token → 404", r.status_code == 404)
r = client.post("/publish/handoff", json={"platform": "nope", "version": {"body": "x"}})
check("未知平台不能发到手机 404", r.status_code == 404)

hp = client.post("/publish/handoff", json={"platform": "tiktok", "version": {"body": "正文"}}).json()["path"]
t = client.get(hp, headers={"user-agent": "Mozilla/5.0 (Linux; Android 14; Pixel 8) Chrome/120 Mobile"}).text
check("安卓打开 TikTok：intent:// 指定包名 + 打不开退到官网，并提示可自己切 App",
      "intent://#Intent;scheme=snssdk1180;package=com.ss.android.ugc.trill;" in t
      and "S.browser_fallback_url=https%3A%2F%2Fwww.tiktok.com%2F" in t and "自己切到 App" in t, t[-600:])
t = client.get(hp, headers={"user-agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)"}).text
check("iPhone 打开 TikTok：用 scheme", 'href="snssdk1233://"' in t)

# 局域网来的请求：只能打开 /m/ 文案页
import asyncio  # noqa: E402
import httpx  # noqa: E402


async def _as(client_ip, method, path, **kw):
    transport = httpx.ASGITransport(app=M.app, client=(client_ip, 5555))
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
        return await c.request(method, path, **kw)


lan = lambda m, p, **kw: asyncio.run(_as("192.168.1.50", m, p, **kw))  # noqa: E731
r1 = lan("GET", "/publish/channels")
r2 = lan("POST", "/publish", json={"platform": "facebook", "version": {"body": "hi"}})
r3 = lan("PUT", "/publish/channels/facebook", json={"creds": {"page_id": "1", "access_token": "x"}})
r4 = lan("GET", hp)
r5 = lan("GET", "/")
check("局域网设备：读账号/发帖/改口令/打开界面一律 403，文案页 200",
      r1.status_code == 403 and r2.status_code == 403 and r3.status_code == 403 and r5.status_code == 403
      and r4.status_code == 200 and "复制" in r4.text, (r1.status_code, r2.status_code, r3.status_code, r4.status_code, r5.status_code))
r = asyncio.run(_as("127.0.0.1", "GET", "/publish/channels"))
r6 = asyncio.run(_as("::1", "GET", "/publish/channels"))
check("本机（127.0.0.1 / ::1）照常能用", r.status_code == 200 and r6.status_code == 200)
_nets = M._TRUSTED_NETS
M._TRUSTED_NETS = M._parse_nets("192.168.1.0/24")
r = lan("GET", "/publish/channels")
M._TRUSTED_NETS = _nets
check("TRUSTED_CLIENTS 里的网段可以用", r.status_code == 200)

print()
if failures:
    print(f"✗ {len(failures)} 项未通过：" + "、".join(failures))
    sys.exit(1)
print("✓ 全部通过")
