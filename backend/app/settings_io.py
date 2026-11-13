"""读写 .env 配置文件：原子写、保留未知变量与注释、保留顺序。

设置页保存设置时只更新指定的几个 REWRITE_* 键，不能动其它密钥
（MOONSHOT_API_KEY / PINECONE_API_KEY 等）和注释。这里把纯文件读写逻辑
单独拆出来，方便离线单元测试，不依赖 fastapi。
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

# 需要加引号的值：包含空白或会被 shell/dotenv 误解析的字符。
_NEEDS_QUOTE = set(" \t\"'#$`\\")


def _split_line(line: str):
    """把一行解析成 (key, raw_value)；不是赋值行返回 None。

    支持前导 `export `、key 周围空白；忽略注释行与空行。
    """
    stripped = line.strip()
    if not stripped or stripped.startswith("#"):
        return None
    if stripped.startswith("export "):
        stripped = stripped[len("export "):].lstrip()
    if "=" not in stripped:
        return None
    key, value = stripped.split("=", 1)
    key = key.strip()
    if not key or not all(ch.isalnum() or ch == "_" for ch in key):
        return None
    return key, value.strip()


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def _quote(value: str) -> str:
    value = "" if value is None else str(value)
    if value == "" or any(ch in _NEEDS_QUOTE for ch in value):
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    return value


def read_env_file(path: str | os.PathLike) -> dict[str, str]:
    """读取 .env，返回 {KEY: value}（已去引号）。文件不存在返回 {}。"""
    p = Path(path)
    if not p.exists():
        return {}
    result: dict[str, str] = {}
    for line in p.read_text(encoding="utf-8").splitlines():
        parsed = _split_line(line)
        if parsed:
            key, raw = parsed
            result[key] = _unquote(raw)
    return result


def update_env_file(path: str | os.PathLike, updates: dict[str, str]) -> dict[str, str]:
    """把 updates 原子写回 .env。

    - 已存在的 key：就地替换值，保留行所在位置与前后注释/空行。
    - 新 key：追加到文件末尾。
    - 未在 updates 中出现的 key、注释、空行：原样保留。
    返回写入后的完整 {KEY: value} 映射。
    """
    p = Path(path)
    updates = {str(k): ("" if v is None else str(v)) for k, v in updates.items()}
    remaining = dict(updates)

    lines: list[str] = []
    if p.exists():
        lines = p.read_text(encoding="utf-8").splitlines()

    out: list[str] = []
    for line in lines:
        parsed = _split_line(line)
        if parsed and parsed[0] in remaining:
            key = parsed[0]
            out.append(f"{key}={_quote(remaining.pop(key))}")
        else:
            out.append(line)

    if remaining:
        # 末尾有内容时先空一行，避免新值粘在上一行尾部。
        if out and out[-1].strip():
            out.append("")
        for key, value in remaining.items():
            out.append(f"{key}={_quote(value)}")

    content = "\n".join(out).rstrip("\n") + "\n"

    # 原子写：同目录临时文件 + fsync + os.replace，崩溃也不会写坏 .env。
    parent = p.parent if str(p.parent) else Path(".")
    parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(parent), prefix=".env.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, p)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise

    try:
        os.chmod(p, 0o600)  # .env 含密钥，尽量私有
    except OSError:
        pass
    return read_env_file(p)
