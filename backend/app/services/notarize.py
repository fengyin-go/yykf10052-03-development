"""链上存证领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

除通用存证记录的确认/撤回外，本模块还负责“按交付单的存证核验视图”：
D9/D10 交付单、H1/H2 哈希完整度、常规签收与 H2 独立补核、受理回条重查。
具体台账逻辑在 :mod:`app.services.notarize_verification`，这里做薄委托，
保证 ``SERVICES['notarize']`` 与核验接口共用同一个实例和同一份证据。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.notarize_verification import verification_service


class NotarizeService(BaseModuleService):
    MODULE = "notarize"
    ENTITY = "存证"
    OPERATION_TERM = "存证确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["存证编号", "交易哈希", "存证时间", "区块高度", "负责人", "附注"]
    REQUIRED_FIELDS = ["存证编号", "交易哈希", "存证时间"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"存证确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    # ------------------------------------------------------------ 核验视图
    def list_deliveries(self) -> list[dict[str, Any]]:
        return [
            view for view in (self.delivery_view(key)[0] for key in verification_service.deliveries)
            if view is not None
        ]

    def delivery_view(self, delivery_no: str) -> tuple[dict[str, Any] | None, str]:
        return verification_service.view(delivery_no)

    def hash_detail(self, delivery_no: str, hash_no: str) -> tuple[dict[str, Any] | None, str]:
        return verification_service.detail(delivery_no, hash_no)

    def evidence(self, delivery_no: str) -> tuple[dict[str, Any] | None, str]:
        return verification_service.evidence(delivery_no)

    def pending_signoffs(self) -> dict[str, Any]:
        return verification_service.pending()

    def receipt_lookup(self, receipt_no: str) -> tuple[dict[str, Any] | None, str]:
        return verification_service.receipt(receipt_no)

    def perform_delivery_action(
        self, delivery_no: str, action: str, values: dict[str, Any] | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        return verification_service.delivery_action(delivery_no, action, values)

    def perform_hash_action(
        self,
        delivery_no: str,
        hash_no: str,
        action: str,
        values: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        return verification_service.hash_action(delivery_no, hash_no, action, values)

    def verification_snapshot(self) -> dict[str, Any]:
        rows = verification_service.list_hashes()
        return {
            "deliveries": len(verification_service.deliveries),
            "hashes": len(rows),
            "complete": sum(1 for row in rows if row["哈希完整度"] == "完整"),
            "missing_height": sum(1 for row in rows if row["哈希完整度"] == "缺高度"),
            "closures": len(verification_service.closures_view()),
            "pending": verification_service.pending()["count"],
        }

    def domain_snapshot(self) -> dict[str, Any]:
        snapshot = super().domain_snapshot()
        snapshot["verification"] = self.verification_snapshot()
        return snapshot
