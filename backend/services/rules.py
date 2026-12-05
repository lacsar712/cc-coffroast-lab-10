# -*- coding: utf-8 -*-
"""咖啡烘焙曲线台 · 行业规则册（功能题切口预留）。

CR-云南-13 收口：出厂封袋一旦「已封签」（已封/已签发），规则册对外一律标
`revert_allowed=False`，并在阻断文案里钉死「禁止回改草稿」；旁灯与阻断队列
不得再把它涂成可继续/可回改的草绿。
"""
from __future__ import annotations
from typing import Any

CHAIN = '生豆入仓 → 烘焙批 → 温升曲线 → 一爆标记 → 出豆冷却 → 色泽杯测 → 含水复测 → 出厂封袋'
FORBID = '渥堆/F0/扣留匣/放行证/轧染/切向/波美'
PRODUCT = 'cc-coffroast-lab'

# 已封签态：封袋册落定后禁止回改草稿。
SEALED_PACK_STATUSES = {'已封', '已签发'}


def page_entry(step: int, slug: str, title: str, table: str, status: str, default_status: str) -> dict[str, Any]:
    return {
        "step": step,
        "slug": slug,
        "title": title,
        "table": table,
        "status": status,
        "default_status": default_status,
        "hint": f"{title}当前态={status}；主链={CHAIN}",
    }


def _blockers(info: dict[str, Any], title: str) -> list[str]:
    out = []
    if info["status"] in {"草稿", "试焙", "试煮", "试凝", "试拆", "试配"}:
        out.append(f"{title}仍为试/草稿档，下游正式写口应拒")
    if info["status"] in {"失败"}:
        out.append(f"{title}失败档禁止签发类写口")
    return out


def rule_beans_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """生豆入仓入口规则：状态与邻工序对照。"""
    row = row or {}
    return page_entry(1, 'beans', '生豆入仓', 'green_bean', str(row.get("status") or '草稿'), '草稿')


def rule_beans_blockers(row: dict[str, Any] | None = None) -> list[str]:
    return _blockers(rule_beans_entry(row), '生豆入仓')


def rule_batches_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """烘焙批入口规则：状态与邻工序对照。"""
    row = row or {}
    return page_entry(2, 'batches', '烘焙批', 'roast_batch', str(row.get("status") or '试焙'), '试焙')


def rule_batches_blockers(row: dict[str, Any] | None = None) -> list[str]:
    return _blockers(rule_batches_entry(row), '烘焙批')


def rule_curves_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """温升曲线入口规则：状态与邻工序对照。"""
    row = row or {}
    return page_entry(3, 'curves', '温升曲线', 'roast_curve', str(row.get("status") or '待开'), '待开')


def rule_curves_blockers(row: dict[str, Any] | None = None) -> list[str]:
    return _blockers(rule_curves_entry(row), '温升曲线')


def rule_cracks_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """一爆标记入口规则：状态与邻工序对照。"""
    row = row or {}
    return page_entry(4, 'cracks', '一爆标记', 'first_crack', str(row.get("status") or '未记'), '未记')


def rule_cracks_blockers(row: dict[str, Any] | None = None) -> list[str]:
    return _blockers(rule_cracks_entry(row), '一爆标记')


def rule_cools_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """出豆冷却入口规则：状态与邻工序对照。"""
    row = row or {}
    return page_entry(5, 'cools', '出豆冷却', 'bean_cool', str(row.get("status") or '降温中'), '降温中')


def rule_cools_blockers(row: dict[str, Any] | None = None) -> list[str]:
    return _blockers(rule_cools_entry(row), '出豆冷却')


def rule_cups_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """色泽杯测入口规则：状态与邻工序对照。"""
    row = row or {}
    return page_entry(6, 'cups', '色泽杯测', 'cup_color', str(row.get("status") or '待测'), '待测')


def rule_cups_blockers(row: dict[str, Any] | None = None) -> list[str]:
    return _blockers(rule_cups_entry(row), '色泽杯测')


def rule_moistures_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """含水复测入口规则：状态与邻工序对照。"""
    row = row or {}
    return page_entry(7, 'moistures', '含水复测', 'moisture_recheck', str(row.get("status") or '未测'), '未测')


def rule_moistures_blockers(row: dict[str, Any] | None = None) -> list[str]:
    return _blockers(rule_moistures_entry(row), '含水复测')


def pack_revert_allowed(status: str) -> bool:
    """已封签封袋之外才可回改草稿。"""
    return str(status or '') not in SEALED_PACK_STATUSES


def rule_packs_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """出厂封袋入口规则：已封签态外置可回集合，拒因随行。"""
    row = row or {}
    status = str(row.get("status") or '草稿')
    allowed = pack_revert_allowed(status)
    info = page_entry(8, 'packs', '出厂封袋', 'pack_seal', status, '草稿')
    info["revert_allowed"] = allowed
    info["revert_blocked"] = not allowed
    info["revert_reason"] = "" if allowed else f"出厂封袋 {row.get('pack_no') or ''} 已封签，禁止回改草稿".strip()
    return info


def rule_packs_blockers(row: dict[str, Any] | None = None) -> list[str]:
    info = rule_packs_entry(row)
    out = _blockers(info, '出厂封袋')
    if info["revert_blocked"]:
        out.append(f"出厂封袋已封签，禁止回改草稿（{info['status']}）")
    return out


def all_rule_entries() -> list[dict[str, Any]]:
    return [
        rule_beans_entry(),
        rule_batches_entry(),
        rule_curves_entry(),
        rule_cracks_entry(),
        rule_cools_entry(),
        rule_cups_entry(),
        rule_moistures_entry(),
        rule_packs_entry(),
    ]


def rules_bundle() -> dict[str, Any]:
    return {
        "product": PRODUCT,
        "chain": CHAIN,
        "forbid": FORBID,
        "entries": all_rule_entries(),
    }
