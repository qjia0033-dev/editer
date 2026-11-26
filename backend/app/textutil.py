"""文本小工具：截断、分词、判断中日韩文字。"""
from __future__ import annotations
import re



def _short_text(value: str | None, limit: int = 520) -> str:
    text = " ".join((value or "").split())
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "..."


def _split_terms(value: str) -> list[str]:
    for sep in [",", "，", ";", "；", "\n", "\t"]:
        value = value.replace(sep, " ")
    return [part.strip() for part in value.split(" ") if part.strip()]


_CJK_RE = re.compile("[\u3400-\u9fff\uf900-\ufaff]")


def _has_cjk(value: str) -> bool:
    return bool(_CJK_RE.search(value or ""))


def is_cjk_text(text: str) -> bool:
    """按主要文字选择新闻稿的长度单位。"""
    cjk = len(re.findall(r"[㐀-鿿]", text or ""))
    letters = len(re.findall(r"[A-Za-z]", text or ""))
    return cjk >= max(10, letters * 0.2)
