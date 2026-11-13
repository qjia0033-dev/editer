"""发到手机：局域网地址、生成链接、手机文案页。"""
from __future__ import annotations
import re
from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse

from .. import handoff as handoff_mod, platforms as platforms_mod, security, state
from ..config import settings
from ..schemas.publish import HandoffReq
from ..schemas.publish import HandoffOut, LanUrlOut
from .base import ContractRouter

router = ContractRouter(tags=["handoff"])


@router.get("/publish/lan-url", response_model=LanUrlOut)
def publish_lan_url(request: Request):
    port = request.url.port or (443 if request.url.scheme == "https" else 80)
    base = settings.handoff_base_url
    if re.match(r"^https?://[^\s/]+$", base or ""):
        return {"url": base, "ip": "", "port": port, "note": "用的是 HANDOFF_BASE_URL；手机要能打开这个地址"}
    if security._in_docker():
        # 容器里查到的是网桥地址（172.17.x.x），手机永远连不上
        return {"url": "", "ip": "", "port": port,
                "note": "后端跑在 Docker 里，查不到电脑的局域网地址：在 .env 里设 HANDOFF_BASE_URL=http://电脑的局域网IP:8000，"
                        "并把 docker-compose.yml 的端口改成 \"8000:8000\"，再重启"}
    ip = security._lan_ipv4()
    if not ip:
        return {"url": "", "ip": "", "port": port, "note": "没找到局域网地址：电脑要连上 Wi-Fi 或有线网"}
    return {"url": f"http://{ip}:{port}", "ip": ip, "port": port,
            "note": "手机和电脑要连同一个 Wi-Fi；后端要用 --host 0.0.0.0 启动，手机才连得上（局域网设备只能打开文案页）"}


@router.post("/publish/handoff", response_model=HandoffOut)
def publish_handoff(req: HandoffReq):
    """把这一版文案存 24 小时，返回手机页路径 /m/{token}。"""
    spec = platforms_mod.PLATFORMS.get(req.platform)
    if not spec:
        raise HTTPException(status_code=404, detail=f"未知平台：{req.platform}")
    v = req.version
    if not (v.body or "").strip():
        raise HTTPException(status_code=400, detail="正文为空")
    if len(v.body) > 30000 or len(v.title) > 500 or len(v.hashtags) > 50:
        raise HTTPException(status_code=400, detail="文案太长")
    body = v.body.strip()
    bullets = [b.strip() for b in v.bullets if b and b.strip()]
    if bullets:
        body += "\n\n" + "\n".join("• " + b for b in bullets)
    rec = state.handoff_store.create(req.platform, spec["name"], (v.title or "").strip(), body,
                               [str(h).strip() for h in v.hashtags if str(h).strip()])
    return {"token": rec["token"], "path": f"/m/{rec['token']}", "expires_at": rec["expires_at"]}


_HANDOFF_HEADERS = {"Cache-Control": "no-store", "X-Robots-Tag": "noindex", "Referrer-Policy": "no-referrer"}


@router.get("/m/{token}", response_class=HTMLResponse)
def handoff_page(token: str, request: Request):
    rec = state.handoff_store.get(token)
    if not rec:
        return HTMLResponse(handoff_mod.render_missing(), status_code=404, headers=_HANDOFF_HEADERS)
    ua = request.headers.get("user-agent", "")[:400]
    return HTMLResponse(handoff_mod.render_page(rec, ua), headers=_HANDOFF_HEADERS)
