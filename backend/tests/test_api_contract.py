"""接口契约测试（pytest）：拆路由 / 加响应模型以后，对外接口一个都不能少、字段一个都不能丢。

    cd backend && .venv/bin/python -m pytest tests/test_api_contract.py -q

基线是拆分前导出的 OpenAPI（tests/fixtures/openapi-baseline.json）。检查四件事：
  1 路径 + 方法一个不少，请求体字段名、必填项、查询 / 路径参数不变；
  2 每个返回 JSON 的接口都声明了响应模型（不再是空 {}）；
  3 静态：形状固定的响应模型（Out）覆盖了接口里 return 字面量的每个键；
  4 动态：离线能跑的接口真实调用一遍，响应模型序列化前后逐键逐值一致（没被过滤、没被改类型）。
不联网、不调模型：写作模型调用全部打桩，落盘路径由 conftest.py 指到临时目录。
"""
import ast
import inspect
import json
import os
import textwrap
import typing

import pytest
from fastapi import routing as fastapi_routing
from fastapi.encoders import jsonable_encoder
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app import main as M
from app.schemas.common import OpenOut, Out
from app.services import llm_call

BASELINE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "openapi-baseline.json")
METHODS = {"get", "post", "put", "patch", "delete"}
# 不返回 JSON 的接口：下载导出文件、手机交接页（HTML）
NON_JSON = {("/exports/{filename}", "get"), ("/m/{token}", "get")}


@pytest.fixture(scope="module")
def baseline():
    with open(BASELINE_PATH, encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(scope="module")
def current():
    return M.app.openapi()


def _ops(spec):
    return {(path, m): op for path, item in spec["paths"].items() for m, op in item.items() if m in METHODS}


def _resolve(spec, schema):
    """把 $ref / anyOf(… , null) 展开成 (字段名集合, 必填集合)。"""
    if "$ref" in schema:
        return _resolve(spec, spec["components"]["schemas"][schema["$ref"].rsplit("/", 1)[-1]])
    if "anyOf" in schema:
        parts = [_resolve(spec, s) for s in schema["anyOf"] if s.get("type") != "null"]
        return parts[0] if len(parts) == 1 else parts
    return sorted(schema.get("properties", {})), sorted(schema.get("required", []))


# ----------------------------------------------------------------- 1 基线
def test_no_path_or_method_lost(baseline, current):
    missing = sorted(set(_ops(baseline)) - set(_ops(current)))
    assert not missing, f"接口丢了：{missing}"
    assert len(_ops(baseline)) == 80


def test_request_bodies_unchanged(baseline, current):
    cur = _ops(current)
    problems = []
    for key, op in _ops(baseline).items():
        new = cur[key]
        old_rb, new_rb = op.get("requestBody"), new.get("requestBody")
        if bool(old_rb) != bool(new_rb):
            problems.append((key, "请求体有无变了"))
            continue
        if old_rb:
            if old_rb.get("required", False) != new_rb.get("required", False):
                problems.append((key, "请求体是否必填变了"))
            old_s = _resolve(baseline, old_rb["content"]["application/json"]["schema"])
            new_s = _resolve(current, new_rb["content"]["application/json"]["schema"])
            if old_s != new_s:
                problems.append((key, old_s, new_s))
    assert not problems, problems


def test_parameters_unchanged(baseline, current):
    cur = _ops(current)
    problems = []
    for key, op in _ops(baseline).items():
        old = sorted((p["name"], p["in"], p.get("required", False)) for p in op.get("parameters", []))
        new = sorted((p["name"], p["in"], p.get("required", False)) for p in cur[key].get("parameters", []))
        if old != new:
            problems.append((key, old, new))
    assert not problems, problems


def test_request_schema_names_kept(baseline, current):
    """组件名来自请求模型的类名，前端 / 生成的客户端会用到，不能改名。"""
    missing = sorted(set(baseline["components"]["schemas"]) - set(current["components"]["schemas"]))
    assert not missing, missing


def test_operation_ids_unchanged(baseline, current):
    cur = _ops(current)
    changed = [(k, op.get("operationId"), cur[k].get("operationId"))
               for k, op in _ops(baseline).items() if op.get("operationId") != cur[k].get("operationId")]
    assert not changed, changed


# ----------------------------------------------------------------- 2 响应模型都声明了
def test_every_json_endpoint_has_response_schema(current):
    empty = []
    for key, op in _ops(current).items():
        if key in NON_JSON:
            continue
        schema = op["responses"].get("200", {}).get("content", {}).get("application/json", {}).get("schema")
        if not schema:
            empty.append(key)
    assert not empty, f"这些接口没有响应模型：{empty}"


def test_publish_channels_stays_a_list(current):
    schema = current["paths"]["/publish/channels"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert schema.get("type") == "array"


# ----------------------------------------------------------------- 3 静态：Out 模型覆盖 return 的键
def _model_of(route):
    model = route.response_model
    if typing.get_origin(model) is list:
        model = typing.get_args(model)[0]
    return model if isinstance(model, type) else None


def _returned_dicts(fn, depth=0, seen=None):
    """端点（以及它直接 return 的本仓库 helper）里 return 出去的 dict 字面量。"""
    seen = seen if seen is not None else set()
    if fn in seen or depth > 3:
        return []
    seen.add(fn)
    try:
        tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
    except (OSError, TypeError):
        return []
    assigned = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Dict):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    assigned.setdefault(target.id, []).append(node.value)
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Return) or node.value is None:
            continue
        value = node.value
        if isinstance(value, ast.Dict):
            found.append(value)
        elif isinstance(value, ast.Name):
            found.extend(assigned.get(value.id, []))
        elif isinstance(value, ast.Call):
            func = value.func
            target = None
            if isinstance(func, ast.Name):
                target = fn.__globals__.get(func.id)
            elif isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
                target = getattr(fn.__globals__.get(func.value.id), func.attr, None)
            if inspect.isfunction(target) and target.__module__.startswith("app."):
                found.extend(_returned_dicts(target, depth + 1, seen))
    return found


def test_closed_models_cover_returned_keys():
    problems = []
    for route in M.app.routes:
        if not isinstance(route, APIRoute):
            continue
        model = _model_of(route)
        if model is None or issubclass(model, OpenOut) or not issubclass(model, Out):
            continue
        declared = set(model.model_fields)
        for d in _returned_dicts(route.endpoint):
            keys = {k.value for k in d.keys if isinstance(k, ast.Constant)}
            extra = keys - declared
            if extra:
                problems.append((route.path, sorted(route.methods), model.__name__, sorted(extra)))
    assert not problems, f"响应模型漏了键（会被过滤掉）：{problems}"


# ----------------------------------------------------------------- 4 动态：序列化前后一致
LONG_ZH = ("今年第三季度，公司在马来西亚新开了 12 家门店，营收同比增长 18%。"
           "管理层表示，明年会继续扩张，重点放在槟城和新山。"
           "不过，原材料成本上涨了 9%，毛利率因此下降了 2 个百分点。"
           "分析师认为，扩张速度需要和现金流匹配，否则风险会放大。")


def _strict(*keys):
    return {k: True for k in keys}


def _fake_model(messages, usage_type="rewrite"):
    """离线假模型：按调用类型给出能通过后端硬校验的结构化输出，让各接口走到 200 路径。"""
    from app.services.humanize import HUMANIZE_STRICT_KEYS
    from app.services.rewrite_parse import ARTICLE_STRICT_KEYS, JSON_SCHEMA_KEYS
    anchors = ["新开 12 家门店", "营收同比增长 18%", "原材料成本上涨 9%"]
    if usage_type == "translate":
        payload = json.loads(messages[1]["content"])
        return json.dumps({"translations": list(payload["sentences"])}, ensure_ascii=False)
    if usage_type == "polish":
        return json.dumps({"polished": LONG_ZH}, ensure_ascii=False)
    if usage_type == "rewrite":
        return json.dumps({"suggested_title": "门店扩张", "fact_anchors": anchors, "rewritten_text": LONG_ZH,
                           "omitted_facts": [], "editorial_review_notes": "扩张计划出自管理层表态。",
                           "strict_self_check": _strict(*ARTICLE_STRICT_KEYS)}, ensure_ascii=False)
    if usage_type == "compose":
        out = {k: "" for k in JSON_SCHEMA_KEYS}
        out.update({"suggested_title": "门店扩张", "ai_summary": "第三季度新开 12 家门店。",
                    "ai_rewritten_article": LONG_ZH, "related_reference_articles": [],
                    "self_check": "ok"})
        return json.dumps(out, ensure_ascii=False)
    if usage_type == "humanize":
        return json.dumps({"fact_anchors": anchors, "rewritten_text": LONG_ZH, "changes": [],
                           "editor_notes": "", "self_check": "ok",
                           "strict_self_check": _strict(*HUMANIZE_STRICT_KEYS)}, ensure_ascii=False)
    if usage_type == "self_detect":
        return json.dumps({"naturalness_score": 80, "naturalness_verdict": "比较自然", "ai_risk_level": "low",
                           "ai_risk_reason": "句子长短有变化", "issues": [], "suggestions": [],
                           "overall_comment": "可以用"}, ensure_ascii=False)
    raise llm_call.ServiceError("契约测试不调用真实模型", 502)


@pytest.fixture(scope="module")
def captured():
    """记录每次响应模型序列化的 (原始返回, 序列化结果)。"""
    records = []
    original = fastapi_routing.serialize_response

    async def spy(*args, **kwargs):
        out = await original(*args, **kwargs)
        if kwargs.get("field") is not None:
            records.append((jsonable_encoder(kwargs.get("response_content")), jsonable_encoder(out)))
        return out

    mp = pytest.MonkeyPatch()
    mp.setattr(fastapi_routing, "serialize_response", spy)
    mp.setattr(llm_call, "_call_rewrite_api", _fake_model)
    mp.setattr(M.settings, "rewrite_api_key", "sk-contract-test-not-real")
    yield records
    mp.undo()


def _call(client, captured, method, path, body=None, ok=(200,)):
    before = len(captured)
    resp = client.request(method, path, json=body)
    assert resp.status_code in ok, (method, path, resp.status_code, resp.text[:300])
    if resp.status_code == 200:
        assert len(captured) == before + 1, f"{method} {path} 没走响应模型"
        raw, serialized = captured[-1]
        assert serialized == raw, f"{method} {path} 序列化后和原始返回不一致"
        assert resp.json() == raw
    return resp


def test_responses_survive_serialization(captured):
    client = TestClient(M.app)
    for path in ("/health", "/articles", "/sources", "/style", "/style/documents", "/style/libraries",
                 "/tone/presets", "/brand-voices", "/drafts", "/exports", "/platforms", "/publish/channels",
                 "/jobs", "/settings/status", "/settings/rewrite", "/settings/search", "/usage/summary",
                 "/training/stats", "/detector/status", "/publish/lan-url"):
        _call(client, captured, "GET", path)

    voices = client.get("/brand-voices").json()
    voice_list = voices.get("voices") or voices.get("items") or []
    if voice_list:
        _call(client, captured, "GET", f"/brand-voices/{voice_list[0]['id']}")
    _call(client, captured, "POST", "/brand-voices/test", {"text": LONG_ZH})

    art = _call(client, captured, "POST", "/articles/paste", {"text": LONG_ZH * 2, "title": "契约测试文章"}).json()
    article_id = art.get("article", art).get("id") or art.get("article_id")
    _call(client, captured, "GET", f"/articles/{article_id}")
    _call(client, captured, "POST", "/filter", {"query": "门店"})
    _call(client, captured, "POST", "/search", {"keywords": ["门店"]})
    _call(client, captured, "POST", "/confirm", {"article_ids": [article_id]})
    _call(client, captured, "POST", "/rewrite/brief", {"article_id": article_id})
    _call(client, captured, "POST", "/ignore", {"article_ids": [article_id]})

    _call(client, captured, "POST", "/naturalness", {"text": LONG_ZH})
    _call(client, captured, "POST", "/self-detector/scan", {"text": LONG_ZH, "use_model": False})
    _call(client, captured, "POST", "/translate", {"text": LONG_ZH, "direction": "zh2en"})
    _call(client, captured, "POST", "/polish", {"text": LONG_ZH})
    _call(client, captured, "POST", "/platforms/check",
          {"platform": "xiaohongshu", "title": "门店扩张", "body": LONG_ZH, "hashtags": ["门店"]})

    saved = _call(client, captured, "POST", "/humanize/save",
                  {"original": LONG_ZH, "rewritten": LONG_ZH, "title": "契约测试"}).json()
    draft_id = (saved.get("draft") or {}).get("id")
    assert draft_id
    _call(client, captured, "GET", f"/drafts/{draft_id}")
    _call(client, captured, "PATCH", f"/drafts/{draft_id}", {"title": "改过的标题", "content": LONG_ZH})
    _call(client, captured, "POST", f"/drafts/{draft_id}/review", {"score": 4, "note": "ok"})
    _call(client, captured, "POST", f"/drafts/{draft_id}/submit")
    _call(client, captured, "POST", f"/drafts/{draft_id}/reject", {"reason": "再改改"})
    _call(client, captured, "GET", "/drafts")
    _call(client, captured, "POST", "/matrix/save",
          {"source_text": LONG_ZH, "versions": [{"platform": "xiaohongshu", "title": "t", "body": LONG_ZH}]})

    # 要调模型的同步接口：假模型给出合格输出，走到 200 路径，逐键核对响应模型没有吞字段
    short = {"length": "100-300 中文字符"}
    _call(client, captured, "POST", "/rewrite", {"article_id": article_id, "structured": short})
    _call(client, captured, "POST", "/compose", {"topic": "门店扩张", "notes": LONG_ZH, "structured": short})
    _call(client, captured, "POST", "/check", {"text": LONG_ZH})
    _call(client, captured, "POST", "/humanize", {"text": LONG_ZH, "mode": "deai"})
    _call(client, captured, "POST", "/humanize", {"text": LONG_ZH})
    _call(client, captured, "POST", "/self-detector/scan", {"text": LONG_ZH, "use_model": True})
    _call(client, captured, "POST", "/detector/scan", {"text": LONG_ZH})
    # 设置保存：写的是临时 .env；值和当前一致，不影响后面的测试
    _call(client, captured, "PUT", "/settings/rewrite", {"temperature": M.settings.rewrite_temperature})
    _call(client, captured, "PUT", "/settings/search", {"provider": M.settings.search_provider})

    # 后台任务：提交后立刻返回任务视图（这里只看提交接口的形状）
    job = _call(client, captured, "POST", "/jobs/humanize", {"text": LONG_ZH}).json()
    _call(client, captured, "GET", f"/jobs/{job['id']}")
    _call(client, captured, "POST", "/jobs/rewrite", {"article_id": article_id})
    _call(client, captured, "GET", "/jobs")

    assert len(captured) >= 45
