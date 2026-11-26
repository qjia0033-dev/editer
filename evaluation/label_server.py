"""人工标注小服务（只用标准库）。只绑 127.0.0.1，只给本机浏览器用。

    backend/.venv/bin/python evaluation/label_server.py            # 默认 8765 端口
    浏览器打开 http://127.0.0.1:8765

- GET  /               标注页（label.html）
- GET  /api/data       要标的内容（不含“哪个方法提名的”）+ 已标的答案
- POST /api/label      {task, id, label, seconds}；label 为 null 表示清掉这一条
每点一次就原子写回 evaluation/data/labels.json（先写临时文件再改名），关掉再开从上次停的地方接着标。
服务自己从不写答案：labels.json 里的每一条都来自页面上人的一次点击。
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evallib as E  # noqa: E402

HTML_PATH = Path(__file__).resolve().parent / "label.html"
HIDDEN_FIELDS = ("proposed_by", "stratum")
MAX_BODY = 64 * 1024


class LabelStore:
    """标注文件的读写。只在收到人的点击时写；文件坏了就拒绝启动，绝不覆盖。"""

    def __init__(self, pools_path: Path, labels_path: Path):
        self.pools_path = pools_path
        self.labels_path = labels_path
        self.lock = threading.Lock()
        self.pools = json.loads(pools_path.read_text(encoding="utf-8")) if pools_path.exists() else None
        try:
            self.data = E.load_labels(labels_path)
        except (json.JSONDecodeError, OSError) as e:
            raise SystemExit(f"✗ 标注文件读不了：{labels_path}（{e}）。为了不丢已标的内容，先不启动；请手动检查这个文件。")
        self.valid = self._valid_ids()

    def _valid_ids(self) -> dict[str, set]:
        out = {t: set() for t in E.LABELS}
        if not self.pools:
            return out
        tasks = self.pools.get("tasks", {})
        out["dup"] = {it["id"] for it in tasks.get("dup", {}).get("items", [])}
        for t in ("topic", "style"):
            out[t] = {it["id"] for q in tasks.get(t, {}).get("queries", []) for it in q["items"]}
        return out

    def public_data(self) -> dict:
        """给页面的数据：去掉提名方法等隐藏字段。"""
        if not self.pools:
            return {"ready": False, "message": "还没有待标注池子。先运行：backend/.venv/bin/python evaluation/make_pools.py"}
        tasks = self.pools.get("tasks", {})

        def clean(item):
            return {k: v for k, v in item.items() if k not in HIDDEN_FIELDS}

        pub = {
            "dup": {"items": [clean(it) for it in tasks.get("dup", {}).get("items", [])]},
            "topic": {"queries": [{**{k: v for k, v in q.items() if k != "items"},
                                   "items": [clean(it) for it in q["items"]]}
                                  for q in tasks.get("topic", {}).get("queries", [])]},
            "style": {"queries": [{**{k: v for k, v in q.items() if k != "items"},
                                   "items": [clean(it) for it in q["items"]]}
                                  for q in tasks.get("style", {}).get("queries", [])]},
        }
        with self.lock:
            labels = json.loads(json.dumps(self.data.get("labels", {})))
        return {"ready": True, "synthetic": bool(self.pools.get("synthetic")),
                "docs": self.pools.get("docs", {}), "tasks": pub, "labels": labels,
                "choices": {t: list(v) for t, v in E.LABELS.items()},
                "seconds_per_item": E.SECONDS_PER_ITEM}

    def set_label(self, task: str, iid: str, label, seconds) -> dict:
        if task not in E.LABELS:
            raise ValueError("未知任务")
        if iid not in self.valid[task]:
            raise ValueError("这一条不在待标注池子里")
        if label is not None and label not in E.LABELS[task]:
            raise ValueError("答案不合法")
        try:
            seconds = round(min(max(float(seconds), 0.0), 3600.0), 1) if seconds is not None else None
        except (TypeError, ValueError):
            seconds = None
        with self.lock:
            store = self.data.setdefault("labels", {}).setdefault(task, {})
            if label is None:
                store.pop(iid, None)
            else:
                store[iid] = {"label": label, "at": _now(), "seconds": seconds}
            self.data["version"] = 1
            self.data["updated_at"] = _now()
            if self.pools_path.exists():
                self.data["pools_sha1"] = E.file_sha1(self.pools_path)
            E.write_json_atomic(self.labels_path, self.data)
            done = {t: len(self.valid[t] & set(self.data["labels"].get(t, {}))) for t in E.LABELS}
        return {"ok": True, "done": done}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def make_handler(store: LabelStore, html_path: Path):
    class Handler(BaseHTTPRequestHandler):
        server_version = "newsroom-label/1"

        def log_message(self, fmt, *args):  # 不刷屏
            pass

        def _host_ok(self) -> bool:
            # 防 DNS rebinding：只认本机地址
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]")
            return host in ("127.0.0.1", "localhost", "::1")

        def _send(self, code: int, body: bytes, ctype: str):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, data):
            self._send(code, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def do_GET(self):
            if not self._host_ok():
                return self._json(403, {"error": "只接受本机访问"})
            path = self.path.split("?", 1)[0]
            if path in ("/", "/index.html"):
                return self._send(200, html_path.read_bytes(), "text/html; charset=utf-8")
            if path == "/api/data":
                return self._json(200, store.public_data())
            if path == "/favicon.ico":  # 页面里有内联图标；浏览器还是会来要，回个空的，控制台不报 404
                self.send_response(204)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self._json(404, {"error": "没有这个地址"})

        def do_POST(self):
            if not self._host_ok():
                return self._json(403, {"error": "只接受本机访问"})
            if self.path.split("?", 1)[0] != "/api/label":
                return self._json(404, {"error": "没有这个地址"})
            # 只收 JSON：别的网站的表单不能跨站提交过来（JSON 会触发预检，这里不应答）
            if not (self.headers.get("Content-Type") or "").startswith("application/json"):
                return self._json(415, {"error": "只收 JSON"})
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            if length <= 0 or length > MAX_BODY:
                return self._json(400, {"error": "请求体大小不对"})
            try:
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                result = store.set_label(body.get("task"), body.get("id"), body.get("label"), body.get("seconds"))
            except (ValueError, json.JSONDecodeError, AttributeError) as e:
                return self._json(400, {"error": str(e)})
            except OSError as e:
                return self._json(500, {"error": f"保存失败：{e}"})
            self._json(200, result)

    return Handler


def serve(port: int, pools_path: Path, labels_path: Path, html_path: Path = HTML_PATH):
    store = LabelStore(pools_path, labels_path)
    httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(store, html_path))
    return httpd, store


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="人工标注页面（只绑本机 127.0.0.1）")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--pools", type=Path, default=E.POOLS_PATH)
    ap.add_argument("--labels", type=Path, default=E.LABELS_PATH)
    ap.add_argument("--synthetic", action="store_true", help="打开合成演练的池子，答案写到 results/synthetic/labels_demo.json")
    args = ap.parse_args(argv)
    pools, labels = args.pools, args.labels
    if args.synthetic:
        pools = E.SYNTH_OUT / "pools.json"
        labels = E.SYNTH_OUT / "labels_demo.json"
    elif not E.check_gitignored(labels):
        print(f"✗ {labels} 没被 gitignore，不启动（标注只留本机）。", file=sys.stderr)
        return 2
    httpd, store = serve(args.port, pools, labels)
    n = {t: len(v) for t, v in store.valid.items()}
    print(f"标注页：http://127.0.0.1:{httpd.server_address[1]}  （去重 {n['dup']} 对 / 主题 {n['topic']} 条 / "
          f"写法 {n['style']} 条；答案存到 {labels}）  Ctrl+C 结束", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
