"""链上存证核验场景的回归测试：D9/D10、H1/H2、常规签收与独立补核。"""
from __future__ import annotations

import pytest

from app.services.notarize_verification import (
    ACTIONABLE,
    RECEIPT_INTERRUPTED,
    SIGNED,
    WAIT_INDEPENDENT,
    WAIT_SUPPLEMENT,
    verification_service,
)


@pytest.fixture(autouse=True)
def fresh_view():
    verification_service.reset()
    yield
    verification_service.reset()


def view(delivery: str = "D9") -> dict:
    payload, message = verification_service.view(delivery)
    assert payload is not None, message
    return payload


def status(delivery: str, hash_no: str) -> str:
    detail, message = verification_service.detail(delivery, hash_no)
    assert detail is not None, message
    return detail["签收状态"]


class TestVerificationView:
    def test_d9_is_h1_actionable_h2_pending_supplement(self):
        payload = view("D9")
        assert payload["哈希完整度"]["总数"] == 2
        assert payload["哈希完整度"]["缺高度"] == 1
        assert payload["可办"] == ["H1"]
        assert payload["待补"] == ["H2"]
        assert payload["哈希"][0]["区块高度"] == 120
        assert payload["哈希"][1]["区块高度"] is None

    def test_d10_not_part_of_d9(self):
        payload = view("D9")
        assert payload["哈希完整度"]["总数"] == 2
        assert [row["交付单号"] for row in payload["哈希"]] == ["D9", "D9"]
        assert payload["本单以外"] == ["H1"]
        d10 = view("D10")
        assert d10["哈希"][0]["交易哈希"] == payload["哈希"][0]["交易哈希"]
        assert d10["可办"] == ["H1"]

    def test_evidence_contains_two_approvals_and_sync(self):
        evidence, message = verification_service.evidence("D9")
        assert evidence is not None, message
        assert evidence["批准数"] == 2
        assert evidence["两个批准"] == ["AP-901", "AP-902"]
        assert evidence["审计核对"]["核对结果"] == "两个批准均有效"
        pending = verification_service.pending()["items"]
        assert {(row["交付单号"], row["哈希标识"]): row["签收状态"] for row in pending} == {
            ("D9", "H1"): ACTIONABLE,
            ("D9", "H2"): WAIT_SUPPLEMENT,
            ("D10", "H1"): ACTIONABLE,
        }

    def test_cross_delivery_hash_is_separated(self):
        detail, message = verification_service.hash_action("D9", "H1", "常规签收", {})
        # D9 H1 可办；D10 的同名哈希不会因为 D9 的结案记录而被一并处理。
        assert detail is not None, message
        d10_detail, _ = verification_service.detail("D10", "H1")
        assert d10_detail["结案记录号"] is None
        assert status("D10", "H1") == ACTIONABLE


class TestRegularAndIndependent:
    def test_missing_height_cannot_be_signed(self):
        result, message = verification_service.hash_action("D9", "H2", "常规签收", {})
        assert result is None
        assert "缺少区块高度" in message

    def test_h1_regular_signoff_receipt_recheck_after_withdraw(self):
        result, message = verification_service.hash_action("D9", "H1", "常规签收", {})
        assert result is not None, message
        assert result["生效"] and result["结案记录号"]
        receipt_no = result["回条号"]

        withdrawn, message = verification_service.delivery_action("D9", "撤回", {})
        assert withdrawn is not None, message
        assert withdrawn["交付单"]["交付状态"] == "已撤回"

        # 经办员撤回后仍打开 H1 受理详情，回条原号能对照高度 120。
        detail, _ = verification_service.detail("D9", "H1")
        assert detail["签收受理回条"]["回条号"] == receipt_no
        assert detail["签收受理回条"]["区块高度"] == 120
        rechecked, message = verification_service.receipt(receipt_no)
        assert rechecked is not None, message
        assert rechecked["区块高度"] == 120

    def test_withdraw_and_late_supplement_same_transaction(self):
        withdrawn, message = verification_service.delivery_action(
            "D9", "撤回", {"哈希标识": "H2", "区块高度": 122})
        assert withdrawn is not None, message
        assert withdrawn["交付单"]["交付状态"] == "已撤回"
        assert withdrawn["补报"]["区块高度"] == 122
        assert status("D9", "H2") == WAIT_INDEPENDENT

    def test_independent_signoff_after_late_supplement(self):
        verification_service.hash_action("D9", "H1", "常规签收", {})
        verification_service.delivery_action("D9", "撤回", {"哈希标识": "H2", "区块高度": 122})
        result, message = verification_service.hash_action("D9", "H2", "独立签收", {})
        assert result is not None, message
        assert result["已受理"] and result["生效"]
        assert result["冲突"] is False
        # 已受理，且交付端确认结论明确。
        assert "需交付端确认" in result["交付端确认"]
        evidence = verification_service.evidence("D9")[0]
        assert evidence["批准数"] == 2

    def test_regular_signoff_not_applied_to_independent_hash(self):
        verification_service.delivery_action("D9", "撤回", {"哈希标识": "H2", "区块高度": 122})
        result, message = verification_service.hash_action("D9", "H2", "常规签收", {})
        assert result is None
        assert "独立" in message
        assert status("D9", "H2") == WAIT_INDEPENDENT

    def test_h2_independent_requires_supplement_first(self):
        result, message = verification_service.hash_action("D9", "H2", "独立签收", {})
        assert result is None
        assert "补报" in message

    def test_single_effective_closure_for_same_evidence(self):
        first, message = verification_service.hash_action("D9", "H1", "常规签收", {})
        assert first is not None, message
        second, message = verification_service.hash_action("D9", "H1", "独立签收", {})
        assert second is None
        assert "仅保留一次生效记录" in message
        assert verification_service.closures_view() == [first["结案记录"]]

    def test_late_supplement_after_withdraw_keeps_single_closure(self):
        verification_service.hash_action("D9", "H1", "常规签收", {})
        verification_service.delivery_action("D9", "撤回", {"哈希标识": "H2", "区块高度": 122})
        first, _ = verification_service.hash_action("D9", "H2", "独立签收", {})
        assert first is not None
        again, message = verification_service.hash_action("D9", "H2", "常规签收", {})
        assert again is None
        assert "仅保留一次生效记录" in message
        assert len(verification_service.closures_view()) == 2


class TestReceiptReturn:
    def test_interrupted_then_restore_then_regular_signoff_single_effect(self):
        result, message = verification_service.hash_action(
            "D9", "H1", "常规签收", {},)
        assert result is not None, message
        closure_no = result["结案记录号"]

        interrupted, message = verification_service.hash_action("D9", "H1", "回包中断", {})
        assert interrupted is not None, message
        assert interrupted["签收状态"] == RECEIPT_INTERRUPTED

        restored, message = verification_service.hash_action("D9", "H1", "恢复", {})
        assert restored is not None, message
        assert restored["结案记录号"] == closure_no

        repeated, message = verification_service.hash_action("D9", "H1", "常规签收", {})
        assert repeated is None
        assert "仅保留一次生效记录" in message
        assert [row["记录号"] for row in verification_service.closures_view()] == [closure_no]
        attempts = verification_service.attempts_view()
        effective = [row for row in attempts if row["生效"]]
        assert len(effective) == 1

    def test_late_receipt_return_reports_actual_scope(self):
        verification_service.hash_action("D9", "H1", "常规签收", {})
        result, message = verification_service.hash_action(
            "D9", "H1", "回包", {"迟到": True, "实际接收范围": "D9/H1/高度 120"})
        assert result is not None, message
        assert result["回包状态"] == "迟到回包"
        assert result["实际接收范围"] == "D9/H1/高度 120"
