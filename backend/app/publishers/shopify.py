"""Shopify 商品：Admin GraphQL productCreate，默认建 DRAFT 商品。

两种口令：
- Dev Dashboard 应用（2026 年起新店只能这样建）：填 Client ID/Secret，用 client credentials 换口令，
  口令 24 小时过期，这里缓存到快过期再换；
- 旧的后台自定义应用：直接填 shpat_ 口令，继续能用。
权限要 write_products。
"""
from __future__ import annotations

import re
import threading
import time

from .base import (BasePublisher, PublishError, article_html, body_json, call, clean_tags,
                   field, http_error)

DEFAULT_VERSION = "2026-07"
_SHOP_RE = re.compile(r"^[a-z0-9][a-z0-9-]*\.myshopify\.com$")
_REFRESH_EARLY = 60

_CREATE = """mutation productCreate($product: ProductCreateInput!) {
  productCreate(product: $product) {
    product { id handle status }
    userErrors { field message }
  }
}"""
_TEST = "query { shop { name } currentAppInstallation { accessScopes { handle } } }"

# (店铺, client_id) → (口令, 过期时间戳)；只在内存里，不落盘
_TOKENS: dict[tuple[str, str], tuple[str, float]] = {}
_TOKENS_LOCK = threading.Lock()
_now = time.time  # 测试里替换掉


def normalize_shop(value: str) -> str:
    shop = (value or "").strip().lower()
    shop = re.sub(r"^https?://", "", shop).split("/")[0]
    if shop and "." not in shop:
        shop += ".myshopify.com"
    if not _SHOP_RE.match(shop):
        raise PublishError("Shopify 店铺地址要写成 你的店.myshopify.com", 400)
    return shop


class ShopifyPublisher(BasePublisher):
    key = "shopify"
    name = "Shopify"
    modes = ["draft", "active"]
    default_mode = "draft"
    mode_labels = {"draft": "存草稿", "active": "设为在售（还要到后台加销售渠道）"}
    fields = [
        field("shop", "店铺地址", placeholder="your-shop.myshopify.com", help="只认 .myshopify.com 域名，不填自定义域名"),
        field("client_id", "Client ID", required=False,
              help="Dev Dashboard 建应用 → 开 write_products → 装到店铺 → 应用设置里的 Client ID/Secret（应用和店铺要在同一组织）"),
        field("client_secret", "Client Secret", secret=True, required=False),
        field("access_token", "Admin API 口令（旧应用）", secret=True, required=False, placeholder="shpat_…",
              help="只有 2026 年前在后台「开发应用」建的旧自定义应用才有；有 Client ID 就不用填"),
        field("api_version", "API 版本", required=False, placeholder=DEFAULT_VERSION, help="留空用 " + DEFAULT_VERSION),
    ]

    def normalize(self, creds):
        out = super().normalize(creds)
        out["shop"] = normalize_shop(out["shop"])
        if out["api_version"] and not re.fullmatch(r"20\d\d-\d\d", out["api_version"]):
            raise PublishError("Shopify API 版本要写成 年-月，比如 " + DEFAULT_VERSION, 400)
        has_client = out["client_id"] and out["client_secret"]
        if bool(out["client_id"]) != bool(out["client_secret"]):
            raise PublishError("Shopify 的 Client ID 和 Client Secret 要一起填", 400)
        if not has_client and not out["access_token"]:
            raise PublishError("Shopify 要填 Client ID + Client Secret，或旧应用的 Admin API 口令", 400)
        return out

    def _token(self, creds, fresh=False) -> str:
        if not creds.get("client_id"):
            return creds["access_token"]
        shop = normalize_shop(creds["shop"])
        cache_key = (shop, creds["client_id"])
        with _TOKENS_LOCK:
            hit = _TOKENS.get(cache_key)
            if hit and not fresh and hit[1] > _now():
                return hit[0]
        resp = call(self.name, "POST", f"https://{shop}/admin/oauth/access_token",
                    data={"grant_type": "client_credentials", "client_id": creds["client_id"],
                          "client_secret": creds["client_secret"]}, allow_redirects=False)
        data = body_json(resp)
        if resp.status_code != 200 or not data.get("access_token"):
            why = str(data.get("error") or "") + " " + str(data.get("error_description") or "")
            if "shop_not_permitted" in why:
                raise PublishError("Shopify：应用和店铺不在同一个组织，换不到口令", 502)
            if resp.status_code in (400, 401) and ("client" in why or "invalid" in why):
                raise PublishError("Shopify：Client ID 或 Client Secret 不对，或应用还没装到这个店铺", 502)
            raise http_error(self.name, resp.status_code, why, self.secret_values(creds))
        ttl = int(data.get("expires_in") or 86399)
        with _TOKENS_LOCK:
            _TOKENS[cache_key] = (data["access_token"], _now() + max(ttl - _REFRESH_EARLY, 0))
        return data["access_token"]

    def _gql(self, creds, query, variables=None, denied="口令缺少 write_products 权限"):
        shop = normalize_shop(creds["shop"])
        url = f"https://{shop}/admin/api/{creds.get('api_version') or DEFAULT_VERSION}/graphql.json"
        secrets = self.secret_values(creds)
        for attempt in (0, 1):
            token = self._token(creds, fresh=attempt == 1)
            resp = call(self.name, "POST", url, json={"query": query, "variables": variables or {}},
                        headers={"X-Shopify-Access-Token": token, "Content-Type": "application/json"},
                        allow_redirects=False)
            # 换来的口令被提前作废时，重新换一次再试
            if resp.status_code == 401 and attempt == 0 and creds.get("client_id"):
                continue
            break
        data = body_json(resp)
        if resp.status_code != 200:
            raise http_error(self.name, resp.status_code, str(data.get("errors") or ""), secrets + [token])
        errors = data.get("errors") or []
        if errors:
            codes = {str((e.get("extensions") or {}).get("code", "")) for e in errors if isinstance(e, dict)}
            if "THROTTLED" in codes:
                raise PublishError("Shopify 平台限流，请过一会儿再发", 502)
            if "ACCESS_DENIED" in codes:
                raise PublishError(f"Shopify 授权失效或权限不够：{denied}", 502)
            msg = "；".join(str(e.get("message", "")) for e in errors if isinstance(e, dict))
            raise http_error(self.name, 400, msg, secrets + [token])
        return data.get("data") or {}

    def test(self, creds):
        data = self._gql(creds, _TEST, denied="口令无效或应用没装到这个店铺")
        scopes = {str(s.get("handle")) for s in
                  ((data.get("currentAppInstallation") or {}).get("accessScopes") or []) if isinstance(s, dict)}
        if "write_products" not in scopes:
            raise PublishError("Shopify 应用没有 write_products 权限：到应用设置里勾上并重新安装", 400)
        return {"ok": True, "account": (data.get("shop") or {}).get("name") or creds["shop"]}

    def publish(self, version, creds, mode):
        title = (version.get("title") or "").strip()
        if not title:
            raise PublishError("Shopify 商品要有标题", 400)
        active = mode == "active"
        product = {"title": title, "descriptionHtml": article_html(version),
                   "status": "ACTIVE" if active else "DRAFT"}
        seo = {k: v for k, v in (("title", (version.get("seo_title") or "").strip()),
                                 ("description", (version.get("seo_description") or "").strip())) if v}
        if seo:
            product["seo"] = seo
        tags = [t.lstrip("#") for t in clean_tags(version, self.key)]
        if tags:
            product["tags"] = tags
        data = (self._gql(creds, _CREATE, {"product": product}).get("productCreate") or {})
        errs = data.get("userErrors") or []
        if errs:
            raise PublishError("Shopify 没建成商品：" + "；".join(str(e.get("message", "")) for e in errs)[:200], 502)
        p = data.get("product") or {}
        gid = p.get("id") or ""
        num = gid.rsplit("/", 1)[-1] if gid else ""
        store = normalize_shop(creds["shop"]).split(".")[0]
        url = f"https://admin.shopify.com/store/{store}/products/{num}" if num else None
        note = ("商品已设为在售（ACTIVE），但还没上任何销售渠道：到后台把它加到网店才会出现" if active
                else "已建成草稿商品，到 Shopify 后台补价格、图片后再上架")
        return self.result("active" if active else "draft", gid, url, raw_status=p.get("status") or "", note=note)
