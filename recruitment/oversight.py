"""監督統計：從稽核日誌計算人如何處理 AI 的產出，以及系統自己擋下了什麼。"""
from __future__ import annotations

import statistics
from datetime import datetime
from typing import Any, Iterable

from .demo import NOTE, SIMULATED

OUTCOME = {"approve": "used", "edit": "changed", "adjust": "changed", "reject": "redo"}
KINDS = {"gate_jd": "職缺內容", "gate_plan": "面試題目", "gate_evaluation": "面試評分"}
QUICK = 10  # 幾秒內就送出的決定，值得回頭看是否真的讀過
MIN_GROUP = 30  # 人數低於此值時，通過率的差異多半只是巧合
GENDERS = ("女", "男", "其他")
AGE_BANDS = ("未滿 30 歲", "30 到 44 歲", "45 歲以上")
BLOCKED = {
    "returned_for_rework": "檢查沒有通過，退回 Agent 重做", "marked_uncertain": "分數找不到證據，改標為不確定",
    "concern_dropped": "合規疑慮找不到原句，予以移除", "escalated_to_hr": "超過重試上限，轉交 HR",
}


def summarize(rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    rows = [r for r in rows if not str(r["case_id"]).startswith("drill-")]  # 控制測試是演練，不是真的案件
    # 自動示範的「人」是程式模擬的，不能算進人工修正率。以每一次決定為準：
    # 示範捷徑會先由程式走完前面的步驟，後面真人做的決定仍然要算
    fake = lambda r: SIMULATED in str(r.get("actor", "")) or NOTE in str(r["payload"])  # noqa: E731
    simulated = {r["case_id"] for r in rows if r["event"] == "human_decision" and fake(r)}
    kinds = {g: {"label": n, "used": 0, "changed": 0, "redo": 0} for g, n in KINDS.items()}
    concerns = {"confirmed": 0, "cleared": 0, "dismissed": 0}
    gaps: list[int] = []
    reviews = {"opened": 0, "closed": 0, "changed": 0}
    blocked = dict.fromkeys(BLOCKED, 0)
    decisions = 0
    ai_time: dict[str, float] = {}
    waits: list[float] = []
    last: dict[str, datetime] = {}
    for r in rows:
        p = r["payload"]
        when = datetime.fromisoformat(r["ts"]) if r.get("ts") else None
        before, case = last.get(r["case_id"]), r["case_id"]
        if when:
            last[case] = when
        if r["event"] == "agent_run":
            ai_time[case] = ai_time.get(case, 0.0) + float(p.get("seconds") or 0)
        if r["event"] in blocked:
            blocked[r["event"]] += 1
        elif r["event"] == "review_opened":
            reviews["opened"] += 1
        elif r["event"] == "review_closed":
            reviews["closed"] += 1
            reviews["changed"] += p["decision"] != "unchanged"
        # 補充需求和提供逐字稿是輸入資料，不是對 AI 產出的決定
        if r["event"] != "human_decision" or fake(r) or r["unit"] in ("clarify_jd", "interview"):
            continue
        decisions += 1
        if when and before:  # 從上一件事完成到人送出決定；包含離開座位的時間，所以只看偏短的
            waits.append((when - before).total_seconds())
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
        "ai_seconds": {"cases": len(ai_time), "mean": statistics.mean(ai_time.values()) if ai_time else None},
        "review_time": {
            "n": len(waits), "median": statistics.median(waits) if waits else None, "quick": sum(w < QUICK for w in waits),
        },
    }


def selection_rates(people: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """各族群的邀請面試率與錄用率，以及和通過率最高的族群相比的比值（影響比率）。

    people：[{gender, age_band, invited, hired}]，只含自願提供資料且已有結果的候選人。
    比值低於 0.8 在美國常被當成需要進一步檢視的訊號；人數太少時不能據以下結論。
    """
    out = []
    for field, label, groups in (("gender", "性別", GENDERS), ("age_band", "年齡", AGE_BANDS)):
        rows = []
        for g in groups:
            members = [p for p in people if p[field] == g]
            if members:
                n = len(members)
                rows.append({"group": g, "n": n, "invited": sum(p["invited"] for p in members) / n, "hired": sum(p["hired"] for p in members) / n})
        for key in ("invited", "hired"):
            top = max((r[key] for r in rows), default=0)
            for r in rows:
                r[f"{key}_ratio"] = r[key] / top if top else None
        if rows:
            out.append({"label": label, "rows": rows, "small": any(r["n"] < MIN_GROUP for r in rows)})
    return out
