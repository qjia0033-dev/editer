"""可替换的 embedding 层。

- local:  零依赖、零密钥的哈希词向量（用于本地开发与小规模验证）。
- pinecone: 用 Pinecone 托管 embedding（语义质量更好，需密钥）。

切换只改 .env 的 VECTOR_BACKEND，不动业务代码。
"""
from __future__ import annotations
import re
import math
import hashlib
import logging
import numpy as np

from .config import settings

log = logging.getLogger("embedding")

# 本地向量算法版本。任何会改变同一文本→向量映射的改动都必须 bump 这个值，
# 让向量库检测到不一致后用已存文本重建向量（见 vectordb / style_store 的迁移）。
EMBEDDING_VERSION = "local-stable-v1"

_LOCAL_DIM = 512
# 拉丁/数字按词切；CJK 连续文本按字符 bigram（单字时退化为 unigram）切，
# 否则纯中文文本会被原 [a-z0-9] 正则丢成零向量、永远召回不到。
_latin_re = re.compile(r"[a-z0-9]+")
_cjk_re = re.compile("[㐀-鿿豈-﫿]+")


def _tokenize(text: str) -> list[str]:
    lowered = (text or "").lower()
    tokens = _latin_re.findall(lowered)
    for run in _cjk_re.findall(lowered):
        if len(run) == 1:
            tokens.append(run)
            continue
        for i in range(len(run) - 1):
            tokens.append(run[i:i + 2])
    return tokens


def _token_hash(token: str) -> tuple[int, float]:
    """稳定哈希：token -> (固定桶, 固定符号)。

    必须用 hashlib 而不是内置 hash()——CPython 的 str hash 默认带每进程随机
    种子（PYTHONHASHSEED），重启后同一个词会落到不同桶，导致旧向量与新向量
    不在同一空间、相似度计算失真。blake2b 是纯函数，跨进程、跨机器都一致。
    """
    digest = hashlib.blake2b(token.encode("utf-8"), digest_size=16).digest()
    bucket = int.from_bytes(digest[:8], "big") % _LOCAL_DIM
    sign = 1.0 if (digest[8] & 1) == 0 else -1.0
    return bucket, sign


def _local_embed(text: str) -> np.ndarray:
    """哈希词向量 + tf 加权 + L2 归一化（稳定哈希，跨进程一致）。"""
    vec = np.zeros(_LOCAL_DIM, dtype=np.float32)
    tokens = _tokenize(text)
    if not tokens:
        return vec
    for tok in tokens:
        idx, sign = _token_hash(tok)
        vec[idx] += sign
    norm = np.linalg.norm(vec)
    if norm > 0:
        vec /= norm
    return vec


def embed_texts(texts: list[str]) -> list[np.ndarray]:
    """本地后端批量向量化。Pinecone 后端不在本函数做（托管 embedding 在检索时完成）。"""
    return [_local_embed(t) for t in texts]


def embedding_signature(text: str) -> str:
    """文本向量的稳定指纹：当且仅当两次向量完全一致时返回值相同。

    用于跨进程一致性测试——两个独立 Python 进程对同一文本求该指纹，
    结果应完全相等（旧的内置 hash() 实现做不到这一点）。
    """
    vec = _local_embed(text)
    rounded = np.round(vec.astype(np.float64), 6) + 0.0  # +0.0 把 -0.0 归一成 0.0
    return f"{EMBEDDING_VERSION}:" + hashlib.sha256(rounded.tobytes()).hexdigest()


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    if a is None or b is None:
        return 0.0
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    if na == 0 or nb == 0:
        return 0.0
    return float(np.dot(a, b) / (na * nb))
