"""以 Streamlit AppTest 模擬使用者操作網頁走完整個流程。"""
import re

from streamlit.testing.v1 import AppTest

from recruitment.config import ROOT


def click(at, label):
    next(b for b in at.button if b.label == label).click()
    at.run()
    assert not at.exception, at.exception
    return at


def case_of(at):
    value = at.query_params["case"]
    return value if isinstance(value, str) else value[0]


def gate(at):
    """目前關卡的標題（顯示在自訂 HTML 區塊中）。"""
    bodies = [e.proto.body for e in at.get("html")]
    return next(re.search(r"<h2>(.*?)</h2>", b).group(1) for b in bodies if 'class="turn' in b)


def fill_reasons(at, text="測試理由"):
    for t in at.text_input:
        if "必填" in t.label or "理由" in t.label:
            t.input(text)


def test_full_flow_in_browser_ui():
    import streamlit as st

    st.cache_resource.clear()
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    assert not at.exception
    click(at, "使用示範資料")
    assert gate(at) == "補充職缺資訊"
    at.text_input[0].input("需要 4 年以上")
    click(at, "送出回覆")
    assert "關卡 1" in gate(at)

    click(at, "送出決定")  # 沒填理由不可通過
    assert any("必須填寫理由" in e.value for e in at.error)
    fill_reasons(at)
    click(at, "送出決定")
    assert "關卡 2" in gate(at)

    radios = [r for r in at.radio if r.label == "是否邀請面試"]
    for r, v in zip(radios, ["邀請面試", "邀請面試", "不邀請"]):
        r.set_value(v)
    fill_reasons(at)
    click(at, "送出面試名單")
    fill_reasons(at)
    click(at, "送出題庫確認")
    assert gate(at) == "進行真人面試"

    click(at, "送出面試內容")  # 沒勾選同意不可繼續
    assert any("同意" in e.value for e in at.error)
    for c in at.checkbox:
        if "同意錄音" in c.label:
            c.check()
    click(at, "送出面試內容")
    assert "關卡 4" in gate(at)

    for r in at.radio:
        r.set_value("confirm")
    click(at, "送出確認結果")
    assert "關卡 5" in gate(at)
    fill_reasons(at)
    click(at, "送出覆核")
    assert gate(at) == "最終錄用決策"
    for r in at.radio:
        r.set_value("hold")
    fill_reasons(at)
    click(at, "送出最終決策")
    assert any("流程已完成" in s.value for s in at.success)
    st.cache_resource.clear()


def test_delete_case_needs_confirmation():
    import streamlit as st

    from recruitment.tools.store import list_cases, read_audit, verify_audit

    st.cache_resource.clear()
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    click(at, "使用示範資料")
    keep = case_of(at)
    click(at, "建立招募案")
    click(at, "使用示範資料")
    gone = case_of(at)

    assert next(b for b in at.button if b.label == "永久刪除").disabled  # 未勾選前不能按
    next(c for c in at.checkbox if "確定要刪除" in c.label).check()
    at.run()
    click(at, "永久刪除")

    assert [c["case_id"] for c in list_cases()] == [keep]  # 只刪除指定的案件
    assert any(gone in s.value for s in at.success)
    assert read_audit(gone)[-1]["event"] == "case_deleted"
    assert verify_audit()["ok"]
    st.cache_resource.clear()


def test_untrusted_text_is_escaped_and_report_exports(settings):
    """履歷、逐字稿與 LLM 輸出中的標記只能當文字顯示。"""
    from recruitment.demo import SimulatedReviewer, sample_case
    from recruitment.graph import RecruitmentSystem
    from ui import components as ui

    system, reviewer = RecruitmentSystem(settings), SimulatedReviewer()
    gate = system.start("demo-x", *sample_case())
    while gate:
        gate = system.resume("demo-x", reviewer.respond(gate))
    state = system.state("demo-x")
    system.close()
    bad = "<img src=x onerror=alert(1)>"
    art = state["artifacts"]
    art["jd:case"]["title"] = art["jd:case"]["competencies"][0]["name"] = bad
    art["record:C01"]["turns"][0]["text"] = bad
    art["evaluation:C01"]["scores"][0]["evidence"][0]["quote"] = bad
    art["screening:C01"]["gaps"] = art["screening:C01"]["security_flags"] = [bad]
    art["plan:C01"]["questions"][0]["question"] = bad
    decisions = {c: {"decision": "hold", "reason": bad} for c in ("C01", "C02")}
    pages = [
        ui.report_html("demo-x", state, decisions, "mock"), ui.chat(art["record:C01"]), ui.screening(art["screening:C01"]),
        ui.question(art["plan:C01"]["questions"][0], {}), ui.turn("HR", bad, bad),
    ]
    assert all("<img" not in p and "&lt;img" in p for p in pages)
    assert "林雅婷" not in pages[0]
