"""微信公众号：stable_token 换口令 → draft/add 建草稿 →（可选）freepublish/submit 发布。

发布接口只对认证过的企业/个体户号开放；没权限（48001）时只建草稿并提示手动发。
freepublish/submit 是异步的：拿到 publish_id 只算「已提交」，结果用 freepublish/get 查。
请求体要按 UTF-8 原样发（不能 \\u 转义），否则后台显示乱码。
"""
from __future__ import annotations

import json
import os

from .. import platforms as platforms_mod
from .base import (BasePublisher, PublishError, article_html, body_json, call, field,
                   http_error, plain_digest)

API = "https://api.weixin.qq.com/cgi-bin"
# 官方上限（draft/add）：标题 32 字、作者 16 字、摘要 120 字、正文少于 2 万字符且小于 1MB
TITLE_MAX, AUTHOR_MAX, DIGEST_MAX = 32, 16, 120
CONTENT_MAX_CHARS, CONTENT_MAX_BYTES = 20000, 1024 * 1024
COVER_MAX_BYTES = 10 * 1024 * 1024
_COVER_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".gif": "image/gif",
                ".bmp": "image/bmp"}

_ERRCODES = {
    40001: "口令无效或已过期，请重新测试连接",
    42001: "口令已过期，请重新测试连接",
    40013: "AppID 不对，请到公众平台「设置与开发 → 基本配置」核对",
    40125: "AppSecret 不对，请重新生成后填写",
    40164: "本机出口 IP 不在白名单里：到公众平台「设置与开发 → 基本配置 → IP 白名单」加上",
    40007: "封面图素材 ID 无效：请在发布设置里重新上传封面图",
    45009: "平台限流（接口当日调用次数用完），请明天再试",
    45011: "平台限流，请过一会儿再发",
    45002: "正文太长（要少于 2 万字、1MB）",
    45003: "标题太长（最多 32 字）",
    45004: "摘要太长（最多 120 字）",
    45110: "作者名太长（最多 16 字）",
    48001: "公众号未认证，没有这个接口的权限",
    89503: "这次调用要管理员确认：请管理员在公众号后台或微信里点确认后再试",
    89506: "管理员拒绝了这次调用，24 小时内不能再调",
    89507: "管理员拒绝了这次调用，1 小时内不能再调",
    53503: "草稿没通过发布检查，请到后台打开草稿看提示",
    53504: "这篇草稿要到公众号后台手动发表",
    53505: "要先在公众号后台手动保存一次草稿才能发表",
    -1: "微信服务繁忙，请稍后再试",
}

# freepublish/get 的 publish_status
_STATUS = {0: ("published", "已发表"), 1: ("submitted", "发布中，微信还在处理"),
           2: ("failed", "原创校验没通过"), 3: ("failed", "发布失败"), 4: ("failed", "审核没通过"),
           5: ("failed", "发布后被用户删除"), 6: ("failed", "发布后被系统封禁")}


def _dumps(payload) -> bytes:
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


def _wlen(text: str) -> int:
    # 跟文案矩阵的检查同一口径：汉字算 1，其他算 0.5
    return platforms_mod.measure("cjk_chars", text or "")


class WechatPublisher(BasePublisher):
    key = "wechat"
    name = "微信公众号"
    modes = ["draft", "publish"]
    default_mode = "draft"
    fields = [
        field("appid", "AppID", placeholder="wx…", help="公众平台「设置与开发 → 基本配置」里的开发者 ID"),
        field("secret", "AppSecret", secret=True, placeholder="32 位", help="同一页生成；本机出口 IP 要加进 IP 白名单"),
        field("thumb_media_id", "封面图素材 ID", required=False, placeholder="上传封面后自动填",
              help="草稿必须有封面：保存 AppID/AppSecret 后，在下面上传一张封面图，会自动填这里"),
        field("author", "默认作者", required=False, placeholder="可不填", help="最多 16 字"),
    ]

    def normalize(self, creds):
        out = super().normalize(creds)
        if _wlen(out["author"]) > AUTHOR_MAX:
            raise PublishError(f"作者名最多 {AUTHOR_MAX} 字", 400)
        return out

    def _err(self, data, creds):
        code = data.get("errcode")
        msg = _ERRCODES.get(code)
        if msg:
            return PublishError(f"微信公众号：{msg}", 502)
        errmsg = str(data.get("errmsg") or "")
        for s in self.secret_values(creds):
            if s and len(s) >= 4:
                errmsg = errmsg.replace(s, "••••")
        return PublishError(f"微信返回错误码 {code}：{errmsg[:200]}", 502)

    def _post(self, url, payload, creds, params=None):
        resp = call(self.name, "POST", url, params=params, data=_dumps(payload),
                    headers={"Content-Type": "application/json; charset=utf-8"})
        if resp.status_code != 200:
            raise http_error(self.name, resp.status_code, secrets=self.secret_values(creds))
        return body_json(resp)

    def token(self, creds) -> str:
        # stable_token 普通模式在有效期内返回同一个口令，不用自己缓存
        data = self._post(f"{API}/stable_token",
                          {"grant_type": "client_credential", "appid": creds["appid"],
                           "secret": creds["secret"], "force_refresh": False}, creds)
        if not data.get("access_token"):
            raise self._err(data, creds)
        return data["access_token"]

    def test(self, creds):
        token = self.token(creds)
        appid = creds["appid"]
        out = {"ok": True, "account": f"公众号 {appid[:4]}…{appid[-4:]}" if len(appid) > 8 else "公众号"}
        if not creds.get("thumb_media_id"):
            out["note"] = "还没上传封面图，发文章前要先传"
            return out
        # 永久素材是图片时接口直接回图片内容；回 JSON 且有 errcode 才是 ID 不对
        resp = call(self.name, "POST", f"{API}/material/get_material", params={"access_token": token},
                    data=_dumps({"media_id": creds["thumb_media_id"]}),
                    headers={"Content-Type": "application/json; charset=utf-8"})
        if resp.status_code != 200:
            raise http_error(self.name, resp.status_code, secrets=self.secret_values(creds))
        if body_json(resp).get("errcode"):
            raise PublishError("微信公众号：封面图素材 ID 无效，请重新上传封面图", 400)
        return out

    def upload_cover(self, creds, filename: str, content: bytes) -> dict:
        """把封面图传成永久图片素材，返回 {"thumb_media_id", "url"}。"""
        ext = os.path.splitext(filename or "")[1].lower()
        if ext not in _COVER_TYPES:
            raise PublishError("封面图只支持 jpg、png、gif、bmp", 400)
        if not content:
            raise PublishError("封面图是空文件", 400)
        if len(content) > COVER_MAX_BYTES:
            raise PublishError("封面图不能超过 10MB", 400)
        token = self.token(creds)
        resp = call(self.name, "POST", f"{API}/material/add_material",
                    params={"access_token": token, "type": "image"},
                    files={"media": ("cover" + ext, content, _COVER_TYPES[ext])})
        if resp.status_code != 200:
            raise http_error(self.name, resp.status_code, secrets=self.secret_values(creds))
        data = body_json(resp)
        if not data.get("media_id"):
            raise self._err(data, creds)
        return {"thumb_media_id": data["media_id"], "url": data.get("url") or ""}

    def _check_lengths(self, title, author, digest, content):
        if _wlen(title) > TITLE_MAX:
            raise PublishError(f"公众号标题最多 {TITLE_MAX} 字，请改短", 400)
        if _wlen(author) > AUTHOR_MAX:
            raise PublishError(f"作者名最多 {AUTHOR_MAX} 字", 400)
        if _wlen(digest) > DIGEST_MAX:
            raise PublishError(f"摘要最多 {DIGEST_MAX} 字，请改短", 400)
        if len(content) >= CONTENT_MAX_CHARS or len(content.encode("utf-8")) >= CONTENT_MAX_BYTES:
            raise PublishError("公众号正文要少于 2 万字、1MB，请删减", 400)

    def publish(self, version, creds, mode):
        title = (version.get("title") or "").strip()
        if not title:
            raise PublishError("公众号文章要有标题", 400)
        if not creds.get("thumb_media_id"):
            raise PublishError("公众号文章要有封面：先在发布设置里上传封面图", 400)
        author = creds.get("author") or ""
        digest = plain_digest(version, DIGEST_MAX)
        content = article_html(version)
        self._check_lengths(title, author, digest, content)
        article = {"title": title, "digest": digest, "content": content,
                   "thumb_media_id": creds["thumb_media_id"], "need_open_comment": 0}
        if author:
            article["author"] = author
        token = self.token(creds)
        data = self._post(f"{API}/draft/add", {"articles": [article]}, creds, params={"access_token": token})
        media_id = data.get("media_id")
        if not media_id:
            raise self._err(data, creds)
        if mode != "publish":
            return self.result("draft", media_id, None, raw_status="draft",
                               note="已推到公众号草稿箱，到后台「内容管理 → 草稿箱」查看")
        data = self._post(f"{API}/freepublish/submit", {"media_id": media_id}, creds,
                          params={"access_token": token})
        if data.get("errcode") == 48001:
            return self.result("draft", media_id, None, raw_status="48001",
                               note="公众号未认证不能用发布接口，已推到草稿箱，请到后台手动发表")
        if data.get("errcode") not in (0, None) or not data.get("publish_id"):
            err = self._err(data, creds)
            raise PublishError(f"草稿已建好，但发布失败：{err}", 502)
        return self.result("submitted", data["publish_id"], None, raw_status="submitted",
                           note="已提交发布，微信处理完才会出现在公众号里；可点「查结果」")

    def status(self, creds, publish_id: str) -> dict:
        """查 freepublish 结果：{"mode": submitted/published/failed, "url", "note"}。"""
        token = self.token(creds)
        data = self._post(f"{API}/freepublish/get", {"publish_id": str(publish_id)}, creds,
                          params={"access_token": token})
        if data.get("errcode") not in (0, None):
            raise self._err(data, creds)
        code = data.get("publish_status")
        mode, note = _STATUS.get(code, ("submitted", f"状态码 {code}"))
        items = ((data.get("article_detail") or {}).get("item") or [])
        url = next((i.get("article_url") for i in items if isinstance(i, dict) and i.get("article_url")), None)
        if code == 2 and data.get("fail_idx"):
            note += "（第 " + "、".join(str(i + 1) for i in data["fail_idx"]) + " 篇）"
        return {"mode": mode, "url": url, "note": note, "raw_status": str(code)}
