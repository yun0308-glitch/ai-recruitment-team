"""Coordinator Agent：檢查產出、決定下一步、打回重做或轉交 HR、彙整報告。

路由與檢查以規則為主；只有「評語是否與證據矛盾」這類內容品質問題才呼叫 LLM。
Coordinator 只退件或標記，不改寫其他 Agent 的分析。
"""
from __future__ import annotations

import re
from typing import Any

from .agents.evaluation import concern_items, evidence_items
from .errors import AgentError
from .gateway import ToolGateway
from .llm import LLM
from .schemas import QualityVerdict

NAME = "coordinator"
ABSTRACT = re.compile(r"潛力|態度|人格|個性|文化契合|氣質|potential|culture\s*fit|attitude", re.I)
MAX_CLARIFY_ROUNDS = 2
JD = "jd:case"

# 產出種類 -> 負責的 Agent
AGENT_OF = {
    "jd": "job_requirement",
    "screening": "resume_screening",
    "plan": "interview_planner",
    "record": "interview_recorder",
    "evaluation": "evaluation",
}


def active(state: dict[str, Any]) -> list[str]:
    return [c for c in state.get("resumes", {}) if c not in state.get("withdrawn", {})]


def interviewees(state: dict[str, Any]) -> list[str]:
    return [c for c in active(state) if c in state.get("selected", [])]


def coverage(state: dict[str, Any], cid: str) -> dict[str, list[str]]:
    """面試實際問到了什麼：題庫中沒問到的題目，以及完全沒有可用回答的職能。

    在評分之前就讓面試官知道，還來得及補問；否則只會在評分時看到「證據不足」。
    """
    art = state["artifacts"]
    record, skip = art[f"record:{cid}"], set(art[f"record:{cid}"]["unusable_turn_ids"])
    said = {t["id"] for t in record["turns"] if t["speaker"] == "candidate" and t["id"] not in skip}
    answered = [p for p in record["pairs"] if said & set(p["answer_turn_ids"])]
    asked = {p["question_id"] for p in answered}
    covered = {k for p in answered for k in p["competency_ids"]}
    return {
        "unasked": [q["id"] for q in art[f"plan:{cid}"]["questions"] if q["id"] not in asked],
        "uncovered": [c["id"] for c in art[JD]["competencies"] if c["id"] not in covered],
    }


# ── 路由（純函式，方便測試） ───────────────────────────────────────────
def next_steps(state: dict[str, Any]) -> list[tuple[str, str]]:
    """回傳 [(節點, 單位)]；多筆代表平行派工。"""
    art, ok = state.get("artifacts", {}), state.get("approved", {})
    if state.get("aborted"):
        return [("end", "")]
    if state.get("open_issues"):
        return [("escalation", "")]
    if JD not in art:
        return [("job_requirement", JD)]
    if JD not in ok:
        rounds = len({c["round"] for c in state.get("clarifications", [])})
        if art[JD]["clarification_questions"] and rounds < MAX_CLARIFY_ROUNDS:
            return [("clarify_jd", "")]
        return [("gate_jd", "")]

    def todo(kind: str, people: list[str]) -> list[tuple[str, str]]:
        return [(AGENT_OF[kind], f"{kind}:{c}") for c in people if f"{kind}:{c}" not in art]

    def waiting(kind: str, people: list[str]) -> bool:
        return any(f"{kind}:{c}" not in ok for c in people)

    if steps := todo("screening", active(state)):
        return steps
    if "screening" not in ok:
        return [("gate_screening", "")]
    people = interviewees(state)
    if steps := todo("plan", people):
        return steps
    if waiting("plan", people):
        return [("gate_plan", "")]
    if any(c not in state.get("interviews", {}) for c in people):
        return [("interview", "")]
    if steps := todo("record", people):
        return steps
    if waiting("record", people):
        return [("gate_record", "")]
    if steps := todo("evaluation", people):
        return steps
    if waiting("evaluation", people):
        return [("gate_evaluation", "")]
    if "final:case" not in art:
        return [("compile_report", "")]
    if "final:case" not in ok:
        return [("gate_final", "")] if people else [("end", "")]
    return [("end", "")]


def build_task(state: dict[str, Any], unit: str) -> dict[str, Any]:
    """Agent 間的 context passing：只給該 Agent 完成任務所需的欄位。"""
    kind, cid = unit.split(":")
    art = state.get("artifacts", {})
    task: dict[str, Any] = {"feedback": state.get("feedback", {}).get(unit, [])}
    if kind == "jd":
        clar = [{k: c[k] for k in ("question", "answer")} for c in state.get("clarifications", [])]
        return {**task, "raw_request": state["raw_request"], "clarifications": clar}
    task |= {"candidate_id": cid, "jd": art[JD]}
    if kind == "screening":
        task["resume_path"] = state["resumes"][cid]["path"]
    elif kind == "plan":
        task["screening"] = art[f"screening:{cid}"]
    elif kind == "record":
        task |= {"plan": art[f"plan:{cid}"], "interview": state["interviews"][cid]}
    elif kind == "evaluation":
        task |= {
            "plan": art[f"plan:{cid}"],
            "record": art[f"record:{cid}"],
            "resume_text": state["contexts"][f"screening:{cid}"]["resume_text"],
        }
    return task


class Coordinator:
    def __init__(self, llm: LLM, gateway: ToolGateway, max_retries: int = 2):
        self.llm = llm
        self.gateway = gateway
        self.max_retries = max_retries

    def tool(self, name: str, **args: Any) -> dict[str, Any]:
        return self.gateway.call(NAME, name, **args)

    def audit(self, state: dict[str, Any], event: str, unit: str = "", **payload: Any) -> None:
        self.tool("write_audit", case_id=state["case_id"], actor=NAME, event=event, unit=unit, payload=payload)

    # ── 內容檢查：每種產出各自的完整性規則 ─────────────────────────────
    def _missing_quotes(self, items: list[tuple[str, str, str]]) -> list[str]:
        payload = [{"label": a, "source": b, "quote": c} for a, b, c in items]
        return self.tool("check_quotes", items=payload)["missing"] if payload else []

    def check_jd(self, d: dict[str, Any], state: dict[str, Any], human_edited: bool = False) -> list[str]:
        issues = []
        total = sum(c["weight"] for c in d["competencies"])
        if abs(total - 1) > 0.02:
            issues.append(f"職能權重總和應為 1，目前為 {total:.2f}")
        ids = [c["id"] for c in d["competencies"]]
        if len(set(ids)) != len(ids):
            issues.append("職能編號重複")
        for c in d["competencies"]:
            if ABSTRACT.search(c["name"]):
                issues.append(f"職能「{c['name']}」過於抽象，需改為可觀察的行為")
        texts = [d["title"], d["summary"]]
        texts += [s["name"] for s in d["required_skills"] + d["preferred_skills"]]
        texts += [f"{c['name']} {c['description']}" for c in d["competencies"]]
        for f in self.tool("check_bias", texts=texts)["findings"]:
            issues.append(f"含可能具歧視性的條件（{f['category']}，觸發詞「{f['matched']}」）：{f['text']}")
        names = [s["name"] for s in d["required_skills"] + d["preferred_skills"]]
        if len(set(names)) != len(names):
            issues.append("技能重複列出")
        if not human_edited:  # HR 親自修改的內容即為確認過的條件
            # 缺少中間級距時，LLM 會在相鄰描述間跳兩分
            issues += [
                f"職能「{c['name']}」的 rubric 必須包含 1 到 5 分各一筆"
                for c in d["competencies"] if sorted(r["score"] for r in c["rubric"]) != [1, 2, 3, 4, 5]
            ]
            source = "\n".join([state["raw_request"], *(c["answer"] for c in state.get("clarifications", []))])
            quotes = [(s["name"], source, s["source_quote"]) for s in d["required_skills"] + d["preferred_skills"]]
            issues += [f"技能「{n}」的引用不在 HR 原始需求中，不可自行新增條件" for n in self._missing_quotes(quotes)]
        return issues

    def check_screening(self, d: dict[str, Any], state: dict[str, Any], ctx: dict[str, Any]) -> list[str]:
        jd, issues = state["artifacts"][JD], []
        expected = sorted(
            [(s["name"], True) for s in jd["required_skills"]] + [(s["name"], False) for s in jd["preferred_skills"]]
        )
        if sorted((m["skill"], m["required"]) for m in d["skill_matches"]) != expected:
            issues.append("skill_matches 必須與 JD 的技能逐項對應，不可缺漏、重複或新增")
        quotes = [
            (f"技能 {m['skill']}", ctx["resume_text"], m["evidence_quote"])
            for m in d["skill_matches"]
            if m["status"] != "not_mentioned"
        ] + [(f"優勢「{s['text']}」", ctx["resume_text"], s["evidence_quote"]) for s in d["strengths"]]
        issues += [f"{n} 的引用不在履歷中" for n in self._missing_quotes(quotes)]
        issues += [f"「{g}」把履歷未提及當成不具備" for g in d["gaps"] if re.search(r"不具備|不會使用|缺乏能力", g)]
        return issues

    def check_plan(self, d: dict[str, Any], state: dict[str, Any], ctx: dict[str, Any]) -> list[str]:
        comps = {c["id"]: c["name"] for c in state["artifacts"][JD]["competencies"]}
        covered = {k for q in d["questions"] for k in q["competency_ids"]}
        issues = [f"職能「{n}」（{k}）沒有對應題目，請補題" for k, n in comps.items() if k not in covered]
        issues += [f"題目使用了 JD 沒有的職能編號 {k}" for k in sorted(covered - comps.keys())]
        ids = [q["id"] for q in d["questions"]]
        if len(set(ids)) != len(ids):
            issues.append("題目編號重複")
        texts = [t for q in d["questions"] for t in (q["question"], *q["follow_ups"])]
        for f in self.tool("check_bias", texts=texts, allow_clients=True)["findings"]:
            issues.append(f"題目與職務無關或具歧視性（{f['category']}，觸發詞「{f['matched']}」）：{f['text']}")
        return issues

    def check_record(self, d: dict[str, Any], state: dict[str, Any], ctx: dict[str, Any]) -> list[str]:
        cid = d["candidate_id"]
        turns = {t["id"]: t["speaker"] for t in d["turns"]}
        questions = {q["id"] for q in state["artifacts"][f"plan:{cid}"]["questions"]}
        comps = {c["id"] for c in state["artifacts"][JD]["competencies"]}
        issues = [] if d["pairs"] else ["沒有任何問答配對"]
        for i, p in enumerate(d["pairs"], 1):
            if p["question_id"] and p["question_id"] not in questions:
                issues.append(f"第 {i} 組使用了不存在的題目 {p['question_id']}")
            if bad := set(p["competency_ids"]) - comps:
                issues.append(f"第 {i} 組使用了不存在的職能 {sorted(bad)}")
            for role, ids in (("interviewer", p["question_turn_ids"]), ("candidate", p["answer_turn_ids"])):
                for t in ids:
                    if t not in turns:
                        issues.append(f"第 {i} 組引用不存在的發言 {t}")
                    elif turns[t] not in (role, "unknown"):
                        issues.append(f"第 {i} 組把 {turns[t]} 的發言 {t} 當成 {role}")
        return issues

    def evidence_problems(self, d: dict[str, Any], state: dict[str, Any], resume_text: str) -> dict[str, str]:
        """回傳 {職能編號: 問題}，逐一確認每項分數都有真實的原文引用。"""
        record = state["artifacts"][f"record:{d['candidate_id']}"]
        problems = {
            s["competency_id"]: "有分數但沒有證據" for s in d["scores"] if s["score"] is not None and not s["evidence"]
        }
        items = evidence_items(d, record, resume_text)
        for k in self.tool("check_quotes", items=items)["missing"] if items else []:
            problems[k] = "引用在候選人回答或履歷中找不到"
        return problems

    def concern_problems(self, d: dict[str, Any], state: dict[str, Any]) -> dict[int, str]:
        """回傳 {第幾則: 問題}。疑慮會影響對人的判斷，因此原句必須真的由候選人說過。"""
        concerns = d["concerns"]
        if not concerns:
            return {}
        items = concern_items(concerns, state["artifacts"][f"record:{d['candidate_id']}"])
        bad = {int(i): "引用在候選人的回答中找不到" for i in self.tool("check_quotes", items=items)["missing"]}
        for i, c in enumerate(concerns):
            if self.tool("check_bias", texts=[c["reason"], c["follow_up"]], allow_clients=True)["findings"]:
                bad[i] = "內容涉及與職務無關的個人條件"
        return bad

    def check_evaluation(self, d: dict[str, Any], state: dict[str, Any], resume_text: str) -> list[str]:
        comps = [c["id"] for c in state["artifacts"][JD]["competencies"]]
        issues = []
        if sorted(s["competency_id"] for s in d["scores"]) != sorted(comps):
            issues.append("評分項目必須與 JD 核心職能完全一致，不可新增或遺漏")
        for s in d["scores"]:
            if s["score"] is not None and s["evidence"] and all(e["source"] == "resume" for e in s["evidence"]):
                if not s["uncertainty"].strip():
                    issues.append(f"{s['competency_id']} 只有履歷佐證，需在 uncertainty 註明面試未驗證")
        return issues

    def review_quality(self, d: dict[str, Any], state: dict[str, Any]) -> list[str]:
        try:
            verdict = self.llm.generate(
                "quality_review",
                "你是品質檢查員。只檢查每項評分是否與所附證據、rubric 明顯矛盾，"
                "不重新評分，也不評論候選人是否適合。沒有明顯矛盾時 acceptable 為 true。",
                {
                    "competencies": state["artifacts"][JD]["competencies"],
                    # 不含合規疑慮與各次評分：只看定案的分數和證據是否矛盾
                    "evaluation": {
                        **{k: v for k, v in d.items() if k != "concerns"},
                        "scores": [{k: v for k, v in s.items() if k != "runs"} for s in d["scores"]],
                    },
                },
                QualityVerdict,
            )
        except AgentError as e:  # 輔助檢查失敗不阻擋流程，後面仍有人工覆核
            self.audit(state, "quality_review_failed", f"evaluation:{d['candidate_id']}", error=str(e))
            return []
        return [] if verdict["acceptable"] else [f"品質檢查：{i}" for i in verdict["issues"]]

    # ── 收件：檢查 outbox 並決定接受、重做或轉交 ───────────────────────
    def process_outbox(self, state: dict[str, Any]) -> dict[str, Any]:
        up: dict[str, Any] = {
            k: {} for k in ("outbox", "artifacts", "contexts", "feedback", "attempts", "open_issues")
        }
        for unit, result in state.get("outbox", {}).items():
            kind, cid = unit.split(":")
            up["outbox"][unit] = None
            tries = state.get("attempts", {}).get(unit, 0) + 1
            up["attempts"][unit] = tries
            last_try = tries > self.max_retries
            ctx, data, retryable = result.get("context", {}), None, True
            problems: dict[str, str] = {}

            if "error" in result:
                issues, retryable = [result["error"]], result["retryable"]
            else:
                checked = self.tool("validate_schema", schema=kind, data=result["output"])
                data, issues = checked["data"], [f"格式錯誤 {e}" for e in checked["errors"]]
                if data and kind != "jd" and data["candidate_id"] != cid:
                    issues, data = [f"candidate_id 應為 {cid}"], None
                if data and kind == "evaluation":
                    resume = state["contexts"][f"screening:{cid}"]["resume_text"]
                    issues = self.check_evaluation(data, state, resume)
                    problems = self.evidence_problems(data, state, resume)
                    if bad := self.concern_problems(data, state):
                        if last_try:  # 沒有根據的疑慮不能留著影響判斷，但要留下紀錄
                            data["concerns"] = [c for i, c in enumerate(data["concerns"]) if i not in bad]
                            self.audit(state, "concern_dropped", unit, reasons=list(bad.values()))
                        else:
                            issues += [f"合規疑慮第 {i + 1} 則：{why}" for i, why in bad.items()]
                    if not issues and not problems:
                        issues = self.review_quality(data, state)
                elif data and kind == "jd":
                    issues = self.check_jd(data, state)
                elif data:
                    issues = getattr(self, f"check_{kind}")(data, state, ctx)

            # 證據問題重試後仍在：改標為「不確定」交人工覆核，而不是保留沒有根據的分數
            if problems and not issues and last_try and data:
                for s in data["scores"]:
                    if why := problems.get(s["competency_id"]):
                        s |= {"score": None, "evidence": [], "strengths": "", "gaps": ""}
                        s["uncertainty"] = f"Coordinator 標記為不確定：{why}"
                self.audit(state, "marked_uncertain", unit, problems=problems)
                problems = {}
            issues += [f"{k}：{v}" for k, v in problems.items()]

            if not issues:
                up["artifacts"][unit], up["contexts"][unit], up["feedback"][unit] = data, ctx, None
                self.audit(state, "accepted", unit, attempt=tries, output=data)
            elif retryable and not last_try:
                up["feedback"][unit] = issues
                self.audit(state, "returned_for_rework", unit, attempt=tries, issues=issues)
            else:
                up["open_issues"][unit] = {"issues": issues, "attempts": tries, "draft": data, "context": ctx}
                up.setdefault("escalations", []).append({"unit": unit, "issues": issues, "attempts": tries})
                self.audit(state, "escalated_to_hr", unit, attempt=tries, issues=issues)
                self.tool("notify_hr", case_id=state["case_id"], message=f"{unit} 需人工處理：{'；'.join(issues)}")
        return {k: v for k, v in up.items() if v}

    # ── 彙整報告 ──────────────────────────────────────────────────────
    def compile_report(self, state: dict[str, Any]) -> dict[str, Any]:
        """依「人工覆核後」的分數計算建議順序，公式固定、可重現。"""
        art, jd = state["artifacts"], state["artifacts"][JD]
        weights = {c["id"]: c["weight"] for c in jd["competencies"]}
        rows, blocked = [], {}
        for cid in interviewees(state):
            ev, scr = art[f"evaluation:{cid}"], art[f"screening:{cid}"]
            scored = {s["competency_id"]: s["score"] for s in ev["scores"] if s["score"] is not None}
            coverage = sum(weights[k] for k in scored)
            avg = sum(weights[k] * v for k, v in scored.items()) / coverage if scored else None
            notes = []
            if coverage < 0.995:
                notes.append(f"僅 {coverage:.0%} 的職能權重有足夠證據，分數不宜直接與他人比較")
            if scr["security_flags"]:
                notes.append("履歷有安全標記，建議人工檢視原始檔案")
            confirmed = sum(c["status"] == "confirmed" for c in ev.get("concerns", []))
            if confirmed:
                notes.insert(0, f"有 {confirmed} 項人工確認的合規疑慮，未計入分數，也不列入建議順序")
            blocked[cid] = bool(confirmed)
            rows.append(
                {
                    "candidate_id": cid,
                    "weighted_score": round(avg, 2) if avg is not None else None,
                    "evidence_coverage": round(min(coverage, 1.0), 2),
                    "fit_score": scr["fit_score"],
                    "notes": notes,
                }
            )
        rows.sort(key=lambda r: (blocked[r["candidate_id"]], -(r["weighted_score"] or 0), -r["evidence_coverage"], r["candidate_id"]))
        for i, r in enumerate(rows):  # 同分同序，不製造不存在的差異
            if blocked[r["candidate_id"]]:
                r["suggested_order"] = None
                continue
            prev = rows[i - 1] if i else None
            r["suggested_order"] = (
                prev["suggested_order"] if prev and prev["weighted_score"] == r["weighted_score"] else i + 1
            )
            gap = None if not prev or None in (prev["weighted_score"], r["weighted_score"]) else prev["weighted_score"] - r["weighted_score"]
            if gap is not None and 0 < gap < 1:  # AI 重複評分的波動就有這麼大
                r["notes"].append(f"與 {prev['candidate_id']} 相差不到 1 分，順序不代表高下，請以證據比較")
        report = {
            "job_title": jd["title"],
            "ranking": rows,
            "escalation_count": len(state.get("escalations", [])),
            "disclaimer": "本排序僅供 HR 參考，不代表錄用建議。請先檢視各職能證據，再做最終決定。",
        }
        return self.tool("validate_schema", schema="final", data=report)["data"]
