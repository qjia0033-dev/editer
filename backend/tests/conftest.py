"""pytest 全局设置。

1 隔离：收集任何测试文件（会导入 app）之前，先把落盘路径指到临时目录。
2 脚本式自检（test_offline / test_platforms / test_publish）：pytest 不按普通模块导入，
  而是在测试阶段整份当脚本跑一遍（等同 python tests/xxx.py），✗ 的检查项就是失败原因。
3 live 标记：要真实模型 key 的测试，没设 RUN_LIVE=1 一律跳过。
4 断网：除 live 测试外，任何连本机以外地址的尝试（DNS 解析或建连）都直接失败，并让该测试报错。
5 脚本式自检跑完把 app 里被它换掉的共享对象（M.draft_store = … 之类）还原，不串到后面的测试。
"""
import contextlib
import io
import os
import runpy
import socket
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from _isolation import isolate  # noqa: E402

isolate("renhua-pytest-")

SCRIPT_TESTS = {"test_offline.py", "test_platforms.py", "test_publish.py"}


class ScriptFailed(Exception):
    pass


# ----------------------------------------------------------------- 断网
_LOCAL_HOSTS = {None, "", "localhost", "127.0.0.1", "::1", "testserver", "testclient"}
_real_getaddrinfo = socket.getaddrinfo
_real_connect = socket.socket.connect


def _host_of(address):
    return address[0] if isinstance(address, tuple) and address else None


@contextlib.contextmanager
def no_network():
    """把出站联网换成立即失败（OSError，和真断网一样走各处的错误处理），并记下试图连的地址。"""
    attempts = []

    def getaddrinfo(host, *args, **kwargs):
        if host in _LOCAL_HOSTS:
            return _real_getaddrinfo(host, *args, **kwargs)
        attempts.append(host)
        raise socket.gaierror(socket.EAI_NONAME, f"测试不许联网：{host}")

    def connect(sock, address):
        # UDP 的 connect 不发包（找本机局域网 IP 就是这么做的），只拦 TCP
        if (sock.family == getattr(socket, "AF_UNIX", None) or sock.type != socket.SOCK_STREAM
                or _host_of(address) in _LOCAL_HOSTS):
            return _real_connect(sock, address)
        attempts.append(_host_of(address))
        raise OSError(f"测试不许联网：{address}")

    socket.getaddrinfo = getaddrinfo
    socket.socket.connect = connect
    try:
        yield attempts
    finally:
        socket.getaddrinfo = _real_getaddrinfo
        socket.socket.connect = _real_connect


@pytest.fixture(autouse=True)
def _block_network(request):
    if "live" in request.keywords:
        yield
        return
    with no_network() as attempts:
        yield
    if attempts:
        pytest.fail(f"测试试图联网：{sorted(set(map(str, attempts)))}（应该打桩）")


# ----------------------------------------------------------------- 脚本式自检
def _snapshot_app_state():
    """记下 app 各模块的全局名字和 settings 的属性；脚本跑完按原样放回。app 还没导入就不用管。"""
    main = sys.modules.get("app.main")
    if main is None:
        return None
    from app.config import settings
    from app.llm import registry
    modules = [*main._COMPAT_MODULES, registry, main]
    return [(m, dict(vars(m))) for m in modules], dict(vars(settings))


def _restore_app_state(snapshot) -> None:
    if snapshot is None:
        return
    from app.config import settings
    modules, settings_vars = snapshot
    for module, names in modules:
        current = vars(module)  # 直接写 __dict__，绕开 main 的兼容层转发
        for name, value in names.items():
            if current.get(name) is not value:
                current[name] = value
    vars(settings).clear()
    vars(settings).update(settings_vars)


class ScriptItem(pytest.Item):
    """把一份脚本式自检当成一个测试项来跑。"""

    def runtest(self):
        env = dict(os.environ)
        snapshot = _snapshot_app_state()
        buf = io.StringIO()
        code = 0
        try:
            with no_network() as attempts, contextlib.redirect_stdout(buf):
                runpy.run_path(str(self.path), run_name="__main__")
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 1
        finally:
            # 脚本会改环境变量（如 test_publish 自己指定落盘路径）、换掉共享对象，跑完都还原
            os.environ.clear()
            os.environ.update(env)
            _restore_app_state(snapshot)
            sys.stdout.write(buf.getvalue())
        if attempts:
            raise ScriptFailed(f"脚本试图联网：{sorted(set(map(str, attempts)))}（应该打桩）")
        if code:
            failed = [line.strip() for line in buf.getvalue().splitlines() if line.strip().startswith("✗")]
            raise ScriptFailed("\n".join(failed) or f"退出码 {code}")

    def repr_failure(self, excinfo):
        if isinstance(excinfo.value, ScriptFailed):
            return f"{self.path.name} 有检查项未通过：\n{excinfo.value}"
        return super().repr_failure(excinfo)

    def reportinfo(self):
        return self.path, 0, f"script: {self.path.name}"


class ScriptFile(pytest.File):
    def collect(self):
        yield ScriptItem.from_parent(self, name="all_checks")


def pytest_pycollect_makemodule(module_path, parent):
    if module_path.name in SCRIPT_TESTS:
        return ScriptFile.from_parent(parent, path=module_path)
    return None


def pytest_collection_modifyitems(config, items):
    if os.getenv("RUN_LIVE") == "1":
        return
    skip = pytest.mark.skip(reason="需要真实模型 key：设 RUN_LIVE=1 再跑")
    for item in items:
        if "live" in item.keywords:
            item.add_marker(skip)
