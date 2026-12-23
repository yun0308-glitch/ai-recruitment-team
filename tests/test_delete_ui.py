"""總覽頁可以刪除單一案件，也可以一次刪除多個；都要先勾選確認，並寫入稽核日誌。"""
from streamlit.testing.v1 import AppTest

from recruitment.config import ROOT
from recruitment.demo import sample_case
from recruitment.graph import RecruitmentSystem
from recruitment.tools.store import list_cases, read_audit, verify_audit


def make_cases(settings, ids):
    system = RecruitmentSystem(settings)
    for cid in ids:
        system.start(cid, *sample_case())
    system.close()


def home():
    import streamlit as st

    st.cache_resource.clear()
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.query_params["page"] = "home"
    return at.run()


def test_delete_one_case_from_overview(settings):
    make_cases(settings, ["demo-aaaa1111", "demo-bbbb2222"])
    at = home()
    assert not at.exception, at.exception
    assert not any(b.label == "永久刪除" for b in at.button)  # 還沒跳出視窗
    next(b for b in at.button if b.key == "del-home-demo-bbbb2222-open").click().run()
    box = next(c for c in at.checkbox if c.key == "del-home-demo-bbbb2222")
    go = next(b for b in at.button if b.key == "del-home-demo-bbbb2222-go")
    assert go.disabled  # 沒勾選前不能刪
    box.check().run()
    assert not next(b for b in at.button if b.key == "del-home-demo-bbbb2222-go").disabled
    next(b for b in at.button if b.key == "del-home-demo-bbbb2222-go").click().run()
    assert not at.exception, at.exception
    assert [c["case_id"] for c in list_cases()] == ["demo-aaaa1111"]
    assert read_audit("demo-bbbb2222")[-1]["event"] == "case_deleted"
    assert verify_audit()["ok"]
