"""示範快填：每一步只按「填入示範內容」再送出，就能走完整個流程，不必自己填任何欄位或選項。"""
from streamlit.testing.v1 import AppTest

from recruitment.config import ROOT


def press(at, label):
    next(b for b in at.button if b.label == label).click()
    at.run()
    assert not at.exception, at.exception


def test_demo_fill_completes_every_step():
    import streamlit as st

    from recruitment.tools.store import read_audit

    st.cache_resource.clear()
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    press(at, "查看示範資料")
    next(r for r in at.radio if r.key == "sample").set_value("advisor").run()
    press(at, "用這份資料開始")
    for _ in range(12):
        if at.query_params.get("page") in ("summary", ["summary"]):
            break
        press(at, "填入示範內容")
        go = [b for b in at.button if str(b.key).endswith("-go") and not str(b.key).startswith(("del", "bulk"))]
        assert go, "找不到送出按鈕"
        go[0].click().run()
        assert not at.exception, at.exception
        assert not at.error, [e.value for e in at.error]  # 快填後不應該有漏填
    assert at.query_params.get("page") in ("summary", ["summary"])
    case = at.query_params["case"]
    case = case if isinstance(case, str) else case[0]
    gates = {r["unit"] for r in read_audit(case) if r["event"] == "human_decision"}
    assert {"gate_jd", "gate_screening", "gate_plan", "gate_record", "gate_evaluation", "gate_final"} <= gates, gates
