"""抖音开放平台（open.douyin.com）代替用户发布视频/图文。

- 能力：控制台「能力管理 → 能力实验室 → 代替用户发布内容到抖音」，scope video.create.bind，用户授权拿 access_token + open_id。
- 授权：设置页按 Client Key 生成授权链接（/platform/oauth/connect/），用户扫码后回调地址带 code；
  填回 code，测试连接时用 Client Key + Client Secret 调 /oauth/access_token/ 换 open_id、access_token、refresh_token。
  回调地址要先在开放平台应用里登记，是你自己的网址（这里不接收回调，code 要手动填回来）。
- 视频：本机下载用户给的链接 → POST /api/douyin/v1/video/upload_video/（multipart 字段 video）拿 video_id
        → POST /api/douyin/v1/video/create_video/ {video_id, text, private_status}。
  官方建议 >50MB 分片上传（减少网关超时），这里没做分片，所以上限就定 50MB。
- 图文（待核实）：逐张下载 → POST /api/douyin/v1/video/upload_image/（字段 image）拿 image_id
        → POST /api/douyin/v1/video/create_image_text/ {image_list, text}。
  这两个接口只在第三方 SDK（douyin-go）里见到，没找到官方文档；不确定支不支持 private_status，
  所以图文只允许公开发布（不发 private_status），免得「仅自己可见」被忽略后误公开。
- 请求头 access-token，query open_id；错误都是 HTTP 200 + error_code。
- 新作品要过审核，审核期间只有作者自己能看到。纯文字不能发。
"""
from __future__ import annotations

from urllib.parse import urlencode

from .base import (BasePublisher, PublishError, body_json, call, check_media, download_public, field,
                   http_error, social_text)

API = "https://open.douyin.com"
TEXT_MAX = 1000
VIDEO_MAX_BYTES = 50 * 1024 * 1024    # 官方：>50MB 建议分片上传；没做分片，本机下载上限就定 50MB
IMAGE_MAX_BYTES = 20 * 1024 * 1024    # 待核实：只见于第三方资料
PHOTO_MAX = 30                        # 待核实：只见于第三方资料
UPLOAD_TIMEOUT = (10, 300)            # 上传：连接 10 秒，等响应最多 300 秒
SCOPES = "user_info,video.create.bind"
_PRIVATE = {"private": 1, "publish": 0}
_EXT = {"video/mp4": ".mp4", "video/quicktime": ".mov", "video/webm": ".webm",
        "image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif"}

# 口令过期/无效：28001xxx 是发布接口的；10008、2190xxx 是 OAuth（userinfo、refresh）文档里的
_TOKEN_CODES = {28001003, 28001008, 10008, 2190008, 2190002}
_EXPIRED = "access_token 已过期（15 天有效），请重新授权，或填 Client Key + refresh_token 让它自动续"
_ERRORS = {
    28001003: "access_token 无效，请重新授权",
    28001008: _EXPIRED,
    10008: _EXPIRED,
    2190008: _EXPIRED,
    2190002: "access_token 无效，请重新授权",
    28001014: "应用还没被授权任何能力",
    28001018: "应用没开通「代替用户发布内容到抖音」能力（video.create.bind），请到开放平台控制台申请",
    28001019: "应用的这个能力被封禁了，请联系抖音开放平台",
    28001016: "应用已被封禁或下线",
    28003017: "接口额度用完了",
    2114007: "这个用户今天通过本应用发的作品到上限了（每天 75 条）",
    2114006: "视频超过 15 分钟",
    2114001: "文案超过 1000 字",
    2100005: "参数不对（文案超 1000 字或缺字段）",
    2190007: "视频 ID 无效，请重新上传",
    2190005: "文件太大",
    2100004: "抖音系统繁忙，请稍后再试",
    28001005: "抖音内部错误，请稍后再试",
    28001006: "抖音网络调用出错，请稍后再试",
    28001007: "参数不合法",
    210005: "参数不合法",
}


def _code(v):
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return -1


class DouyinPublisher(BasePublisher):
    key = "douyin"
    name = "抖音"
    modes = ["private", "publish"]
    default_mode = "private"
    mode_labels = {"private": "发布为仅自己可见（只限视频）", "publish": "公开发布（过审后可见）"}
    # 换了应用或用户、或填了新授权码：旧口令作废，保存时清掉（PublishAccounts.save 处理）
    identity_fields = ("client_key", "open_id")
    token_fields = ("access_token", "refresh_token")
    code_field = "auth_code"
    fields = [
        field("client_key", "Client Key", required=False, placeholder="开放平台应用的 Client Key",
              help="抖音开放平台网站/移动应用（需企业资质），在「能力实验室」申请「代替用户发布内容到抖音」（video.create.bind）并过审。"
                   "生成授权链接、用授权码换口令、自动续口令都要它"),
        field("client_secret", "Client Secret", secret=True, required=False, placeholder="用授权码换口令时要",
              help="只存在本机，不会发给除抖音以外的地方"),
        field("auth_code", "授权码 code", secret=True, required=False, placeholder="授权后回调地址里的 code",
              help="保存 Client Key / Secret 后点「生成授权链接」，用户扫码授权，回调地址里会带 code；"
                   "填进来保存后点「测试连接」换口令（code 10 分钟内有效、只能用一次）。"
                   "回调地址要先在开放平台应用里登记，是你自己的网址"),
        field("open_id", "用户 open_id", required=False, placeholder="换口令后自动填", keep=True,
              help="用授权码换口令时自动填；也可以手动填（和 access_token 一起）"),
        field("access_token", "access_token", secret=True, required=False, placeholder="换到后自动填",
              help="15 天有效；作品发布后要审核，审核期间只有自己可见"),
        field("refresh_token", "refresh_token", secret=True, required=False, placeholder="换到后自动填",
              help="30 天有效；access_token 过期时自动换新并保存。过期后只能让用户重新授权"),
    ]

    def normalize(self, creds):
        out = super().normalize(creds)
        if not ((out["open_id"] and out["access_token"]) or (out["client_key"] and out["client_secret"])):
            raise PublishError("抖音要么填 open_id + access_token，要么填 Client Key + Client Secret 后用授权链接授权", 400)
        if out["refresh_token"] and not out["client_key"]:
            raise PublishError("填了 refresh_token 还要填 Client Key 才能自动续口令", 400)
        return out

    # ------------------------------------------------------------ 授权

    def auth_link(self, creds, redirect: str) -> str:
        """用户扫码授权页（只拼链接，不发请求）。"""
        if not creds.get("client_key"):
            raise PublishError("先保存抖音 Client Key（和 Client Secret），再生成授权链接", 400)
        q = {"client_key": creds["client_key"], "response_type": "code", "scope": SCOPES, "redirect_uri": redirect}
        return f"{API}/platform/oauth/connect/?" + urlencode(q, safe=",")

    def _exchange_code(self, creds):
        """授权码换口令：POST /oauth/access_token/（JSON）。code 只能用一次，不管成败都清掉。"""
        code = creds.get("auth_code") or ""
        creds["auth_code"] = ""
        if not (creds.get("client_key") and creds.get("client_secret")):
            raise PublishError("用授权码换口令要先填 Client Key 和 Client Secret", 400)
        resp = call(self.name, "POST", f"{API}/oauth/access_token/",
                    json={"client_key": creds["client_key"], "client_secret": creds["client_secret"],
                          "code": code, "grant_type": "authorization_code"},
                    headers={"Content-Type": "application/json"})
        d = body_json(resp).get("data") or {}
        if resp.status_code != 200 or _code(d.get("error_code")) or not (d.get("access_token") and d.get("open_id")):
            why = str(d.get("description") or "")[:120]
            raise PublishError("抖音授权码换口令失败（code 10 分钟过期、只能用一次），请重新生成授权链接授权"
                               + (f"：{why}" if why else ""), 502)
        creds["open_id"] = d["open_id"]
        creds["access_token"] = d["access_token"]
        creds["refresh_token"] = d.get("refresh_token") or ""

    def _can_refresh(self, creds):
        return bool(creds.get("refresh_token") and creds.get("client_key"))

    def _ensure_token(self, creds):
        # 填了新授权码就一定换（哪怕旧口令还在），否则重新授权永远不生效
        if creds.get("auth_code"):
            self._exchange_code(creds)
        if creds.get("access_token") and creds.get("open_id"):
            return
        if self._can_refresh(creds):
            self._refresh(creds)
            if creds.get("open_id"):
                return
        raise PublishError("抖音还没授权：在发布设置里生成授权链接，授权后把 code 填进来，保存再点「测试连接」", 400)

    # ------------------------------------------------------------ HTTP

    def _refresh(self, creds):
        resp = call(self.name, "POST", f"{API}/oauth/refresh_token/",
                    data={"client_key": creds["client_key"], "grant_type": "refresh_token",
                          "refresh_token": creds["refresh_token"]},
                    headers={"Content-Type": "application/x-www-form-urlencoded"})
        d = body_json(resp).get("data") or {}
        if resp.status_code != 200 or _code(d.get("error_code")) or not d.get("access_token"):
            raise PublishError("抖音 access_token 过期且自动续失败，请让用户重新授权（refresh_token 30 天过期）", 502)
        creds["access_token"] = d["access_token"]
        if d.get("refresh_token"):
            creds["refresh_token"] = d["refresh_token"]
        if d.get("open_id"):
            creds["open_id"] = d["open_id"]

    def _api(self, path, creds, *, json=None, files=None, retry=True) -> dict:
        if retry:
            self._ensure_token(creds)
        headers = {"access-token": creds["access_token"]}
        kw = {"params": {"open_id": creds["open_id"]}, "headers": headers}
        if files is not None:
            kw["files"] = files   # requests 自己带 multipart/form-data 和 boundary
            kw["timeout"] = UPLOAD_TIMEOUT
        else:
            headers["Content-Type"] = "application/json"
            kw["json"] = json or {}
        resp = call(self.name, "POST", API + path, **kw)
        if resp.status_code != 200:
            raise http_error(self.name, resp.status_code, secrets=self.secret_values(creds))
        data = body_json(resp)
        d = data.get("data") if isinstance(data.get("data"), dict) else {}
        extra = data.get("extra") if isinstance(data.get("extra"), dict) else {}
        code = _code(d.get("error_code")) or _code(extra.get("error_code"))
        if not code:
            return d
        if code in _TOKEN_CODES and retry and self._can_refresh(creds):
            self._refresh(creds)
            return self._api(path, creds, json=json, files=files, retry=False)
        msg = _ERRORS.get(code)
        if not msg:
            msg = str(d.get("description") or extra.get("description") or extra.get("sub_description") or "")[:200]
            msg = f"错误码 {code}" + (f"：{msg}" if msg else "")
        raise PublishError(f"抖音：{msg}", 502)

    # ------------------------------------------------------------ 校验

    def _text(self, version):
        title = (version.get("title") or "").strip()
        rest = social_text(version, self.key)
        text = f"{title}\n{rest}" if title else rest
        if len(text) > TEXT_MAX:
            raise PublishError(f"抖音文案（标题+描述+#话题）最多 {TEXT_MAX} 字，现在 {len(text)}", 400)
        return text

    def validate(self, version, mode):
        media = check_media(version, self.name, max_photos=PHOTO_MAX)
        if media["type"] == "photos" and mode == "private":
            raise PublishError("抖音图文接口没核实到「仅自己可见」，怕被忽略后直接公开，所以图文只能选「公开发布」；"
                               "要仅自己可见请发视频", 400)
        self._text(version)
        return media

    # ------------------------------------------------------------ 接口

    def test(self, creds):
        """先换/续口令，再用 /oauth/userinfo/ 读昵称。口令过期就续一次再试；
        其他错误码（多半是没有 user_info 权限）不算连接失败，但把错误码告诉用户。"""
        self._ensure_token(creds)
        for attempt in (0, 1):
            resp = call(self.name, "POST", f"{API}/oauth/userinfo/",
                        data={"access_token": creds["access_token"], "open_id": creds["open_id"]},
                        headers={"Content-Type": "application/x-www-form-urlencoded"})
            if resp.status_code != 200:
                raise http_error(self.name, resp.status_code, secrets=self.secret_values(creds))
            d = body_json(resp).get("data") or {}
            code = _code(d.get("error_code"))
            if code in _TOKEN_CODES:
                if attempt == 0 and self._can_refresh(creds):
                    self._refresh(creds)
                    continue
                raise PublishError(f"抖音：{_ERRORS[code]}", 502)
            if code:
                return {"ok": True, "account": "抖音账号",
                        "note": f"口令有效，但读不到昵称（错误码 {code}，多半是没有 user_info 权限）；能不能发要以发布结果为准"}
            return {"ok": True, "account": d.get("nickname") or "抖音账号"}
        raise PublishError(f"抖音：{_EXPIRED}", 502)

    def _upload(self, creds, kind, url, idx=0):
        if kind == "video":
            content, ctype = download_public(self.name, url, VIDEO_MAX_BYTES, "video")
            d = self._api("/api/douyin/v1/video/upload_video/", creds,
                          files={"video": ("video" + _EXT.get(ctype, ".mp4"), content, ctype)})
            vid = (d.get("video") or {}).get("video_id")
            if not vid:
                raise PublishError("抖音没返回 video_id，请稍后再试", 502)
            return vid
        content, ctype = download_public(self.name, url, IMAGE_MAX_BYTES, "photos")
        d = self._api("/api/douyin/v1/video/upload_image/", creds,
                      files={"image": (f"image{idx}" + _EXT.get(ctype, ".jpg"), content, ctype)})
        iid = (d.get("image") or {}).get("image_id")
        if not iid:
            raise PublishError("抖音没返回 image_id，请稍后再试", 502)
        return iid

    def publish(self, version, creds, mode):
        media = self.validate(version, mode)
        text = self._text(version)
        private_status = _PRIVATE.get(mode, 1)
        if media["type"] == "video":
            video_id = self._upload(creds, "video", media["urls"][0])
            d = self._api("/api/douyin/v1/video/create_video/", creds,
                          json={"video_id": video_id, "text": text, "private_status": private_status})
        else:
            urls = list(media["urls"])
            # 图文接口没有封面参数：把选的封面挪到第一张
            urls.insert(0, urls.pop(media["cover_index"]))
            ids = [self._upload(creds, "photos", u, i) for i, u in enumerate(urls)]
            # 待核实：图文接口是否支持 private_status；validate 已保证这里只会是公开发布
            d = self._api("/api/douyin/v1/video/create_image_text/", creds,
                          json={"image_list": ids, "text": text})
        item_id = d.get("item_id") or ""
        if not item_id:
            raise PublishError("抖音没返回作品 ID，请到抖音里确认有没有发出", 502)
        note = "已提交到抖音，审核通过前只有自己能看到"
        if mode == "private":
            note = "已发布为仅自己可见，可在抖音里改成公开"
        return self.result(mode, item_id, None, raw_status="created", note=note)
