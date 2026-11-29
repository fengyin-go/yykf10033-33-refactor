"""报表统计领域服务。

报表的逾期率、分子分母和分类明细统一由 reconciliation 基于「当前轮还款核对依据」
的时点记录快照计算，不再直接读取还款记录当前状态，避免混读核对前后的状态。

保留原有报表字段（报表名称/统计周期/放款总额/还款总额/逾期率/坏账率/生成日期/备注说明）
和原有操作入口；额外的核对依据信息以扩展键承载，不影响既有列表与导出。
"""
from __future__ import annotations

import datetime as _dt
from typing import Any

from app.services import reconciliation as recon
from app.services.base import BaseModuleService


class ReportService(BaseModuleService):
    MODULE = "report"
    ENTITY = "报表"
    OPERATION_TERM = "签认报表"
    LIST_FIELDS = ["报表名称", "统计周期", "放款总额", "还款总额", "逾期率", "坏账率", "生成日期", "备注说明"]
    REQUIRED_FIELDS = ["报表名称", "统计周期", "放款总额"]
    STATUS_ORDER = ["草稿", "待签认", "已签认", "已发布"]
    ACTION_RULES = {
        "生成报表": "待签认",
        "重新生成": "待签认",
        "签认报表": "已签认",
        "补充说明": "草稿",
        "发布报表": "已发布",
    }
    NEGATIVE_ACTIONS = []

    # -- 核对依据驱动的报表生成 -------------------------------------------------
    def generate_report(self, *, name: str | None = None, remark: str = "") -> dict[str, Any]:
        """按当前轮核对依据生成一份待签认报表（分子/分母/明细同源快照）。"""
        store = _store()
        rows = store.rows(self.MODULE)
        report_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
        today = _dt.date.today().isoformat()
        report = {
            "id": report_id,
            "status": "草稿",
            "pending": True,
            "abnormal": False,
            "报表名称": name or f"还款核对统计报表-{today}",
            "统计周期": f"月度-{today[:7]}",
            "放款总额": "",
            "还款总额": "",
            "逾期率": "0%",
            "坏账率": "0%",
            "生成日期": today,
            "备注说明": remark or "依据当前轮还款核对依据生成",
        }
        rows.append(report)
        basis = recon.create_basis_for_report(store, report_id)
        assert basis is not None
        self._apply_basis(report, basis, today)
        report["status"] = "待签认"
        return report

    def regenerate_report(self, report_id: int) -> tuple[dict[str, Any] | None, str]:
        """输入未变时按当前轮依据重算；已签认/已发布报表禁止重算，只能凭回执复核。"""
        store = _store()
        report = store.find(self.MODULE, report_id)
        if report is None:
            return None, f"报表 {report_id} 不存在或已归档"
        if report.get("status") in ("已签认", "已发布"):
            return None, (
                f"报表 {report_id} 已{report.get('status')}，核对依据已冻结，"
                "不能重新生成；可凭回执按原轮依据复核"
            )
        previous_basis = recon.find_basis_by_report(store, report_id)
        if previous_basis is None:
            return None, (
                f"报表 {report_id} 为手工登记、未关联还款核对依据，"
                "不能按核对轮次重新生成；如需轮次口径请使用「生成报表」"
            )
        snapshot_before = self._stable_signature(previous_basis) if previous_basis else None
        basis = recon.create_basis_for_report(store, report_id)
        assert basis is not None
        self._apply_basis(report, basis, report.get("生成日期") or _dt.date.today().isoformat())
        report["status"] = "待签认"
        report["pending"] = True
        report["abnormal"] = False
        stable = snapshot_before is not None and snapshot_before == self._stable_signature(basis)
        if stable:
            message = (
                f"报表 {report_id} 已按第{basis['round_no']}轮核对依据重新生成；"
                "输入未变，字段与逾期数值与上一版一致"
            )
        else:
            message = (
                f"报表 {report_id} 已按第{basis['round_no']}轮核对依据重新生成，"
                "数值随本轮核对依据更新"
            )
        return report, message

    @staticmethod
    def _stable_signature(basis: dict[str, Any] | None) -> tuple[Any, ...]:
        if basis is None:
            return ()
        return (
            basis.get("total_count"),
            basis.get("overdue_count"),
            basis.get("overdue_rate"),
            tuple(
                (item["repayment_id"], item["逾期天数"], item["is_overdue"], item["category"])
                for item in basis.get("items", [])
            ),
        )

    @staticmethod
    def _apply_basis(report: dict[str, Any], basis: dict[str, Any], gen_date: str) -> None:
        """把同一轮快照算出的分子、分母、逾期率写回报表原字段，明细留在依据里。"""
        report["逾期率"] = basis["overdue_rate"]
        report["放款总额"] = str(basis["total_count"])
        report["还款总额"] = str(basis["repay_total"])
        report["生成日期"] = gen_date
        report["basis_id"] = basis["id"]
        report["basis_no"] = basis["basis_no"]
        report["check_round_id"] = basis["round_id"]
        report["check_round_no"] = basis["round_no"]
        report["overdue_count"] = basis["overdue_count"]
        report["total_count"] = basis["total_count"]
        report["basis_frozen"] = basis["frozen"]

    # -- 动作入口 ---------------------------------------------------------------
    def run_action(self, entry_id: int, action: str, values: dict[str, Any] | None = None) -> tuple[dict[str, Any] | None, str]:
        if action == "生成报表":
            values = values or {}
            report = self.generate_report(
                name=values.get("报表名称") or None,
                remark=values.get("备注说明") or "",
            )
            basis = recon.find_basis_by_report(_store(), report["id"])
            return report, (
                f"报表已生成并待签认，采用第{basis['round_no']}轮还款核对依据，"
                f"分母{basis['total_count']}笔、分子{basis['overdue_count']}笔、逾期率{basis['overdue_rate']}"
            )
        if action == "重新生成":
            return self.regenerate_report(entry_id)
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action == "签认报表":
            basis = recon.seal_basis(_store(), entry_id)
            if basis is None:
                # 手工登记、无核对依据的历史报表：沿用基类签认，不阻断原操作入口。
                result = super().run_action(entry_id, action)
                if result[0] is not None:
                    result[0]["basis_frozen"] = False
                return result[0], (result[1] + "（该报表无核对依据，为手工登记口径）")
            entry["status"] = "已签认"
            entry["pending"] = False
            entry["abnormal"] = False
            entry["basis_frozen"] = True
            entry["receipt_no"] = basis["receipt_no"]
            entry["sealed_at"] = basis["sealed_at"]
            return entry, (
                f"报表已签认，核对依据{basis['basis_no']}（第{basis['round_no']}轮）已冻结，"
                f"回执号 {basis['receipt_no']}，可凭回执复核"
            )
        return super().run_action(entry_id, action)

    # -- 复核查询 ---------------------------------------------------------------
    def basis_detail(self, report_id: int) -> dict[str, Any] | None:
        report = self.get_entry(report_id)
        if report is None:
            return None
        basis = recon.find_basis_by_report(_store(), report_id)
        if basis is None:
            return {
                "report_id": report_id,
                "has_basis": False,
                "message": "该报表为手工登记，未关联还款核对依据",
            }
        return {
            "has_basis": True,
            "report_id": report_id,
            "basis_id": basis["id"],
            "basis_no": basis["basis_no"],
            "round_id": basis["round_id"],
            "round_no": basis["round_no"],
            "basis_at": basis["basis_at"],
            "frozen": basis["frozen"],
            "sealed_at": basis.get("sealed_at"),
            "receipt_no": basis.get("receipt_no"),
            "total_count": basis["total_count"],
            "overdue_count": basis["overdue_count"],
            "normal_count": basis["normal_count"],
            "overdue_rate": basis["overdue_rate"],
            "items": basis["items"],
        }

    def receipt_detail(self, receipt_no: str) -> dict[str, Any] | None:
        basis = recon.get_receipt(_store(), receipt_no)
        if basis is None:
            return None
        report = self.get_entry(int(basis["report_id"]))
        return {
            "receipt_no": receipt_no,
            "basis_no": basis["basis_no"],
            "report_id": basis["report_id"],
            "report_name": report.get("报表名称") if report else "",
            "round_no": basis["round_no"],
            "sealed_at": basis["sealed_at"],
            "total_count": basis["total_count"],
            "overdue_count": basis["overdue_count"],
            "normal_count": basis["normal_count"],
            "overdue_rate": basis["overdue_rate"],
            "items": basis["items"],
        }


def _store():
    import app.store as _sm
    return _sm.store
