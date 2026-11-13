"""TikTok Content Posting API（open.tiktokapis.com/v2）。

- 不能发纯文字：必须带视频或图片链接（PULL_FROM_URL，链接域名要先在开发者后台验证）。
- draft：MEDIA_UPLOAD，发到用户 TikTok 收件箱，在 App 里点开完成（scope video.upload）。
  视频走 /post/publish/inbox/video/init/（官方这个接口不收文案，文案要在 App 里粘贴）；图片走 content/init。
- publish：DIRECT_POST（scope video.publish）。按 TikTok 内容分享规范，可见范围、评论/合拍/拼接、商业内容披露
  都由用户在发布框里每次自己选（version["options"]），不设默认值；后端再查一次 creator_info 核对。
  未过审的应用只能发 SELF_ONLY，且账号要是私密账号；合作推广（Branded content）不能 SELF_ONLY，所以未过审发不了。
- 媒体要求（Media Transfer Guide）：图片 JPG/WebP、≤1080p、每张 ≤20MB；视频 MP4/MOV/WebM、23–60fps、边长 360–4096px、≤4GB。
  PULL_FROM_URL 不跟随跳转（3xx 算失败），链接要在 1 小时内一直能访问。
- init 之后轮询 status/fetch，最多等 30 秒；没好或查状态出错都返回 submitted，前端可「查结果」，不让用户重发。
"""
from __future__ import annotations

import logging
import time
from urllib.parse import urlsplit

from .base import (BasePublisher, PublishError, body_json, call, check_media, field, http_error,
                   social_text, utf16_len)

API = "https://open.tiktokapis.com/v2"
CAPTION_MAX = 2200      # 视频 post_info.title
PHOTO_TITLE_MAX = 90    # 图文 post_info.title
PHOTO_DESC_MAX = 4000   # 图文 post_info.description
PHOTO_MAX = 35
PRIVACY = ("PUBLIC_TO_EVERYONE", "MUTUAL_FOLLOW_FRIENDS", "FOLLOWER_OF_CREATOR", "SELF_ONLY")
PHOTO_EXT = ("jpg", "jpeg", "webp")
VIDEO_EXT = ("mp4", "mov", "webm")
POLL_SECONDS = 30
POLL_EVERY = 3
_sleep = time.sleep  # 测试里替换掉
log = logging.getLogger("publishers")
_PULL_TIP = "链接要能公开访问、域名已在开发者后台验证、不能跳转（3xx 算失败），且 1 小时内一直有效"

_ERRORS = {
    "access_token_invalid": "访问口令无效或已过期（TikTok 口令 24 小时过期）：重新授权，或在设置里填 refresh_token 让它自动续",
    "scope_not_authorized": "口令缺少权限：直接发布要 video.publish，发到收件箱要 video.upload",
    "unaudited_client_can_only_post_to_private_accounts":
        "应用还没通过 TikTok 审核：只能发「仅自己可见」（SELF_ONLY），而且账号要先设成私密账号",
    "url_ownership_unverified": "媒体链接的域名没在 TikTok 开发者后台验证（Manage URL properties）；拉取链接只能用验证过的域名或前缀",
    "privacy_level_option_mismatch": "可见范围不在这个账号允许的选项里，请重新选",
    "spam_risk_too_many_posts": "这个账号今天的发帖数到上限了，明天再发",
    "spam_risk_user_banned_from_posting": "这个账号被 TikTok 限制发帖",
    "spam_risk_too_many_pending_share": "收件箱里待处理的草稿太多，先在 App 里处理掉几条",
    "reached_active_user_cap": "这个应用今天能发帖的用户数到上限了",
    "app_version_check_failed": "TikTok App 版本太旧：发到收件箱要 31.8 或以上",
    "rate_limit_exceeded": "平台限流（每个口令每分钟 6 次），请过一会儿再发",
}

_FAIL = {
    "file_format_check_failed": "文件格式不支持：图片只能 JPG / WebP，视频只能 MP4 / MOV / WebM",
    "duration_check_failed": "视频时长不符合要求（超过了这个账号允许的最长时长）",
    "frame_rate_check_failed": "视频帧率要在 23–60 fps",
    "picture_size_check_failed": "尺寸不符合要求：图片最大 1080p、每张 ≤20MB；视频边长 360–4096 px",
    "video_pull_failed": "TikTok 拉不到视频：" + _PULL_TIP,
    "photo_pull_failed": "TikTok 拉不到图片：" + _PULL_TIP,
    "publish_cancelled": "发布被取消",
    "auth_removed": "用户已取消授权，请重新授权",
    "spam_risk_too_many_posts": "这个账号今天的发帖数到上限了",
    "spam_risk_user_banned_from_posting": "这个账号被限制发帖",
    "spam_risk_text": "文案被判定为垃圾内容",
    "spam_risk": "内容被判定有风险",
    "internal": "TikTok 内部错误，可以稍后重试",
}


class TikTokPublisher(BasePublisher):
    key = "tiktok"
    name = "TikTok"
    modes = ["draft", "publish"]
    default_mode = "draft"
    mode_labels = {"draft": "发到 TikTok 收件箱（App 里完成）", "publish": "直接发布"}
    fields = [
        field("access_token", "用户访问口令", secret=True, placeholder="act.…",
              help="TikTok 开发者应用开通 Content Posting API，用户 OAuth 授权得到；收件箱模式要 video.upload，直接发布要 video.publish。"
                   "口令 24 小时过期，建议同时填下面三项自动续。视频/图片链接的域名要先在开发者后台「URL properties」验证；"
                   "TikTok 不跟随跳转（3xx 算失败），链接要在 1 小时内一直能访问。"
                   "直接发布时，可见范围、评论/合拍/拼接、商业内容披露都在发布框里每次自己选；"
                   "应用没过审只能选「仅自己可见」，而合作推广内容不能仅自己可见，所以没过审发不了合作推广"),
        field("client_key", "Client Key", required=False, placeholder="用于自动续口令"),
        field("client_secret", "Client Secret", secret=True, required=False, placeholder="用于自动续口令"),
        field("refresh_token", "Refresh Token", secret=True, required=False, placeholder="rft.…",
              help="有效期约 365 天；口令过期时自动换新并保存"),
    ]

    def normalize(self, creds):
        out = super().normalize(creds)
        if out["refresh_token"] and not (out["client_key"] and out["client_secret"]):
            raise PublishError("填了 Refresh Token 还要填 Client Key 和 Client Secret 才能自动续口令", 400)
        return out

    # ------------------------------------------------------------ HTTP

    def _can_refresh(self, creds):
        return bool(creds.get("refresh_token") and creds.get("client_key") and creds.get("client_secret"))

    def _refresh(self, creds):
        """POST /v2/oauth/token/ grant_type=refresh_token；新口令直接写回 creds（路由层负责保存）。"""
        resp = call(self.name, "POST", f"{API}/oauth/token/",
                    data={"client_key": creds["client_key"], "client_secret": creds["client_secret"],
                          "grant_type": "refresh_token", "refresh_token": creds["refresh_token"]},
                    headers={"Content-Type": "application/x-www-form-urlencoded"})
        data = body_json(resp)
        if resp.status_code != 200 or not data.get("access_token"):
            raise PublishError("TikTok 口令过期且自动续失败，请重新授权（refresh_token 可能已失效）", 502)
        creds["access_token"] = data["access_token"]
        if data.get("refresh_token"):
            creds["refresh_token"] = data["refresh_token"]

    def _post(self, path, creds, body=None, retry=True) -> dict:
        kw = {"headers": {"Authorization": "Bearer " + creds["access_token"],
                          "Content-Type": "application/json; charset=UTF-8"}}
        if body is not None:
            kw["json"] = body
        resp = call(self.name, "POST", API + path, **kw)
        data = body_json(resp)
        err = data.get("error") if isinstance(data.get("error"), dict) else {}
        code = err.get("code") or ""
        if 200 <= resp.status_code < 300 and code in ("", "ok"):
            return data.get("data") or {}
        if code == "access_token_invalid" and retry and self._can_refresh(creds):
            self._refresh(creds)
            return self._post(path, creds, body, retry=False)
        if code in _ERRORS:
            raise PublishError(f"TikTok：{_ERRORS[code]}", 502)
        if code == "invalid_param":
            msg = str(err.get("message") or "")[:200]
            raise PublishError("TikTok 说参数不对" + (f"：{msg}" if msg else ""), 502)
        raise http_error(self.name, resp.status_code, str(err.get("message") or ""), self.secret_values(creds))

    # ------------------------------------------------------------ 校验

    def _texts(self, version, media):
        caption = social_text(version, self.key)
        if media["type"] == "video":
            if utf16_len(caption) > CAPTION_MAX:
                raise PublishError(f"TikTok 视频文案最多 {CAPTION_MAX} 字（话题算在内），现在 {utf16_len(caption)}", 400)
            return {"caption": caption}
        title = (version.get("title") or "").strip()
        if utf16_len(title) > PHOTO_TITLE_MAX:
            raise PublishError(f"TikTok 图文标题最多 {PHOTO_TITLE_MAX} 字，请改短", 400)
        if utf16_len(caption) > PHOTO_DESC_MAX:
            raise PublishError(f"TikTok 图文描述最多 {PHOTO_DESC_MAX} 字，请删减", 400)
        return {"title": title, "caption": caption}

    def _check_formats(self, media):
        """只看链接路径的扩展名；没扩展名（签名 CDN 链接）放行，交给 TikTok 判断。"""
        allowed = PHOTO_EXT if media["type"] == "photos" else VIDEO_EXT
        for u in media["urls"]:
            last = urlsplit(u).path.rsplit("/", 1)[-1].lower()
            ext = last.rsplit(".", 1)[-1] if "." in last else ""
            if ext and ext not in allowed:
                if media["type"] == "photos":
                    raise PublishError(f"TikTok 图片只支持 JPG / WebP（这张是 .{ext}）：{u[:80]}", 400)
                raise PublishError(f"TikTok 视频只支持 MP4 / MOV / WebM（这个是 .{ext}）：{u[:80]}", 400)

    def _options(self, version):
        """直接发布的用户选择（发布框里每次选）。可见范围没有默认值。"""
        o = version.get("options") or {}
        privacy = str(o.get("privacy_level") or "").strip().upper()
        if privacy not in PRIVACY:
            raise PublishError("TikTok 直接发布要在发布框里自己选可见范围（TikTok 规定不能有默认值）", 400)
        brand_content = bool(o.get("brand_content"))
        if brand_content and privacy == "SELF_ONLY":
            raise PublishError("合作推广内容不能设成仅自己可见；应用没过审时只能发仅自己可见，所以发不了合作推广", 400)
        if not o.get("music_confirmed"):
            raise PublishError("TikTok 直接发布前要先看过并同意音乐使用确认（Music Usage Confirmation）", 400)
        return {"privacy_level": privacy, "allow_comment": bool(o.get("allow_comment")),
                "allow_duet": bool(o.get("allow_duet")), "allow_stitch": bool(o.get("allow_stitch")),
                "brand_organic": bool(o.get("brand_organic")), "brand_content": brand_content}

    def validate(self, version, mode):
        media = check_media(version, self.name, max_photos=PHOTO_MAX)
        self._check_formats(media)
        self._texts(version, media)
        if mode == "publish":
            self._options(version)
        return media

    # ------------------------------------------------------------ 接口

    def test(self, creds):
        try:
            info = self._post("/post/publish/creator_info/query/", creds)
        except PublishError as e:
            if "缺少权限" in str(e):
                return {"ok": True, "account": "TikTok 账号",
                        "note": "口令没有 video.publish，只能用「发到收件箱」"}
            raise
        out = {"ok": True, "account": info.get("creator_nickname") or info.get("creator_username") or "TikTok 账号",
               "note": "可选可见范围：" + " / ".join(info.get("privacy_level_options") or [])}
        return out

    def creator_info(self, creds) -> dict:
        """发布框用：账号昵称、可选可见范围、哪些互动被创作者关掉、最长视频时长。"""
        info = self._post("/post/publish/creator_info/query/", creds)
        return {"nickname": info.get("creator_nickname") or "", "username": info.get("creator_username") or "",
                "avatar_url": info.get("creator_avatar_url") or "",
                "privacy_level_options": [p for p in (info.get("privacy_level_options") or []) if p in PRIVACY],
                "comment_disabled": bool(info.get("comment_disabled")),
                "duet_disabled": bool(info.get("duet_disabled")),
                "stitch_disabled": bool(info.get("stitch_disabled")),
                "max_video_post_duration_sec": info.get("max_video_post_duration_sec") or 0}

    def publish(self, version, creds, mode):
        media = self.validate(version, mode)
        texts = self._texts(version, media)
        direct = mode == "publish"
        info, opt, privacy = {}, {}, ""
        if direct:
            opt = self._options(version)
            info = self._post("/post/publish/creator_info/query/", creds)
            options = info.get("privacy_level_options") or []
            privacy = opt["privacy_level"]
            if privacy not in options:
                raise PublishError("TikTok 这个账号可选的可见范围是：" + (" / ".join(options) or "（空）")
                                   + f"；选的「{privacy}」不在里面，请重新选", 400)
            # 创作者在 App 里关掉的互动，这里不能打开
            no_comment = not opt["allow_comment"] or bool(info.get("comment_disabled"))
            brand = {"brand_content_toggle": opt["brand_content"], "brand_organic_toggle": opt["brand_organic"]}
        if media["type"] == "photos":
            post_info = {"title": texts["title"], "description": texts["caption"]}
            if direct:
                post_info.update({"privacy_level": privacy, "disable_comment": no_comment,
                                  "auto_add_music": False, **brand})
            body = {"post_info": post_info,
                    "source_info": {"source": "PULL_FROM_URL", "photo_images": media["urls"],
                                    "photo_cover_index": media["cover_index"]},
                    "post_mode": "DIRECT_POST" if direct else "MEDIA_UPLOAD", "media_type": "PHOTO"}
            path = "/post/publish/content/init/"
        elif direct:
            body = {"post_info": {"title": texts["caption"], "privacy_level": privacy,
                                  "disable_comment": no_comment,
                                  "disable_duet": not opt["allow_duet"] or bool(info.get("duet_disabled")),
                                  "disable_stitch": not opt["allow_stitch"] or bool(info.get("stitch_disabled")),
                                  **brand},
                    "source_info": {"source": "PULL_FROM_URL", "video_url": media["urls"][0]}}
            path = "/post/publish/video/init/"
        else:
            body = {"source_info": {"source": "PULL_FROM_URL", "video_url": media["urls"][0]}}
            path = "/post/publish/inbox/video/init/"
        data = self._post(path, creds, body)
        publish_id = data.get("publish_id")
        if not publish_id:
            raise PublishError("TikTok 没返回 publish_id，请稍后再试", 502)
        inbox_video = not direct and media["type"] == "video"
        try:
            st = self._wait(creds, publish_id)
        except PublishError as e:
            # init 已经成功：作品多半已建好或进了收件箱。报错会让用户重发，造成重复帖
            log.warning("tiktok status fetch failed after init: %s", type(e).__name__)
            note = "已提交给 TikTok，但查状态失败：稍后点「查结果」，别重发"
            if inbox_video:
                note += "；收件箱视频不带文案，请在 App 里粘贴文案"
            return self.result("submitted", publish_id, None, raw_status="UNKNOWN", note=note)
        username = info.get("creator_username") or ""
        res = self._result_of(st, media["type"], username, privacy)
        note = res["note"]
        if inbox_video:
            note += "；收件箱视频不带文案，请在 App 里粘贴文案"
        mode_out = {"published": "publish"}.get(res["mode"], res["mode"])
        return self.result(mode_out, publish_id, res["url"], raw_status=res["raw_status"], note=note)

    def _fetch(self, creds, publish_id) -> dict:
        return self._post("/post/publish/status/fetch/", creds, {"publish_id": publish_id})

    def _wait(self, creds, publish_id) -> dict:
        waited = 0
        while True:
            st = self._fetch(creds, publish_id)
            if st.get("status") in ("PUBLISH_COMPLETE", "SEND_TO_USER_INBOX", "FAILED") or waited >= POLL_SECONDS:
                return st
            _sleep(POLL_EVERY)
            waited += POLL_EVERY

    def _result_of(self, st: dict, kind: str = "video", username: str = "", privacy: str = "") -> dict:
        status = st.get("status") or ""
        if status == "FAILED":
            why = st.get("fail_reason") or ""
            raise PublishError("TikTok 发布失败：" + _FAIL.get(why, why or "原因未知"), 502)
        if status == "SEND_TO_USER_INBOX":
            return {"mode": "draft", "url": None, "raw_status": status,
                    "note": "已发到 TikTok 收件箱：打开 App 的通知，点进去完成编辑和发布"}
        if status == "PUBLISH_COMPLETE":
            ids = st.get("publicaly_available_post_id") or []
            url = None
            if ids and username:
                url = f"https://www.tiktok.com/@{username}/{'photo' if kind == 'photos' else 'video'}/{ids[0]}"
            if ids:
                note = "已发布"
            elif privacy == "SELF_ONLY":
                note = "已发布为「仅自己可见」：去 TikTok App 里改可见范围"
            elif privacy == "PUBLIC_TO_EVERYONE":
                note = "已发布（审核通过并公开后才有链接）"
            elif privacy:
                note = "已发布（只给好友或粉丝看，没有公开链接）"
            else:
                note = "已发布；如果是「仅自己可见」或还在审核，就没有公开链接"
            return {"mode": "published", "url": url, "raw_status": status, "note": note}
        return {"mode": "submitted", "url": None, "raw_status": status or "PROCESSING",
                "note": "TikTok 还在拉取和处理媒体，过一会儿点「查结果」"}

    def status(self, creds, publish_id: str) -> dict:
        try:
            return self._result_of(self._fetch(creds, str(publish_id)))
        except PublishError as e:
            if "发布失败" in str(e):
                return {"mode": "failed", "url": None, "raw_status": "FAILED", "note": str(e)}
            raise
