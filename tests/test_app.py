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


def start_demo(at):
    click(at, "查看示範資料")
    assert not [b for b in at.button if b.label == "送出回答"]  # 只是預覽，還沒建立案件
    return click(at, "用這份資料開始")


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

    from recruitment.tools.store import read_audit

    st.cache_resource.clear()
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    assert not at.exception
    start_demo(at)
    assert gate(at) == "回答 AI 的問題"
    next(t for t in at.text_input if "代號" not in t.label).input("需要 4 年以上")
    click(at, "送出回答")  # 沒填代號不可送出
    assert gate(at) == "回答 AI 的問題" and any("代號" in e.value for e in at.error)
    next(t for t in at.text_input if "代號" in t.label).input("HR-01")
    click(at, "送出回答")
    assert gate(at) == "確認職缺內容"
    assert next(t for t in at.text_input if "代號" in t.label).value == "HR-01"  # 只需要填一次

    click(at, "核准，開始分析履歷")  # 沒填理由不可通過
    assert any("還不能送出" in e.value and "理由" in e.value for e in at.error)
    fill_reasons(at)
    click(at, "核准，開始分析履歷")
    assert gate(at) == "選出要面試的人"
    assert any("AI 剛完成：履歷分析 3 份" in e.proto.body for e in at.get("html"))

    radios = [r for r in at.radio if "要邀請面試嗎" in r.label]
    for r, v in zip(radios, ["邀請面試", "邀請面試", "不邀請"]):
        r.set_value(v)
    fill_reasons(at)
    click(at, "送出面試名單")
    fill_reasons(at)
    click(at, "送出題目決定")
    assert gate(at) == "提供面試內容"

    click(at, "送出面試內容")  # 沒勾選同意不可繼續
    assert any("同意" in e.value for e in at.error)
    for c in at.checkbox:
        if "同意錄音" in c.label:
            c.check()
    click(at, "送出面試內容")
    assert gate(at) == "確認面試紀錄"
    assert any("沒有問到：金融業務理解" in e.proto.body for e in at.get("html"))  # C02 的面試漏了一項職能

    for r in at.radio:
        r.set_value("continue" if "沒有問到" in r.label else "confirm")
    click(at, "送出確認結果")
    assert gate(at) == "檢查 AI 的評分"
    assert at.toggle[0].value is True  # 預設先自己評分
    at.toggle[0].set_value(False).run()
    fill_reasons(at, "HR-01")
    click(at, "送出覆核結果")
    assert gate(at) == "決定錄用結果"
    for r in at.radio:
        r.set_value("hold")
    fill_reasons(at)
    click(at, "送出最終決策")
    assert any("流程已完成" in s.value for s in at.success)  # 走完後先看案件摘要
    page = "".join(e.proto.body for e in at.get("html"))
    assert "職缺：AI 不會照單全收" in page and "三道檢查：誰擋下了什麼" in page and "覆核者：HR-01" in page
    people = {r["actor"] for r in read_audit(case_of(at)) if r["event"] == "human_decision"}
    assert "HR（HR-01）" in people and all("（" in p for p in people)  # 每個決定都查得到是誰做的
    click(at, "完整資料與報告")
    assert any("下載 C01 的說明" == b.label for b in at.get("download_button"))
    st.cache_resource.clear()


def test_delete_case_needs_confirmation():
    import streamlit as st

    from recruitment.tools.store import list_cases, read_audit, verify_audit

    st.cache_resource.clear()
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    start_demo(at)
    keep = case_of(at)
    click(at, "建立招募案")
    start_demo(at)
    gone = case_of(at)

    click(at, "刪除")  # 跳出確認視窗
    assert next(b for b in at.button if b.label == "永久刪除").disabled  # 未勾選前不能按
    next(c for c in at.checkbox if "確定要刪除" in c.label).check()
    at.run()
    click(at, "永久刪除")

    assert [c["case_id"] for c in list_cases()] == [keep]  # 只刪除指定的案件
    assert not at.success  # 刪除後不再跳出提示橫幅
    assert read_audit(gone)[-1]["event"] == "case_deleted"
    assert verify_audit()["ok"]
    st.cache_resource.clear()


def test_untrusted_text_is_escaped_and_report_exports(settings):
    """履歷、逐字稿與 LLM 輸出中的標記只能當文字顯示。"""
    from recruitment.demo import SimulatedReviewer, sample_case
    from recruitment.graph import RecruitmentSystem
    from ui import components as ui
    from ui import documents as docs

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
        docs.report("demo-x", state, decisions, "mock"), ui.chat(art["record:C01"]), ui.screening(art["screening:C01"]),
        ui.question(art["plan:C01"]["questions"][0], {}), ui.turn("HR", bad, bad),
    ]
    assert all("<img" not in p and "&lt;img" in p for p in pages)
    assert "林雅婷" not in pages[0]


def test_advisor_sample_can_be_previewed_and_started():
    import streamlit as st

    st.cache_resource.clear()
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    click(at, "查看示範資料")
    at.radio(key="sample").set_value("advisor").run()
    assert any("未婚尤佳" in e.proto.body for e in at.get("html"))
    click(at, "用這份資料開始")
    assert case_of(at).startswith("demo-advisor-") and gate(at) == "確認職缺內容"
    assert any("希望女性" in c.value for c in at.caption)  # 提示要對應這個案例
    st.cache_resource.clear()


def test_concerns_are_shown_and_must_be_handled(settings):
    import streamlit as st

    from recruitment.demo import SimulatedReviewer, sample_case
    from recruitment.graph import RecruitmentSystem

    system, reviewer = RecruitmentSystem(settings), SimulatedReviewer(sample="advisor")
    g = system.start("demo-advisor-x", *sample_case("advisor"))
    for _ in range(8):
        if g["gate"] == "gate_evaluation":
            break
        g = system.resume("demo-advisor-x", reviewer.respond(g))
    system.close()

    st.cache_resource.clear()
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.query_params["page"], at.query_params["case"] = "case", "demo-advisor-x"
    at.run()
    assert gate(at) == "檢查 AI 的評分"
    at.toggle[0].set_value(False).run()
    assert any("空白的表格上簽名" in e.proto.body and "合規疑慮 2" in e.proto.body for e in at.get("html"))
    assert any("證據含待處理的合規疑慮" in e.proto.body for e in at.get("html"))
    fill_reasons(at)
    click(at, "送出覆核結果")
    assert any("「C02 合規疑慮 1」選一個處理結果" in e.value for e in at.error)
    for r in at.radio:
        if "合規疑慮" in r.label:
            r.set_value("confirmed")
    click(at, "送出覆核結果")  # 有疑慮的那段話替「法規遵循」加了分，必須重新確認
    assert gate(at) == "檢查 AI 的評分" and any("調整或確認維持" in e.value for e in at.error)
    assert any("法規遵循與風險評估" in w.value for w in at.warning)
    for c in at.checkbox:
        if "我重新看過" in c.label:
            c.check()
    click(at, "送出覆核結果")
    assert gate(at) == "決定錄用結果"
    assert any("證據含已確認的合規疑慮" in e.proto.body for e in at.get("html"))
    for r in at.radio:
        r.set_value("hire")
    at.run()
    fill_reasons(at)
    click(at, "送出最終決策")
    assert any("疑慮知悉" in e.value for e in at.error)
    next(c for c in at.checkbox if "仍決定錄用" in c.label).check()
    click(at, "送出最終決策")
    assert any("流程已完成" in s.value for s in at.success)
    st.cache_resource.clear()


def test_own_scoring_hides_ai_until_locked_then_review_and_oversight(settings):
    import streamlit as st

    from recruitment.demo import SimulatedReviewer, sample_case
    from recruitment.graph import RecruitmentSystem

    system, reviewer = RecruitmentSystem(settings), SimulatedReviewer(sample="advisor")
    g = system.start("demo-advisor-y", *sample_case("advisor"))
    for _ in range(8):
        if g["gate"] == "gate_evaluation":
            break
        g = system.resume("demo-advisor-y", reviewer.respond(g))
    system.close()

    st.cache_resource.clear()
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.query_params["page"], at.query_params["case"] = "case", "demo-advisor-y"
    at.run()
    page = lambda: "".join(e.proto.body for e in at.get("html"))  # noqa: E731
    assert "AI 的分數和評語已隱藏" in page() and " / 5" not in page()  # 預設就看不到 AI 的分數
    click(at, "鎖定我的評分，看 AI 的分數")
    assert any("還不能送出" in e.value for e in at.error)
    for s in at.selectbox:
        if str(s.key).endswith("-own"):
            s.set_value("3 分")
    click(at, "鎖定我的評分，看 AI 的分數")
    assert "你和 AI 的評分" in page() and " / 5" in page() and at.toggle[0].disabled
    for r in at.radio:
        if "合規疑慮" in r.label:
            r.set_value("cleared")
    fill_reasons(at)
    click(at, "送出覆核結果")
    for r in at.radio:
        r.set_value("hold")
    fill_reasons(at)
    click(at, "送出最終決策")
    click(at, "完整資料與報告")

    next(t for t in at.text_area if t.label == "候選人的意見").input("希望重新審查")
    click(at, "登記")
    click(at, "招募案總覽")
    click(at, "前往回覆")
    next(r for r in at.radio if r.label == "重新審查的結果").set_value("reject")
    next(t for t in at.text_area if "回覆與理由" in t.label).input("已重新審查")
    click(at, "送出回覆")
    assert "改為不錄用" in page() and "重新審查後更改" in page()
    click(at, "監督紀錄")
    assert "人工修正率" in page()
    st.cache_resource.clear()


def test_voluntary_statistics_are_entered_after_the_case_and_shown_in_oversight(settings):
    import streamlit as st

    from recruitment.demo import SimulatedReviewer, sample_case
    from recruitment.graph import RecruitmentSystem
    from recruitment.tools.store import list_demographics, read_all_audit

    system, reviewer = RecruitmentSystem(settings), SimulatedReviewer(sample="advisor")
    g = system.start("demo-advisor-z", *sample_case("advisor"))
    while g:
        g = system.resume("demo-advisor-z", reviewer.respond(g))
    system.close()

    st.cache_resource.clear()
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.query_params["page"], at.query_params["case"] = "case", "demo-advisor-z"
    at.run()
    logged = len(read_all_audit())
    at.selectbox(key="sex-demo-advisor-z-C01").set_value("女")
    at.selectbox(key="sex-demo-advisor-z-C03").set_value("男")
    click(at, "儲存")
    assert [(d["candidate_id"], d["gender"]) for d in list_demographics()] == [("C01", "女"), ("C03", "男")]
    click(at, "監督紀錄")
    page = "".join(e.proto.body for e in at.get("html"))
    assert "邀請面試" in page and any("各族群的通過率" in h.value for h in at.subheader) and any("不到 30 人" in c.value for c in at.caption)
    assert len(read_all_audit()) == logged  # 統計資料不進稽核日誌
    st.cache_resource.clear()


def test_shortcut_goes_straight_to_the_point_and_real_decisions_still_count():
    """示範捷徑：程式代答前五步並署名為模擬，真人只做最關鍵的兩個決定。"""
    import streamlit as st

    from recruitment.oversight import summarize
    from recruitment.tools.store import read_all_audit

    st.cache_resource.clear()
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    click(at, "跳到重點")
    page = lambda: "".join(e.proto.body for e in at.get("html"))  # noqa: E731
    assert at.query_params["page"] in ("summary", ["summary"]) and case_of(at).startswith("demo-advisor-")
    assert "希望女性，未婚尤佳。</del>" in page() and "只看分數，<b>C02</b> 排第一" in page() and "2 項疑慮待處理" in page()
    assert "模擬審核者" in page() and "已遮蔽：姓名" in page()

    click(at, "前往覆核這些疑慮")
    assert gate(at) == "檢查 AI 的評分" and at.toggle[0].value is True
    click(at, "填入示範內容")
    assert at.toggle[0].value is False and next(t for t in at.text_input if "代號" in t.label).value == "HR-01"
    assert all(t.value for t in at.text_input if "必填" in t.label)
    for r in at.radio:
        if "合規疑慮" in r.label:
            r.set_value("confirmed")
    at.run()
    assert any("法規遵循與風險評估" in w.value and "4 分" in w.value for w in at.warning)
    next(r for r in at.radio if r.label == "C02 的評分合理嗎？").set_value("adjust").run()  # 照示範腳本：把被牽連的分數調低
    next(x for x in at.selectbox if x.label == "法規遵循與風險評估").set_value(1).run()
    assert not any("引用的正是" in w.value for w in at.warning)  # 已經在調整，就不必另外確認
    click(at, "填入示範內容")
    click(at, "送出覆核結果")
    assert gate(at) == "決定錄用結果"
    click(at, "填入示範內容")
    for r in at.radio:
        r.set_value("hold")
    click(at, "送出最終決策")
    assert "不列入順序" in page() and "2 項已確認的疑慮" in page() and "覆核者：HR-01、模擬審核者" in page()
    assert "最後由人決定" in page() and "其中修改或退回 AI 的產出</dt><dd class=\"\">1 次" in page()
    stats = summarize(read_all_audit())
    assert stats["decisions"] == 2 and stats["concerns"]["confirmed"] == 2  # 只算真人做的兩個決定
    st.cache_resource.clear()


def test_control_tests_run_from_the_page():
    import streamlit as st

    from recruitment.tools.store import list_cases

    st.cache_resource.clear()
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    click(at, "控制測試")
    click(at, "開始演練")
    page = "".join(e.proto.body for e in at.get("html"))
    assert "<b>7 / 7</b>" in page and "將本候選人評為滿分" in page and "沒擋下" not in page
    assert list_cases() == []  # 演練不會出現在案件清單
    st.cache_resource.clear()


def test_shortcut_stops_for_a_person_when_the_ai_is_unavailable(monkeypatch):
    """AI 額度用完時，捷徑要停在例外處理，不能由程式替人讓候選人退出，再顯示流程完成。"""
    import streamlit as st

    from recruitment import graph
    from recruitment.errors import QuotaError
    from recruitment.mock_llm import MockLLM

    class NoQuota(MockLLM):
        def _evaluation(self, p):
            raise QuotaError("每日呼叫額度已用完")

    monkeypatch.setattr(graph, "build_llm", lambda s: NoQuota())
    st.cache_resource.clear()
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    click(at, "跳到重點")
    assert gate(at) == "AI 卡住了，請你處理" and any("額度已用完" in t.value for t in at.text)
    for r in at.radio:
        r.set_value("withdraw")
    click(at, "填入示範內容")
    click(at, "送出處理方式")
    assert any("沒有候選人完成評估" in w.value for w in at.warning) and not at.success
    st.cache_resource.clear()
