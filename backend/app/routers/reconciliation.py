"""还款核对与报表核对依据的专用查询接口。

这些接口不改变通用资源路由的字段与操作入口，只提供轮次、时点记录、
报表依据快照和签认回执的复核能力。固定路径需在通用 /api/{module} 路由之前注册。
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.services import reconciliation as recon
from app.services.report import ReportService

router = APIRouter(prefix="/api", tags=["还款核对依据"])


@router.get("/repayment/rounds")
def list_rounds() -> dict[str, object]:
    """列出全部还款核对轮次及各轮分子/分母摘要。"""
    store = _store()
    rounds = []
    for row in store.rows(recon.ROUND_TABLE):
        summary = recon.round_summary(store, int(row["id"]))
        rounds.append({
            "round_id": row["id"],
            "round_no": row["round_no"],
            "active": row.get("active", False),
            "opened_at": row.get("opened_at"),
            "opened_by": row.get("opened_by"),
            "superseded_at": row.get("superseded_at"),
            "remark": row.get("remark"),
            **{k: v for k, v in summary.items() if k not in ("round_id", "round_no")},
        })
    return {"items": rounds, "total": len(rounds)}


@router.get("/repayment/rounds/current")
def current_round() -> dict[str, object]:
    """当前轮核对依据：经办可据此确认本轮数量是否包含某期还款。"""
    store = _store()
    current = recon.active_round(store)
    if current is None:
        return {"has_round": False, "items": [], "total": 0}
    checks = recon.round_checks(store, int(current["id"]))
    return {
        "has_round": True,
        "round_id": current["id"],
        "round_no": current["round_no"],
        "opened_at": current.get("opened_at"),
        "summary": recon.round_summary(store, int(current["id"])),
        "items": checks,
        "total": len(checks),
    }


@router.get("/repayment/{repayment_id}/checks")
def repayment_checks(repayment_id: int) -> dict[str, object]:
    """复核员续办前查询某笔还款实际使用过的各轮核对记录。"""
    store = _store()
    entry = store.find(recon.REPAYMENT_MODULE, repayment_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"还款记录 {repayment_id} 不存在或已归档")
    records = [
        row for row in store.rows(recon.CHECK_TABLE)
        if int(row.get("repayment_id", 0)) == repayment_id
    ]
    records.sort(key=lambda r: int(r.get("round_id", 0)))
    return {
        "repayment_id": repayment_id,
        "current_status": entry.get("status"),
        "current_overdue_days": entry.get("逾期天数"),
        "last_check_round_no": entry.get("last_check_round_no"),
        "last_check_category": entry.get("last_check_category"),
        "items": records,
        "total": len(records),
    }


@router.get("/reports/{report_id}/basis")
def report_basis(report_id: int) -> dict[str, object]:
    """查询报表采用的核对依据快照（分子、分母、逐笔分类明细同源）。"""
    detail = ReportService().basis_detail(report_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"报表 {report_id} 不存在或已归档")
    return detail


@router.get("/reports/receipts")
def list_receipts() -> dict[str, object]:
    """已签出报表的回执清单。"""
    store = _store()
    items = [
        {
            "receipt_no": row["receipt_no"],
            "basis_no": row["basis_no"],
            "report_id": row["report_id"],
            "round_no": row["round_no"],
            "sealed_at": row.get("sealed_at"),
            "total_count": row["total_count"],
            "overdue_count": row["overdue_count"],
            "overdue_rate": row["overdue_rate"],
        }
        for row in recon.list_receipts(store)
    ]
    return {"items": items, "total": len(items)}


@router.get("/reports/receipts/{receipt_no}")
def report_receipt(receipt_no: str) -> dict[str, object]:
    """凭原回执复核已签认报表当时采用的核对依据与逐笔分类。"""
    detail = ReportService().receipt_detail(receipt_no)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"回执 {receipt_no} 不存在")
    return detail


def _store():
    import app.store as _sm
    return _sm.store
