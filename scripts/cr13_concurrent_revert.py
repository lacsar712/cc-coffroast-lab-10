# -*- coding: utf-8 -*-
"""CR-云南-13 · 并发双请求回改脚本（双会话）。

用法：
    python3 scripts/cr13_concurrent_revert.py --base http://127.0.0.1:13950

做三件事：
1. 双会话各取一枚令牌（同一账号两次登录，令牌不同）；
2. 造一条已封袋，两端同刻 POST 回改草稿，断言两端皆拒、封袋仍已封、草稿零增；
3. 造一条非已封袋，两端同刻回炉草稿，断言只成一次（200/400 各一）。
"""
from __future__ import annotations

import argparse
import json
import threading
import urllib.error
import urllib.request


def _post(base: str, path: str, body: dict, token: str) -> tuple[int, dict]:
    req = urllib.request.Request(
        base + path,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-Coffroast-Token": token},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8") or "{}")


def _get(base: str, path: str, token: str) -> tuple[int, dict]:
    req = urllib.request.Request(base + path, headers={"X-Coffroast-Token": token}, method="GET")
    with urllib.request.urlopen(req, timeout=10) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8") or "{}")


def login(base: str, user: str = "dispatcher", pw: str = "coffroast") -> str:
    st, data = _post(base, "/api/login", {"username": user, "password": pw}, "")
    assert st == 200 and data.get("token"), f"登录失败: {st} {data}"
    return data["token"]


def run_pair(fn_a, fn_b):
    barrier = threading.Barrier(2)
    out = [None, None]

    def wrap(idx, fn):
        barrier.wait()
        out[idx] = fn()

    t0 = threading.Thread(target=wrap, args=(0, fn_a))
    t1 = threading.Thread(target=wrap, args=(1, fn_b))
    t0.start(); t1.start(); t0.join(); t1.join()
    return out[0], out[1]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:13950")
    args = ap.parse_args()
    base = args.base.rstrip("/")

    tok_a, tok_b = login(base), login(base)
    assert tok_a != tok_b, "双会话令牌应不同"

    # 已封袋：两端同刻回改草稿
    st, created = _post(
        base, "/api/packs",
        {"pack_no": "PACK-CR13-S1", "batch_no": "BATCH-CR13-S",
         "bag_code": "BAG-S1", "status": "已封", "note": "并发脚本夹具"},
        tok_a,
    )
    assert st == 200, created
    pid = created["item"]["id"]

    drafts_before = _get(base, "/api/packs", tok_a)[1]["items"]
    n_before = sum(1 for r in drafts_before if r.get("status") == "草稿")

    path = f"/api/packs/{pid}/status"
    a, b = run_pair(lambda: _post(base, path, {"status": "草稿"}, tok_a),
                    lambda: _post(base, path, {"status": "草稿"}, tok_b))
    for label, res in (("甲", a), ("乙", b)):
        assert res[0] != 200, f"{label}端已封回改未被拒: {res}"
        assert "禁止回改草稿" in json.dumps(res[1], ensure_ascii=False), f"{label}端拒因不对: {res}"

    detail = _get(base, f"/api/packs/{pid}/issue", tok_a)[1]
    assert detail["status"] == "已封", detail
    assert detail["revert_allowed"] is False, detail
    items_after = _get(base, "/api/packs", tok_a)[1]["items"]
    n_after = sum(1 for r in items_after if r.get("status") == "草稿")
    assert n_after == n_before, f"已封回改落下草稿行: {n_before} -> {n_after}"

    # 非已封袋：同窗回炉只许单次
    st, created2 = _post(
        base, "/api/packs",
        {"pack_no": "PACK-CR13-S2", "batch_no": "BATCH-CR13-S",
         "bag_code": "BAG-S2", "status": "已完成", "note": "并发脚本单次夹具"},
        tok_a,
    )
    assert st == 200, created2
    pid2 = created2["item"]["id"]
    n2 = sum(1 for r in _get(base, "/api/packs", tok_a)[1]["items"] if r.get("status") == "草稿")
    path2 = f"/api/packs/{pid2}/status"
    c, d = run_pair(lambda: _post(base, path2, {"status": "草稿"}, tok_a),
                    lambda: _post(base, path2, {"status": "草稿"}, tok_b))
    codes = sorted([c[0], d[0]])
    assert codes == [200, 400], f"同窗回炉未做到单次: {codes} {c} {d}"
    n3 = sum(1 for r in _get(base, "/api/packs", tok_a)[1]["items"] if r.get("status") == "草稿")
    assert n3 == n2 + 1, f"同窗回炉草稿行应只增一: {n2} -> {n3}"

    print(json.dumps({
        "ok": True,
        "sealed_pair": {"甲": a[0], "乙": b[0], "status": detail["status"], "draft_growth": n_after - n_before},
        "rework_pair": {"甲": c[0], "乙": d[0], "draft_growth": n3 - n2},
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
