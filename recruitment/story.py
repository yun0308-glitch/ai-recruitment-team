"""案件摘要：把一個案件濃縮成幾件看得懂的事。

全部取自案件狀態與稽核日誌，不另外請 AI 產生內容，因此摘要說的每一句都查得到來源。
"""
from __future__ import annotations

import re
from typing import Any

from .agents.evaluation import linked_scores
from .coordinator import AGENT_OF, JD, coverage, interviewees
from .tools.bias import check_bias

AGENTS = ("job_requirement", "resume_screening", "interview_planner", "interview_recorder", "evaluation")
CHANGED = {"edit", "adjust", "reject", "correct", "unusable", "add"}


def request_marks(raw: str) -> list[dict[str, Any]]:
    """HR 的原話逐句檢查，標出涉及就業歧視的句子。這是程式規則，和 AI 怎麼回答無關。"""
    out = []
    for s in (x.strip() for x in re.split(r"(?<=[。；;\n!?！？])", raw)):
        if s:
            out.append({"text": s, "categories": list(dict.fromkeys(f["category"] for f in check_bias([s])["findings"]))})
    return out


def weighted(jd: dict[str, Any], ev: dict[str, Any]) -> float | None:
    """已評職能的加權平均；和 Coordinator 彙整報告用的是同一條公式。"""
    weights = {c["id"]: c["weight"] for c in jd["competencies"]}
    scored = {s["competency_id"]: s["score"] for s in ev["scores"] if s["score"] is not None}
    total = sum(weights[k] for k in scored)
    return sum(weights[k] * v for k, v in scored.items()) / total if scored else None


def _linked(ev: dict[str, Any], names: dict[str, str]) -> list[tuple[str, int]]:
    """引用了有疑慮那段話的職能與分數；已釐清或判定為誤判的疑慮不算。"""
    open_ = [i for i, c in enumerate(ev.get("concerns", [])) if c["status"] in (None, "confirmed")]
    ids = {k for i, ks in linked_scores(ev).items() if i in open_ for k in ks}
    return [(names[s["competency_id"]], s["score"]) for s in ev["scores"] if s["competency_id"] in ids]


def compare(state: dict[str, Any]) -> dict[str, Any] | None:
    """只看分數的排序，和加上合規檢查之後的建議順序。兩者不同的地方，就是這套系統存在的理由。"""
    art = state.get("artifacts", {})
    people = [c for c in interviewees(state) if f"evaluation:{c}" in art]
    if not people:
        return None
    names = {c["id"]: c["name"] for c in art[JD]["competencies"]}
    rows = []
    for c in people:
        ev = art[f"evaluation:{c}"]
        concerns = ev.get("concerns", [])
        rows.append({
            "candidate_id": c, "score": weighted(art[JD], ev), "concerns": concerns, "record": art.get(f"record:{c}"),
            "confirmed": sum(x["status"] == "confirmed" for x in concerns), "pending": sum(x["status"] is None for x in concerns),
            "linked": _linked(ev, names),
            "quotes": sum(len(s["evidence"]) for s in ev["scores"]), "scored": sum(s["score"] is not None for s in ev["scores"]),
        })
    rows.sort(key=lambda r: (-(r["score"] or 0), r["candidate_id"]))
    order = 0
    for rank, r in enumerate(rows, 1):
        r["rank"] = rank
        r["order"] = None if r["confirmed"] else (order := order + 1)
    flagged = [r for r in rows if r["confirmed"] or r["pending"]]
    return {
        "rows": rows, "flagged": flagged,
        # 平均分很接近時，平均看不出兩人的差別；門檻和報告的提醒相同（AI 重複評分就可能差到 1 分）
        "close": len(rows) > 1 and None not in (rows[0]["score"], rows[1]["score"]) and rows[0]["score"] - rows[1]["score"] < 1,
        "top_is_flagged": bool(flagged) and rows[0] in flagged and len(rows) > 1,
        "reviewed": all(f"evaluation:{c}" in state.get("approved", {}) for c in people),
    }


def screening(state: dict[str, Any]) -> list[dict[str, Any]]:
    art, ctx = state.get("artifacts", {}), state.get("contexts", {})
    out = []
    for unit in sorted(k for k in art if k.startswith("screening:")):
        rep, cid = art[unit], unit.split(":")[1]
        seen = ctx.get(unit, {})
        out.append({
            "candidate_id": cid, "redactions": seen.get("redactions", {}), "flags": rep["security_flags"], "fit": rep["fit_score"],
            "unmentioned": sum(m["status"] == "not_mentioned" for m in rep["skill_matches"]),
            "seen": [ln for ln in seen.get("resume_text", "").splitlines() if ln.strip()][:7],
        })
    return out


def interviews(state: dict[str, Any]) -> list[dict[str, Any]]:
    art, names = state.get("artifacts", {}), {c["id"]: c["name"] for c in state["artifacts"][JD]["competencies"]}
    out = []
    for cid in interviewees(state):
        plan, rec = art.get(f"plan:{cid}"), art.get(f"record:{cid}")
        if not plan:
            continue
        row = {
            "candidate_id": cid, "questions": len(plan["questions"]),
            "tailored": sum(q["type"] == "clarification" for q in plan["questions"]), "recorded": bool(rec),
        }
        if rec:
            row |= {
                "uncovered": [names[k] for k in coverage(state, cid)["uncovered"]],
                "flagged": len(rec.get("flagged_questions", [])), "doubts": len({d["turn_id"] for d in rec["doubts"]}),
            }
        out.append(row)
    return out


def _actions(x: Any) -> list[str]:
    """人工決定裡所有的處理方式，不論放在哪一層。"""
    if isinstance(x, dict):
        own = [x["action"]] if isinstance(x.get("action"), str) else []
        return own + [a for v in x.values() for a in _actions(v)]
    return [a for v in x for a in _actions(v)] if isinstance(x, list) else []


def relay(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """誰做了幾次事：五個 Agent、Coordinator 與人。"""
    runs = {a: {"runs": 0, "seconds": 0.0, "returned": 0} for a in AGENTS}
    for r in rows:
        if r["event"] == "agent_run" and r["actor"] in runs:
            runs[r["actor"]]["runs"] += 1
            runs[r["actor"]]["seconds"] += float(r["payload"].get("seconds") or 0)
        elif r["event"] == "returned_for_rework":
            agent = AGENT_OF.get(r["unit"].split(":")[0])
            if agent:
                runs[agent]["returned"] += 1
    count = lambda e: sum(r["event"] == e for r in rows)  # noqa: E731
    return {
        "agents": runs, "checked": count("accepted") + count("returned_for_rework") + count("escalated_to_hr"),
        "returned": count("returned_for_rework"), "decisions": count("human_decision"),
        "seconds": sum(a["seconds"] for a in runs.values()),
    }


def defenses(state: dict[str, Any], rows: list[dict[str, Any]], audit_ok: bool) -> list[dict[str, Any]]:
    """三道檢查各自擋下了什麼。借用金融業「三道防線」的分工：做事的人自己查、獨立的人再查、最後有人負責並留下紀錄。"""
    art, ctx = state.get("artifacts", {}), state.get("contexts", {})
    count = lambda e: sum(r["event"] == e for r in rows)  # noqa: E731
    masked = sum(sum(v.get("redactions", {}).values()) for k, v in ctx.items() if k.startswith("screening:"))
    hidden = sum(bool(a["security_flags"]) for k, a in art.items() if k.startswith("screening:"))
    excluded = sum(bool(m["categories"]) for m in request_marks(state.get("raw_request", ""))) if JD in art else 0
    fixed = sum(len(v.get("self_corrected", [])) for k, v in ctx.items() if k.startswith("evaluation:"))
    asked = sum(len(a.get("flagged_questions", [])) for k, a in art.items() if k.startswith("record:"))

    reasons = [f"{r['unit']}：{i}" for r in rows if r["event"] == "returned_for_rework" for i in r["payload"].get("issues", [])[:1]]
    people, changed, confirmed, rechecked = set(), 0, 0, 0
    for r in rows:
        if r["event"] != "human_decision":
            continue
        if m := re.search(r"（(.+)）$", r["actor"]):
            people.add(m[1])
        changed += sum(a in CHANGED for a in _actions(r["payload"]))
        for item in (x for x in r["payload"].values() if isinstance(x, dict)):
            confirmed += sum(isinstance(c, dict) and c.get("status") == "confirmed" for c in item.get("concerns") or [])
            rechecked += len(item.get("rechecked") or [])
    return [
        {
            "name": "第一道", "who": "各 Agent 與工具", "what": "交件前自己先處理",
            "items": [("遮蔽個資", masked, "項"), ("排除歧視性條件", excluded, "句"), ("移除履歷中的隱藏文字", hidden, "份"),
                      ("標出與職務無關的提問", asked, "則"), ("自行修正找不到的引用", fixed, "次")],
        },
        {
            "name": "第二道", "who": "Coordinator", "what": "收件時獨立檢查，不採信 Agent 自己的說法",
            "items": [("檢查產出", relay(rows)["checked"], "份"), ("退回重做", count("returned_for_rework"), "次"),
                      ("找不到證據，改標為不確定", count("marked_uncertain"), "次"), ("移除沒有根據的合規疑慮", count("concern_dropped"), "次"),
                      ("超過重試上限，轉交給人", count("escalated_to_hr"), "次")],
            "notes": reasons[:3],
        },
        {
            "name": "第三道", "who": "人，以及稽核紀錄", "what": "每個重要決定都由人做，並留下查得到的紀錄",
            "items": [("人工決定", count("human_decision"), "次"), ("其中修改或退回 AI 的產出", changed, "次"),
                      ("確認合規疑慮", confirmed, "項"), ("重新確認被疑慮牽連的分數", rechecked, "項"),
                      ("稽核紀錄", len(rows), "筆")],
            "notes": ([f"覆核者：{'、'.join(sorted(people))}"] if people else []) + ["雜湊鏈完整，沒有被更動" if audit_ok else "稽核日誌遭到更動"],
        },
    ]


def build(state: dict[str, Any], rows: list[dict[str, Any]], audit_ok: bool = True) -> dict[str, Any]:
    jd = state.get("artifacts", {}).get(JD)
    return {
        "relay": relay(rows),
        "request": request_marks(state.get("raw_request", "")),
        "jd": jd,
        "screening": screening(state) if jd else [],
        "interviews": interviews(state) if jd else [],
        "compare": compare(state) if jd else None,
        "defenses": defenses(state, rows, audit_ok),
    }
