# -*- coding: utf-8 -*-
"""CR-云南-13 · 乙席：回改齐套灯不得把已封袋误涂成可回草绿。

失败态（基线）：
1) rules.pack 的可回判定只按 status，已封袋被当作可回草稿；
2) roast_gate 旁灯 readiness 只看“有记录”，已封袋被点亮成可继续；
3) triage 不把已封回改列为阻断项。
"""
from __future__ import annotations


def test_packs_rule_marks_sealed_as_not_revertible(fresh_db):
    """已封袋在规则册里必须是不可回改，且拒因文案明确。"""
    from services.rules import rule_packs_entry, rule_packs_blockers

    sealed = {"pack_no": "PACK-CR13-B1", "status": "已封", "batch_no": "BATCH-CR13-B"}
    info = rule_packs_entry(sealed)
    assert info["status"] == "已封"
    assert info["revert_allowed"] is False
    assert "禁止回改草稿" in info["revert_reason"]

    draft = {"pack_no": "PACK-CR13-B2", "status": "草稿"}
    info2 = rule_packs_entry(draft)
    assert info2["revert_allowed"] is True

    blockers = rule_packs_blockers(sealed)
    assert any("已封签" in b and "禁止回改草稿" in b for b in blockers), blockers


def test_roast_gate_readiness_lights_sealed_as_blocked(fresh_db):
    """roast_gate 旁灯：有已封袋时，旁灯不得报“可继续/绿”，须报已封锁定。"""
    from services import packs_svc
    from services import roast_gate

    packs_svc.create_item(
        {
            "pack_no": "PACK-CR13-B3",
            "batch_no": "BATCH-CR13-B",
            "bag_code": "BAG-B3",
            "status": "已封",
            "note": "CR-云南-13 夹具",
        },
        "seeder",
    )

    snap = roast_gate.snapshot("BATCH-CR13-B")
    pack_check = next(c for c in snap["readiness"]["checks"] if c["title"] == "packs")
    assert pack_check["ok"] is False, "已封袋被旁灯误亮成绿"
    assert pack_check["code"] == "sealed_locked"
    assert "已封" in pack_check["detail"]
    assert "禁止回改草稿" in pack_check["detail"]


def test_triage_lists_sealed_revert_block(fresh_db):
    """阻断队列须把已封回改风险列为阻断，不是静默通过。"""
    from services import packs_svc
    from services import roast_gate

    packs_svc.create_item(
        {
            "pack_no": "PACK-CR13-B4",
            "batch_no": "BATCH-CR13-B",
            "bag_code": "BAG-B4",
            "status": "已封",
            "note": "CR-云南-13 夹具",
        },
        "seeder",
    )
    tri = roast_gate.triage()
    items = tri["items"]
    sealed_items = [i for i in items if i.get("ref") == "packs" and "已封" in str(i.get("text"))]
    assert sealed_items, f"triage 未列出已封回改阻断: {items}"
    assert any("禁止回改草稿" in str(i.get("text")) for i in sealed_items)
