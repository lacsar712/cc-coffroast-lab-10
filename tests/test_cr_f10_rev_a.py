# -*- coding: utf-8 -*-
"""CR-云南-13 · 甲席：已封签封袋禁止回改草稿（写口硬拒）。

失败态（基线）：
1) update_status 不拦已封 → 草稿，账实分裂；
2) 封袋列表读不到拒因；
3) 拒因未钉到封袋条（audit 未落 revert_reject）；
4) 签发详情对已封态失守。
"""
from __future__ import annotations

import pytest

from conftest import BACKEND  # noqa: F401  (确保 sys.path 已装)


def _create_pack(status: str, pack_no: str, batch_no: str = "BATCH-CR13-A"):
    from services import packs_svc

    return packs_svc.create_item(
        {
            "pack_no": pack_no,
            "batch_no": batch_no,
            "bag_code": f"BAG-{pack_no}",
            "status": status,
            "note": "CR-云南-13 夹具",
        },
        "seeder",
    )


def _draft_rows() -> int:
    from services import packs_svc

    rows = packs_svc.list_items(500)
    return sum(1 for r in rows if str(r.get("status")) == "草稿")


def _latest_revert_reject(item_id: int) -> dict | None:
    from db import connect

    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM audit_log WHERE table_name='pack_seal' AND row_id=?"
            " AND action='revert_reject' ORDER BY id DESC LIMIT 1",
            (item_id,),
        ).fetchone()
    return dict(row) if row else None


def test_sealed_pack_revert_to_draft_is_refused(fresh_db):
    """已封袋回改草稿必须当场拒，且草稿行数不增、封袋仍已封。"""
    from services import packs_svc

    item = _create_pack("已封", "PACK-CR13-A1")
    before = _draft_rows()
    with pytest.raises(ValueError) as exc:
        packs_svc.update_status(item["id"], "草稿", "reviewer-a")
    reason = str(exc.value)
    assert "已封签" in reason
    assert "禁止回改草稿" in reason
    assert "PACK-CR13-A1" in reason
    after = packs_svc.get_item(item["id"])
    assert after is not None and after["status"] == "已封"
    assert _draft_rows() == before, "已封回改不得新增草稿行"


def test_refusal_reason_pinned_to_pack_row(fresh_db):
    """拒因钉封袋条：审计落 revert_reject，且封袋列表可读拒因。"""
    from services import packs_svc

    item = _create_pack("已封", "PACK-CR13-A2")
    with pytest.raises(ValueError):
        packs_svc.update_status(item["id"], "草稿", "reviewer-a")

    reject = _latest_revert_reject(item["id"])
    assert reject is not None, "已封回改被拒未落审计（拒因未钉封袋条）"
    assert "已封签" in str(reject.get("detail"))
    assert reject.get("actor") == "reviewer-a"

    rows = packs_svc.list_items(500)
    row = next(r for r in rows if r["id"] == item["id"])
    assert row.get("revert_blocked") is True, "封袋列表未标出回改封锁"
    assert "禁止回改草稿" in str(row.get("revert_reason") or ""), "封袋列表读不到拒因"
    assert row.get("status") == "已封"


def test_issue_detail_matches_sealed_state(fresh_db):
    """签发详情对已封态：封袋列表与签发详情对读一致。"""
    from services import packs_svc

    item = _create_pack("已封", "PACK-CR13-A3")
    with pytest.raises(ValueError):
        packs_svc.update_status(item["id"], "草稿", "reviewer-a")

    detail = packs_svc.issue_detail(item["id"])
    assert detail["id"] == item["id"]
    assert detail["status"] == "已封"
    assert detail["sealed"] is True
    assert detail["revert_allowed"] is False
    assert "禁止回改草稿" in detail["revert_reason"]

    rows = packs_svc.list_items(500)
    row = next(r for r in rows if r["id"] == item["id"])
    assert row["status"] == detail["status"], "封袋列表与签发详情对读不一致"


def test_unsealed_draft_item_still_editable(fresh_db):
    """本闸只拦签后回退：草稿态仍可被正常改态。"""
    from services import packs_svc

    item = _create_pack("草稿", "PACK-CR13-A4")
    detail_before = packs_svc.issue_detail(item["id"])
    assert detail_before["revert_allowed"] is True
    updated = packs_svc.update_status(item["id"], "已封", "reviewer-a")
    assert updated["status"] == "已封"
