"""发布适配器接口（可插拔）。

当前只实现 ExportPublisher（本地导出）。将来加平台 = 实现同一接口：
class WordPressPublisher(Publisher): ...
class AyrsharePublisher(Publisher): ...
主流程不变。
"""
from __future__ import annotations
import os
import csv
import json
import time
from typing import Protocol


class Publisher(Protocol):
    def publish(self, items: list[dict]) -> dict: ...


class ExportPublisher:
    """把传入内容导出成 CSV + JSON。主发布流程使用审核通过的重写稿。"""
    def __init__(self, out_dir: str = "exports"):
        self.out_dir = out_dir

    def publish(self, items: list[dict]) -> dict:
        os.makedirs(self.out_dir, exist_ok=True)
        ts = time.strftime("%Y%m%d-%H%M%S")
        json_path = os.path.join(self.out_dir, f"drafts-{ts}.json")
        csv_path = os.path.join(self.out_dir, f"drafts-{ts}.csv")
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(items, f, ensure_ascii=False, indent=2)
        if items:
            cols = ["title", "url", "source", "score", "matched_keywords",
                    "published_at", "summary"]
            with open(csv_path, "w", encoding="utf-8", newline="") as f:
                w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
                w.writeheader()
                for it in items:
                    row = dict(it)
                    if isinstance(row.get("matched_keywords"), list):
                        row["matched_keywords"] = ", ".join(row["matched_keywords"])
                    w.writerow(row)
        return {"exported": len(items), "json": json_path, "csv": csv_path}


def get_publisher() -> Publisher:
    # 当前固定本地导出；将来按配置返回 WordPress/Ayrshare 适配器
    return ExportPublisher()
