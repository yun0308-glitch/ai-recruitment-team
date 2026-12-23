"""案件頁的步驟列：已完成的步驟可以點開回顧 AI 做了什麼、人決定了什麼；進行中與之後的步驟不能點。"""
from streamlit.testing.v1 import AppTest

from recruitment.config import ROOT


def run_case(settings, case_id, stop_at=None):
    from recruitment.demo import SimulatedReviewer, sample_case
    from recruitment.graph import RecruitmentSystem

    system, reviewer = RecruitmentSystem(settings), SimulatedReviewer(sample="advisor")
    gate = system.start(case_id, *sample_case("advisor"))
    while gate and gate["gate"] != stop_at:
        gate = system.resume(case_id, reviewer.respond(gate))
    system.close()


def open_case(case_id):
    import streamlit as st

    st.cache_resource.clear()
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.query_params["page"], at.query_params["case"] = "case", case_id
    return at.run()


def test_every_finished_step_can_be_reviewed(settings):
    run_case(settings, "demo-advisor-review1")
    at = open_case("demo-advisor-review1")
    assert not at.exception
    for i in range(7):
        next(b for b in at.button if b.key == f"stepbtn-done-{i}").click().run()
        assert not at.exception, (i, at.exception)
        page = "".join(e.proto.body for e in at.get("html"))
        assert "人決定了什麼" in page, i


def test_current_and_future_steps_are_locked(settings):
    run_case(settings, "demo-advisor-review2", stop_at="gate_evaluation")
    at = open_case("demo-advisor-review2")
    keys = {b.key: b.disabled for b in at.button if str(b.key).startswith("stepbtn-")}
    assert keys["stepbtn-now-5"] and keys["stepbtn-todo-6"]  # 獨立評分時不能先點開看 AI 的分數
    assert not keys["stepbtn-done-4"]
