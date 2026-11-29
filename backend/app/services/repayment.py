"""还款记录领域服务：逾期判断与贷后报表共用 app.services.overdue 的分类依据。

「核对逾期」「更正逾期天数」均通过 reconciliation 归档到当前核对轮次，
分类结果同时回写到还款待办，复核员续办前可查到实际使用的还款核对轮次。
逾期时仍自动创建催收管理草稿，联动行为与原口径保持一致。
"""
from __future__ import annotations

from typing import Any

from app.services import reconciliation as recon
from app.services.base import BaseModuleService
from app.services.overdue import classify_repayment, parse_overdue_days


class RepaymentService(BaseModuleService):
    MODULE = "repayment"
    ENTITY = "还款记录"
    OPERATION_TERM = "核对逾期"
    LIST_FIELDS = ["关联合同", "应还日期", "应还金额", "实还日期", "实还金额", "还款方式", "逾期天数", "备注说明"]
    REQUIRED_FIELDS = ["关联合同", "应还日期", "应还金额"]
    STATUS_ORDER = ["草稿", "已核对", "逾期中", "已结清"]
    ACTION_RULES = {
        "核对逾期": "已核对",
        "更正逾期天数": "已核对",
        "发起催收": "已核对",
        "标记结清": "已结清",
    }
    NEGATIVE_ACTIONS = []

    def run_action(self, entry_id: int, action: str, values: dict[str, Any] | None = None) -> tuple[dict[str, Any] | None, str]:
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"还款记录 {entry_id} 不存在或已归档"
        if action == "核对逾期":
            updated, round_row, check, _ = recon.record_manual_check(
                _store(), entry_id, corrected_days=None)
            if updated is None:
                return None, f"还款记录 {entry_id} 不存在或已归档"
            message = self._overdue_message(updated, round_row)
            if updated.get("abnormal"):
                from app.services.data_flow import run_flow_for_action
                run_flow_for_action(self.MODULE, entry_id, "逾期中")
            return updated, message
        if action == "更正逾期天数":
            values = values or {}
            if str(values.get("逾期天数", "")).strip() == "":
                return None, "更正逾期天数必须提供新的「逾期天数」"
            new_days = parse_overdue_days(values.get("逾期天数"))
            updated, round_row, check, opened_new = recon.record_manual_check(
                _store(), entry_id, corrected_days=new_days,
                operator=str(values.get("经办人员") or "还款经办"))
            if updated is None:
                return None, f"还款记录 {entry_id} 不存在或已归档"
            if opened_new:
                prefix = f"已开立第{round_row['round_no']}轮核对依据并登记更正"
            else:
                prefix = f"已在第{round_row['round_no']}轮核对依据登记更正"
            return updated, (
                f"{prefix}：还款记录 {entry_id} 逾期天数更正为 {new_days} 天，"
                f"分类为「{check['category']}」，后继报表将采用该已确认结果"
            )
        result = super().run_action(entry_id, action)
        return result

    @staticmethod
    def _overdue_message(entry: dict[str, Any], round_row: dict[str, Any]) -> str:
        classified = classify_repayment(entry)
        round_no = round_row.get("round_no")
        if classified["is_overdue"]:
            return (
                f"还款记录标记为逾期中（第{round_no}轮核对依据，"
                f"逾期{classified['overdue_days']}天）"
            )
        return f"还款记录已核对（第{round_no}轮核对依据，逾期0天）"


def _store():
    import app.store as _sm
    return _sm.store
