"""还款核对轮次与报表核对依据的端到端测试。

覆盖需求：
1. 逾期判断收拢为共用分类依据，还款核对与报表统计同口径；
2. 两笔场景还款（一期原登记逾期 8 天、一期 0 天），报表生成时把 8 天更正为 0 天；
3. 经办可确认本轮数量是否包含该期；签认后可按当时依据复算；
4. 同一报表分子、分母、分类明细基于同一轮依据，不混读核对前后状态；
5. 输入未变时重新生成的报表字段与逾期数值不变；已签认报表可凭回执复核；
6. 更正为 0 天的已确认核对结果可被后继有资格的报表生成采用；
7. 分类结果回写签认待办，复核员续办前能查到实际使用的还款核对；
8. 分子/分母按对应时点的记录计算。

每个场景函数只重载一次内存仓库，避免模块级服务单例与旧 store 引用混用。
"""
from __future__ import annotations

import importlib
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import app.seed as seed_mod
import app.store as store_mod
from app.services import reconciliation as recon
from app.services.overdue import classify_overdue, is_overdue


def _reload_store():
    importlib.reload(seed_mod)
    importlib.reload(store_mod)
    from app.store import store
    return store


class Checker:
    def __init__(self) -> None:
        self.passed = 0
        self.failed = 0
        self.errors: list[str] = []

    def check(self, condition: bool, msg: str) -> None:
        if condition:
            self.passed += 1
        else:
            self.failed += 1
            self.errors.append(msg)
            print(f"  FAIL: {msg}")


def scenario_shared_classifier(c: Checker) -> None:
    print("=== Test 0: 逾期判断共用同一分类依据 ===")
    c.check(is_overdue("8") is True, "共用口径：逾期天数8应判逾期")
    c.check(is_overdue("0") is False, "共用口径：逾期天数0应判正常")
    c.check(is_overdue("无法解析") is False, "共用口径：无法解析按0天处理")
    c8 = classify_overdue("8")
    c.check(c8["category"] == "逾期" and c8["status"] == "逾期中", "共用口径：8天分类为逾期/逾期中")
    c0 = classify_overdue("0")
    c.check(c0["category"] == "正常" and c0["status"] == "已核对", "共用口径：0天分类为正常/已核对")


def scenario_main(c: Checker) -> None:
    """两笔还款、8→0更正、两轮报表、重新生成、签认回执、复核全链路。"""
    print("=== Test 1-7: 两轮核对主场景 ===")
    store = _reload_store()
    from app.services import service_for
    repayment_svc = service_for("repayment")
    report_svc = service_for("report")

    scenario_8d = store.find("repayment", 9)
    scenario_0d = store.find("repayment", 10)
    c.check(scenario_8d is not None and scenario_8d["逾期天数"] == "8", "场景笔A初始登记逾期8天")
    c.check(scenario_0d is not None and scenario_0d["逾期天数"] == "0", "场景笔B逾期0天")

    # -- 首轮报表：8天计入分子，两笔均被本轮依据包含 --
    report1 = report_svc.generate_report(name="第一轮核对报表")
    basis1 = recon.find_basis_by_report(store, report1["id"])
    c.check(basis1 is not None and basis1["round_no"] == 1, "首次生成应开立第1轮核对依据")
    c.check(basis1["total_count"] == len(store.rows("repayment")),
            f"分母应等于时点还款笔数 (got {basis1['total_count']})")
    ids_in_round = {item["repayment_id"] for item in basis1["items"]}
    c.check(9 in ids_in_round and 10 in ids_in_round, "本轮依据应同时包含两笔场景还款")
    item9_r1 = next(i for i in basis1["items"] if i["repayment_id"] == 9)
    item10_r1 = next(i for i in basis1["items"] if i["repayment_id"] == 10)
    c.check(item9_r1["is_overdue"] is True and item9_r1["逾期天数"] == 8, "第1轮：8天期次分类为逾期")
    c.check(item10_r1["is_overdue"] is False, "第1轮：0天期次分类为正常")
    current = recon.active_round(store)
    current_checks = recon.round_checks(store, int(current["id"]))
    c.check(any(int(x["repayment_id"]) == 9 for x in current_checks), "经办可在当前轮查到8天期次已纳入")
    c.check(basis1["overdue_count"] == sum(1 for i in basis1["items"] if i["is_overdue"]),
            "分子应与分类明细中的逾期笔数一致")
    c.check(report1["逾期率"] == basis1["overdue_rate"], "报表逾期率字段必须取自同一轮依据")
    c.check(report1["total_count"] == basis1["total_count"], "报表分母回写与依据一致")

    # -- 报表生成期间更正 8→0：自动开立第2轮并回写待办 --
    updated, round2, check_row, opened_new = recon.record_manual_check(
        store, 9, corrected_days=0, operator="还款经办")
    c.check(opened_new is True, "对已有时点记录的期次更正应开立新一轮")
    c.check(int(round2["round_no"]) == 2, "应开立第2轮核对依据")
    c.check(updated["逾期天数"] == "0", "还款记录逾期天数应更正为0")
    c.check(updated["status"] == "已核对" and updated["abnormal"] is False,
          "更正后分类结果应回写还款待办：已核对/非异常")
    c.check(updated["pending"] is False, "更正确认后该笔不再处于待办")
    c.check(updated["last_check_round_no"] == 2, "待办应回写实际使用的核对轮次（第2轮）")
    c.check(updated["last_check_category"] == "正常", "待办应回写分类为正常")
    # 待办回写可经服务动作入口取得
    entry9 = repayment_svc.get_entry(9)
    c.check(entry9["last_check_round_no"] == 2 and entry9["last_checked_at"],
            "复核员续办前在还款记录上即可查实际使用的还款核对轮次")

    # -- 旧轮快照不可变 --
    item9_r1_after = next(i for i in basis1["items"] if i["repayment_id"] == 9)
    c.check(item9_r1_after["逾期天数"] == 8 and item9_r1_after["is_overdue"] is True,
          "第1轮报表依据快照必须保留8天逾期，不被后续更正污染")
    c.check(recon.round_summary(store, int(basis1["round_id"]))["overdue_count"]
            == basis1["overdue_count"], "第1轮分子在更正后保持不变")
    r2_checks = recon.round_checks(store, int(round2["id"]))
    c.check(len(r2_checks) == basis1["total_count"], "第2轮应结转全部期次的时点记录")
    r2_item9 = recon.find_check(store, int(round2["id"]), 9)
    c.check(r2_item9["is_overdue"] is False and r2_item9["逾期天数"] == 0,
          "第2轮：8天期次的已确认更正为0天/正常")
    checks9 = [x for x in store.rows(recon.CHECK_TABLE) if int(x["repayment_id"]) == 9]
    c.check(len({int(x["round_id"]) for x in checks9}) == 2, "8天期次应留有两轮核对记录")

    # -- 后继报表采用第2轮 --
    report2 = report_svc.generate_report(name="第二轮核对报表")
    basis2 = recon.find_basis_by_report(store, report2["id"])
    c.check(basis2["round_no"] == 2, "新报表应采用第2轮核对依据")
    item9_r2 = next(i for i in basis2["items"] if i["repayment_id"] == 9)
    c.check(item9_r2["is_overdue"] is False and item9_r2["逾期天数"] == 0,
          "后继报表分子必须排除已更正为0天的期次")
    c.check(basis2["overdue_count"] == basis1["overdue_count"] - 1,
          f"第2轮分子应比第1轮少1笔 ({basis1['overdue_count']} -> {basis2['overdue_count']})")
    c.check(basis2["total_count"] == basis1["total_count"], "两轮分母一致（输入期次未变）")
    c.check(report2["逾期率"] == basis2["overdue_rate"], "报表2逾期率与第2轮依据一致")

    # -- 输入未变重新生成：字段与数值稳定 --
    stable_fields_before = {f: report2[f] for f in report_svc.LIST_FIELDS}
    regen, regen_msg = report_svc.regenerate_report(report2["id"])
    c.check(regen is not None, f"重新生成应成功 (msg={regen_msg})")
    stable_fields_after = {f: regen[f] for f in report_svc.LIST_FIELDS}
    c.check(stable_fields_before == stable_fields_after,
          "输入未变时重新生成的报表原有字段与值必须保持一致")
    c.check(regen["overdue_count"] == basis2["overdue_count"], "重新生成后分子不变")
    c.check(regen["total_count"] == basis2["total_count"], "重新生成后分母不变")
    c.check("输入未变" in regen_msg, f"回执应提示输入未变 (msg={regen_msg})")
    basis2b = recon.find_basis_by_report(store, report2["id"])
    c.check(basis2b["id"] != basis2["id"] and basis2b["round_no"] == 2,
          "重新生成应留痕新依据但仍锚定同一轮")
    c.check(report_svc._stable_signature(basis2b) == report_svc._stable_signature(basis2),
          "两份依据的稳定签名（逐笔分类）一致")

    # -- 签认两轮并凭回执复核 --
    signed1, msg1 = report_svc.run_action(report1["id"], "签认报表")
    signed2, msg2 = report_svc.run_action(report2["id"], "签认报表")
    c.check(signed1 is not None and signed2 is not None, "两份报表签认应成功")
    sealed1 = recon.find_basis_by_report(store, report1["id"])
    sealed2 = recon.find_basis_by_report(store, report2["id"])
    receipt1, receipt2 = sealed1["receipt_no"], sealed2["receipt_no"]
    c.check(bool(receipt1) and bool(receipt2) and receipt1 != receipt2, "两轮报表应取得不同回执号")
    c.check(sealed1["frozen"] is True and sealed2["frozen"] is True, "签认后依据应冻结")
    blocked, block_msg = report_svc.regenerate_report(report1["id"])
    c.check(blocked is None and "冻结" in block_msg, f"已签认报表不得重新生成 (msg={block_msg})")
    rec1 = report_svc.receipt_detail(receipt1)
    rec2 = report_svc.receipt_detail(receipt2)
    rec1_item9 = next(i for i in rec1["items"] if i["repayment_id"] == 9)
    rec2_item9 = next(i for i in rec2["items"] if i["repayment_id"] == 9)
    c.check(rec1_item9["逾期天数"] == 8 and rec1_item9["is_overdue"] is True,
          "原轮回执复核：该期仍为8天逾期")
    c.check(rec2_item9["逾期天数"] == 0 and rec2_item9["is_overdue"] is False,
          "新轮回执复核：该期为0天正常")
    c.check(rec1["overdue_count"] == basis1["overdue_count"], "回执可复算原轮分子")
    c.check(rec2["overdue_count"] == basis2["overdue_count"], "回执可复算新一轮分子")
    c.check(rec1["total_count"] == rec2["total_count"], "两轮回执分母一致")
    detail1 = report_svc.basis_detail(report1["id"])
    c.check(detail1["has_basis"] and detail1["receipt_no"] == receipt1
            and len(detail1["items"]) == detail1["total_count"], "报表依据查询应含完整分类明细")

    # -- 签认后再更正：原回执不变，新报表采用第3轮 --
    before_receipt = report_svc.receipt_detail(receipt1)["overdue_count"]
    recon.record_manual_check(store, 3, corrected_days=0)  # 种子55天笔改0天
    c.check(report_svc.receipt_detail(receipt1)["overdue_count"] == before_receipt,
          "签认后任何更正都不得改变原回执分子")
    report3 = report_svc.generate_report(name="第三轮核对报表")
    basis3 = recon.find_basis_by_report(store, report3["id"])
    c.check(basis3["round_no"] == 3, "再次更正后新报表应采用第3轮")
    c.check(basis3["overdue_count"] == basis2["overdue_count"] - 1, "第3轮分子应再减1笔")
    detail3 = report_svc.basis_detail(report3["id"])
    detail_overdue = sum(1 for i in detail3["items"] if i["is_overdue"])
    c.check(detail3["overdue_count"] == detail_overdue
            and detail3["total_count"] == len(detail3["items"]),
          "分子、分母、分类明细必须来自同一份快照")


def scenario_service_actions(c: Checker) -> None:
    """还款核对动作：催收联动、参数校验、更正回执。"""
    print("=== Test 8: 服务动作与催收联动 ===")
    store = _reload_store()
    from app.services import service_for
    repayment_svc = service_for("repayment")

    collection_before = len(store.rows("collection"))
    entry, msg = repayment_svc.run_action(3, "核对逾期")  # 种子逾期55天
    c.check(entry is not None and entry["status"] == "逾期中", f"55天应核对为逾期中 (msg={msg})")
    c.check(len(store.rows("collection")) == collection_before + 1, "逾期核对仍应触发催收草稿")
    c.check(entry["last_check_round_no"] == 1, "首次人工核对应开立并锚定第1轮")
    col_before = len(store.rows("collection"))
    entry4, msg4 = repayment_svc.run_action(4, "核对逾期")  # 0天
    c.check(entry4["status"] == "已核对" and entry4["last_check_category"] == "正常",
          f"0天应核对为已核对 (msg={msg4})")
    c.check(len(store.rows("collection")) == col_before, "正常核对不应触发催收")

    # 更正动作（本轮已有时点记录 → 新轮）
    entry, msg = repayment_svc.run_action(
        9, "更正逾期天数", {"逾期天数": "0", "经办人员": "还款经办"})
    c.check(entry is not None and entry["逾期天数"] == "0" and entry["status"] == "已核对",
          f"服务动作「更正逾期天数」应生效 (msg={msg})")
    c.check("第2轮" in msg and "后继报表" in msg, f"动作回执应说明新轮与后继采用 (msg={msg})")
    missing, msg_missing = repayment_svc.run_action(9, "更正逾期天数", {})
    c.check(missing is None and "逾期天数" in msg_missing, "缺少逾期天数应被拒绝")
    not_found, _ = repayment_svc.run_action(999, "更正逾期天数", {"逾期天数": "1"})
    c.check(not_found is None, "不存在的还款记录应返回空")


def scenario_flow06(c: Checker) -> None:
    print("=== Test 9: Flow-06 联动报表共用轮次依据且不改写旧报表 ===")
    store = _reload_store()
    old_rates = {r["id"]: r["逾期率"] for r in store.rows("report")}
    from app.services.data_flow import flow_06_review_to_report
    result = flow_06_review_to_report(3)
    c.check(result is not None and result["new_report_id"] is not None, "Flow06应生成新报表")
    c.check(result["check_round_no"] == 1, "联动报表应锚定第1轮核对依据")
    for rid, rate in old_rates.items():
        c.check(store.find("report", rid)["逾期率"] == rate,
              f"联动生成不得改写既有报表 {rid} 的逾期率")
    linked = store.find("report", result["new_report_id"])
    c.check(linked["逾期率"] == result["overdue_rate"] and linked["check_round_no"] == 1,
          "联动报表字段与轮次依据一致")


def scenario_manual_signoff(c: Checker) -> None:
    print("=== Test 10: 手工登记报表（无依据）签认不阻断 ===")
    _reload_store()
    from app.services import service_for
    report_svc = service_for("report")
    # 种子报表 id=2 为手工登记、无核对依据
    blocked, block_msg = report_svc.regenerate_report(2)
    c.check(blocked is None and "手工登记" in block_msg, "手工报表不得按核对轮次重新生成")
    signed, msg = report_svc.run_action(2, "签认报表")
    c.check(signed is not None and signed["status"] == "已签认", f"手工报表签认应成功 (msg={msg})")
    c.check(report_svc.basis_detail(2)["has_basis"] is False, "手工报表应明确无核对依据")


def _run_tests():
    c = Checker()
    scenario_shared_classifier(c)
    scenario_main(c)
    scenario_service_actions(c)
    scenario_flow06(c)
    scenario_manual_signoff(c)
    print(f"\n{'='*50}")
    print(f"还款核对轮次与报表依据测试结果: {c.passed} 通过, {c.failed} 失败")
    if c.errors:
        for e in c.errors:
            print(f"  - {e}")
    return c


if __name__ == "__main__":
    c = _run_tests()
    sys.exit(1 if c.failed else 0)
