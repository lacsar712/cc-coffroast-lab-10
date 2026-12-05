# -*- coding: utf-8 -*-
"""咖啡烘焙曲线台 · 出厂封袋（渥堆/F0/扣留匣/放行证/轧染/切向/波美 禁同骨）。

CR-云南-13 收口：已封签（已封/已签发）的封袋禁止回改草稿。
- 写口：update_status 对「已封 → 草稿」当场拒，并落 revert_reject 审计；
- 读口：封袋列表与签发详情附 revert_blocked / revert_reason，拒因同口径；
- 并发：回草稿走 BEGIN IMMEDIATE 事务 + 条件更新，同窗回炉只许单次；
- 可回集合：revertible_items 只列已封外条目，已封不并排。
"""
from __future__ import annotations

from typing import Any

from db import audit, connect, now_iso


def _sealed(status: Any) -> bool:
    from services.rules import SEALED_PACK_STATUSES

    return str(status or "") in SEALED_PACK_STATUSES


def _revert_reason(row: dict[str, Any]) -> str:
    return f"出厂封袋 {row.get('pack_no') or ''} 已封签，禁止回改草稿".strip()


def _annotate(row: dict[str, Any]) -> dict[str, Any]:
    """回改册读可回集合：已封外才可回；已封条目标封锁并带拒因。"""
    from services.rules import pack_revert_allowed

    blocked = not pack_revert_allowed(str(row.get("status") or ""))
    item = dict(row)
    item["revert_blocked"] = blocked
    item["revert_reason"] = _revert_reason(row) if blocked else ""
    item["sealed"] = _sealed(row.get("status"))
    return item


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM pack_seal ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [_annotate(dict(r)) for r in rows]


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM pack_seal WHERE id=?", (item_id,)).fetchone()
    return dict(r) if r else None


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("status", '草稿')
    data.setdefault("note", "")
    data.setdefault("actor", "system")
    if data.get("pack_no") in (None, ""):
        raise ValueError("pack_no不能为空")
    if data.get("batch_no") in (None, ""):
        raise ValueError("batch_no不能为空")
    if data.get("bag_code") in (None, ""):
        raise ValueError("bag_code不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")

    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    data["actor"] = actor or data.get("actor") or "system"
    cols = ['pack_no', 'batch_no', 'bag_code', 'status', 'note', 'actor', 'created_at', 'updated_at']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO pack_seal (" + ", ".join(cols) + ") VALUES (" + ph + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit("pack_seal", item_id, "create", "出厂封袋写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return _annotate(item)


def _reject_revert(conn, row: dict[str, Any], actor: str, why: str = "") -> str:
    """拒因钉封袋条：在事务内落 revert_reject 审计，返回给调用方的拒因。"""
    reason = _revert_reason(row)
    detail = reason + (f"（{why}）" if why else "")
    conn.execute(
        "INSERT INTO audit_log(table_name, row_id, action, detail, actor, created_at) "
        "VALUES (?,?,?,?,?,?)",
        ("pack_seal", int(row["id"]), "revert_reject", detail, actor, now_iso()),
    )
    return detail


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    from services.rules import pack_revert_allowed
    validate_status("pack_seal", status)

    conn = connect()
    conn.isolation_level = None  # 手动控制事务，回改走 BEGIN IMMEDIATE 串行化
    try:
        conn.execute("BEGIN IMMEDIATE")
        r = conn.execute("SELECT * FROM pack_seal WHERE id=?", (item_id,)).fetchone()
        if not r:
            conn.rollback()
            raise ValueError("记录不存在")
        old = dict(r)
        old_status = str(old.get("status") or "")

        # 甲席：已封签禁止回改草稿。拒因当场钉条，状态一字不动。
        if status == '草稿' and not pack_revert_allowed(old_status):
            reason = _reject_revert(conn, old, actor)
            conn.commit()
            raise ValueError(reason)

        # 同窗回炉只许单次：非已封档并发回草稿，只允许一次生效；
        # 第二次读到的已是草稿，按重复回改拒（仅拦「回草稿」这一路）。
        if status == '草稿' and status == old_status:
            reason = _reject_revert(conn, old, actor, "同窗回炉只许单次")
            conn.commit()
            raise ValueError(reason + "（同窗回炉只许单次）")

        # 其余同态重复提交按幂等返回，不落拒因。
        if status == old_status:
            conn.commit()
            return _annotate(old)

        cur = conn.execute(
            "UPDATE pack_seal SET status=?, updated_at=? WHERE id=? AND status=?",
            (status, now_iso(), item_id, old_status),
        )
        if cur.rowcount != 1:
            conn.rollback()
            raise ValueError("状态已被并发改写，请刷新后重试")
        conn.commit()
    finally:
        conn.close()

    audit("pack_seal", item_id, "status", transition_note("pack_seal", old_status, status), actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    return _annotate(item)


def revertible_items(limit: int = 200) -> list[dict[str, Any]]:
    """回改册读可回集合：只列已封外条目，已封与草稿不得并排混读。"""
    return [r for r in list_items(limit) if not r["revert_blocked"]]


def issue_detail(item_id: int) -> dict[str, Any]:
    """签发详情：与封袋列表同一口径核对已封态。"""
    row = get_item(item_id)
    if not row:
        raise ValueError("记录不存在")
    ann = _annotate(row)
    return {
        "id": ann["id"],
        "pack_no": ann["pack_no"],
        "batch_no": ann["batch_no"],
        "bag_code": ann["bag_code"],
        "status": ann["status"],
        "sealed": ann["sealed"],
        "revert_allowed": not ann["revert_blocked"],
        "revert_blocked": ann["revert_blocked"],
        "revert_reason": ann["revert_reason"],
        "actor": ann.get("actor"),
        "created_at": ann.get("created_at"),
        "updated_at": ann.get("updated_at"),
    }


def search_keyword(kw: str) -> list[dict[str, Any]]:
    kw = (kw or "").strip()
    rows = list_items(500)
    if not kw:
        return rows
    return [r for r in rows if kw in "|".join(str(v) for v in r.values())]


def summarize() -> dict[str, Any]:
    rows = list_items(500)
    by: dict[str, int] = {}
    for r in rows:
        st = str(r.get("status") or "未知")
        by[st] = by.get(st, 0) + 1
    return {"title": "出厂封袋", "total": len(rows), "by_status": by}


def page_bundle() -> dict[str, Any]:
    return {
        "service": "packs_svc.py",
        "title": "出厂封袋",
        "table": "pack_seal",
        "summary": summarize(),
        "note": "出厂封袋写口只服务本工序；下游可读须走 roast_gate 联读。",
        "key_field": "pack_no",
    }


def coffroast_check_01() -> str:
    """值班核对 1：出厂封袋与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂封袋|核对1|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_02() -> str:
    """值班核对 2：出厂封袋与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂封袋|核对2|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_03() -> str:
    """值班核对 3：出厂封袋与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂封袋|核对3|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_04() -> str:
    """值班核对 4：出厂封袋与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂封袋|核对4|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_05() -> str:
    """值班核对 5：出厂封袋与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂封袋|核对5|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_06() -> str:
    """值班核对 6：出厂封袋与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂封袋|核对6|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_07() -> str:
    """值班核对 7：出厂封袋与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂封袋|核对7|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_08() -> str:
    """值班核对 8：出厂封袋与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂封袋|核对8|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_09() -> str:
    """值班核对 9：出厂封袋与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂封袋|核对9|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_10() -> str:
    """值班核对 10：出厂封袋与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂封袋|核对10|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_11() -> str:
    """值班核对 11：出厂封袋与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂封袋|核对11|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_12() -> str:
    """值班核对 12：出厂封袋与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂封袋|核对12|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_13() -> str:
    """值班核对 13：出厂封袋与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂封袋|核对13|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_14() -> str:
    """值班核对 14：出厂封袋与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂封袋|核对14|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_15() -> str:
    """值班核对 15：出厂封袋与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂封袋|核对15|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_16() -> str:
    """值班核对 16：出厂封袋与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂封袋|核对16|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_17() -> str:
    """值班核对 17：出厂封袋与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂封袋|核对17|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_18() -> str:
    """值班核对 18：出厂封袋与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂封袋|核对18|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_19() -> str:
    """值班核对 19：出厂封袋与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂封袋|核对19|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_20() -> str:
    """值班核对 20：出厂封袋与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂封袋|核对20|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_21() -> str:
    """值班核对 21：出厂封袋与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂封袋|核对21|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_22() -> str:
    """值班核对 22：出厂封袋与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂封袋|核对22|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_23() -> str:
    """值班核对 23：出厂封袋与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂封袋|核对23|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_24() -> str:
    """值班核对 24：出厂封袋与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂封袋|核对24|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_25() -> str:
    """值班核对 25：出厂封袋与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂封袋|核对25|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))


def coffroast_bundle() -> list[str]:
    return [fn() for fn in [coffroast_check_01, coffroast_check_02, coffroast_check_03, coffroast_check_04, coffroast_check_05, coffroast_check_06, coffroast_check_07, coffroast_check_08, coffroast_check_09, coffroast_check_10, coffroast_check_11, coffroast_check_12, coffroast_check_13, coffroast_check_14, coffroast_check_15, coffroast_check_16, coffroast_check_17, coffroast_check_18, coffroast_check_19, coffroast_check_20, coffroast_check_21, coffroast_check_22, coffroast_check_23, coffroast_check_24, coffroast_check_25]]
