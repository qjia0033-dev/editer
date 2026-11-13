"""通用持久化工具：原子 JSON 写入 + 安全读取。

所有新增 store 都走这里，确保写入要么完整要么不写，避免崩溃时留下半截文件。
"""
from __future__ import annotations
import json
import logging
import os
import tempfile

log = logging.getLogger("storage")


def atomic_write_json(path: str, data) -> None:
    """原子写 JSON：先写同目录临时文件，fsync 后 os.replace 覆盖目标。

    临时文件放在目标同目录，保证 os.replace 在同一文件系统内是原子操作。
    """
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", suffix=".json", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def read_json(path: str, default=None):
    """读取 JSON；文件不存在或损坏时返回 default，而不是抛错。"""
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        log.warning("读取 %s 失败，使用默认值：%s", path, e)
        return default
