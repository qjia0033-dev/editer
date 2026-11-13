"""自动发布的平台账号（口令/密钥）存储。

- 存在 data/publish_accounts.json，权限 600，原子写（临时文件 + os.replace）。
- 对外只给脱敏视图：密钥字段只露末 4 位，任何接口都不返回原值。
- 保存时密钥字段（和标了 keep 的自动填字段）留空 = 沿用旧值。
- 填了新授权码、或换了 identity_fields（店铺/应用/用户）：token_fields 里的旧口令清掉。
"""
from __future__ import annotations

import os
import threading
import time

from .publishers import PUBLISHERS, PublishError
from .storage import atomic_write_json, read_json


def mask(value: str) -> str:
    value = str(value or "")
    if not value:
        return ""
    return "••••" if len(value) <= 8 else "••••" + value[-4:]


class PublishAccounts:
    def __init__(self, path: str):
        self.path = path
        self._lock = threading.RLock()
        data = read_json(path, default=None) or {}
        self.accounts: dict[str, dict] = data.get("accounts", {}) or {}

    def _save_locked(self):
        atomic_write_json(self.path, {"accounts": self.accounts})
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    def creds(self, key: str) -> dict | None:
        with self._lock:
            rec = self.accounts.get(key)
            return dict(rec["creds"]) if rec and rec.get("creds") else None

    def save(self, key: str, incoming: dict) -> dict:
        pub = PUBLISHERS[key]
        with self._lock:
            old = (self.accounts.get(key) or {}).get("creds") or {}
            merged = {}
            given = {}
            for f in pub.fields:
                val = str((incoming or {}).get(f["name"]) or "").strip()
                given[f["name"]] = val
                if (f["secret"] or f.get("keep")) and not val:
                    val = old.get(f["name"], "")
                merged[f["name"]] = val
            # 填了新授权码、或换了店铺/应用/用户：旧口令属于旧授权，清掉（这次明确填了的除外）
            tokens = getattr(pub, "token_fields", ())
            if tokens and old:
                code = getattr(pub, "code_field", "")
                rebind = any(merged.get(k, "") != old.get(k, "") for k in getattr(pub, "identity_fields", ()))
                if rebind or (code and given.get(code)):
                    for k in tokens:
                        if not given.get(k):
                            merged[k] = ""
            creds = pub.normalize(merged)
            rec = self.accounts.get(key) or {}
            changed = creds != old
            self.accounts[key] = {"creds": creds, "account": "" if changed else rec.get("account", ""),
                                  "tested_at": "" if changed else rec.get("tested_at", ""),
                                  "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            self._save_locked()
        return self.public(key)

    def patch_creds(self, key: str, patch: dict) -> None:
        """平台自己取到的字段（自动识别的 URN、上传后的封面 ID）写回去，不清掉测试状态。"""
        pub = PUBLISHERS[key]
        names = {f["name"] for f in pub.fields}
        with self._lock:
            rec = self.accounts.get(key)
            if not rec or not rec.get("creds"):
                return
            rec["creds"].update({k: str(v or "") for k, v in (patch or {}).items() if k in names})
            rec["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            self._save_locked()

    def set_account(self, key: str, account: str) -> None:
        with self._lock:
            rec = self.accounts.get(key)
            if not rec:
                return
            rec["account"] = str(account or "")[:120]
            rec["tested_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            self._save_locked()

    def delete(self, key: str) -> bool:
        with self._lock:
            if key not in self.accounts:
                return False
            del self.accounts[key]
            self._save_locked()
            return True

    def public(self, key: str) -> dict:
        """单个平台的对外视图：不含任何密钥原值。"""
        pub = PUBLISHERS[key]
        with self._lock:
            rec = self.accounts.get(key) or {}
            creds = rec.get("creds") or {}
            values = {f["name"]: (mask(creds.get(f["name"])) if f["secret"] else creds.get(f["name"], ""))
                      for f in pub.fields}
            return {
                "key": key, "name": pub.name, "supported": True,
                "fields": [dict(f) for f in pub.fields], "modes": list(pub.modes),
                "mode_labels": {m: pub.mode_labels.get(m, m) for m in pub.modes},
                "default_mode": pub.default_mode, "connected": bool(creds),
                "account": rec.get("account", ""), "tested_at": rec.get("tested_at", ""),
                "values": values,
            }


__all__ = ["PublishAccounts", "PublishError", "mask"]
