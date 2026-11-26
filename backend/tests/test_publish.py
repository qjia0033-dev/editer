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
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _isolation import isolate  # noqa: E402

isolate()  # 其余落盘路径（文章库、任务、用量……）也指到临时目录

from app.publishers import base as B  # noqa: E402
from app.publishers import PUBLISHERS, PublishError  # noqa: E402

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
     "digest": "一句话摘要", "bullets": ["• 须核对 <原文>", "第二项"]}


def no_token_in(e):
    return e is not None and TOKEN not in str(e) and "abcdef123456" not in str(e)


# ----------------------------------------------------------------- A
print("A) 内容转换")
html = B.md_to_html(V["body"])
check("## 转 h2、列表转 ul、段落转 p",
      "<h2>为什么</h2>" in html and "<ul><li>轻</li><li>快</li></ul>" in html and "<p>最后一段。</p>" in html, html)
check("HTML 特殊字符被转义", "&lt;b&gt;" in B.md_to_html("<b>x</b>"))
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
check("WordPress 保留已审稿的列表，并转义原文", "<ul><li>须核对 &lt;原文&gt;</li><li>第二项</li></ul>" in c["json"]["content"])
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

print()
if failures:
    print(f"✗ {len(failures)} 项未通过：" + "、".join(failures))
    sys.exit(1)
print("✓ 全部通过")
