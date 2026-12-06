"""审计记录领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

审计收件人核对交付核验证据时，从链上存证核验台账读取两个批准与哈希完整度。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService


class AuditService(BaseModuleService):
    MODULE = "audit"
    ENTITY = "审计"
    OPERATION_TERM = "审计确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["审计编号", "操作时间", "操作类型", "操作详情", "负责人", "附注"]
    REQUIRED_FIELDS = ["审计编号", "操作时间", "操作类型"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"审计确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def delivery_evidence(self, delivery_no: str) -> tuple[dict[str, Any] | None, str]:
        """核对交付核验证据里的两个批准，并回带签收状态快照。"""
        from app.services.notarize_verification import verification_service

        evidence, message = verification_service.evidence(delivery_no)
        if evidence is None:
            return None, message
        evidence["签收状态"] = [
            {"哈希标识": row["哈希标识"], "签收状态": row["签收状态"]}
            for row in verification_service.pending()["items"]
            if row["交付单号"] == evidence["交付单号"]
        ]
        return evidence, ""

    def domain_snapshot(self) -> dict[str, Any]:
        snapshot = super().domain_snapshot()
        from app.services.notarize_verification import verification_service

        snapshot["delivery_evidence"] = [
            {
                "交付单号": delivery_no,
                "批准数": len([
                    item for item in verification_service.approvals
                    if item["交付单号"] == delivery_no
                ]),
            }
            for delivery_no in verification_service.deliveries
        ]
        return snapshot
