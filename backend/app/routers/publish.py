"""发布渠道配置和发帖。"""
from __future__ import annotations
import json
import logging
import os
import time
from fastapi import HTTPException

from .. import review_gate, state
from ..config import settings
from ..publishers import PUBLISHERS, PublishError
from ..schemas.publish import PublishChannelReq, PublishReq
from ..textutil import _short_text
from ..schemas.publish import ChannelDeleteOut, ChannelTestOut, PublishChannelOut, PublishOut
from .base import ContractRouter

log = logging.getLogger("main")

router = ContractRouter(tags=["publish"])


def _require_publisher(key: str):
    pub = PUBLISHERS.get(key)
    if pub:
        return pub
    raise HTTPException(status_code=404, detail=f"未知平台：{key}")


def _with_creds(key: str, fn, missing: str):
    creds = state.publish_accounts.creds(key)
    if not creds:
        raise HTTPException(status_code=400, detail=missing)
    return fn(creds)


def _append_publish_log(entry: dict) -> None:
    path = settings.publish_log_path
    with state._publish_log_lock:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")


@router.get("/publish/channels", response_model=list[PublishChannelOut])
def publish_channels():
    return [state.publish_accounts.public(key) for key in PUBLISHERS]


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
    state.publish_accounts.set_account(key, res.get("account", ""))
    return {"ok": True, "account": res.get("account", ""), **({"note": res["note"]} if res.get("note") else {})}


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
    try:
        res = _with_creds(req.platform, lambda c: pub.publish(version, c, mode),
                          f"还没连接{pub.name}，请先在发布设置里填写账号")
    except PublishError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e))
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
