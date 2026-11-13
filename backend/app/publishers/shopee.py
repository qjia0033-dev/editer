"""Shopee Open Platform v2（马来西亚店铺）：只改已有商品的标题和描述。

新建商品要类目、图片、价格、库存、重量、物流、属性，远不止文案，所以只做「更新已有商品文案」：
GET /api/v2/product/get_item_base_info 先看原商品名 → POST /api/v2/product/update_item。

签名：sign = HMAC-SHA256(partner_key, partner_id + path + timestamp + access_token + shop_id) 的十六进制；
公共接口（换/续口令）只签 partner_id + path + timestamp。参数放 query：partner_id、timestamp、access_token、shop_id、sign。
access_token 约 4 小时过期；refresh_token 一次性，续一次就换新的，所以每次续完都要立刻存（路由层负责）。
路由层按平台加锁、在锁里读最新口令：两个请求同时拿旧 refresh_token 去续，后一个必败。
填了新授权码就一定重新换口令；换了店铺/Partner/域名，旧口令在保存时清掉（PublishAccounts.save）。
图文描述（extended）的商品：只换文字段，描述里原有的图片原样保留。
"""
from __future__ import annotations

import hashlib
import hmac
import time
from urllib.parse import urlencode

from .base import BasePublisher, PublishError, body_json, call, clean_tags, field, plain_text

HOSTS = ("partner.shopeemobile.com", "partner.test-stable.shopeemobile.com")
TITLE_MAX = 120   # 马来西亚站卖家课件：商品名 120 字符
DESC_MIN = 50     # 同上课件：描述至少 50 字符（platforms_data shopee_my）
DESC_MAX = 3000   # 二手来源 3000～5000，取保守值（同 platforms_data）
TAGS_MAX = 18     # 二手来源：最多显示约 18 个
_now = time.time  # 测试里替换掉
_AUTH_ERRORS = ("invalid_acceess_token", "invalid_access_token", "error_token")


def sign(partner_key: str, base: str) -> str:
    return hmac.new(partner_key.encode("utf-8"), base.encode("utf-8"), hashlib.sha256).hexdigest()


class ShopeePublisher(BasePublisher):
    key = "shopee_my"
    name = "Shopee 马来西亚"
    modes = ["update"]
    default_mode = "update"
    mode_labels = {"update": "覆盖已有商品的标题和描述"}
    identity_fields = ("partner_id", "shop_id", "api_host")
    token_fields = ("access_token", "refresh_token")
    code_field = "auth_code"
    fields = [
        field("partner_id", "Partner ID", placeholder="数字",
              help="Shopee Open Platform 控制台里应用的 Partner ID；应用要上线（Live）并有 Product 权限"),
        field("partner_key", "Partner Key", secret=True, placeholder="控制台里的 Live Partner Key"),
        field("shop_id", "店铺 ID", required=False, placeholder="数字", help="授权回调地址里的 shop_id（授权后再填）"),
        field("auth_code", "授权码 code", secret=True, required=False, placeholder="授权后回调地址里的 code",
              help="店铺授权：保存 Partner ID/Key 后点「生成授权链接」，卖家登录授权，回调地址里会带 code 和 shop_id；"
                   "填进来保存后点「测试连接」换口令（code 10 分钟内有效、只能用一次）"),
        field("access_token", "access_token", secret=True, required=False, placeholder="换到后自动填",
              help="约 4 小时过期，过期后用 refresh_token 自动续"),
        field("refresh_token", "refresh_token", secret=True, required=False, placeholder="换到后自动填",
              help="每续一次都会换新的，系统会自动保存；店铺授权 365 天后要重新授权"),
        field("api_host", "接口域名", required=False, placeholder=HOSTS[0],
              help="留空用正式环境；测试用 " + HOSTS[1]),
    ]

    def normalize(self, creds):
        out = super().normalize(creds)
        if not out["partner_id"].isdigit():
            raise PublishError("Shopee Partner ID 应该是一串数字", 400)
        if out["shop_id"] and not out["shop_id"].isdigit():
            raise PublishError("Shopee 店铺 ID 应该是一串数字", 400)
        host = out["api_host"].lower().replace("https://", "").strip("/")
        if host and host not in HOSTS:
            raise PublishError("Shopee 接口域名只能是 " + " 或 ".join(HOSTS), 400)
        out["api_host"] = host
        # 可以先只存 Partner ID/Key，用来生成授权链接；口令在测试连接/发布时再检查
        return out

    # ------------------------------------------------------------ 签名与请求

    def _host(self, creds):
        return "https://" + (creds.get("api_host") or HOSTS[0])

    def _public_params(self, creds, path):
        ts = int(_now())
        return {"partner_id": int(creds["partner_id"]), "timestamp": ts,
                "sign": sign(creds["partner_key"], f"{creds['partner_id']}{path}{ts}")}

    def _shop_params(self, creds, path):
        ts = int(_now())
        base = f"{creds['partner_id']}{path}{ts}{creds['access_token']}{creds['shop_id']}"
        return {"partner_id": int(creds["partner_id"]), "timestamp": ts, "access_token": creds["access_token"],
                "shop_id": int(creds["shop_id"]), "sign": sign(creds["partner_key"], base)}

    def _err(self, data, status=200):
        err = str(data.get("error") or "")
        msg = str(data.get("message") or "")[:200]
        if err in _AUTH_ERRORS or (err == "error_auth" and "token" in msg.lower()):
            return PublishError(f"Shopee 授权失效：access_token 无效或过期，请重新授权店铺（{msg}）", 502)
        if err == "error_auth" or err == "error_sign":
            return PublishError(f"Shopee 签名或权限不对：检查 Partner ID / Partner Key 和接口域名（{msg}）", 502)
        if err == "error_permission":
            return PublishError(f"Shopee 应用没有这个接口的权限或店铺没授权给应用（{msg}）", 502)
        if err in ("error_item_not_found", "error_not_found") or "not found" in msg.lower():
            return PublishError(f"Shopee 找不到这个商品，请核对商品 ID（{msg}）", 502)
        if status == 429 or "rate" in err:
            return PublishError("Shopee 平台限流，请过一会儿再发", 502)
        return PublishError(f"Shopee 拒绝了这次请求（{err or status}）" + (f"：{msg}" if msg else ""), 502)

    def _is_token_err(self, data):
        err = str(data.get("error") or "")
        return err in _AUTH_ERRORS or (err == "error_auth" and "token" in str(data.get("message") or "").lower())

    def _save_tokens(self, creds, data, replace=False):
        """replace=True（授权码换来的）：两个口令都整体换掉，不留旧的。"""
        if not data.get("access_token"):
            raise self._err(data)
        creds["access_token"] = data["access_token"]
        if replace or data.get("refresh_token"):
            creds["refresh_token"] = data.get("refresh_token") or ""

    def _exchange_code(self, creds):
        path = "/api/v2/auth/token/get"
        resp = call(self.name, "POST", self._host(creds) + path, params=self._public_params(creds, path),
                    json={"code": creds["auth_code"], "shop_id": int(creds["shop_id"]),
                          "partner_id": int(creds["partner_id"])})
        data = body_json(resp)
        creds["auth_code"] = ""   # code 只能用一次，不管成败都清掉
        if data.get("error"):
            raise PublishError("Shopee 授权码换口令失败（code 10 分钟过期、只能用一次），请重新授权："
                               + str(data.get("message") or data["error"])[:120], 502)
        self._save_tokens(creds, data, replace=True)

    def _refresh(self, creds):
        if not creds.get("refresh_token"):
            raise PublishError("Shopee access_token 过期了，又没有 refresh_token，请重新授权店铺", 502)
        path = "/api/v2/auth/access_token/get"
        resp = call(self.name, "POST", self._host(creds) + path, params=self._public_params(creds, path),
                    json={"refresh_token": creds["refresh_token"], "shop_id": int(creds["shop_id"]),
                          "partner_id": int(creds["partner_id"])})
        data = body_json(resp)
        if data.get("error"):
            raise PublishError("Shopee 续口令失败，请重新授权店铺：" + str(data.get("message") or data["error"])[:120], 502)
        self._save_tokens(creds, data)

    def _ensure_token(self, creds):
        if not (creds.get("access_token") or creds.get("refresh_token") or creds.get("auth_code")):
            raise PublishError("Shopee 还没授权店铺：在发布设置里生成授权链接，授权后把 code 和 shop_id 填进来", 400)
        if not creds.get("shop_id"):
            raise PublishError("Shopee 还缺店铺 ID（授权回调地址里的 shop_id）", 400)
        # 填了新授权码就一定换（哪怕旧口令还在）：重新授权、换店铺都靠这一步
        if creds.get("auth_code"):
            self._exchange_code(creds)
        elif not creds.get("access_token"):
            self._refresh(creds)

    def _call(self, method, path, creds, *, params=None, json=None, retry=True) -> dict:
        self._ensure_token(creds)
        q = {**(params or {}), **self._shop_params(creds, path)}
        kw = {"params": q}
        if json is not None:
            kw["json"] = json
        resp = call(self.name, method, self._host(creds) + path, **kw)
        data = body_json(resp)
        if resp.status_code == 200 and not data.get("error"):
            return data
        if retry and self._is_token_err(data) and creds.get("refresh_token"):
            self._refresh(creds)
            return self._call(method, path, creds, params=params, json=json, retry=False)
        raise self._err(data, resp.status_code)

    # ------------------------------------------------------------ 授权链接

    def auth_link(self, creds, redirect: str) -> str:
        """卖家授权页链接（公共签名，5 分钟内有效）。"""
        if not (creds.get("partner_id") and creds.get("partner_key")):
            raise PublishError("先保存 Partner ID 和 Partner Key，再生成授权链接", 400)
        path = "/api/v2/shop/auth_partner"
        q = self._public_params(creds, path)
        q["redirect"] = redirect
        return self._host(creds) + path + "?" + urlencode(q)

    # ------------------------------------------------------------ 接口

    def test(self, creds):
        data = self._call("GET", "/api/v2/shop/get_shop_info", creds)
        info = data.get("response") if isinstance(data.get("response"), dict) else data
        return {"ok": True, "account": info.get("shop_name") or f"店铺 {creds['shop_id']}"}

    def _item_id(self, target):
        item_id = str((target or {}).get("item_id") or "").strip()
        if not item_id:
            raise PublishError("Shopee 只能改已有商品：请填商品 ID（item_id）", 400)
        if not item_id.isdigit() or len(item_id) > 20:
            raise PublishError("Shopee 商品 ID 应该是一串数字（商品链接 -i.店铺ID.商品ID 里最后那段）", 400)
        return item_id

    def _base_info(self, creds, item_id) -> dict:
        data = self._call("GET", "/api/v2/product/get_item_base_info", creds,
                          params={"item_id_list": item_id})
        items = ((data.get("response") or {}).get("item_list") or [])
        if not items:
            raise PublishError("Shopee 找不到这个商品，请核对商品 ID 和店铺", 400)
        return items[0]

    @staticmethod
    def _field_list(it):
        ext = (it.get("description_info") or {}).get("extended_description") or {}
        fl = ext.get("field_list")
        return fl if isinstance(fl, list) else None

    def _summary(self, item_id, it) -> dict:
        out = {"item_id": item_id, "item_name": it.get("item_name") or "",
               "description_type": it.get("description_type") or "normal",
               "item_status": it.get("item_status") or ""}
        if out["description_type"] == "extended":
            fl = self._field_list(it) or []
            out["desc_images"] = sum(1 for f in fl if isinstance(f, dict) and f.get("field_type") == "image")
        return out

    def preview(self, creds, target) -> dict:
        item_id = self._item_id(target)
        return self._summary(item_id, self._base_info(creds, item_id))

    def _extended_fields(self, it, desc) -> list:
        """只换文字：第一个文字段换成新描述、其余文字段去掉，图片段原样按原位置保留。
        update_item 会整体替换 field_list，不带上旧图片就会把描述图全删掉。"""
        fl = self._field_list(it)
        if fl is None:
            raise PublishError("Shopee 读不到这个商品原来的图文描述；为了不把描述里的图片删掉，这次没改。请到卖家后台改", 502)
        out, placed = [], False
        for f in fl:
            if not isinstance(f, dict):
                continue
            if f.get("field_type") == "image":
                iid = (f.get("image_info") or {}).get("image_id")
                if iid:
                    out.append({"field_type": "image", "image_info": {"image_id": iid}})
            elif f.get("field_type") == "text" and not placed:
                out.append({"field_type": "text", "text": desc})
                placed = True
        if not placed:
            out.insert(0, {"field_type": "text", "text": desc})
        return out

    def _texts(self, version):
        title = (version.get("title") or "").strip()
        if len(title) > TITLE_MAX:
            raise PublishError(f"Shopee 商品名最多 {TITLE_MAX} 字符，现在 {len(title)}", 400)
        tags = clean_tags(version, self.key)
        if len(tags) > TAGS_MAX:
            raise PublishError(f"Shopee 话题最多 {TAGS_MAX} 个，现在 {len(tags)}，请删几个", 400)
        desc = plain_text(version, self.key).strip()
        if not desc:
            raise PublishError("Shopee 描述为空", 400)
        if len(desc) < DESC_MIN:
            raise PublishError(f"Shopee 描述至少 {DESC_MIN} 字符（卖点和话题算在内），现在 {len(desc)}", 400)
        if len(desc) > DESC_MAX:
            raise PublishError(f"Shopee 描述最多 {DESC_MAX} 字符（卖点和话题算在内），现在 {len(desc)}，请删减", 400)
        return title, desc

    def validate(self, version, mode):
        self._item_id(version.get("target"))
        self._texts(version)

    def publish(self, version, creds, mode):
        item_id = self._item_id(version.get("target"))
        title, desc = self._texts(version)
        it = self._base_info(creds, item_id)
        before = self._summary(item_id, it)
        body = {"item_id": int(item_id)}
        if title:
            body["item_name"] = title
        if before["description_type"] == "extended":
            # 开了图文描述的店：description 不生效，要走 description_info；图片段要带上
            body["description_type"] = "extended"
            body["description_info"] = {"extended_description": {"field_list": self._extended_fields(it, desc)}}
        else:
            body["description"] = desc
        data = self._call("POST", "/api/v2/product/update_item", creds, json=body)
        warn = str(data.get("warning") or "")[:120]
        note = f"已覆盖商品「{before['item_name'][:40]}」的" + ("标题和描述" if title else "描述")
        if before.get("desc_images"):
            note += f"，描述里 {before['desc_images']} 张图已保留"
        if warn:
            note += f"（Shopee 提示：{warn}）"
        return self.result("update", item_id, f"https://shopee.com.my/product/{creds['shop_id']}/{item_id}",
                           raw_status="updated", note=note)
