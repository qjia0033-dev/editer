"""Threads 发帖：建容器 POST /{user-id}/threads → 查容器状态到 FINISHED → POST /{user-id}/threads_publish。

权限 threads_basic + threads_content_publish。每帖只有第一个话题标签生效，只带一个。
"""
from __future__ import annotations

import time

from .. import platforms as platforms_mod
from . import meta
from .base import BasePublisher, PublishError, call, clean_tags, field, social_text

API = "https://graph.threads.net/v1.0"
LIMIT = 500
LINK_LIMIT = 5
POLL_SECONDS = 30
POLL_EVERY = 3
_sleep = time.sleep  # 测试里替换掉


def threads_len(text: str) -> int:
    """Threads 口径：普通字符算 1，emoji 按 UTF-8 字节算。"""
    return sum(len(c.encode("utf-8")) if platforms_mod._EMOJI_RE.match(c) else 1 for c in text)


def threads_text(version: dict) -> str:
    text = social_text(version, "threads", clean_tags(version, "threads")[:1])
    n = threads_len(text)
    if n > LIMIT:
        raise PublishError(f"Threads 正文超过 {LIMIT} 字（现在 {n}，emoji 按字节算），请删短再发", 400)
    links = len(set(platforms_mod._URL_RE.findall(text)))
    if links > LINK_LIMIT:
        raise PublishError(f"Threads 每帖最多 {LINK_LIMIT} 个链接（现在 {links} 个），请删掉一些", 400)
    return text


class ThreadsPublisher(BasePublisher):
    key = "threads"
    name = "Threads"
    modes = ["publish"]
    default_mode = "publish"
    fields = [
        field("user_id", "Threads 用户 ID", required=False, placeholder="me",
              help="留空用 me（口令所属账号）"),
        field("access_token", "访问口令", secret=True, placeholder="THAA…",
              help="Threads 长期口令，权限要有 threads_basic 和 threads_content_publish"),
    ]

    def _uid(self, creds):
        return creds.get("user_id") or "me"

    def _status(self, creds, container_id, secrets) -> dict:
        resp = call(self.name, "GET", f"{API}/{container_id}",
                    params={"fields": "status,error_message", "access_token": creds["access_token"]})
        return meta.check(self.name, resp, secrets)

    def _wait_ready(self, creds, container_id, secrets):
        """官方要求容器 FINISHED 后再发布；文字帖通常马上就好。"""
        waited = 0
        while True:
            data = self._status(creds, container_id, secrets)
            status = data.get("status") or ""
            if status in ("FINISHED", "PUBLISHED"):
                return status
            if status in ("ERROR", "EXPIRED"):
                why = (data.get("error_message") or "").strip()[:200]
                raise PublishError(f"Threads 容器处理失败（{status}）" + (f"：{why}" if why else ""), 502)
            if waited >= POLL_SECONDS:
                raise PublishError("Threads 处理超过 30 秒还没好，请稍后再发", 502)
            _sleep(POLL_EVERY)
            waited += POLL_EVERY

    def test(self, creds):
        resp = call(self.name, "GET", f"{API}/me",
                    params={"fields": "id,username", "access_token": creds["access_token"]})
        data = meta.check(self.name, resp, self.secret_values(creds))
        return {"ok": True, "account": "@" + data["username"] if data.get("username") else "Threads 账号"}

    def publish(self, version, creds, mode):
        secrets = self.secret_values(creds)
        text = threads_text(version)
        uid = self._uid(creds)
        resp = call(self.name, "POST", f"{API}/{uid}/threads",
                    params={"media_type": "TEXT", "text": text, "access_token": creds["access_token"]})
        creation_id = meta.check(self.name, resp, secrets).get("id")
        if not creation_id:
            raise PublishError("Threads 没返回容器 id，请稍后再试", 502)
        if self._wait_ready(creds, creation_id, secrets) == "PUBLISHED":
            return self.result("publish", creation_id, None, raw_status="PUBLISHED")
        try:
            resp = call(self.name, "POST", f"{API}/{uid}/threads_publish",
                        params={"creation_id": creation_id, "access_token": creds["access_token"]})
            media_id = meta.check(self.name, resp, secrets).get("id") or ""
        except PublishError:
            # 发布报错但其实已发出（比如重试）：容器状态是 PUBLISHED 就算成功，不再重发
            try:
                published = (self._status(creds, creation_id, secrets).get("status") == "PUBLISHED")
            except PublishError:
                published = False
            if published:
                return self.result("publish", creation_id, None, raw_status="PUBLISHED")
            raise
        url = None
        # 链接要再查一次；查不到不影响发布结果
        try:
            resp = call(self.name, "GET", f"{API}/{media_id}",
                        params={"fields": "permalink", "access_token": creds["access_token"]})
            url = meta.check(self.name, resp, secrets).get("permalink")
        except Exception:
            url = None
        return self.result("publish", media_id, url, raw_status="PUBLISHED")
