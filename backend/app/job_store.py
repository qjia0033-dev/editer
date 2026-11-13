"""后台任务管理：有状态、有进度、有失败信息、有结果，可轮询。

零外部依赖：标准库 ThreadPoolExecutor 跑任务，RLock 保证内存状态与 JSON 文件
一致，原子写避免半截文件。任务函数由调用方（main）注册，避免循环导入。

设计要点：
- 任务状态机：queued -> running -> succeeded / failed。
- 进度可写：worker 通过 JobContext.progress(done, total, message) 上报。
- 进程重启后无法恢复在跑的线程，加载时把非终态任务标记为 failed（中断），
  绝不假装任务还在运行。
- payload 落盘前剔除疑似密钥字段，确保任务文件里不出现 key。
- 记下创建任务的请求 ID；worker 线程里沿用它，任务日志能和那次请求对上。
"""
from __future__ import annotations
import logging
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from .logging_setup import request_id_var
from .storage import atomic_write_json, read_json

log = logging.getLogger("job_store")

TERMINAL = {"succeeded", "failed"}
_MAX_JOBS = 200
_SECRET_HINTS = ("key", "secret", "token", "password", "authorization")


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _expected(exc: Exception) -> bool:
    """业务错误（有中文提示的）不打堆栈；其余异常带堆栈方便按 request_id 排查。"""
    return hasattr(exc, "status_code") or type(exc).__name__.endswith("ValidationError")


class JobContext:
    """传给 worker 的轻量句柄，只暴露进度上报。"""

    def __init__(self, manager: "JobManager", job_id: str):
        self._manager = manager
        self._job_id = job_id

    def progress(self, done: int, total: int, message: str = "") -> None:
        self._manager.update_progress(self._job_id, done, total, message)


class JobManager:
    def __init__(self, path: str, max_workers: int = 2):
        self.path = path
        self.jobs: dict[str, dict] = {}
        self._order: list[str] = []
        self._workers: dict[str, callable] = {}
        self._lock = threading.RLock()
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="job")
        self._load()

    # ---- 注册任务类型 ----
    def register(self, job_type: str, fn) -> None:
        self._workers[job_type] = fn

    # ---- 持久化 ----
    def _load(self) -> None:
        data = read_json(self.path, default=None)
        if not data:
            return
        jobs = data.get("jobs", {}) or {}
        order = data.get("order") or list(jobs.keys())
        for job in jobs.values():
            if job.get("status") not in TERMINAL:
                job["status"] = "failed"
                job["error"] = job.get("error") or "服务重启，任务已中断"
                job["finished_at"] = job.get("finished_at") or _now_iso()
        self.jobs = jobs
        self._order = [jid for jid in order if jid in jobs]

    def _save_locked(self) -> None:
        atomic_write_json(self.path, {"jobs": self.jobs, "order": self._order})

    # ---- 提交 ----
    def submit(self, job_type: str, payload: dict, title: str = "") -> dict:
        if job_type not in self._workers:
            raise ValueError(f"未知任务类型：{job_type}")
        job_id = "job-" + uuid.uuid4().hex[:16]
        now = _now_iso()
        job = {
            "id": job_id,
            "type": job_type,
            "title": title,
            "status": "queued",
            "progress": {"done": 0, "total": 0, "message": "", "percent": 0},
            "payload": self._safe_payload(payload),
            "result": None,
            "error": None,
            "request_id": request_id_var.get(),
            "created_at": now,
            "started_at": None,
            "finished_at": None,
        }
        with self._lock:
            self.jobs[job_id] = job
            self._order.append(job_id)
            self._evict_locked()
            self._save_locked()
            public = self._public(job)
        self._executor.submit(self._run, job_id, payload)
        return public

    @staticmethod
    def _safe_payload(payload) -> dict:
        if not isinstance(payload, dict):
            return {}
        return {
            k: v for k, v in payload.items()
            if not any(hint in k.lower() for hint in _SECRET_HINTS)
        }

    # ---- 执行 ----
    def _run(self, job_id: str, payload: dict) -> None:
        with self._lock:
            job = self.jobs.get(job_id)
            if not job:
                return
            request_id = job.get("request_id")
        token = request_id_var.set(request_id)  # 线程池不继承 contextvar，手动带过去
        try:
            self._run_job(job_id, payload)
        finally:
            request_id_var.reset(token)

    def _run_job(self, job_id: str, payload: dict) -> None:
        with self._lock:
            job = self.jobs.get(job_id)
            if not job:
                return
            job_type = job["type"]
            job["status"] = "running"
            job["started_at"] = _now_iso()
            self._save_locked()
        fn = self._workers.get(job_type)
        if fn is None:
            self._finish(job_id, error=f"未知任务类型：{job_type}")
            return
        ctx = JobContext(self, job_id)
        try:
            result = fn(payload, ctx)
            self._finish(job_id, result=result)
        except Exception as e:  # 任何 worker 异常都落到 job.error，不让线程静默死掉
            log.warning("任务 %s 失败：%s", job_id, e, exc_info=not _expected(e),
                        extra={"job_id": job_id, "job_type": job_type})
            self._finish(job_id, error=str(e) or e.__class__.__name__)

    def _finish(self, job_id: str, result=None, error: str | None = None) -> None:
        with self._lock:
            job = self.jobs.get(job_id)
            if job is None:
                return
            if error is None:
                job["status"] = "succeeded"
                job["result"] = result
                progress = job.get("progress") or {}
                if progress.get("total"):
                    progress["done"] = progress["total"]
                    progress["percent"] = 100
            else:
                job["status"] = "failed"
                job["error"] = error
            job["finished_at"] = _now_iso()
            self._save_locked()

    def update_progress(self, job_id: str, done: int, total: int, message: str = "") -> None:
        with self._lock:
            job = self.jobs.get(job_id)
            if not job:
                return
            total = max(int(total or 0), 0)
            done = int(done or 0)
            if total:
                done = max(0, min(done, total))
                percent = int(done / total * 100)
            else:
                done = max(0, done)
                percent = 0
            job["progress"] = {"done": done, "total": total, "message": message, "percent": percent}
            self._save_locked()

    def _evict_locked(self) -> None:
        if len(self._order) <= _MAX_JOBS:
            return
        excess = len(self._order) - _MAX_JOBS
        removable = [jid for jid in self._order
                     if self.jobs.get(jid, {}).get("status") in TERMINAL]
        for jid in removable[:excess]:
            self.jobs.pop(jid, None)
            self._order.remove(jid)

    # ---- 查询 ----
    def get(self, job_id: str) -> dict | None:
        with self._lock:
            job = self.jobs.get(job_id)
            return self._public(job) if job else None

    def list(self, limit: int = 50) -> list[dict]:
        limit = max(1, min(int(limit or 50), _MAX_JOBS))
        with self._lock:
            ids = list(reversed(self._order))[:limit]
            return [self._public(self.jobs[jid]) for jid in ids if jid in self.jobs]

    @staticmethod
    def _public(job: dict) -> dict:
        return {
            "id": job["id"],
            "type": job["type"],
            "title": job.get("title", ""),
            "status": job["status"],
            "progress": job.get("progress", {}),
            "result": job.get("result"),
            "error": job.get("error"),
            "request_id": job.get("request_id"),
            "created_at": job.get("created_at"),
            "started_at": job.get("started_at"),
            "finished_at": job.get("finished_at"),
        }
