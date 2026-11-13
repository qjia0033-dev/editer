"""文案矩阵：多平台版本生成、校验、后台任务。"""
from __future__ import annotations
import contextvars
import json
import logging
import re

from .. import (auto_plan, brand_voice as brand_voice_mod, fact_check, platforms as platforms_mod, self_detector as detect_engine)
from ..api_errors import ServiceError
from ..schemas.matrix import MatrixReq
from ..services import llm_call
from ..services.llm_call import _loads_model_json
from ..services.quality import _findings_for_prompt
from ..services.style import _resolve_brand_voice, _style_available

log = logging.getLogger("main")


_MATRIX_MAX_PLATFORMS = 12


_MATRIX_LANG_NAME = {"zh": "中文", "en": "英文", "ms": "马来文"}


_MATRIX_UNIT_NOTE = {
    "chars": "字符", "cjk_chars": "字（汉字算 1，英文/数字算 0.5）", "cjk2": "字符（汉字算 2，英文/数字/空格算 1，即 N/2 个汉字）",
    "bytes": "字节（UTF-8，中文每字 3 字节）", "x_weighted": "加权字符（中文、emoji 和 • → … 等符号算 2，链接算 23）",
    "words": "词", "items": "个",
}


def _validate_matrix_req(req: MatrixReq) -> None:
    """校验并规范化（平台去重保序）。失败抛 ServiceError(400)。"""
    text = (req.text or "").strip()
    if len(re.sub(r"\s", "", text)) < 40:
        raise ServiceError("素材太短：至少 40 个字（不含空白）才能写出各平台版本", 400)
    if len(text) > 8000:
        raise ServiceError(f"素材太长：最多 8000 字，当前 {len(text)} 字，请精简后再试", 400)
    if not req.platforms:
        raise ServiceError("请至少选择一个平台", 400)
    req.platforms = list(dict.fromkeys(req.platforms))
    if len(req.platforms) > _MATRIX_MAX_PLATFORMS:
        raise ServiceError(f"一次最多选 {_MATRIX_MAX_PLATFORMS} 个平台，当前选了 {len(req.platforms)} 个，请分批生成", 400)
    bad = [k for k in req.platforms if k not in platforms_mod.PLATFORMS]
    if bad:
        raise ServiceError("未知平台：" + "、".join(bad), 400)
    if len((req.requirements or "").strip()) > 500:
        raise ServiceError("额外要求最多 500 字", 400)
    for k, v in (req.output_language or {}).items():
        if k not in platforms_mod.PLATFORMS or v not in ("zh", "en", "ms"):
            raise ServiceError("output_language 的平台必须有效，语言只能是 zh、en 或 ms", 400)
    voice_id = (req.voice_id or "").strip()
    if voice_id and voice_id != brand_voice_mod._ALL_ID and not _style_available(voice_id):
        raise ServiceError("找不到这套品牌声音，请重新选择", 400)


def _matrix_guidance(req: MatrixReq, lang: str) -> list[str]:
    """品牌声音 + 语气的提示词行，口径与 compose 一致。"""
    rules: list[str] = []
    voice_id = (req.voice_id or "").strip()
    if voice_id:
        library = None if voice_id == brand_voice_mod._ALL_ID else voice_id
        bv = _resolve_brand_voice(True, library, lang) or {}
        for r in [r for r in (bv.get("do_rules") or []) if str(r).strip()]:
            rules.append(f"品牌声音 Do：{r}")
        for r in [r for r in (bv.get("dont_rules") or []) if str(r).strip()]:
            rules.append(f"品牌声音 Don't：{r}")
        prefer = [w for w in (bv.get("vocabulary_prefer") or []) if str(w).strip()]
        avoid = [w for w in (bv.get("vocabulary_avoid") or []) if str(w).strip()]
        if prefer:
            rules.append("在自然的前提下优先使用品牌高频词：" + "、".join(prefer))
        if avoid:
            rules.append("避免使用这些词/说法：" + "、".join(avoid))
        if bv.get("voice"):
            rules.append(f"品牌声音概述：{bv['voice']}")
    tid = (req.tone_id or "").strip()
    if tid and not auto_plan.is_auto(tid):
        preset, _ = auto_plan.resolve_tone(tid, None, "", lang)
        guidance = auto_plan.preset_field(preset, "prompt", lang).strip()
        if guidance:
            rules.append(f"语气库说明——全篇保持这一语气：{guidance}")
    return rules


_MATRIX_FACT_RULES = [
    "只使用素材里出现的事实；你用到的每个数字都必须和素材里的写法完全一致，不得换算、四舍五入或新增",
    "不得编造数据、引语、个人经历或结果；素材没说的就不写",
    "第一人称可以用，但必须是品牌/编辑在分享信息，不要虚构“我亲自试过”之类的经历",
]


_MATRIX_ECOM_RULES = [
    "电商文案：不得编造规格、材质、认证、产地、保修、价格、折扣、评价、销量或任何承诺；素材没写的参数一律不写",
    "不写虚假原价/虚假折扣；『热销』『畅销』『爆款』『好评如潮』只有素材里有依据才能写",
]


_MATRIX_ANTI_TEMPLATE = [
    "不用万能开头，如「在当今……时代」「随着……的发展」/ \"In today's fast-paced world\"",
    "不用空洞总结，如「总体而言」「综上所述」/ \"In conclusion\"",
    "不用「不仅……更……」「既……又……」式排比，不三连排比",
    "不用赋能、闭环、抓手、生态、打造、助力这类黑话 / leverage, synergy, game-changer, delve",
    "长短句交错，别每句一个节奏；用具体名词和动作，少用抽象大词",
]


def _matrix_limit_lines(spec: dict) -> list[str]:
    """把规格里的限制翻译成提示词：硬上限写数字，建议值单列。"""
    fields = spec["fields"]
    out: list[str] = []
    for x in spec["limits"]:
        f = x["field"]
        label = platforms_mod._FIELD_LABEL.get(f)
        if f in ("title", "body", "digest", "seo_title", "seo_description", "hashtags") and f not in fields:
            continue
        if f == "bullets_each" and "bullets" not in fields:
            continue
        unit = _MATRIX_UNIT_NOTE.get(x["unit"], x["unit"])
        rec = f"；建议 {x['recommended']}" if x["recommended"] else ""
        if label and f in platforms_mod.CHECKABLE and x["hard"] and x["max"]:
            lo = f"{x['min']}–" if x["enforce_min"] and x["min"] else "不超过 "
            out.append(f"{label}{lo}{x['max']} {unit}（硬上限，超了会发不出去）{rec}")
        elif x["recommended"]:
            out.append(f"{label or f}：建议 {x['recommended']}（不是硬限制）")
        elif label and x["max"]:
            out.append(f"{label}最多约 {x['max']} {unit}（软限制）")
    return out


def _build_matrix_messages(req: MatrixReq, key: str, lang: str, source: str) -> list[dict]:
    spec = platforms_mod.PLATFORMS[key]
    fields = spec["fields"]
    limits = _matrix_limit_lines(spec)
    if "title" not in fields:
        limits.insert(0, "没有标题字段，不要输出 title")
    if spec.get("hook_chars"):
        limits.append(f"正文前 {spec['hook_chars']} 个字符必须是钩子")
    lang_name = _MATRIX_LANG_NAME.get(lang, "中文")
    keys = [f for f in ("title", "digest", "bullets", "body", "hashtags", "seo_title", "seo_description") if f in fields]
    schema = {k: ([] if k in ("bullets", "hashtags") else "") for k in keys}
    system_prompt = (
        f"你是资深内容编辑，把同一份素材改写成适合「{spec['name']}」发布的版本。"
        f"所有文字字段全部用{lang_name}写。"
        "读起来要像熟悉这个平台的真人写的，不像 AI 模板。事实以素材为准，不增不改。"
        "品牌名、产品名、人名、地名照素材原样写，不要意译成别的语言（写英文版时可在原名后加拼音或英文说明，但原名必须保留）；"
        "素材里没有的购买渠道、联系方式、优惠、号召（如“私信我们”“限时折扣”）不要自己加。"
        f"只返回一个合法 JSON 对象，键只能是：{', '.join(keys)}；"
        "不要 Markdown 代码块，不要多余说明，不要输出其他键。"
    )
    rules = (_MATRIX_FACT_RULES + (_MATRIX_ECOM_RULES if spec["category"] == "ecommerce" else [])
             + _MATRIX_ANTI_TEMPLATE + spec["style"] + _matrix_guidance(req, lang))
    if "bullets" in fields:
        rules.append("bullets 是 JSON 字符串数组，每条一个卖点，不要自己加序号或「•」")
    tag_fmt = {"double": "写成 #话题#（前后各一个井号）", "plain": "不带 # 号，只写词"}.get(spec["tags_style"], "写成 #话题")
    if "hashtags" in fields:
        rules.append(f"hashtags 是字符串数组，{tag_fmt}，放在 hashtags 字段，不要写进正文")
    if spec["no_cjk_body"]:
        rules.append("body 必须是英文或马来文，不得出现中文字符")
    if spec["forbid_absolute"]:
        rules.append("不用绝对化用词：最、第一、唯一、绝对、100%保证、万能、顶级、国家级、最佳、极致等")
    if spec["forbid_medical"]:
        rules.append("不用医疗用语和疗效宣称：治疗、消炎、降血压、根治、祛痘等")
    if spec["forbid_promo"]:
        rules.append("不写 best seller、No.1、cheapest、hot sale、free shipping、x% off 等促销或最高级说法")
    if spec["forbid_my_legal"]:
        rules.append("不写疗效（cure/治愈），不写 Halal/清真，除非素材里明确给出批准/认证编号")
    if spec["no_emoji"]:
        rules.append("标题和卖点里不用 emoji")
    for fld, chars in spec["bad_chars"].items():
        rules.append(f"{platforms_mod._FIELD_LABEL[fld]}里不能出现这些字符：{' '.join(chars)}")
    for f in spec["forbid_rules"]:
        if f["confidence"] in ("high", "medium"):
            rules.append("平台禁忌：" + f["rule"])
    extra = (req.requirements or "").strip()
    if extra:
        rules.append(f"用户额外要求（不得违反事实和平台规则）：{extra}")
    user = {
        "platform": {"key": key, "name": spec["name"], "category": spec["category"]},
        "output_language": lang,
        "hard_limits": limits,
        "source": {"title": (req.title or "").strip(), "text": source},
        "rules": rules,
        "json_schema": schema,
    }
    return [{"role": "system", "content": system_prompt},
            {"role": "user", "content": json.dumps(user, ensure_ascii=False, indent=2)}]


def _parse_matrix_output(raw: str) -> dict:
    """解析并校验类型。不合格抛 ValueError。"""
    try:
        data = _loads_model_json(raw)
    except json.JSONDecodeError as e:
        raise ValueError("模型没有返回合法 JSON") from e
    if not isinstance(data, dict):
        raise ValueError("模型返回的不是 JSON 对象")
    body = data.get("body")
    if not isinstance(body, str) or not body.strip():
        raise ValueError("模型返回的 body 为空")
    tags = data.get("hashtags") or []
    if isinstance(tags, str):
        tags = re.split(r"[\s,，、]+", tags)
    bullets = data.get("bullets") or []
    if isinstance(bullets, str):
        bullets = [x for x in bullets.splitlines() if x.strip()]
    strs = {k: data.get(k) or "" for k in ("title", "digest", "seo_title", "seo_description")}
    if (not all(isinstance(v, str) for v in strs.values()) or not isinstance(tags, list)
            or not isinstance(bullets, list)):
        raise ValueError("字段类型不对（title/digest/seo_* 应为字符串，hashtags/bullets 应为数组）")
    out = {k: v.strip() for k, v in strs.items()}
    out.update(body=body.strip(), hashtags=[str(t) for t in tags if str(t).strip()],
               bullets=[str(b) for b in bullets if str(b).strip()])
    return out


def _matrix_evaluate(key: str, lang: str, source: str, ver: dict) -> dict:
    """autofix → check → 数字比对 → 自然度扫描。返回带评估结果的版本。"""
    spec = platforms_mod.PLATFORMS[key]
    fields = spec["fields"]
    fx = platforms_mod.autofix_all(
        key, ver.get("title", ""), ver["body"], ver.get("hashtags"), ver.get("digest", ""),
        ver.get("bullets"), ver.get("seo_title", ""), ver.get("seo_description", ""))
    # 平台不需要的字段一律清空，避免模型多写的内容流到界面
    out = {f: (fx[f] if f in fields or f == "body" else ([] if f in ("bullets", "hashtags") else ""))
           for f in ("title", "body", "hashtags", "digest", "bullets", "seo_title", "seo_description")}
    chk = platforms_mod.check(
        key, out["title"], out["body"], out["hashtags"],
        out["digest"] if "digest" in fields else None,
        out["bullets"] if "bullets" in fields else None,
        out["seo_title"] if "seo_title" in fields else None,
        out["seo_description"] if "seo_description" in fields else None)
    joined = "\n".join([out["title"], out["body"], out["digest"], *out["bullets"],
                        out["seo_title"], out["seo_description"]])
    numbers = fact_check.compare(source, joined)
    scan = detect_engine.scan(out["body"], "zh" if lang == "zh" else "en")
    return {**out, "check": chk, "fixes": fx["fixes"], "numbers": numbers,
            "naturalness": {"score": scan["ai_pattern_score"], "risk": scan["risk_level"]}}


def _matrix_problems(key: str, lang: str, ev: dict) -> list[str]:
    """需要找模型修的问题。长度/标签/新增数字/高 AI 腔；残留的引流/链接/绝对化也算。"""
    out = [i["message"] for i in ev["check"]["issues"]]
    if ev["numbers"]["new"]:
        out.append("出现了素材里没有的数字：" + "、".join(ev["numbers"]["new"])
                   + "。删掉或改回素材里的写法")
    if ev["naturalness"]["risk"] == "high":
        out.append("读起来有明显 AI 模板腔（得分 %s），按下面清单改自然" % ev["naturalness"]["score"])
        for f in _findings_for_prompt(ev["body"], lang):
            out.append(f"句子「{f['sentence']}」：{f['problem']}；{f['why']}；建议：{f['suggested_fix']}")
    return out


def _generate_platform_version(req: MatrixReq, key: str, source: str) -> dict:
    spec = platforms_mod.PLATFORMS[key]
    lang = (req.output_language or {}).get(key) or spec["lang_default"]
    result = {"platform": key, "name": spec["name"], "category": spec["category"], "lang": lang,
              "title": "", "body": "", "hashtags": [], "digest": "", "bullets": [],
              "seo_title": "", "seo_description": "", "check": None, "fixes": [], "numbers": None,
              "naturalness": None, "repaired": False, "error": None}
    try:
        messages = _build_matrix_messages(req, key, lang, source)
        raw = llm_call._call_rewrite_api(messages, usage_type="matrix")
        ver = _parse_matrix_output(raw)
        ev = _matrix_evaluate(key, lang, source, ver)
        problems = _matrix_problems(key, lang, ev)
        repaired = False
        if problems:
            repair = messages + [
                {"role": "assistant", "content": raw[:6000]},
                {"role": "user", "content": (
                    "上一版有这些问题，请逐条修掉，其余内容和事实保持不变；"
                    "超长就压缩（删次要细节，不是硬截断）。返回完整 JSON，不要多余文字：\n- "
                    + "\n- ".join(problems))},
            ]
            try:
                raw2 = llm_call._call_rewrite_api(repair, usage_type="matrix")
                ev2 = _matrix_evaluate(key, lang, source, _parse_matrix_output(raw2))
                ev, repaired = ev2, True
            except (ServiceError, ValueError) as e:
                log.warning("matrix repair failed for %s: %s", key, e)
        result.update(ev)
        result["repaired"] = repaired
    except ServiceError as e:
        result["error"] = str(e)
    except ValueError as e:
        result["error"] = f"模型返回的内容无法使用：{e}"
    except Exception as e:  # 单个平台出任何错都不能拖垮其他平台
        log.exception("matrix platform %s failed", key)
        result["error"] = f"生成失败：{type(e).__name__}"
    return result


def _job_matrix(payload: dict, ctx) -> dict:
    from concurrent.futures import ThreadPoolExecutor, as_completed
    req = MatrixReq(**payload)
    _validate_matrix_req(req)
    source = req.text.strip()
    keys = req.platforms
    total = len(keys)
    ctx.progress(0, total, "准备中")
    results: dict[str, dict] = {}
    with ThreadPoolExecutor(max_workers=min(total, 4)) as pool:
        # 每个平台一份 context 副本：子线程日志也带上这次请求的 request_id
        futures = {pool.submit(contextvars.copy_context().run, _generate_platform_version, req, k, source): k
                   for k in keys}
        for done, fut in enumerate(as_completed(futures), 1):
            k = futures[fut]
            results[k] = fut.result()
            ctx.progress(done, total, f"{platforms_mod.PLATFORMS[k]['name']} 完成")
    versions = [results[k] for k in keys]
    failed = [v for v in versions if v.get("error")]
    if versions and len(failed) == len(versions):
        # 一个平台都没生成出来：任务算失败，不能让只看 status 的调用方以为成功了
        reasons = list(dict.fromkeys(v["error"] for v in failed))
        if len(reasons) == 1:
            raise ServiceError(reasons[0], 502)
        raise ServiceError("所有平台都没生成出来：" + "；".join(f"{v['name']}：{v['error']}" for v in failed), 502)
    # 部分失败：各平台的 error 照旧留在 versions 里，另给失败个数
    return {"versions": versions, "source_chars": len(source), "failed": len(failed)}


_MATRIX_SHORT_NAMES = {"wechat": "公众号", "xiaohongshu": "小红书", "website": "官网", "linkedin": "LinkedIn"}


def _matrix_short_name(key: str) -> str:
    """草稿标题前缀：老平台用短名，新平台用规格里的全名。"""
    return _MATRIX_SHORT_NAMES.get(key) or platforms_mod.PLATFORMS[key]["name"]
