"""人工關卡（Human-in-the-loop）。

每個關卡分成三部分：要給人看的資料 view、檢查人工輸入 check、套用決定 apply。
檢查不通過會帶著錯誤訊息再次 interrupt，因此不可能以空白理由通過。
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any, Callable

from langgraph.types import interrupt

from .coordinator import JD, Coordinator, active, interviewees

Response = dict[str, Any]
MIN_REASON = 2


def _reason(resp: Any, label: str) -> list[str]:
    ok = isinstance(resp, dict) and len(str(resp.get("reason", "")).strip()) >= MIN_REASON
    return [] if ok else [f"{label}：必須填寫理由"]


def _per_person(resp: Any, people: list[str]) -> list[str]:
    if not isinstance(resp, dict):
        return ["回覆格式必須是物件"]
    return [f"{c}：尚未處理" for c in people if not isinstance(resp.get(c), dict)]


class Gates:
    def __init__(self, coordinator: Coordinator):
        self.co = coordinator

    def ask(self, gate: str, role: str, view: dict[str, Any], check: Callable[[Response], list[str]]) -> Response:
        errors: list[str] = []
        while True:
            resp = interrupt({"gate": gate, "role": role, "view": view, "errors": errors})
            errors = check(resp)
            if not errors:
                return resp

    def record(self, state: dict[str, Any], gate: str, role: str, resp: Response) -> dict[str, Any]:
        self.co.tool(
            "write_audit", case_id=state["case_id"], actor=role, event="human_decision", unit=gate, payload=resp
        )
        return {"decisions": [{"gate": gate, "role": role, "response": resp}]}

    def _pending(self, state: dict[str, Any], kind: str) -> list[str]:
        return [c for c in interviewees(state) if f"{kind}:{c}" not in state.get("approved", {})]

    @staticmethod
    def _redo(up: dict[str, Any], unit: str, reason: str) -> None:
        """人工退回：清掉舊產出並把意見交給 Agent；重試次數重新計算。"""
        up["artifacts"][unit] = None
        up["feedback"][unit] = [f"人工退回意見：{reason}"]
        up["attempts"][unit] = None

    # ── 追問 ──────────────────────────────────────────────────────────
    def clarify_jd(self, state: dict[str, Any]) -> dict[str, Any]:
        questions = state["artifacts"][JD]["clarification_questions"]

        def check(r: Response) -> list[str]:
            answers = r.get("answers") if isinstance(r, dict) else None
            if not isinstance(answers, list) or len(answers) != len(questions):
                return [f"需要回答 {len(questions)} 個問題"]
            return [f"第 {i} 題尚未回答" for i, a in enumerate(answers, 1) if not str(a).strip()]

        r = self.ask("clarify_jd", "HR", {"questions": questions}, check)
        rnd = len({c["round"] for c in state.get("clarifications", [])}) + 1
        return {
            **self.record(state, "clarify_jd", "HR", r),
            "clarifications": [
                {"round": rnd, "question": q, "answer": str(a).strip()} for q, a in zip(questions, r["answers"])
            ],
            "artifacts": {JD: None},
            "attempts": {JD: None},
        }

    # ── 關卡 1：JD ────────────────────────────────────────────────────
    def gate_jd(self, state: dict[str, Any]) -> dict[str, Any]:
        draft = state["artifacts"][JD]

        def check(r: Response) -> list[str]:
            if not isinstance(r, dict) or r.get("action") not in ("approve", "edit", "reject"):
                return ["action 必須是 approve、edit 或 reject"]
            errors = _reason(r, "JD")
            if r["action"] == "edit":
                v = self.co.tool("validate_schema", schema="jd", data=r.get("jd") or {})
                errors += v["errors"] or self.co.check_jd(v["data"], state, human_edited=True)
            return errors

        r = self.ask("gate_jd", "HR", {"jd": draft}, check)
        up = {**self.record(state, "gate_jd", "HR", r), "artifacts": {}, "feedback": {}, "attempts": {}}
        if r["action"] == "reject":
            self._redo(up, JD, r["reason"])
            return up
        final = {**(r["jd"] if r["action"] == "edit" else draft), "clarification_questions": []}
        if r["action"] == "edit":
            self.co.tool("save_correction", kind="jd", before=draft, after=final, reason=r["reason"])
        skills = "、".join(s["name"] for s in final["required_skills"])
        self.co.tool("save_knowledge", kind="jd", text=f"{final['title']} {final['summary']} {skills}", data=final)
        up["artifacts"][JD] = final
        up["approved"] = {JD: True}
        return up

    # ── 關卡 2：面試名單 ───────────────────────────────────────────────
    def gate_screening(self, state: dict[str, Any]) -> dict[str, Any]:
        people = active(state)

        def check(r: Response) -> list[str]:
            errors = _per_person(r, people)
            if errors:
                return errors
            for c in people:
                if not isinstance(r[c].get("interview"), bool):
                    errors.append(f"{c}：請選擇是否邀請面試")
                errors += _reason(r[c], c)
            return errors

        view = {"reports": {c: state["artifacts"][f"screening:{c}"] for c in people}}
        r = self.ask("gate_screening", "HR", view, check)
        for c in people:  # 人工判斷與適配度明顯不同時，保留為後續參考案例
            fit = state["artifacts"][f"screening:{c}"]["fit_score"]
            if fit is not None and r[c]["interview"] != (fit >= 50):
                self.co.tool(
                    "save_correction", kind="screening", before={"fit_score": fit},
                    after={"interview": r[c]["interview"]}, reason=r[c]["reason"],
                )
        return {
            **self.record(state, "gate_screening", "HR", r),
            "selected": [c for c in people if r[c]["interview"]],
            "approved": {"screening": True},
        }

    # ── 關卡 3：題庫 ───────────────────────────────────────────────────
    def gate_plan(self, state: dict[str, Any]) -> dict[str, Any]:
        people = self._pending(state, "plan")

        def check(r: Response) -> list[str]:
            errors = _per_person(r, people)
            for c in people if not errors else []:
                if r[c].get("action") not in ("approve", "edit", "reject"):
                    errors.append(f"{c}：action 必須是 approve、edit 或 reject")
                    continue
                errors += _reason(r[c], c)
                if r[c]["action"] == "edit":
                    v = self.co.tool("validate_schema", schema="plan", data=r[c].get("plan") or {})
                    bad = v["errors"] or self.co.check_plan(v["data"], state, {})
                    errors += [f"{c}：{e}" for e in bad]
            return errors

        r = self.ask("gate_plan", "面試官", {"plans": {c: state["artifacts"][f"plan:{c}"] for c in people}}, check)
        up = {**self.record(state, "gate_plan", "面試官", r), "artifacts": {}, "feedback": {}, "attempts": {}, "approved": {}}
        for c in people:
            unit = f"plan:{c}"
            if r[c]["action"] == "reject":
                self._redo(up, unit, r[c]["reason"])
                continue
            plan = state["artifacts"][unit]
            if r[c]["action"] == "edit":
                self.co.tool("save_correction", kind="plan", before=plan, after=r[c]["plan"], reason=r[c]["reason"])
                plan = up["artifacts"][unit] = {**r[c]["plan"], "candidate_id": c}
            names = {k["id"]: k["name"] for k in state["artifacts"][JD]["competencies"]}
            for q in plan["questions"]:
                if q["type"] != "clarification":  # 釐清題針對個人履歷，不進共用題庫
                    label = "、".join(names[k] for k in q["competency_ids"])
                    self.co.tool(
                        "save_knowledge", kind="question", text=f"{label} {q['question']}",
                        data={"competency": label, "question": q["question"], "scoring_guide": q["scoring_guide"]},
                    )
            up["approved"][unit] = True
        return up

    # ── 真人面試 ───────────────────────────────────────────────────────
    def interview(self, state: dict[str, Any]) -> dict[str, Any]:
        people = [c for c in interviewees(state) if c not in state.get("interviews", {})]

        def check(r: Response) -> list[str]:
            errors = _per_person(r, people)
            for c in people if not errors else []:
                if r[c].get("withdraw"):
                    errors += _reason(r[c], c)
                elif r[c].get("consent") is not True:
                    errors.append(f"{c}：必須先取得候選人同意才能提供錄音或逐字稿")
                elif not (str(r[c].get("transcript") or "").strip() or r[c].get("audio_path")):
                    errors.append(f"{c}：請提供逐字稿或錄音檔")
            return errors

        view = {"plans": {c: state["artifacts"][f"plan:{c}"] for c in people}}
        r = self.ask("interview", "面試官", view, check)
        # 稽核只記是否同意與長度，不保存未去識別化的原始逐字稿
        safe = {
            c: {"withdraw": True, "reason": r[c]["reason"]}
            if r[c].get("withdraw")
            else {"consent": True, "chars": len(r[c].get("transcript") or ""), "audio": bool(r[c].get("audio_path"))}
            for c in people
        }
        return {
            **self.record(state, "interview", "面試官", safe),
            "interviews": {
                c: {k: r[c].get(k) for k in ("consent", "transcript", "audio_path")}
                for c in people
                if not r[c].get("withdraw")
            },
            "withdrawn": {c: r[c]["reason"] for c in people if r[c].get("withdraw")},
        }

    # ── 關卡 4：轉錄疑慮 ────────────────────────────────────────────────
    def gate_record(self, state: dict[str, Any]) -> dict[str, Any]:
        people = self._pending(state, "record")
        records = {c: state["artifacts"][f"record:{c}"] for c in people}
        doubtful = {c: sorted({d["turn_id"] for d in rec["doubts"]}) for c, rec in records.items() if rec["doubts"]}
        done = {f"record:{c}": True for c in people}
        if not doubtful:  # 沒有疑慮就不打擾面試官
            return {"approved": done}

        def check(r: Response) -> list[str]:
            errors = _per_person(r, list(doubtful))
            for c, ids in doubtful.items() if not errors else []:
                turns = {t["id"]: t for t in records[c]["turns"]}
                for t in ids:
                    a = r[c].get(t) or {}
                    if a.get("action") not in ("confirm", "correct", "unusable"):
                        errors.append(f"{c} {t}：請選擇 confirm、correct 或 unusable")
                    elif a["action"] == "correct" and not str(a.get("text") or "").strip():
                        errors.append(f"{c} {t}：請填寫更正後的內容")
                    elif a["action"] != "unusable" and turns[t]["speaker"] == "unknown":
                        if a.get("speaker") not in ("interviewer", "candidate"):
                            errors.append(f"{c} {t}：請指定發言者")
            return errors

        r = self.ask("gate_record", "面試官", {"records": {c: records[c] for c in doubtful}}, check)
        up = {**self.record(state, "gate_record", "面試官", r), "approved": done, "artifacts": {}}
        for c, ids in doubtful.items():
            rec = deepcopy(records[c])
            for t in rec["turns"]:
                if t["id"] not in ids:
                    continue
                a = r[c][t["id"]]
                if a["action"] == "unusable":
                    rec["unusable_turn_ids"].append(t["id"])
                    continue
                t["speaker"] = a.get("speaker") or t["speaker"]
                if a["action"] == "correct":
                    self.co.tool(
                        "save_correction", kind="record", before=t["text"], after=a["text"], reason="人工校正逐字稿"
                    )
                    t["text"] = a["text"].strip()
                t["confidence"] = 1.0
            up["artifacts"][f"record:{c}"] = rec
        return up

    # ── 關卡 5：評估覆核 ────────────────────────────────────────────────
    def gate_evaluation(self, state: dict[str, Any]) -> dict[str, Any]:
        people = self._pending(state, "evaluation")
        jd = state["artifacts"][JD]
        comps = {c["id"] for c in jd["competencies"]}
        evs = {c: state["artifacts"][f"evaluation:{c}"] for c in people}

        def check(r: Response) -> list[str]:
            errors = _per_person(r, people)
            for c in people if not errors else []:
                if r[c].get("action") not in ("approve", "adjust", "reject"):
                    errors.append(f"{c}：action 必須是 approve、adjust 或 reject")
                    continue
                errors += _reason(r[c], c)
                own = r[c].get("own_scores")
                if own is not None and (not isinstance(own, dict) or set(own) != comps or any(v not in (None, 1, 2, 3, 4, 5) for v in own.values())):
                    errors.append(f"{c}：自己評的分數必須涵蓋每項職能，且為 1 到 5 分")
                found = evs[c].get("concerns", [])
                if r[c]["action"] != "reject" and found:
                    given = r[c].get("concerns") or []
                    if len(given) != len(found) or any(h.get("status") not in ("confirmed", "cleared", "dismissed") for h in given):
                        errors.append(f"{c}：每一項合規疑慮都要選擇處理結果")
                    for i, h in enumerate(given, 1):
                        errors += _reason({"reason": h.get("note")}, f"{c} 合規疑慮 {i}")
                if r[c]["action"] == "adjust":
                    if not r[c].get("adjustments"):
                        errors.append(f"{c}：請至少調整一項分數")
                    for a in r[c].get("adjustments") or []:
                        if a.get("competency_id") not in comps or a.get("score") not in (None, 1, 2, 3, 4, 5):
                            errors.append(f"{c}：調整項目的職能或分數無效")
                        errors += _reason(a, f"{c} {a.get('competency_id')}")
            return errors

        view = {
            "evaluations": evs,
            "records": {c: state["artifacts"][f"record:{c}"] for c in people},
            "radar": {c: self.co.tool("build_radar", jd=jd, evaluation=evs[c]) for c in people},
        }
        r = self.ask("gate_evaluation", "HR／面試官", view, check)
        # 面試官先獨立評分時，一併記下當時的 AI 分數，之後才能比較兩者差距
        r = {
            c: {**r[c], "ai_scores": {s["competency_id"]: s["score"] for s in evs[c]["scores"]}} if r[c].get("own_scores") else r[c]
            for c in people
        }
        up = {**self.record(state, "gate_evaluation", "HR／面試官", r), "artifacts": {}, "feedback": {}, "attempts": {}, "approved": {}}
        for c in people:
            unit = f"evaluation:{c}"
            if r[c]["action"] == "reject":
                self._redo(up, unit, r[c]["reason"])
                continue
            ev = deepcopy(evs[c])
            for found, h in zip(ev.get("concerns", []), r[c].get("concerns") or []):
                found |= {"status": h["status"], "note": h["note"].strip()}
            if r[c]["action"] == "adjust":
                for a in r[c]["adjustments"]:
                    s = next(x for x in ev["scores"] if x["competency_id"] == a["competency_id"])
                    self.co.tool(
                        "save_correction", kind="evaluation", reason=a["reason"],
                        before={"evidence": [e["quote"] for e in s["evidence"]], "score": s["score"]},
                        after={"score": a["score"]},
                    )
                    note = f"人工覆核調整（{s['score']} → {a['score']}）：{a['reason']}"
                    s["uncertainty"] = "；".join(x for x in (s["uncertainty"], note) if x)
                    s["score"] = a["score"]
            up["artifacts"][unit] = ev
            up["approved"][unit] = True
        return up

    # ── 最終決策 ───────────────────────────────────────────────────────
    def gate_final(self, state: dict[str, Any]) -> dict[str, Any]:
        people = interviewees(state)
        evs = {c: state["artifacts"][f"evaluation:{c}"] for c in people}

        def check(r: Response) -> list[str]:
            errors = _per_person(r, people)
            for c in people if not errors else []:
                concern = any(x.get("status") == "confirmed" for x in evs[c].get("concerns", []))
                if r[c].get("decision") == "hire" and concern and r[c].get("acknowledged") is not True:
                    errors.append(f"{c}：有已確認的合規疑慮，錄用前請勾選知悉")
                if r[c].get("decision") not in ("hire", "reject", "hold"):
                    errors.append(f"{c}：decision 必須是 hire、reject 或 hold")
                errors += _reason(r[c], c)
            return errors

        view = {
            "report": state["artifacts"]["final:case"],
            "evaluations": evs,
        }
        r = self.ask("gate_final", "HR", view, check)
        return {**self.record(state, "gate_final", "HR", r), "approved": {"final:case": True}}

    # ── 例外轉交 ───────────────────────────────────────────────────────
    def escalation(self, state: dict[str, Any]) -> dict[str, Any]:
        """重試上限或重大疑慮：由 HR 決定重試、採用草稿，或讓候選人退出／終止案件。"""
        issues = state["open_issues"]

        def check(r: Response) -> list[str]:
            errors = _per_person(r, list(issues))
            for u, info in issues.items() if not errors else []:
                action = r[u].get("action")
                if action not in ("retry", "accept", "withdraw"):
                    errors.append(f"{u}：action 必須是 retry、accept 或 withdraw")
                elif action == "accept" and not info["draft"]:
                    errors.append(f"{u}：沒有格式正確的草稿可採用")
                errors += _reason(r[u], u)
            return errors

        view = {u: {k: i[k] for k in ("issues", "attempts", "draft")} for u, i in issues.items()}
        r = self.ask("escalation", "HR", view, check)
        up: dict[str, Any] = {
            **self.record(state, "escalation", "HR", r),
            "open_issues": {u: None for u in issues},
            "artifacts": {}, "contexts": {}, "feedback": {}, "attempts": {}, "withdrawn": {}, "interviews": {},
        }
        for unit, info in issues.items():
            kind, cid = unit.split(":")
            action, reason = r[unit]["action"], r[unit]["reason"]
            if action == "accept":
                up["artifacts"][unit], up["contexts"][unit] = info["draft"], info["context"]
                up["feedback"][unit] = None
            elif action == "retry":
                up["feedback"][unit] = [*info["issues"], f"人工意見：{reason}"]
                up["attempts"][unit] = None
                if kind == "record":  # 逐字稿本身有問題時，重試前要重新提供
                    up["interviews"][cid] = None
            elif kind == "jd":
                up["aborted"] = reason
            else:
                up["withdrawn"][cid] = reason
        return up
