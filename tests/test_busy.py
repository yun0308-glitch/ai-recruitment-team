"""AI 還在處理時，畫面不可以顯示「流程已完成」。"""
import threading
import time

from streamlit.testing.v1 import AppTest

from recruitment.config import ROOT
from recruitment.demo import sample_case
from recruitment.graph import RecruitmentSystem
from recruitment.mock_llm import MockLLM


class SlowLLM(MockLLM):
    """每次呼叫多等一下，模擬真正 AI 的回應時間。"""

    def generate(self, *args, **kwargs):
        time.sleep(1.0)
        return super().generate(*args, **kwargs)


def test_case_page_shows_processing_not_finished(settings):
    import streamlit as st

    system = RecruitmentSystem(settings, SlowLLM())
    worker = threading.Thread(target=system.start, args=("demo-busy", *sample_case()))
    worker.start()
    try:
        deadline = time.time() + 20
        while not system.state("demo-busy") and time.time() < deadline:
            time.sleep(0.1)
        assert system.pending("demo-busy") is None  # 還沒停在任何關卡

        st.cache_resource.clear()
        at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
        at.query_params["page"] = "case"
        at.query_params["case"] = "demo-busy"
        at.run()
        assert not at.exception, at.exception
        assert any("AI 正在處理" in i.value for i in at.info)
        assert not any("流程已完成" in s.value for s in at.success)

        at.query_params["page"] = "home"
        at.run()
        assert not at.exception, at.exception
        assert any(h.value == "AI 處理中" for h in at.subheader)
    finally:
        worker.join(60)
        system.close()
        st.cache_resource.clear()

    done = RecruitmentSystem(settings)
    assert done.pending("demo-busy") is not None  # 跑完後停在下一個關卡，不是結束
    done.close()
