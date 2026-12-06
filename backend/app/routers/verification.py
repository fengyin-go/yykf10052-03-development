"""链上存证核验接口：按交付单呈现哈希完整度，受理常规签收与独立补核。

固定路径必须早于通用 ``/api/{module}/{entry_id}`` 注册，否则会被动态路径抢先匹配，
因此本路由使用独立的 ``/api/notarize-verification`` 前缀并排在最前；
同时提供 ``/api/notarize/verification`` 与 ``/api/notarize/deliveries`` 两个兼容入口，
它们与核验台账共用同一个内存实例，同一份证据不会因为入口不同而重复结案。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.services.notarize_verification import verification_service

router = APIRouter(prefix="/api/notarize-verification", tags=["链上存证核验"])
alias_router = APIRouter(prefix="/api/notarize/verification", tags=["链上存证核验（兼容入口）"])
delivery_alias_router = APIRouter(prefix="/api/notarize/deliveries", tags=["链上存证核验（交付入口）"])


class VerificationActionPayload(BaseModel):
    action: str
    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None


def _english_aliases(payload: dict[str, Any]) -> dict[str, Any]:
    payload = dict(payload)
    payload.setdefault("delivery_no", payload.get("交付单号"))
    payload.setdefault("items", payload.get("哈希"))
    payload.setdefault("actionable", payload.get("可办"))
    payload.setdefault("pending", payload.get("待补"))
    payload.setdefault("hash_completeness", payload.get("哈希完整度"))
    return payload


def _action_response(result: Any, message: str, delivery_no: str = "", hash_no: str = "") -> dict[str, Any]:
    if result is None:
        repeated = (
            verification_service.duplicate_response(delivery_no, hash_no, "重复签收")
            if delivery_no and hash_no else None
        )
        if repeated:
            return repeated
        return {"ok": False, "message": message}
    return {"ok": True, "message": message, **result}


@router.get("/deliveries")
def list_deliveries() -> dict[str, Any]:
    items = []
    for delivery_no in verification_service.deliveries:
        view, _ = verification_service.view(delivery_no)
        if view:
            items.append(_english_aliases(view))
    return {"items": items, "total": len(items)}


@router.get("/deliveries/{delivery_no}")
def delivery_view(delivery_no: str) -> dict[str, Any]:
    view, message = verification_service.view(delivery_no)
    if view is None:
        raise HTTPException(status_code=404, detail=message)
    return _english_aliases(view)


@router.get("/deliveries/{delivery_no}/hashes/{hash_no}")
def hash_detail(delivery_no: str, hash_no: str) -> dict[str, Any]:
    detail, message = verification_service.detail(delivery_no, hash_no)
    if detail is None:
        raise HTTPException(status_code=404, detail=message)
    return detail


@router.get("/deliveries/{delivery_no}/evidence")
def delivery_evidence(delivery_no: str) -> dict[str, Any]:
    """审计收件人的存证核验视图：两个批准、完整度与审计核对结论。"""
    evidence, message = verification_service.evidence(delivery_no)
    if evidence is None:
        raise HTTPException(status_code=404, detail=message)
    evidence["approvals"] = evidence.get("批准")
    return evidence


@router.get("/pending")
def pending_list() -> dict[str, Any]:
    payload = verification_service.pending()
    payload["items"] = payload.get("items", [])
    return payload


@router.get("/receipts")
def list_receipts(delivery_no: str | None = Query(default=None)) -> dict[str, Any]:
    items = verification_service.list_receipts(delivery_no)
    return {"items": items, "total": len(items)}


@router.get("/receipts/{receipt_no}")
def get_receipt(receipt_no: str) -> dict[str, Any]:
    receipt, message = verification_service.receipt(receipt_no)
    if receipt is None:
        raise HTTPException(status_code=404, detail=message)
    return receipt


@router.get("/closures")
def list_closures() -> dict[str, Any]:
    items = verification_service.closures_view()
    return {"items": items, "total": len(items)}


@router.get("/attempts")
def list_attempts() -> dict[str, Any]:
    items = verification_service.attempts_view()
    return {"items": items, "total": len(items)}


@router.post("/deliveries/{delivery_no}/actions")
def delivery_action(delivery_no: str, payload: VerificationActionPayload) -> dict[str, Any]:
    """交付单动作：撤回（可在同一事务内带 H2 补报 122）。"""
    result, message = verification_service.delivery_action(
        delivery_no, payload.action.strip(), payload.values)
    return _action_response(result, message, delivery_no)


@router.post("/deliveries/{delivery_no}/hashes/{hash_no}/actions")
def hash_action(delivery_no: str, hash_no: str, payload: VerificationActionPayload) -> dict[str, Any]:
    """哈希动作：常规签收、补报、独立签收、回包、回包中断、恢复。"""
    result, message = verification_service.hash_action(
        delivery_no, hash_no, payload.action.strip(), payload.values)
    return _action_response(result, message, delivery_no, hash_no)


@router.post("/reset")
def reset_verification() -> dict[str, Any]:
    """恢复验收起始数据，便于反复核对 D9/D10 场景。"""
    verification_service.reset()
    return {"ok": True, "message": "链上存证核验视图已恢复起始数据"}


# ---------------------------------------------------------------- 兼容入口
# 这些路由复用同一套处理函数，保证两个入口对同一份证据只产生一次生效记录。


@alias_router.get("/deliveries")
def alias_list_deliveries() -> dict[str, Any]:
    return list_deliveries()


@alias_router.get("/deliveries/{delivery_no}")
def alias_delivery_view(delivery_no: str) -> dict[str, Any]:
    return delivery_view(delivery_no)


@alias_router.get("/deliveries/{delivery_no}/hashes/{hash_no}")
def alias_hash_detail(delivery_no: str, hash_no: str) -> dict[str, Any]:
    return hash_detail(delivery_no, hash_no)


@alias_router.get("/deliveries/{delivery_no}/evidence")
def alias_delivery_evidence(delivery_no: str) -> dict[str, Any]:
    return delivery_evidence(delivery_no)


@alias_router.get("/pending")
def alias_pending_list() -> dict[str, Any]:
    return pending_list()


@alias_router.get("/receipts")
def alias_list_receipts(delivery_no: str | None = Query(default=None)) -> dict[str, Any]:
    return list_receipts(delivery_no)


@alias_router.get("/receipts/{receipt_no}")
def alias_get_receipt(receipt_no: str) -> dict[str, Any]:
    return get_receipt(receipt_no)


@alias_router.get("/closures")
def alias_list_closures() -> dict[str, Any]:
    return list_closures()


@alias_router.post("/deliveries/{delivery_no}/actions")
def alias_delivery_action(delivery_no: str, payload: VerificationActionPayload) -> dict[str, Any]:
    return delivery_action(delivery_no, payload)


@alias_router.post("/deliveries/{delivery_no}/hashes/{hash_no}/actions")
def alias_hash_action(
    delivery_no: str, hash_no: str, payload: VerificationActionPayload
) -> dict[str, Any]:
    return hash_action(delivery_no, hash_no, payload)


@alias_router.post("/reset")
def alias_reset_verification() -> dict[str, Any]:
    return reset_verification()


@delivery_alias_router.get("")
def direct_list_deliveries() -> dict[str, Any]:
    return list_deliveries()


@delivery_alias_router.get("/{delivery_no}")
def direct_delivery_view(delivery_no: str) -> dict[str, Any]:
    return delivery_view(delivery_no)


@delivery_alias_router.get("/{delivery_no}/hashes/{hash_no}")
def direct_hash_detail(delivery_no: str, hash_no: str) -> dict[str, Any]:
    return hash_detail(delivery_no, hash_no)


@delivery_alias_router.get("/{delivery_no}/evidence")
def direct_delivery_evidence(delivery_no: str) -> dict[str, Any]:
    return delivery_evidence(delivery_no)


@delivery_alias_router.post("/{delivery_no}/actions")
def direct_delivery_action(delivery_no: str, payload: VerificationActionPayload) -> dict[str, Any]:
    return delivery_action(delivery_no, payload)


@delivery_alias_router.post("/{delivery_no}/hashes/{hash_no}/actions")
def direct_hash_action(
    delivery_no: str, hash_no: str, payload: VerificationActionPayload
) -> dict[str, Any]:
    return hash_action(delivery_no, hash_no, payload)
