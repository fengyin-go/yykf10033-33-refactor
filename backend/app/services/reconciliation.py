"""还款核对轮次与报表核对依据的归档逻辑。

设计要点（对应业务约定）：

1. 每一轮「还款核对依据」（repayment_check_round）在首次需要时开立，
   开立时点把当时全部还款记录按 app.services.overdue 的共用口径分类，
   逐笔固化为时点记录（repayment_check）。
2. 报表生成只读取「当前轮」的时点记录计算分子、分母和分类明细，
   并把同一批记录快照进报表自己的核对依据（report_basis）。同一份报表的
   分子、分母、分类明细因此永远来自同一轮核对依据，不会混读核对前后的状态。
3. 还款经办对已有时点记录的期次做逾期更正时，自动开立下一轮并把更正后的
   已确认结果写入新轮；后继报表生成采用新轮，旧轮及其报表依据保持不变，
   已签认报表仍可凭原回执按当时依据复算。
4. 签认时为核对依据加盖回执（receipt_no）并冻结，已签出的报表可凭回执复核。
"""
from __future__ import annotations

import datetime as _dt
from typing import Any

from app.services.overdue import classify_repayment

REPAYMENT_MODULE = "repayment"
ROUND_TABLE = "repayment_check_round"
CHECK_TABLE = "repayment_check"
BASIS_TABLE = "report_basis"

# 时点记录来源
SOURCE_REPORT_SNAPSHOT = "报表生成时点记录"
SOURCE_MANUAL_CHECK = "还款核对"
SOURCE_CORRECTION = "逾期更正"


def _now() -> str:
    return _dt.datetime.now().isoformat(timespec="seconds")


def _next_id(store, table: str) -> int:
    rows = store.rows(table)
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


def _rounds(store):
    return store.rows(ROUND_TABLE)


def _checks(store):
    return store.rows(CHECK_TABLE)


def _bases(store):
    return store.rows(BASIS_TABLE)


def active_round(store) -> dict[str, Any] | None:
    """返回当前启用中的核对轮次；从未开立过时返回 None。"""
    for row in reversed(_rounds(store)):
        if row.get("active"):
            return row
    return None


def get_round(store, round_id: int) -> dict[str, Any] | None:
    for row in _rounds(store):
        if int(row.get("id", 0)) == round_id:
            return row
    return None


def _round_no(store, round_id: int) -> int:
    round_row = get_round(store, round_id)
    return int(round_row["round_no"]) if round_row else 0


def open_round(store, opened_by: str) -> dict[str, Any]:
    """开立新一轮核对依据：停用旧轮、把旧轮时点记录结转后重新固化当前状态。"""
    previous = active_round(store)
    if previous is not None:
        previous["active"] = False
        previous["superseded_at"] = _now()
    round_no = max((int(r.get("round_no", 0)) for r in _rounds(store)), default=0) + 1
    round_row = {
        "id": _next_id(store, ROUND_TABLE),
        "round_no": round_no,
        "opened_at": _now(),
        "opened_by": opened_by,
        "active": True,
        "superseded_at": None,
        "remark": f"第{round_no}轮还款核对依据" if opened_by != SOURCE_CORRECTION
        else f"第{round_no}轮还款核对依据（逾期更正开立）",
    }
    _rounds(store).append(round_row)
    if previous is not None:
        # 结转旧轮的逐笔记录，保证每一轮都有完整的时点分类，再用当前还款状态覆盖。
        for old in list(_checks(store)):
            if int(old.get("round_id", 0)) != int(previous["id"]):
                continue
            carried = dict(old)
            carried["id"] = _next_id(store, CHECK_TABLE)
            carried["round_id"] = round_row["id"]
            carried["remark"] = f"由第{previous['round_no']}轮结转"
            _checks(store).append(carried)
    # 以开立时点的真实还款记录刷新分类（新增期次/已更正期次都在此体现）。
    known = {
        int(c["repayment_id"])
        for c in _checks(store) if int(c.get("round_id", 0)) == int(round_row["id"])
    }
    for repayment in store.rows(REPAYMENT_MODULE):
        rid = int(repayment.get("id", 0))
        classified = classify_repayment(repayment)
        if rid in known:
            for check in _checks(store):
                if int(check.get("round_id", 0)) == int(round_row["id"]) and \
                        int(check.get("repayment_id", 0)) == rid:
                    check.update({
                        "关联合同": classified["contract"],
                        "逾期天数": classified["overdue_days"],
                        "is_overdue": classified["is_overdue"],
                        "category": classified["category"],
                        "status": classified["status"],
                        "checked_at": _now(),
                    })
                    break
        else:
            _checks(store).append({
                "id": _next_id(store, CHECK_TABLE),
                "round_id": round_row["id"],
                "repayment_id": rid,
                "关联合同": classified["contract"],
                "逾期天数": classified["overdue_days"],
                "is_overdue": classified["is_overdue"],
                "category": classified["category"],
                "status": classified["status"],
                "source": SOURCE_REPORT_SNAPSHOT,
                "operator": "系统时点归档",
                "checked_at": _now(),
                "remark": f"第{round_no}轮开立时点记录",
            })
    return round_row


def ensure_round(store, opened_by: str) -> dict[str, Any]:
    """确保存在当前轮：报表生成/人工核对首次发生时自动开立第 1 轮。"""
    current = active_round(store)
    if current is None:
        current = open_round(store, opened_by)
    return current


def find_check(store, round_id: int, repayment_id: int) -> dict[str, Any] | None:
    for row in _checks(store):
        if int(row.get("round_id", 0)) == round_id and \
                int(row.get("repayment_id", 0)) == repayment_id:
            return row
    return None


def round_checks(store, round_id: int) -> list[dict[str, Any]]:
    return [
        row for row in _checks(store)
        if int(row.get("round_id", 0)) == round_id
    ]


def _materialize_missing(store, round_row: dict[str, Any]) -> None:
    """轮次开立后新增的还款期次，在本轮首次被报表采用时补登时点记录。"""
    round_id = int(round_row["id"])
    existing = {
        int(c["repayment_id"]) for c in round_checks(store, round_id)
    }
    for repayment in store.rows(REPAYMENT_MODULE):
        rid = int(repayment.get("id", 0))
        if rid in existing:
            continue
        classified = classify_repayment(repayment)
        _checks(store).append({
            "id": _next_id(store, CHECK_TABLE),
            "round_id": round_id,
            "repayment_id": rid,
            "关联合同": classified["contract"],
            "逾期天数": classified["overdue_days"],
            "is_overdue": classified["is_overdue"],
            "category": classified["category"],
            "status": classified["status"],
            "source": SOURCE_REPORT_SNAPSHOT,
            "operator": "系统时点归档",
            "checked_at": _now(),
            "remark": f"第{round_row['round_no']}轮补登时点记录",
        })


def round_summary(store, round_id: int) -> dict[str, Any]:
    checks = round_checks(store, round_id)
    total = len(checks)
    overdue = sum(1 for c in checks if c.get("is_overdue"))
    rate = f"{(overdue / total * 100):.1f}%" if total else "0%"
    return {
        "round_id": round_id,
        "round_no": _round_no(store, round_id),
        "total_count": total,
        "overdue_count": overdue,
        "normal_count": total - overdue,
        "overdue_rate": rate,
    }


def record_manual_check(
    store,
    repayment_id: int,
    *,
    corrected_days: int | None = None,
    operator: str = "风控专员",
    force_new_round: bool = False,
) -> tuple[dict[str, Any] | None, dict[str, Any], dict[str, Any], bool]:
    """登记一次人工还款核对/逾期更正，回写还款待办并返回（还款记录, 轮次, 时点记录, 是否新开轮）。

    - corrected_days 为 None 时按还款记录当前逾期天数核对；
    - 传入 corrected_days 时为「逾期更正」，若本轮已存在该期次的时点记录，
      自动开立下一轮，保证更正后的已确认结果只被后继报表采用。
    """
    entry = store.find(REPAYMENT_MODULE, repayment_id)
    if entry is None:
        return None, {}, {}, False
    is_correction = corrected_days is not None
    current = ensure_round(store, SOURCE_CORRECTION if is_correction else SOURCE_MANUAL_CHECK)
    opened_new = False
    if is_correction and (force_new_round or find_check(store, int(current["id"]), repayment_id) is not None):
        current = open_round(store, SOURCE_CORRECTION)
        opened_new = True
    if is_correction:
        entry["逾期天数"] = str(int(corrected_days))  # type: ignore[arg-type]
    classified = classify_repayment(entry)
    check = find_check(store, int(current["id"]), repayment_id)
    payload = {
        "关联合同": classified["contract"],
        "逾期天数": classified["overdue_days"],
        "is_overdue": classified["is_overdue"],
        "category": classified["category"],
        "status": classified["status"],
        "source": SOURCE_CORRECTION if is_correction else SOURCE_MANUAL_CHECK,
        "operator": operator,
        "checked_at": _now(),
        "remark": "逾期天数更正后确认" if is_correction else "人工核对逾期确认",
    }
    if check is None:
        check = {"id": _next_id(store, CHECK_TABLE),
                 "round_id": int(current["id"]), "repayment_id": repayment_id}
        _checks(store).append(check)
    check.update(payload)
    # 分类结果回写到签认待办（还款记录本身），复核员续办前即可看到实际使用的核对轮次。
    entry["status"] = classified["status"]
    entry["pending"] = False
    entry["abnormal"] = classified["is_overdue"]
    entry["last_check_round_id"] = int(current["id"])
    entry["last_check_round_no"] = int(current["round_no"])
    entry["last_check_category"] = classified["category"]
    entry["last_checked_at"] = _now()
    return entry, current, check, opened_new


def create_basis_for_report(store, report_id: int) -> dict[str, Any] | None:
    """按当前轮核对依据为报表生成不可变快照依据，并把引用回写到报表记录。"""
    report = store.find("report", report_id)
    if report is None:
        return None
    current = ensure_round(store, "报表生成")
    _materialize_missing(store, current)
    round_id = int(current["id"])
    checks = round_checks(store, round_id)
    items = [
        {
            "repayment_id": int(c["repayment_id"]),
            "关联合同": c.get("关联合同", ""),
            "逾期天数": c.get("逾期天数", 0),
            "is_overdue": bool(c.get("is_overdue")),
            "category": c.get("category", ""),
            "status": c.get("status", ""),
            "source": c.get("source", ""),
            "checked_at": c.get("checked_at", ""),
        }
        for c in checks
    ]
    total = len(items)
    overdue = sum(1 for item in items if item["is_overdue"])
    rate = f"{(overdue / total * 100):.1f}%" if total else "0%"
    repay_total = sum(
        float(store.find(REPAYMENT_MODULE, item["repayment_id"]).get("应还金额", 0) or 0)
        for item in items
        if store.find(REPAYMENT_MODULE, item["repayment_id"]) is not None
    )
    basis = {
        "id": _next_id(store, BASIS_TABLE),
        "basis_no": f"RB-{_dt.date.today().isoformat().replace('-', '')}-"
                    f"{_next_id(store, BASIS_TABLE):03d}",
        "report_id": report_id,
        "round_id": round_id,
        "round_no": int(current["round_no"]),
        "basis_at": _now(),
        "frozen": False,
        "sealed_at": None,
        "receipt_no": None,
        "total_count": total,
        "overdue_count": overdue,
        "normal_count": total - overdue,
        "overdue_rate": rate,
        "repay_total": repay_total,
        "items": items,
    }
    _bases(store).append(basis)
    # 报表记录回写核对依据引用（不改变原有报表字段与操作入口）。
    report["basis_id"] = basis["id"]
    report["basis_no"] = basis["basis_no"]
    report["check_round_id"] = round_id
    report["check_round_no"] = int(current["round_no"])
    report["overdue_count"] = overdue
    report["total_count"] = total
    report["basis_frozen"] = False
    return basis


def get_basis(store, basis_id: int) -> dict[str, Any] | None:
    for row in _bases(store):
        if int(row.get("id", 0)) == basis_id:
            return row
    return None


def find_basis_by_report(store, report_id: int) -> dict[str, Any] | None:
    for row in reversed(_bases(store)):
        if int(row.get("report_id", 0)) == report_id:
            return row
    return None


def seal_basis(store, report_id: int) -> dict[str, Any] | None:
    """签认时冻结报表采用的核对依据并签发回执；同一报表重复签认沿用原回执。"""
    report = store.find("report", report_id)
    if report is None:
        return None
    basis = find_basis_by_report(store, report_id)
    if basis is None:
        return None
    if basis.get("receipt_no"):
        return basis
    basis["frozen"] = True
    basis["sealed_at"] = _now()
    seq = sum(1 for b in _bases(store) if b.get("receipt_no")) + 1
    basis["receipt_no"] = f"RC-{_dt.date.today().isoformat().replace('-', '')}-{seq:03d}"
    report["basis_frozen"] = True
    report["receipt_no"] = basis["receipt_no"]
    report["sealed_at"] = basis["sealed_at"]
    return basis


def get_receipt(store, receipt_no: str) -> dict[str, Any] | None:
    for row in _bases(store):
        if row.get("receipt_no") == receipt_no:
            return row
    return None


def list_receipts(store) -> list[dict[str, Any]]:
    return [row for row in _bases(store) if row.get("receipt_no")]
