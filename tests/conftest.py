# -*- coding: utf-8 -*-
"""pytest 引导：把 backend 放进 sys.path，并为每次用例重置业务模块。

业务模块在 import 时读取 COFFROAST_DATA，必须逐用例重载，否则后续用例会
复用前一个用例的临时库路径。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

_PURGE_NAMES = {"db", "seed", "auth", "session_util", "http_core", "main"}


def purge_modules() -> None:
    for name in list(sys.modules):
        if name in _PURGE_NAMES or name.startswith("services"):
            sys.modules.pop(name, None)


@pytest.fixture()
def fresh_db(tmp_path, monkeypatch):
    """独立的临时数据库 + 种子数据，模块按用例重新加载。"""
    monkeypatch.setenv("COFFROAST_DATA", str(tmp_path))
    monkeypatch.setenv("LAB_FRONTEND", str(ROOT / "frontend"))
    purge_modules()
    import db

    db.ensure_db()
    import seed

    seed.seed_data()
    yield tmp_path
    purge_modules()


@pytest.fixture(autouse=True)
def _purge_after_each_test():
    yield
    purge_modules()
