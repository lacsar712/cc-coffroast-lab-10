# -*- coding: utf-8 -*-
"""联读门闩 · 咖啡烘焙曲线台。

CR-云南-13 收口：出厂封袋旁灯按「已封签」单列判定。已封袋不得再被点亮成
可继续（绿）；阻断队列须把已封回改风险明列，拒因与封袋列表、签发详情保持
同一口径。
"""
from __future__ import annotations
from typing import Any
from db import connect

PACK_TABLES = {
    "beans": ("green_bean", "生豆入仓", "bean_lot"),
    "batches": ("roast_batch", "烘焙批", "batch_no"),
    "curves": ("roast_curve", "温升曲线", "batch_no"),
    "cracks": ("first_crack", "一爆标记", "batch_no"),
    "cools": ("bean_cool", "出豆冷却", "batch_no"),
    "cups": ("cup_color", "色泽杯测", "batch_no"),
    "moistures": ("moisture_recheck", "含水复测", "batch_no"),
    "packs": ("pack_seal", "出厂封袋", "batch_no"),
}


def _rows(conn, table: str, ref_key: str, ref: str) -> list[dict[str, Any]]:
    if ref:
        q = f"SELECT * FROM {table} WHERE {ref_key}=? ORDER BY id DESC LIMIT 8"
        return [dict(r) for r in conn.execute(q, (ref,)).fetchall()]
    q = f"SELECT * FROM {table} ORDER BY id DESC LIMIT 8"
    return [dict(r) for r in conn.execute(q).fetchall()]


def snapshot(ref: str = "") -> dict[str, Any]:
    with connect() as conn:
        out = {k: _rows(conn, table, ref_key, ref) for k, (table, _title, ref_key) in PACK_TABLES.items()}

    checks = []
    for k, rows in out.items():
        if k == "packs":
            checks.append(_pack_check(rows, ref))
            continue
        ok = bool(rows)
        checks.append({
            "title": k,
            "code": "has_rows" if ok else "empty",
            "ok": ok,
            "detail": ("已有记录" if ok else "尚无记录") + (f" · 引用={ref}" if ref else ""),
        })

    from services.rules import rules_bundle
    return {
        "ref": ref,
        "pages": out,
        "rules": rules_bundle(),
        "readiness": {
            "summary_zh": "联读齐套概览（出厂封袋旁灯按已封签单列判定）",
            "checks": checks,
        },
    }


def _pack_check(rows: list[dict[str, Any]], ref: str) -> dict[str, Any]:
    from services.rules import SEALED_PACK_STATUSES

    if not rows:
        return {
            "title": "packs",
            "code": "empty",
            "ok": False,
            "detail": "尚无记录" + (f" · 引用={ref}" if ref else ""),
        }
    sealed = [r for r in rows if str(r.get("status")) in SEALED_PACK_STATUSES]
    if sealed:
        pack_no = ",".join(str(r.get("pack_no")) for r in sealed)
        return {
            "title": "packs",
            "code": "sealed_locked",
            "ok": False,
            "detail": f"已封 {len(sealed)} 条（{pack_no}）已封签，禁止回改草稿"
            + (f" · 引用={ref}" if ref else ""),
            "sealed_count": len(sealed),
        }
    return {
        "title": "packs",
        "code": "draft_open",
        "ok": True,
        "detail": f"草稿 {len(rows)} 条，可继续" + (f" · 引用={ref}" if ref else ""),
        "sealed_count": 0,
    }


def triage() -> dict[str, Any]:
    items = []
    snap = snapshot()
    for c in snap["readiness"]["checks"]:
        if c.get("code") == "sealed_locked":
            items.append({"kind": "已封锁定", "ref": "packs", "text": c["detail"]})
        elif not c["ok"]:
            items.append({"kind": "缺册", "ref": c["title"], "text": c["detail"]})
    from services.rules import all_rule_entries
    for e in all_rule_entries():
        if e.get("status") in {"草稿", "试焙", "试煮", "试凝", "试拆", "试配", "失败"}:
            items.append({"kind": "规则提示", "ref": e["slug"], "text": e["hint"]})
    return {"count": len(items), "items": items}


def board() -> dict[str, Any]:
    t = triage()
    from services.rules import rules_bundle
    return {"title": '咖啡烘焙曲线台', "triage": t, "chain": '生豆入仓 → 烘焙批 → 温升曲线 → 一爆标记 → 出豆冷却 → 色泽杯测 → 含水复测 → 出厂封袋', "rules": rules_bundle()}
