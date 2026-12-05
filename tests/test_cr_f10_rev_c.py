# -*- coding: utf-8 -*-
"""CR-云南-13 · 丙席：争用/双会话并发回改。

要求：
- 同一已封袋两端同时回改草稿：两端皆拒，封袋仍已封，草稿行数零增；
- 同窗回炉只许单次：非已封袋并发回草稿，只允许一次生效，第二次拒；
- 双会话：两个独立登录令牌，走 http_core 真实请求链。
"""
from __future__ import annotations

import threading

import pytest

from conftest import BACKEND  # noqa: F401


def _login(username: str = "dispatcher") -> str:
    from auth import login

    token = login(username, "coffroast")
    assert token, "登录失败，夹具不可用"
    return token


def _handle(token: str, path: str, body: dict):
    from http_core import handle

    return handle("POST", path, body, {"coffroast_session": token}, {})


def _draft_rows() -> int:
    from services import packs_svc

    return sum(1 for r in packs_svc.list_items(500) if str(r.get("status")) == "草稿")


def _concurrent(fn_a, fn_b):
    barrier = threading.Barrier(2)

    def run(fn):
        barrier.wait()
        return fn()

    out: list = [None, None]

    def w0():
        out[0] = run(fn_a)

    def w1():
        out[1] = run(fn_b)

    t0 = threading.Thread(target=w0)
    t1 = threading.Thread(target=w1)
    t0.start()
    t1.start()
    t0.join()
    t1.join()
    return out[0], out[1]


def test_two_sessions_concurrent_revert_sealed_both_refused(fresh_db):
    """同一已封批两端同时回改草稿：不得双成。"""
    from services import packs_svc

    item = packs_svc.create_item(
        {
            "pack_no": "PACK-CR13-C1",
            "batch_no": "BATCH-CR13-C",
            "bag_code": "BAG-C1",
            "status": "已封",
            "note": "CR-云南-13 争用夹具",
        },
        "seeder",
    )
    token_a = _login("dispatcher")
    token_b = _login("dispatcher")
    assert token_a != token_b, "双会话令牌应不同"

    before = _draft_rows()
    path = f"/api/packs/{item['id']}/status"

    def a():
        return _handle(token_a, path, {"status": "草稿"})

    def b():
        return _handle(token_b, path, {"status": "草稿"})

    res_a, res_b = _concurrent(a, b)

    assert res_a[0] != 200, f"甲端已封回改未被拒: {res_a[1]!r}"
    assert res_b[0] != 200, f"乙端已封回改未被拒: {res_b[1]!r}"
    for st, body, *_ in (res_a, res_b):
        text = body.decode("utf-8")
        assert "禁止回改草稿" in text, f"拒因不对: {text}"

    after = packs_svc.get_item(item["id"])
    assert after is not None and after["status"] == "已封", "已封被改回草稿（双成）"
    assert _draft_rows() == before, "已封回改落下草稿行"


def test_same_window_revert_single_shot(fresh_db):
    """非已封档并发回草稿：一窗只许单次，第二次拒。"""
    from services import packs_svc

    item = packs_svc.create_item(
        {
            "pack_no": "PACK-CR13-C2",
            "batch_no": "BATCH-CR13-C",
            "bag_code": "BAG-C2",
            "status": "已完成",
            "note": "CR-云南-13 单次回炉夹具",
        },
        "seeder",
    )
    token_a = _login("dispatcher")
    token_b = _login("dispatcher")
    before = _draft_rows()
    path = f"/api/packs/{item['id']}/status"

    def a():
        return _handle(token_a, path, {"status": "草稿"})

    def b():
        return _handle(token_b, path, {"status": "草稿"})

    res_a, res_b = _concurrent(a, b)
    codes = sorted([res_a[0], res_b[0]])
    assert codes == [200, 400], f"同窗回炉未做到单次: {codes} {res_a[1]!r} {res_b[1]!r}"

    after = packs_svc.get_item(item["id"])
    assert after is not None and after["status"] == "草稿"
    assert _draft_rows() == before + 1, "同窗回炉草稿行应只增一"
