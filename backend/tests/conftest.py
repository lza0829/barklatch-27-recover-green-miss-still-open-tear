"""测试夹具：每个用例独立临时库，避免与 /workspace/data 互相污染。"""
from __future__ import annotations

import importlib
import os
import sys
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))


@pytest.fixture()
def app_ctx(monkeypatch):
    tmpdir = tempfile.mkdtemp(prefix="barklatch-test-")
    db_path = Path(tmpdir) / "test.db"
    monkeypatch.setenv("BARKLATCH_DB", str(db_path))

    # config 在 import 时读环境变量，需先清缓存再导入；各 app 模块也重新加载，
    # 保证每个用例拿到指向临时库的全新连接配置。
    for name in list(sys.modules):
        if name == "app" or name.startswith("app."):
            del sys.modules[name]

    import app.config  # noqa: F401
    import app.main as main_mod
    importlib.reload(main_mod)

    def make_client():
        # raise_server_exceptions=False：让服务层注入的故障以 HTTP 500 落回，
        # 便于断言“整笔回滚”而非在测试进程里直接抛栈。
        return TestClient(main_mod.app, raise_server_exceptions=False)

    yield {"module": main_mod, "make_client": make_client, "db_path": db_path}

    import app.services.recovery as recovery_mod

    recovery_mod.arm_fail_before_commit(False)
    try:
        os.remove(db_path)
    except OSError:
        pass


@pytest.fixture()
def client(app_ctx):
    with app_ctx["make_client"]() as c:
        yield c
