"""正式工作台的双窗口验收。构建前端后由 RUN_UI=1 scripts/test.sh 单独运行。"""
import asyncio
from pathlib import Path
import socket

import uvicorn

from app import main, state
from test_workflow import add_article, wf  # noqa: F401

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


def test_edit_and_approval_in_two_windows(wf, monkeypatch):
    assert (FRONTEND / "dist/index.html").is_file(), "请先构建正式工作台"
    monkeypatch.setattr(main, "WEB_DIR", str(FRONTEND / "dist"))
    article = add_article()
    server = uvicorn.Server(uvicorn.Config(main.create_app(), log_level="warning", ws="none"))

    async def exercise():
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            url = f"http://127.0.0.1:{sock.getsockname()[1]}"
            task = asyncio.create_task(server.serve(sockets=[sock]))
            try:
                async with asyncio.timeout(10):
                    while not server.started:
                        if task.done():
                            await task
                            raise RuntimeError("本地审稿服务未启动")
                        await asyncio.sleep(0.02)
                client = await asyncio.create_subprocess_exec(
                    "node", "tests/revisions.cjs", url, cwd=FRONTEND,
                )
                try:
                    assert await asyncio.wait_for(client.wait(), 60) == 0
                finally:
                    if client.returncode is None:
                        client.kill()
                        await client.wait()
            finally:
                server.should_exit = True
                await task

    asyncio.run(exercise())
    drafts = [d for d in state.draft_store.list() if d["article_id"] == article]
    assert len(drafts) == 1
    assert drafts[0]["status"] == "approved" and drafts[0]["edit_count"] == 2
    assert "12 家门店" in drafts[0]["title"]
