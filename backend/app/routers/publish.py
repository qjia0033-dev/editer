"""发布渠道配置和发帖。"""
from __future__ import annotations
import base64
import json
import logging
import os
import re
import threading
import time
from fastapi import HTTPException

from .. import platforms as platforms_mod, review_gate, state
from ..config import settings
from ..publishers import COPY_REASON, HANDOFF_PLATFORMS, PUBLISHERS, PublishError
from ..schemas.publish import (PublishChannelReq, PublishCoverReq, PublishPreviewReq, PublishReq, PublishStatusReq)
from ..textutil import _short_text
from ..schemas.publish import AuthLinkOut, ChannelDeleteOut, ChannelTestOut, PublishChannelOut, PublishOut, PublishPlatformOut, WechatCoverOut
from .base import ContractRouter

log = logging.getLogger("main")

router = ContractRouter(tags=["publish"])


def _require_publisher(key: str):
    pub = PUBLISHERS.get(key)
    if pub:
        return pub
    if key in platforms_mod.PLATFORMS:
        raise HTTPException(status_code=400, detail=COPY_REASON)
    raise HTTPException(status_code=404, detail=f"未知平台：{key}")


def _creds_lock(key: str) -> threading.Lock:
    with state._creds_locks_guard:
        return state._creds_locks.setdefault(key, threading.Lock())


def _with_creds(key: str, fn, missing: str):
    """同一平台的接口调用排队：在锁里读最新口令 → 调接口 → 自动续出来的口令不管成败都立刻存回去。
    Shopee 的 refresh_token 是一次性的：两个请求同时拿旧快照去续，后一个必败，还会误报「重新授权」。"""
    with _creds_lock(key):
        creds = state.publish_accounts.creds(key)
        if not creds:
            raise HTTPException(status_code=400, detail=missing)
        before = dict(creds)
        try:
            return fn(creds)
        finally:
            changed = {k: v for k, v in creds.items() if before.get(k) != v}
            if changed:
                state.publish_accounts.patch_creds(key, changed)


def _append_publish_log(entry: dict) -> None:
    path = settings.publish_log_path
    with state._publish_log_lock:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")


@router.get("/publish/channels", response_model=list[PublishChannelOut])
def publish_channels():
    out = []
    for key, spec in platforms_mod.PLATFORMS.items():
        if key in PUBLISHERS:
            item = state.publish_accounts.public(key)
        else:
            item = {"key": key, "name": spec["name"], "supported": False, "reason": COPY_REASON}
        item["handoff"] = key in HANDOFF_PLATFORMS
        out.append(item)
    return out


@router.put("/publish/channels/{key}", response_model=PublishChannelOut)
def publish_channel_save(key: str, req: PublishChannelReq):
    _require_publisher(key)
    try:
        return state.publish_accounts.save(key, req.creds)
    except PublishError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e))


@router.delete("/publish/channels/{key}", response_model=ChannelDeleteOut)
def publish_channel_delete(key: str):
    _require_publisher(key)
    return {"ok": True, "key": key, "removed": state.publish_accounts.delete(key)}


@router.post("/publish/channels/{key}/test", response_model=ChannelTestOut)
def publish_channel_test(key: str):
    pub = _require_publisher(key)
    try:
        res = _with_creds(key, pub.test, f"还没连接{pub.name}，请先填写账号信息")
    except PublishError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e))
    if res.get("creds_update"):
        state.publish_accounts.patch_creds(key, res["creds_update"])
    state.publish_accounts.set_account(key, res.get("account", ""))
    return {"ok": True, "account": res.get("account", ""), **({"note": res["note"]} if res.get("note") else {})}


@router.post("/publish/channels/wechat/cover", response_model=WechatCoverOut)
def publish_wechat_cover(req: PublishCoverReq):
    """公众号封面：传成永久图片素材，media_id 自动存进账号。"""
    pub = _require_publisher("wechat")
    creds = state.publish_accounts.creds("wechat")
    if not creds:
        raise HTTPException(status_code=400, detail="先保存 AppID 和 AppSecret，再上传封面图")
    try:
        content = base64.b64decode(req.data_b64.split(",", 1)[-1], validate=True)
    except ValueError:
        raise HTTPException(status_code=400, detail="封面图读不出来，请换一张")
    try:
        res = pub.upload_cover(creds, req.filename, content)
    except PublishError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e))
    state.publish_accounts.patch_creds("wechat", {"thumb_media_id": res["thumb_media_id"]})
    return {"ok": True, "thumb_media_id": res["thumb_media_id"], "url": res.get("url", "")}


@router.post("/publish/status", response_model=PublishPlatformOut)
def publish_status(req: PublishStatusReq):
    """查异步发布的结果（目前只有公众号 freepublish）；查到结果就记进草稿和日志。"""
    pub = _require_publisher(req.platform)
    if not hasattr(pub, "status"):
        raise HTTPException(status_code=400, detail=f"{pub.name}发出去就是结果，不用查")
    try:
        res = _with_creds(req.platform, lambda c: pub.status(c, req.remote_id), f"还没连接{pub.name}")
    except PublishError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e))
    if res["mode"] != "submitted":
        entry = {"platform": req.platform, "mode": res["mode"], "remote_id": req.remote_id,
                 "url": res.get("url"), "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        if req.draft_id:
            try:
                state.draft_store.record_publish(req.draft_id, entry)
            except KeyError:
                log.warning("publish status recorded without draft: %s", req.draft_id)
        try:
            _append_publish_log({**entry, "draft_id": req.draft_id or "", "title": ""})
        except OSError as e:
            log.warning("publish log write failed: %s", e)
    return {"ok": True, "platform": req.platform, "remote_id": req.remote_id, **res}


@router.post("/publish", response_model=PublishOut)
def publish_to_platform(req: PublishReq):
    pub = _require_publisher(req.platform)
    mode = req.mode or pub.default_mode
    if mode not in pub.modes:
        raise HTTPException(status_code=400, detail=f"{pub.name}不支持这种发布方式：{mode}")
    if not (req.version.body or "").strip():
        raise HTTPException(status_code=400, detail="正文为空，不能发布")
    draft = state.draft_store.get(req.draft_id) if req.draft_id else None
    if req.draft_id and not draft:
        raise HTTPException(status_code=404, detail="草稿不存在")
    try:
        review_gate.check(req.platform, draft, draft_id=req.draft_id, platform_name=pub.name)
    except review_gate.GateError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message)
    with review_gate.lock_for(req.draft_id, req.platform):
        return _publish_locked(req, pub, mode)


def _publish_locked(req: PublishReq, pub, mode: str) -> dict:
    """查重、发布、记录都在同一把锁里，同一篇草稿不会被并发请求发两次。"""
    if req.draft_id:
        prev = review_gate.previous_publish(state.draft_store.get(req.draft_id), req.platform, mode)
        if prev:
            return {"ok": True, "platform": req.platform, "mode": prev.get("mode"), "remote_id": prev.get("remote_id"),
                    "url": prev.get("url"), "note": "这篇稿子已经用这种方式发过，没有重复发", "duplicate": True}
    version = req.version.model_dump()
    if req.media:
        version["media"] = req.media.model_dump()
    if req.target:
        version["target"] = req.target.model_dump()
    if req.options:
        version["options"] = req.options.model_dump()
    # 先在本地把媒体、商品 ID、字数查一遍，不对直接 400，不发任何请求
    if hasattr(pub, "validate"):
        try:
            pub.validate(version, mode)
        except PublishError as e:
            raise HTTPException(status_code=e.status_code, detail=str(e))
    try:
        res = _with_creds(req.platform, lambda c: pub.publish(version, c, mode),
                          f"还没连接{pub.name}，请先在发布设置里填写账号")
    except PublishError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e))
    if res.get("creds_update"):
        state.publish_accounts.patch_creds(req.platform, res["creds_update"])
    at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    entry = {"platform": req.platform, "mode": res["mode"], "requested_mode": mode, "remote_id": res["remote_id"],
             "url": res["url"], "at": at}
    if req.draft_id:
        try:
            state.draft_store.record_publish(req.draft_id, entry)
        except KeyError:
            log.warning("publish recorded without draft: %s", req.draft_id)
    try:
        _append_publish_log({**entry, "draft_id": req.draft_id or "",
                             "title": _short_text(req.version.title or req.version.body, 40)})
    except OSError as e:
        log.warning("publish log write failed: %s", e)
    return {"ok": True, "platform": req.platform, "mode": res["mode"], "remote_id": res["remote_id"],
            "url": res["url"], "note": res.get("note", "")}


@router.post("/publish/preview", response_model=PublishPlatformOut)
def publish_preview(req: PublishPreviewReq):
    """覆盖前先看一眼：目前只有 Shopee（按商品 ID 读原商品名）。"""
    pub = _require_publisher(req.platform)
    if not hasattr(pub, "preview"):
        raise HTTPException(status_code=400, detail=f"{pub.name}不需要预览")
    try:
        return {"ok": True, **_with_creds(req.platform, lambda c: pub.preview(c, req.target.model_dump()),
                                          f"还没连接{pub.name}")}
    except PublishError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e))


@router.post("/publish/channels/tiktok/creator-info", response_model=PublishPlatformOut)
def publish_tiktok_creator_info():
    """TikTok 直接发布框用：账号昵称、可选可见范围、被关掉的互动、最长视频时长。"""
    pub = _require_publisher("tiktok")
    try:
        return {"ok": True, **_with_creds("tiktok", pub.creator_info, "还没连接 TikTok")}
    except PublishError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e))


@router.get("/publish/channels/{key}/auth-link", response_model=AuthLinkOut)
def publish_auth_link(key: str, redirect: str):
    """生成授权链接（只拼链接/签名，不发请求）：Shopee 店铺授权、抖音用户扫码授权。
    授权后回调地址里带 code，用户把 code 填回设置页，测试连接时换口令。"""
    pub = _require_publisher(key)
    if not hasattr(pub, "auth_link"):
        raise HTTPException(status_code=400, detail=f"{pub.name}不用生成授权链接，直接填口令")
    creds = state.publish_accounts.creds(key) or {}
    redirect = (redirect or "").strip()
    if not re.match(r"^https?://[^\s]+$", redirect) or len(redirect) > 500:
        raise HTTPException(status_code=400, detail="回调地址要填应用里登记的完整网址（http:// 或 https:// 开头）")
    try:
        url = pub.auth_link(creds, redirect)
    except PublishError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e))
    return {"url": url, "expires_in": 300 if key == "shopee_my" else 0}
