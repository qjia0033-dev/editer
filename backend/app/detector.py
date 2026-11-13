"""本地零样本 AI 文本检测（Fast-DetectGPT analytic 版核心）。

原理（https://github.com/baoguangsheng/fast-detect-gpt ）：
用一个参考语言模型，一次前向拿到每个位置的 logits，计算「条件概率曲率」——
真实 token 的 log-prob 与该位置条件分布期望 log-prob 的差，再按分布标准差归一：

    d(x) = Σ(logp(x_i) - μ_i) / sqrt(Σ σ_i²)

AI 生成文本在自己的分布里更"典型"，曲率分布与人写文本不同。这是**参考**信号，
不是判决——对中文可靠性有限（见项目 research 结论），响应里带 disclaimer。

模型懒加载：中英各一个小模型，首次调用时下载 + 常驻。缺依赖/加载失败时
抛 DetectorUnavailable，由路由降级为「本地检测不可用」，绝不影响其它功能。
"""
from __future__ import annotations
import math
import threading

_MODELS = {
    # 小到能在 CPU/MPS 上快速跑；越大越准但越慢。
    "zh": "uer/gpt2-chinese-cluecorpussmall",
    "en": "gpt2",
}
_cache: dict[str, tuple] = {}
_lock = threading.Lock()
_device = None


class DetectorUnavailable(Exception):
    """torch/transformers 缺失或模型加载失败。路由据此降级，不报 500。"""


def _get_device():
    global _device
    if _device is not None:
        return _device
    import torch
    if torch.backends.mps.is_available():
        _device = "mps"
    elif torch.cuda.is_available():
        _device = "cuda"
    else:
        _device = "cpu"
    return _device


def _load(lang: str):
    key = "zh" if lang == "zh" else "en"
    if key in _cache:
        return _cache[key]
    with _lock:
        if key in _cache:
            return _cache[key]
        try:
            import torch  # noqa: F401
            from transformers import AutoModelForCausalLM, AutoTokenizer
        except Exception as e:  # transformers/torch 没装
            raise DetectorUnavailable(f"依赖缺失：{e}") from e
        try:
            name = _MODELS[key]
            tok = AutoTokenizer.from_pretrained(name)
            model = AutoModelForCausalLM.from_pretrained(name)
            model.eval()
            model.to(_get_device())
            _cache[key] = (tok, model)
            return _cache[key]
        except Exception as e:
            raise DetectorUnavailable(f"模型加载失败：{e}") from e


def is_ready() -> bool:
    try:
        import torch  # noqa: F401
        import transformers  # noqa: F401
        return True
    except Exception:
        return False


def detect(text: str, lang: str = "zh") -> dict:
    """返回 {sampling_discrepancy, ai_likelihood_pct, perplexity, token_count}。

    ai_likelihood_pct 是把曲率经 logistic 压到 0-100 的**启发式**刻度，
    阈值来自 Fast-DetectGPT 论文的经验范围，未在中文上重标定——仅供参考。
    """
    try:
        import torch
    except Exception as e:  # 没装 torch：和 _load 一样降级，不报 500
        raise DetectorUnavailable(f"依赖缺失：{e}") from e

    lang = "zh" if lang == "zh" else "en"
    tok, model = _load(lang)
    device = _get_device()

    enc = tok(text, return_tensors="pt", truncation=True, max_length=512)
    input_ids = enc["input_ids"].to(device)
    if input_ids.shape[1] < 5:
        raise DetectorUnavailable("文本过短，无法可靠打分")

    with torch.no_grad():
        logits = model(input_ids).logits  # [1, T, V]

    # 用位置 0..T-2 的分布预测 token 1..T-1
    shift_logits = logits[0, :-1, :].float()          # [T-1, V]
    targets = input_ids[0, 1:]                         # [T-1]
    log_probs = torch.log_softmax(shift_logits, dim=-1)
    probs = log_probs.exp()

    # 真实 token 的 log-prob
    tok_lp = log_probs[torch.arange(targets.shape[0]), targets]   # [T-1]
    # 每个位置条件分布的期望 log-prob μ 与方差 σ²
    mu = (probs * log_probs).sum(dim=-1)                          # [T-1]
    ex2 = (probs * log_probs.pow(2)).sum(dim=-1)
    var = (ex2 - mu.pow(2)).clamp(min=1e-8)                       # [T-1]

    num = (tok_lp - mu).sum()
    den = var.sum().sqrt()
    discrepancy = float(num / den) if float(den) > 0 else 0.0

    nll = float(-tok_lp.mean())
    perplexity = float(math.exp(min(20.0, nll)))

    # 经验映射：Fast-DetectGPT 里 AI 文本的 discrepancy 明显更高。
    # 用 logistic 把它压到 0-100（中心 ~1.0、斜率 2.5 为经验值，非标定阈值）。
    ai_pct = round(100.0 / (1.0 + math.exp(-2.5 * (discrepancy - 1.0))))
    return {
        "sampling_discrepancy": round(discrepancy, 4),
        "ai_likelihood_pct": ai_pct,
        "perplexity": round(perplexity, 2),
        "token_count": int(input_ids.shape[1]),
        "model": _MODELS[lang],
        "device": device,
    }
