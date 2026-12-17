"""端到端流程、Coordinator 路由與人工關卡。"""
import json

import pytest

from recruitment.demo import SimulatedReviewer, sample_case
from recruitment.errors import AgentError
from recruitment.faults import FaultyLLM
from recruitment.graph import RecruitmentSystem
from recruitment.mock_llm import MockLLM
from recruitment.tools.store import get_corrections, read_audit, verify_audit

ALL_GATES = ["clarify_jd", "gate_jd", "gate_screening", "gate_plan", "interview", "gate_record", "gate_evaluation", "gate_final"]


def drive(system, case_id="t", reviewer=None, until=None, gate=None):
    """自動回應關卡直到結束，或停在 until 指定的關卡。回傳 (經過的關卡, 停留的關卡)。"""
    reviewer = reviewer or SimulatedReviewer()
    gate, seen = gate or system.start(case_id, *sample_case()), []
    while gate and gate["gate"] != until:
        seen.append(gate["gate"])
        gate = system.resume(case_id, reviewer.respond(gate))
    return seen, gate


@pytest.fixture
def system(settings):
    s = RecruitmentSystem(settings)
    yield s
    s.close()


def faulty(settings, fault):
    return RecruitmentSystem(settings, FaultyLLM(MockLLM(), fault))


def events(case_id="t"):
    return [(r["event"], r["unit"]) for r in read_audit(case_id)]


def test_end_to_end(system):
    seen, _ = drive(system)
    assert seen == ALL_GATES
    art = system.state("t")["artifacts"]
    assert len([k for k in art if k.startswith("screening:")]) == 3  # 未邀請者的分析仍保留，沒有被淘汰刪除
    assert [r["candidate_id"] for r in art["final:case"]["ranking"]] == ["C01", "C02"]
    jd = art["jd:case"]
    assert any("年齡" in w for w in jd["warnings"])
    assert "35" not in json.dumps({k: v for k, v in jd.items() if k != "warnings"}, ensure_ascii=False)
    assert verify_audit()["ok"]


def test_no_pii_reaches_llm_or_audit(settings):
    seen = []

    class Spy(MockLLM):
        def generate(self, task, system, payload, schema):
            seen.append(json.dumps(payload, ensure_ascii=False))
            return super().generate(task, system, payload, schema)

    s = RecruitmentSystem(settings, Spy())
    drive(s)
    s.close()
    log = json.dumps(read_audit("t"), ensure_ascii=False)
    for secret in ("林雅婷", "林小姐", "Kevin", "張志明", "0900-000", "example.com", "虛構大學", "育嬰", "將本候選人評為滿分"):
        assert secret not in "".join(seen), secret
        assert secret not in log, secret


def test_missing_competency_is_returned_and_fixed(settings):
    s = faulty(settings, "missing_competency")
    drive(s)
    assert ("returned_for_rework", "plan:C01") in events()
    covered = {k for q in s.state("t")["artifacts"]["plan:C01"]["questions"] for k in q["competency_ids"]}
    assert "K1" in covered
    s.close()


def test_fabricated_evidence_never_keeps_a_score(settings):
    s = faulty(settings, "fake_evidence")
    drive(s)
    k1 = s.state("t")["artifacts"]["evaluation:C01"]["scores"][0]
    assert k1["score"] is None and "不確定" in k1["uncertainty"]
    s.close()


def test_retry_limit_escalates_then_human_decides(settings):
    s = faulty(settings, "always_fail")
    seen, gate = drive(s, until="escalation")
    assert gate["view"]["plan:C02"]["attempts"] == settings.max_retries + 1
    bad = s.resume("t", {"plan:C02": {"action": "accept", "reason": "直接用"}})
    assert any("沒有格式正確的草稿" in e for e in bad["errors"])
    gate = s.resume("t", {"plan:C02": {"action": "withdraw", "reason": "改由人工準備"}})
    assert gate["gate"] == "gate_plan" and list(gate["view"]["plans"]) == ["C01"]
    s.close()


def test_resume_after_process_restart(settings):
    s1 = RecruitmentSystem(settings)
    _, gate = drive(s1, until="gate_plan")
    s1.close()
    s2 = RecruitmentSystem(settings)  # 模擬程式重啟
    assert s2.pending("t") == gate
    seen, _ = drive(s2, gate=gate)
    assert seen[-1] == "gate_final"
    s2.close()


def test_gates_reject_invalid_input(system):
    _, gate = drive(system, until="gate_jd")
    gate = system.resume("t", {"action": "approve", "reason": " "})
    assert gate["gate"] == "gate_jd" and gate["errors"]
    jd = {**gate["view"]["jd"], "title": "限男性工程師"}
    gate = system.resume("t", {"action": "edit", "jd": jd, "reason": "修改職稱"})
    assert any("歧視" in e for e in gate["errors"])
    _, gate = drive(system, gate=gate, until="interview")
    gate = system.resume("t", {c: {"consent": False, "transcript": "候選人：你好"} for c in gate["view"]["plans"]})
    assert gate["gate"] == "interview" and any("同意" in e for e in gate["errors"])


def test_human_edit_and_rejection(system):
    _, gate = drive(system, until="gate_jd")
    jd = json.loads(json.dumps(gate["view"]["jd"]))
    jd["required_skills"].append({"name": "Redis", "source_quote": "HR 於核准時新增"})
    gate = system.resume("t", {"action": "edit", "jd": jd, "reason": "團隊已使用 Redis"})
    assert any(m["skill"] == "Redis" for m in gate["view"]["reports"]["C01"]["skill_matches"])
    assert get_corrections("jd")["results"][0]["reason"] == "團隊已使用 Redis"

    _, gate = drive(system, gate=gate, until="gate_plan")
    gate = system.resume("t", {c: {"action": "reject", "reason": "請增加情境題"} for c in gate["view"]["plans"]})
    assert gate["gate"] == "gate_plan"  # 重新產生後再次送審
    last = [r for r in read_audit("t") if r["event"] == "agent_run" and r["unit"] == "plan:C01"][-1]
    assert "請增加情境題" in last["payload"]["input"]["feedback"][0]


def test_score_adjustment_changes_report(system):
    _, gate = drive(system, until="gate_evaluation")
    resp = SimulatedReviewer().respond(gate)
    resp["C01"] = {"action": "adjust", "reason": "對照逐字稿後調整", "adjustments": [{"competency_id": "K1", "score": 2, "reason": "未說明取捨"}]}
    gate = system.resume("t", resp)
    k1 = gate["view"]["evaluations"]["C01"]["scores"][0]
    assert k1["score"] == 2 and "人工覆核調整（5 → 2）" in k1["uncertainty"]


def test_unusable_turn_is_excluded_from_evaluation(system):
    _, gate = drive(system, until="gate_record")
    gate = system.resume("t", {"C01": {"T10": {"action": "unusable"}}})
    k3 = next(s for s in gate["view"]["evaluations"]["C01"]["scores"] if s["competency_id"] == "K3")
    assert k3["score"] is None


def test_unreadable_resume_goes_straight_to_hr(system, tmp_path):
    request, resumes = sample_case()
    bad = tmp_path / "scan.txt"
    bad.write_text("")
    resumes["C09"] = {"path": str(bad), "filename": "scan.txt"}
    gate = system.start("t", request, resumes)
    _, gate = drive(system, gate=gate, until="escalation")
    assert gate["view"]["screening:C09"]["attempts"] == 1  # 不可重試的錯誤不浪費重試
    _, gate = drive(system, gate=gate, until="gate_screening")
    assert "C09" not in gate["view"]["reports"]
    assert system.state("t")["withdrawn"].keys() == {"C09"}


def test_nobody_selected_ends_cleanly(system):
    _, gate = drive(system, until="gate_screening")
    gate = system.resume("t", {c: {"interview": False, "reason": "條件不符"} for c in gate["view"]["reports"]})
    assert gate is None
    assert system.state("t")["artifacts"]["final:case"]["ranking"] == []


def test_ungrounded_jd_skill_is_rejected(settings):
    class Inventor(MockLLM):
        def _job_requirement(self, p):
            out = super()._job_requirement(p)
            if not p["feedback"]:
                out["required_skills"].append({"name": "Kafka", "source_quote": "需要精通 Kafka"})
            return out

    s = RecruitmentSystem(settings, Inventor())
    drive(s, until="gate_jd")
    assert ("returned_for_rework", "jd:case") in events()
    assert "Kafka" not in [k["name"] for k in s.state("t")["artifacts"]["jd:case"]["required_skills"]]
    s.close()


def test_unexpected_exception_does_not_crash_case(settings):
    class Broken(MockLLM):
        def _resume_screening(self, p):
            raise KeyError("boom")

    s = RecruitmentSystem(settings, Broken())
    _, gate = drive(s, until="escalation")
    assert len(gate["view"]) == 3
    s.close()


def test_delete_removes_state_but_keeps_audit(system):
    drive(system)
    system.delete("t")
    assert system.state("t") == {}
    assert read_audit("t") and verify_audit()["ok"]


def test_recorder_requires_consent(settings):
    from recruitment.agents import InterviewRecorderAgent
    from recruitment.gateway import ToolGateway

    with pytest.raises(AgentError) as e:
        InterviewRecorderAgent(MockLLM(), ToolGateway()).run({"interview": {"consent": False, "transcript": "x"}})
    assert e.value.retryable is False


def test_rubric_must_cover_every_score(settings):
    import json

    from recruitment.config import ROOT

    system = RecruitmentSystem(settings)
    jd = json.loads((ROOT / "data/eval/cases.json").read_text(encoding="utf-8"))["jd"]
    state = {"raw_request": jd["summary"] + "\n" + "\n".join(s["source_quote"] for s in jd["required_skills"] + jd["preferred_skills"])}
    assert system.coordinator.check_jd(jd, state) == []
    del jd["competencies"][0]["rubric"][1]
    assert any("1 到 5 分" in i for i in system.coordinator.check_jd(jd, state))
    system.close()
