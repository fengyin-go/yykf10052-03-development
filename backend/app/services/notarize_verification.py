"""链上存证核验领域：按交付单呈现哈希完整度，受理常规签收与独立补核。

设计要点（对应审计验收口径）：

* 核验视图只按 ``交付单号`` 聚合，D10 的同名哈希不会出现在 D9 的视图里；
* 每条哈希的完整度由区块高度决定，缺高度的哈希拿不到签收受理；
* D9 的常规交付有 H1、H2：H1 高度 120 已有领用回条，H2 更正前缺高度；
* 审计员给出两个批准：常规交付批准 + H2 独立补核批准，审计证据同时呈现两条；
* 常规签收与独立补核共用一份证据台账，同一份有效证据只允许一条生效结案记录；
* 签收受理回条按原号持久保存，交付撤回后仍可在详情页重查，且保留受理时高度快照；
* 回包可能迟到或中断，恢复后再次走常规签收入口也不会产生第二条生效记录。
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime
from threading import RLock
from typing import Any

# D10 的 H1 与 D9 的 H1 使用同一个交易哈希值，用于验证“同名哈希不能混单”。
_TX_H1 = "0xa3f9c1e58b7d4026f9e1c8a4b5d6e7f8091a2b3c4d5e6f70112233445566aabb"
_TX_H2 = "0xb4e0d2f69c8e5137a0f2d9b5c6e7f8091b3c4d5e6f7081922334455667788cc"
_TX_D10 = _TX_H1

SIGNED = "已受理"
WAIT_SUPPLEMENT = "待补"
ACTIONABLE = "可办"
WAIT_INDEPENDENT = "待独立签收"
RECEIPT_INTERRUPTED = "回包中断"

_REGULAR = "常规签收"
_INDEPENDENT = "独立补核"


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class NotarizeVerificationService:
    """交付单核验台账；所有状态流转都在本服务内完成。"""

    DELIVERY_ALIASES = {"撤回", "撤回常规交付", "撤回交付", "撤回并补报"}

    def __init__(self) -> None:
        self._lock = RLock()
        self.reset()

    # ------------------------------------------------------------------ 种子
    def reset(self) -> None:
        """恢复验收起始状态：D9（H1 可办 / H2 待补）与 D10（另有同名 H1）。"""
        with self._lock:
            self.deliveries: dict[str, dict[str, Any]] = {
                "D9": {
                    "交付单号": "D9",
                    "交付类型": "常规交付",
                    "交付状态": "已提交",
                    "审计记录号": "AUD-D9",
                    "备注": "常规交付含 H1、H2",
                    "更新时间": _now(),
                },
                "D10": {
                    "交付单号": "D10",
                    "交付类型": "常规交付",
                    "交付状态": "已提交",
                    "审计记录号": "AUD-D10",
                    "备注": "另一交付单，同名哈希不属于 D9",
                    "更新时间": _now(),
                },
            }
            self.approvals: list[dict[str, Any]] = [
                {
                    "批准编号": "AP-901",
                    "交付单号": "D9",
                    "批准范围": "常规交付",
                    "批准人": "审计员",
                    "批准状态": "有效",
                    "批准时间": "2026-12-05",
                    "备注": "D9 常规交付批准",
                },
                {
                    "批准编号": "AP-902",
                    "交付单号": "D9",
                    "批准范围": "H2 独立补核",
                    "批准人": "审计员",
                    "批准状态": "有效",
                    "批准时间": "2026-12-05",
                    "备注": "H2 独立补核批准，尚未发签收单",
                },
                {
                    "批准编号": "AP-1001",
                    "交付单号": "D10",
                    "批准范围": "常规交付",
                    "批准人": "审计员",
                    "批准状态": "有效",
                    "批准时间": "2026-12-05",
                    "备注": "D10 常规交付批准",
                },
            ]
            self.hashes: list[dict[str, Any]] = [
                self._seed_hash(
                    1, "D9", "H1", _TX_H1, 120, "常规交付", ACTIONABLE,
                    approval="AP-901", pickup_receipt="LY-D9-H1-001",
                    note="高度 120，已有领用回条",
                ),
                self._seed_hash(
                    2, "D9", "H2", _TX_H2, None, "常规交付", WAIT_SUPPLEMENT,
                    approval="AP-902", pickup_receipt=None,
                    note="更正前缺区块高度；审计员已批准独立补核，未发签收单",
                ),
                self._seed_hash(
                    3, "D10", "H1", _TX_D10, 120, "常规交付", ACTIONABLE,
                    approval="AP-1001", pickup_receipt="LY-D10-H1-001",
                    note="D10 的 H1，与本单 D9 无关",
                ),
            ]
            self.receipts: list[dict[str, Any]] = []
            self.closures: list[dict[str, Any]] = []
            self.attempts: list[dict[str, Any]] = []
            self._closure_seq = 0
            self._receipt_seq = 0
            self._event_seq = 0

    @staticmethod
    def _seed_hash(
        entry_id: int,
        delivery: str,
        hash_no: str,
        tx_hash: str,
        height: int | None,
        delivery_type: str,
        status: str,
        *,
        approval: str,
        pickup_receipt: str | None,
        note: str,
    ) -> dict[str, Any]:
        return {
            "id": entry_id,
            "交付单号": delivery,
            "哈希标识": hash_no,
            "交易哈希": tx_hash,
            "区块高度": height,
            "交付类型": delivery_type,
            "哈希完整度": "完整" if height is not None else "缺高度",
            "签收状态": status,
            "批准编号": approval,
            "领用回条号": pickup_receipt,
            "签收受理回条号": None,
            "结案记录号": None,
            "回包状态": None,
            "实际接收范围": None,
            "补报": None,
            "更新时间": _now(),
            "备注": note,
        }

    # -------------------------------------------------------------- 查询接口
    def list_hashes(self, filters: dict[str, str] | None = None) -> list[dict[str, Any]]:
        rows = deepcopy(self.hashes)
        filters = filters or {}
        for field, expected in filters.items():
            if field in ("交付单号", "哈希标识", "签收状态", "交易哈希"):
                rows = [
                    row for row in rows
                    if expected.casefold() in str(row.get(field, "")).casefold()
                ]
        return [self._row_view(row) for row in rows]

    def view(self, delivery_no: str) -> tuple[dict[str, Any] | None, str]:
        delivery = self.deliveries.get(self._normalize_delivery(delivery_no))
        if delivery is None:
            return None, f"交付单 {delivery_no} 不存在"
        rows = self._delivery_hashes(delivery["交付单号"])
        complete = sum(1 for row in rows if row["哈希完整度"] == "完整")
        missing = sum(1 for row in rows if row["哈希完整度"] == "缺高度")
        total = len(rows)
        return {
            "交付单号": delivery["交付单号"],
            "交付类型": delivery["交付类型"],
            "交付状态": delivery["交付状态"],
            "审计记录号": delivery["审计记录号"],
            "哈希": [self._row_view(row) for row in rows],
            "哈希完整度": {
                "总数": total,
                "完整": complete,
                "缺高度": missing,
                "完整率": f"{round(complete / total * 100)}%" if total else "0%",
            },
            "可办": [row["哈希标识"] for row in rows if row["签收状态"] == ACTIONABLE],
            "待补": [row["哈希标识"] for row in rows if row["签收状态"] == WAIT_SUPPLEMENT],
            "待独立签收": [row["哈希标识"] for row in rows if row["签收状态"] == WAIT_INDEPENDENT],
            "已受理": [row["哈希标识"] for row in rows if row["签收状态"] in (SIGNED, RECEIPT_INTERRUPTED)],
            "本单以外": [
                row["哈希标识"] for row in self.hashes
                if row["交付单号"] != delivery["交付单号"]
                and row["交易哈希"] == _TX_D10
            ],
        }, ""

    def detail(self, delivery_no: str, hash_no: str) -> tuple[dict[str, Any] | None, str]:
        row, error = self._find_hash(delivery_no, hash_no)
        if row is None:
            return None, error
        detail = self._row_view(row)
        detail["所属交付单"] = row["交付单号"]
        detail["领用回条"] = self._pickup_receipt(row)
        detail["签收受理回条"] = self._receipt_for_hash(row)
        detail["可执行动作"] = self._actions_for(row)
        return detail, ""

    def evidence(self, delivery_no: str) -> tuple[dict[str, Any] | None, str]:
        """审计收件人看到的确认依据：两个批准 + 哈希完整度 + 审计核对结果。"""
        delivery = self.deliveries.get(self._normalize_delivery(delivery_no))
        if delivery is None:
            return None, f"交付单 {delivery_no} 不存在"
        rows = self._delivery_hashes(delivery["交付单号"])
        approvals = [
            deepcopy(item) for item in self.approvals
            if item["交付单号"] == delivery["交付单号"]
        ]
        complete = sum(1 for row in rows if row["哈希完整度"] == "完整")
        return {
            "交付单号": delivery["交付单号"],
            "审计记录号": delivery["审计记录号"],
            "批准": approvals,
            "批准数": len(approvals),
            "两个批准": [item["批准编号"] for item in approvals],
            "哈希完整度": {
                "总数": len(rows),
                "完整": complete,
                "缺高度": len(rows) - complete,
            },
            "审计核对": {
                "审计记录号": delivery["审计记录号"],
                "核对批准": [item["批准编号"] for item in approvals],
                "核对结果": (
                    "两个批准均有效" if approvals and all(item["批准状态"] == "有效" for item in approvals)
                    else "存在无效批准，需复核"
                ),
            },
        }, ""

    def pending(self) -> dict[str, Any]:
        """待审清单：签收状态实时同步，供审计收件人复核。"""
        items = [
            {
                "交付单号": row["交付单号"],
                "哈希标识": row["哈希标识"],
                "签收状态": row["签收状态"],
                "区块高度": row["区块高度"],
                "哈希完整度": row["哈希完整度"],
                "批准编号": row["批准编号"],
                "审计记录号": self.deliveries[row["交付单号"]]["审计记录号"],
                "领用回条号": row["领用回条号"],
                "签收受理回条号": row["签收受理回条号"],
                "结案记录号": row["结案记录号"],
                "更新时间": row["更新时间"],
            }
            for row in self.hashes
        ]
        return {
            "count": len(items),
            "items": items,
            "更新时间": _now(),
        }

    def list_receipts(self, delivery_no: str | None = None) -> list[dict[str, Any]]:
        rows = deepcopy(self.receipts)
        if delivery_no:
            normalized = self._normalize_delivery(delivery_no)
            rows = [row for row in rows if row["交付单号"] == normalized]
        return rows

    def receipt(self, receipt_no: str) -> tuple[dict[str, Any] | None, str]:
        """按原回条号重查，不受交付是否撤回影响；受理时的高度快照不变。"""
        target = str(receipt_no or "").strip()
        for row in self.receipts:
            if row["回条号"].casefold() == target.casefold():
                return deepcopy(row), ""
        # 领用回条号同样可按原号重查，并回带对应的签收受理回条。
        for row in self.hashes:
            if row["领用回条号"] and row["领用回条号"].casefold() == target.casefold():
                pickup = self._pickup_receipt(row)
                pickup["签收受理回条"] = self._receipt_for_hash(row)
                return pickup, ""
        return None, f"回条 {receipt_no} 不存在或未受理"

    def closures_view(self) -> list[dict[str, Any]]:
        return deepcopy(self.closures)

    def attempts_view(self) -> list[dict[str, Any]]:
        return deepcopy(self.attempts)

    # -------------------------------------------------------------- 动作接口
    def delivery_action(
        self, delivery_no: str, action: str, values: dict[str, Any] | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        with self._lock:
            return self._delivery_action(delivery_no, action, values or {})

    def _delivery_action(
        self, delivery_no: str, action: str, values: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str]:
        key = self._normalize_delivery(delivery_no)
        delivery = self.deliveries.get(key)
        if delivery is None:
            return None, f"交付单 {delivery_no} 不存在"
        if action not in self.DELIVERY_ALIASES:
            return None, f"动作「{action}」不属于交付单 {key} 可执行范围"

        supplement_error = ""
        supplement_hash: dict[str, Any] | None = None
        height = self._height_from(values)
        if height is not None or values.get("补报") or values.get("哈希标识"):
            hash_no = self._hash_no_from(values)
            if not hash_no:
                pending = [row for row in self._delivery_hashes(key) if row["签收状态"] == WAIT_SUPPLEMENT]
                hash_no = pending[0]["哈希标识"] if pending else "H2"
            supplement_hash, supplement_error = self._find_hash(key, hash_no)
            if supplement_hash is not None:
                supplement_error = self._validate_independent_supplement(
                    supplement_hash, height, values
                )

        # 撤回与 H2 补报 122 必须同一事务：补报不成立时整个动作回滚。
        if supplement_error:
            return None, supplement_error

        already_withdrawn = delivery["交付状态"] == "已撤回"
        if already_withdrawn and supplement_hash is None:
            return None, f"交付单 {key} 已撤回，不能重复撤回"

        delivery["交付状态"] = "已撤回"
        delivery["更新时间"] = _now()
        message = (
            f"交付单 {key} 已撤回" if not already_withdrawn
            else f"交付单 {key} 此前已撤回"
        )
        result: dict[str, Any] = {"交付单": deepcopy(delivery)}
        if already_withdrawn:
            result["已撤回"] = True

        if supplement_hash is not None:
            corrected = self._apply_supplement(supplement_hash, height, values)
            message += f"；哈希 {supplement_hash['哈希标识']} 已同时补报区块高度 {corrected}"
            result["补报"] = self._row_view(supplement_hash)

        return result, message

    def hash_action(
        self,
        delivery_no: str,
        hash_no: str,
        action: str,
        values: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        with self._lock:
            return self._hash_action(delivery_no, hash_no, action, values or {})

    def _hash_action(
        self, delivery_no: str, hash_no: str, action: str, values: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str]:
        row, error = self._find_hash(delivery_no, hash_no)
        if row is None:
            return None, error
        key = row["交付单号"]

        if action in ("常规签收", "签收受理", "常规交付签收"):
            return self._regular_signoff(row, key)
        if action in ("补报", "补报高度", "提交补报", "独立补报", "补核提交"):
            return self._supplement_action(row, key, values)
        if action in ("补报更正", "更正高度", "补报122"):
            return self._supplement_action(row, key, {**values, "区块高度": values.get("区块高度", 122)})
        if action in ("独立签收", "独立签收受理", "发独立签收"):
            return self._independent_signoff(row, key, values)
        if action in ("回包", "登记回包", "迟到回包"):
            return self._receipt_return(row, values)
        if action in ("回包中断", "中断回包"):
            return self._receipt_interrupt(row)
        if action in ("恢复", "恢复H2", "恢复补核", "恢复哈希"):
            return self._restore(row)
        if action in ("迟到回包查询", "查询接收范围"):
            return self._receipt_return(row, {**values, "迟到": True})
        return None, f"动作「{action}」不属于哈希 {row['哈希标识']} 可执行范围"

    def _regular_signoff(self, row: dict[str, Any], delivery_no: str) -> tuple[dict[str, Any] | None, str]:
        closure = self._closure_for(row)
        if closure:
            return None, self._duplicate_message(row, closure, _REGULAR)

        if self._missing_height(row):
            return None, f"哈希 {row['哈希标识']} 缺少区块高度，无法签收受理"

        if self._approval_is_independent(row):
            return None, (
                f"哈希 {row['哈希标识']} 已按独立补核批准 {row['批准编号']} 登记，"
                "需按独立批准向审计提交，常规签收不适用"
            )

        delivery = self.deliveries[delivery_no]
        if delivery["交付状态"] == "已撤回":
            hint = (
                f"；哈希 {row['哈希标识']} 已有受理回条 {row['签收受理回条号']}，"
                "可在受理详情按原号重查并对照高度"
                if row["签收受理回条号"] else ""
            )
            return None, (
                f"交付单 {delivery_no} 已撤回，常规签收不再受理{hint}"
            )

        approval = self._valid_approval(delivery_no, "常规交付")
        if approval is None:
            return None, f"交付单 {delivery_no} 缺少有效的常规交付批准，无法常规签收"

        result = self._conclude(
            row, delivery_no, _REGULAR, approval,
            message=f"哈希 {row['哈希标识']} 常规签收已受理，领用回条 {row['领用回条号'] or '无'}，区块高度 {row['区块高度']}",
        )
        return result, result["message"]

    def _supplement_action(
        self, row: dict[str, Any], delivery_no: str, values: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str]:
        closure = self._closure_for(row)
        if closure:
            return None, self._duplicate_message(row, closure, _INDEPENDENT)

        height = self._height_from(values)
        if height is None:
            return None, f"哈希 {row['哈希标识']} 缺少区块高度，无法补报"

        error = self._validate_independent_supplement(row, height, values)
        if error:
            return None, error

        corrected = self._apply_supplement(row, height, values)
        return {
            "哈希": self._row_view(row),
            "补报高度": corrected,
            "批准编号": row["批准编号"],
        }, (
            f"哈希 {row['哈希标识']} 已补报区块高度 {corrected}，"
            f"独立补核批准 {row['批准编号']} 有效，可提交独立签收"
        )

    def _independent_signoff(
        self, row: dict[str, Any], delivery_no: str, values: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str]:
        closure = self._closure_for(row)
        if closure:
            return None, self._duplicate_message(row, closure, _INDEPENDENT)

        delivery = self.deliveries[delivery_no]
        processed = delivery["交付状态"] == "已撤回" or row["签收状态"] in (
            WAIT_INDEPENDENT, ACTIONABLE,
        )
        if not processed:
            return None, (
                f"哈希 {row['哈希标识']} 尚未按独立批准提交补核，"
                "需先提交补报（或随交付撤回同事务补报），再发独立签收"
            )

        if self._missing_height(row):
            return None, f"哈希 {row['哈希标识']} 缺少区块高度，无法签收受理"

        error = self._validate_independent_supplement(row, row["区块高度"], values)
        if error:
            return None, error

        approval = self._independent_approval(row, delivery_no, values)
        if approval is None:
            return None, f"哈希 {row['哈希标识']} 缺少有效的独立补核批准，无法发独立签收"

        original = [
            item for item in self.closures
            if item["交付单号"] == delivery_no and item["证据标识"] != self._evidence_key(row)
        ]
        if original:
            delivery_confirm = "需交付端确认不与本单原签收冲突"
            conflicts = [
                item["记录号"] for item in original
                if item["交易哈希"] == row["交易哈希"] or item["哈希标识"] == row["哈希标识"]
            ]
            conflict = bool(conflicts)
            review = (
                f"与本单原签收 {', '.join(conflicts)} 存在证据重叠，需交付端确认"
                if conflict else
                f"已核对本单原签收 {', '.join(item['记录号'] for item in original)}，证据不同，无冲突"
            )
        else:
            delivery_confirm = "本单无原签收，无需交付端确认"
            conflict = False
            review = "本单此前无生效签收，独立补核独立受理"

        result = self._conclude(
            row, delivery_no, _INDEPENDENT, approval,
            message=(
                f"哈希 {row['哈希标识']} 独立签收已受理，区块高度 {row['区块高度']}，"
                f"批准 {approval['批准编号']}；{review}"
            ),
        )
        result["受理结论"] = (
            "独立签收已受理，交付端确认存在冲突" if conflict
            else "独立签收已受理，交付端无需重复确认（无冲突）"
        )
        result["受理状态"] = SIGNED
        result["交付端确认"] = delivery_confirm
        result["交付端核对"] = review
        result["冲突"] = conflict
        result["已受理"] = True
        return result, result["message"]

    def _receipt_return(self, row: dict[str, Any], values: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        receipt = self._receipt_for_hash(row)
        if receipt is None:
            return None, f"哈希 {row['哈希标识']} 尚未生成签收受理回条，无法登记回包"
        scope = (
            self._value(values, "实际接收范围", "scope", "接收范围")
            or f"{row['交付单号']}/{row['哈希标识']}/高度 {row['区块高度']}"
        )
        late = bool(self._value(values, "迟到", "迟到回包", "late"))
        status = "迟到回包" if late else "已回包"
        receipt["回包状态"] = status
        receipt["实际接收范围"] = scope
        receipt["回包时间"] = _now()
        row["回包状态"] = status
        row["实际接收范围"] = scope
        row["更新时间"] = _now()
        self._accept_attempt(row, "回包", effective=False, note=status)
        return {
            "回条": deepcopy(receipt),
            "实际接收范围": scope,
            "回包状态": status,
        }, f"哈希 {row['哈希标识']} 回包已登记，实际接收范围：{scope}"

    def _receipt_interrupt(self, row: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        receipt = self._receipt_for_hash(row)
        if receipt is None:
            return None, f"哈希 {row['哈希标识']} 尚未生成签收受理回条，无法登记回包中断"
        receipt["回包状态"] = "回包中断"
        receipt["中断时间"] = _now()
        row["回包状态"] = "回包中断"
        row["签收状态"] = RECEIPT_INTERRUPTED
        row["更新时间"] = _now()
        self._accept_attempt(row, "回包中断", effective=False, note="回包中断")
        return {
            "回条": deepcopy(receipt),
            "签收状态": row["签收状态"],
            "结案记录号": row["结案记录号"],
        }, f"哈希 {row['哈希标识']} 签收回包中断，结案记录 {row['结案记录号']} 仍有效"

    def _restore(self, row: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        if row["签收状态"] != RECEIPT_INTERRUPTED and row["回包状态"] != "回包中断":
            return None, f"哈希 {row['哈希标识']} 当前无回包中断，无需恢复"
        receipt = self._receipt_for_hash(row)
        if receipt is not None:
            receipt["回包状态"] = "已恢复"
            receipt["恢复时间"] = _now()
        row["回包状态"] = "已恢复"
        row["签收状态"] = SIGNED
        row["更新时间"] = _now()
        self._accept_attempt(row, "恢复", effective=False, note="恢复后保留原结案记录")
        return {
            "哈希": self._row_view(row),
            "结案记录号": row["结案记录号"],
        }, (
            f"哈希 {row['哈希标识']} 已恢复，原结案记录 {row['结案记录号']} 仍为唯一生效记录"
        )

    # -------------------------------------------------------------- 内部实现
    def _conclude(
        self,
        row: dict[str, Any],
        delivery_no: str,
        entry: str,
        approval: dict[str, Any],
        *,
        message: str,
    ) -> dict[str, Any]:
        self._closure_seq += 1
        self._receipt_seq += 1
        closure_no = f"JG-{self._closure_seq:04d}"
        receipt_no = f"SJ-{delivery_no}-{row['哈希标识']}-{self._receipt_seq:03d}"
        scope = f"{delivery_no}/{row['哈希标识']}/高度 {row['区块高度']}"
        closure = {
            "记录号": closure_no,
            "证据标识": self._evidence_key(row),
            "交付单号": delivery_no,
            "哈希标识": row["哈希标识"],
            "交易哈希": row["交易哈希"],
            "区块高度": row["区块高度"],
            "入口": entry,
            "批准编号": approval["批准编号"],
            "回条号": receipt_no,
            "生效": True,
            "生效时间": _now(),
        }
        receipt = {
            "回条号": receipt_no,
            "交付单号": delivery_no,
            "哈希标识": row["哈希标识"],
            "交易哈希": row["交易哈希"],
            "区块高度": row["区块高度"],
            "签收类型": entry,
            "受理状态": SIGNED,
            "回包状态": "待回包",
            "实际接收范围": None,
            "原领用回条号": row["领用回条号"],
            "关联结案记录号": closure_no,
            "发放时间": _now(),
        }
        self.closures.append(closure)
        self.receipts.append(receipt)
        row["签收状态"] = SIGNED
        row["签收受理回条号"] = receipt_no
        row["结案记录号"] = closure_no
        row["回包状态"] = "待回包"
        row["实际接收范围"] = None
        row["更新时间"] = _now()
        self._accept_attempt(row, entry, effective=True, note=message, closure=closure)
        result = {
            "ok": True,
            "生效": True,
            "结案记录号": closure_no,
            "回条号": receipt_no,
            "哈希": self._row_view(row),
            "回条": deepcopy(receipt),
            "结案记录": deepcopy(closure),
            "message": message,
        }
        return result

    def _apply_supplement(
        self, row: dict[str, Any], height: int | None, values: dict[str, Any]
    ) -> int:
        corrected = height if height is not None else self._height_from(values)
        if corrected is None:
            raise ValueError(f"哈希 {row['哈希标识']} 缺少区块高度，无法补报")
        previous = row["区块高度"]
        row["区块高度"] = corrected
        row["哈希完整度"] = "完整"
        row["补报"] = {
            "更正前高度": previous,
            "补报高度": corrected,
            "补报时间": _now(),
            "批准编号": row["批准编号"],
        }
        row["签收状态"] = WAIT_INDEPENDENT
        row["更新时间"] = _now()
        self._accept_attempt(row, "补报", effective=False, note=f"补报高度 {corrected}")
        return corrected

    def _validate_independent_supplement(
        self,
        row: dict[str, Any],
        height: int | None,
        values: dict[str, Any],
    ) -> str:
        if self._approval_is_regular_only(row):
            return f"哈希 {row['哈希标识']} 没有独立补核批准，不能按独立补核提交"
        approval = self._independent_approval(row, row["交付单号"], values)
        if approval is None:
            return f"哈希 {row['哈希标识']} 的独立补核批准无效，无法补报或独立签收"
        if height is None:
            return f"哈希 {row['哈希标识']} 缺少区块高度，无法补报"
        return ""

    def _independent_approval(
        self, row: dict[str, Any], delivery_no: str, values: dict[str, Any]
    ) -> dict[str, Any] | None:
        requested = self._value(values, "批准编号", "approval_id", "approval") or row["批准编号"]
        for item in self.approvals:
            if item["交付单号"] != delivery_no:
                continue
            if item["批准编号"].casefold() != str(requested).casefold():
                continue
            if "独立" not in item["批准范围"]:
                return None
            if item["批准状态"] != "有效":
                return None
            return item
        return None

    def _valid_approval(self, delivery_no: str, scope_keyword: str) -> dict[str, Any] | None:
        for item in self.approvals:
            if item["交付单号"] != delivery_no:
                continue
            if scope_keyword not in item["批准范围"]:
                continue
            if "独立" in item["批准范围"]:
                continue
            if item["批准状态"] == "有效":
                return item
        return None

    def _approval_is_independent(self, row: dict[str, Any]) -> bool:
        for item in self.approvals:
            if item["批准编号"] == row.get("批准编号") and "独立" in item["批准范围"]:
                return True
        return False

    def _approval_is_regular_only(self, row: dict[str, Any]) -> bool:
        matches = [item for item in self.approvals if item["批准编号"] == row.get("批准编号")]
        return bool(matches) and not any("独立" in item["批准范围"] for item in matches)

    def _duplicate_message(self, row: dict[str, Any], closure: dict[str, Any], entry: str) -> str:
        self._accept_attempt(row, entry, effective=False, note="重复结案被拒绝", closure=closure)
        return (
            f"哈希 {row['哈希标识']}（交付单 {row['交付单号']}）已由「{closure['入口']}」"
            f"结案（{closure['记录号']}），同一份有效证据仅保留一次生效记录"
        )

    def duplicate_response(self, delivery_no: str, hash_no: str, entry: str) -> dict[str, Any] | None:
        """供路由在重复结案时回带既有生效记录（不新增任何提交记录）。"""
        row, _ = self._find_hash(delivery_no, hash_no)
        if row is None:
            return None
        closure = self._closure_for(row)
        if not closure:
            return None
        return {
            "ok": False,
            "生效": False,
            "重复结案": True,
            "结案记录号": closure["记录号"],
            "已生效记录": deepcopy(closure),
            "哈希": self._row_view(row),
            "message": self._duplicate_message(row, closure, entry),
        }

    def _accept_attempt(
        self,
        row: dict[str, Any],
        entry: str,
        *,
        effective: bool,
        note: str,
        closure: dict[str, Any] | None = None,
    ) -> None:
        self._event_seq += 1
        self.attempts.append({
            "序号": self._event_seq,
            "交付单号": row["交付单号"],
            "哈希标识": row["哈希标识"],
            "入口": entry,
            "生效": effective,
            "结案记录号": (closure or {}).get("记录号") or row.get("结案记录号"),
            "说明": note,
            "时间": _now(),
        })

    def _closure_for(self, row: dict[str, Any]) -> dict[str, Any] | None:
        key = self._evidence_key(row)
        return next((item for item in self.closures if item["证据标识"] == key), None)

    @staticmethod
    def _evidence_key(row: dict[str, Any]) -> str:
        # 交付单号参与证据身份，D10 的同名/同值哈希不会与 D9 发生结案冲突。
        return f"{row['交付单号']}|{row['哈希标识']}|{row['交易哈希']}"

    def _actions_for(self, row: dict[str, Any]) -> list[str]:
        if self._closure_for(row):
            return ["回包", "回包中断", "恢复"]
        actions: list[str] = []
        if row["哈希完整度"] == "缺高度":
            actions.append("补报")
        elif self._approval_is_independent(row):
            actions.extend(["补报", "独立签收"])
        else:
            actions.append("常规签收")
        return actions

    def _find_hash(self, delivery_no: str, hash_no: str) -> tuple[dict[str, Any] | None, str]:
        normalized_delivery = self._normalize_delivery(delivery_no)
        if normalized_delivery not in self.deliveries:
            return None, f"交付单 {delivery_no} 不存在"
        target = str(hash_no or "").strip()
        for row in self.hashes:
            if row["交付单号"] == normalized_delivery and row["哈希标识"].casefold() == target.casefold():
                return row, ""
        elsewhere = [row["交付单号"] for row in self.hashes if row["哈希标识"].casefold() == target.casefold()]
        suffix = f"（{target} 属于 {', '.join(sorted(set(elsewhere)))}，不能混入本单）" if elsewhere else ""
        return None, f"哈希 {hash_no} 不属于交付单 {normalized_delivery}{suffix}"

    def _delivery_hashes(self, delivery_no: str) -> list[dict[str, Any]]:
        return [row for row in self.hashes if row["交付单号"] == delivery_no]

    def _pickup_receipt(self, row: dict[str, Any]) -> dict[str, Any] | None:
        if not row.get("领用回条号"):
            return None
        return {
            "回条号": row["领用回条号"],
            "交付单号": row["交付单号"],
            "哈希标识": row["哈希标识"],
            "交易哈希": row["交易哈希"],
            "区块高度": row["区块高度"],
            "类型": "领用回条",
            "状态": "已领用",
        }

    def _receipt_for_hash(self, row: dict[str, Any]) -> dict[str, Any] | None:
        if not row.get("签收受理回条号"):
            return None
        return next(
            (deepcopy(item) for item in self.receipts if item["回条号"] == row["签收受理回条号"]),
            None,
        )

    def _row_view(self, row: dict[str, Any]) -> dict[str, Any]:
        view = deepcopy(row)
        view["delivery"] = row["交付单号"]
        view["hash"] = row["哈希标识"]
        view["height"] = row["区块高度"]
        view["status"] = row["签收状态"]
        view["完整度"] = row["哈希完整度"]
        view["可执行动作"] = self._actions_for(row)
        return view

    @staticmethod
    def _missing_height(row: dict[str, Any]) -> bool:
        return row.get("区块高度") in (None, "", 0)

    @staticmethod
    def _normalize_delivery(delivery_no: str) -> str:
        return str(delivery_no or "").strip().upper()

    @staticmethod
    def _value(values: dict[str, Any], *names: str) -> Any:
        for name in names:
            if values.get(name) not in (None, ""):
                return values[name]
        return None

    def _height_from(self, values: dict[str, Any]) -> int | None:
        raw = self._value(values, "区块高度", "height", "补报高度")
        if raw in (None, ""):
            return None
        try:
            parsed = int(str(raw).strip())
        except (TypeError, ValueError):
            return None
        return parsed

    def _hash_no_from(self, values: dict[str, Any]) -> str:
        return str(self._value(values, "哈希标识", "hash_no", "hash") or "").strip()


verification_service = NotarizeVerificationService()
