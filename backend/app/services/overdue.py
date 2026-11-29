"""逾期分类的共用依据。

还款核对（repayment）与贷后报表（report）原先各自写了一遍逾期判断：
- 还款核对在「核对逾期」动作里直接判断逾期天数是否大于 0；
- 报表在数据流里按还款记录状态是否等于「逾期中」统计逾期率。

两处判断口径在此收拢为同一套分类依据，现有口径不变：
逾期天数 > 0 即判为逾期，对应状态「逾期中」；逾期天数 <= 0 或无法解析时
判为正常，对应状态「已核对」。任何模块都不得再自行复制这段判断。
"""
from __future__ import annotations

from typing import Any

# 共用口径常量：两个模块都以这些值为准，避免各写一份字符串/阈值。
OVERDUE_STATUS = "逾期中"
NORMAL_STATUS = "已核对"
OVERDUE_LABEL = "逾期"
NORMAL_LABEL = "正常"


def parse_overdue_days(raw: Any) -> int:
    """把「逾期天数」字段解析为整数；无法解析时按 0 天处理（沿用原口径）。"""
    try:
        return int(raw)
    except (TypeError, ValueError):
        return 0


def is_overdue(overdue_days: Any) -> bool:
    """唯一的逾期判定入口：逾期天数 > 0 为逾期，其余为正常。"""
    return parse_overdue_days(overdue_days) > 0


def classify_overdue(overdue_days: Any) -> dict[str, Any]:
    """返回某笔还款在给定逾期天数下的分类结果。

    分类结果同时给出布尔标记、分类标签和对应状态，还款核对写状态、
    报表统计分子/分类明细都从这里取数，保证两边依据一致。
    """
    days = parse_overdue_days(overdue_days)
    overdue = days > 0
    return {
        "overdue_days": days,
        "is_overdue": overdue,
        "category": OVERDUE_LABEL if overdue else NORMAL_LABEL,
        "status": OVERDUE_STATUS if overdue else NORMAL_STATUS,
    }


def classify_repayment(entry: dict[str, Any]) -> dict[str, Any]:
    """对一条还款记录按共用依据分类，附带记录定位信息。"""
    result = classify_overdue(entry.get("逾期天数", 0))
    result["repayment_id"] = int(entry.get("id", 0))
    result["contract"] = entry.get("关联合同", "")
    return result
