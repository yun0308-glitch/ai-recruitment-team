"""監督統計：從稽核日誌計算人如何處理 AI 的產出，以及系統自己擋下了什麼。"""
from __future__ import annotations

from typing import Any, Iterable

from .demo import NOTE

OUTCOME = {"approve": "used", "edit": "changed", "adjust": "changed", "reject": "redo"}
KINDS = {"gate_jd": "職缺內容", "gate_plan": "面試題目", "gate_evaluation": "面試評分"}
BLOCKED = {
    "returned_for_rework": "檢查沒有通過，退回 Agent 重做", "marked_uncertain": "分數找不到證據，改標為不確定",
    "concern_dropped": "合規疑慮找不到原句，予以移除", "escalated_to_hr": "超過重試上限，轉交 HR",
}


def summarize(rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    rows = list(rows)
    # 自動示範的「人」是程式模擬的，不能算進人工修正率
    simulated = {r["case_id"] for r in rows if r["event"] == "human_decision" and NOTE in str(r["payload"])}
    kinds = {g: {"label": n, "used": 0, "changed": 0, "redo": 0} for g, n in KINDS.items()}
    concerns = {"confirmed": 0, "cleared": 0, "dismissed": 0}
    gaps: list[int] = []
    reviews = {"opened": 0, "closed": 0, "changed": 0}
    blocked = dict.fromkeys(BLOCKED, 0)
    decisions = 0
    for r in rows:
        p = r["payload"]
        if r["event"] in blocked:
            blocked[r["event"]] += 1
        elif r["event"] == "review_opened":
            reviews["opened"] += 1
        elif r["event"] == "review_closed":
            reviews["closed"] += 1
            reviews["changed"] += p["decision"] != "unchanged"
        # 補充需求和提供逐字稿是輸入資料，不是對 AI 產出的決定
        if r["event"] != "human_decision" or r["case_id"] in simulated or r["unit"] in ("clarify_jd", "interview"):
            continue
        decisions += 1
        if r["unit"] not in kinds:
            continue
        for item in [p] if r["unit"] == "gate_jd" else [x for x in p.values() if isinstance(x, dict)]:
            if result := OUTCOME.get(item.get("action")):
                kinds[r["unit"]][result] += 1
            for c in item.get("concerns") or []:
                concerns[c["status"]] += 1
            own, ai = item.get("own_scores") or {}, item.get("ai_scores") or {}
            gaps += [abs(own[k] - ai[k]) for k in own if own[k] is not None and ai.get(k) is not None]
    out = []
    for k in kinds.values():
        total = k["used"] + k["changed"] + k["redo"]
        out.append({**k, "total": total, "rate": (k["changed"] + k["redo"]) / total if total else None})
    total = sum(k["total"] for k in out)
    return {
        "decisions": decisions, "kinds": out, "total": total,
        "rate": sum(k["changed"] + k["redo"] for k in out) / total if total else None,
        "concerns": concerns, "reviews": reviews,
        "blocked": [{"label": BLOCKED[e], "count": n} for e, n in blocked.items()],
        "blind": {
            "n": len(gaps), "same": sum(g == 0 for g in gaps), "near": sum(g == 1 for g in gaps),
            "far": sum(g >= 2 for g in gaps), "mean": sum(gaps) / len(gaps) if gaps else None,
        },
        "simulated_cases": len(simulated),
    }
