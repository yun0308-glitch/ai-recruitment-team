"""候選人意見與重新審查。

流程結束後，候選人仍可要求由人重新審查。每一筆都必須由人回覆；
回覆可以維持或改變原決定，原決定與修改過程都會留在稽核日誌。
"""
from __future__ import annotations

from typing import Any

from .tools import store

DECISIONS = ("hire", "hold", "reject")


def final_decisions(state: dict[str, Any]) -> dict[str, Any]:
    """最終決策；重新審查後有改變的，以最新的決定為準。"""
    done = next((d["response"] for d in reversed(state.get("decisions", [])) if d["gate"] == "gate_final"), None)
    if not done:
        return {}
    out = {c: dict(d) for c, d in done.items()}
    for r in store.list_reviews(state["case_id"]):
        if r["decision"] and r["candidate_id"] in out:
            out[r["candidate_id"]] = {"decision": r["decision"], "reason": f"重新審查後更改：{r['reply']}"}
    return out


def _actor(who: str) -> str:
    return f"HR（{who.strip()[:40]}）" if who.strip() else "HR"


def open_review(state: dict[str, Any], candidate_id: str, request: str, who: str = "") -> int:
    if candidate_id not in state.get("resumes", {}):
        raise ValueError("找不到這位候選人")
    if len(request.strip()) < 2:
        raise ValueError("請填寫候選人的意見")
    number = store.add_review(state["case_id"], candidate_id, request.strip())
    # 意見內容可能含個資，稽核只記編號與長度
    store.write_audit(state["case_id"], _actor(who), "review_opened", f"review:{candidate_id}", {"review": number, "chars": len(request.strip())})
    return number


def has_confirmed_concern(state: dict[str, Any], candidate_id: str) -> bool:
    ev = state.get("artifacts", {}).get(f"evaluation:{candidate_id}") or {}
    return any(c.get("status") == "confirmed" for c in ev.get("concerns", []))


def close_review(
    state: dict[str, Any], number: int, reply: str, decision: str | None = None, acknowledged: bool = False, who: str = ""
) -> None:
    """decision 為 None 代表維持原決定。"""
    review = next((r for r in store.list_reviews(state["case_id"]) if r["id"] == number), None)
    if not review or review["replied_at"]:
        raise ValueError("找不到待回覆的意見")
    cid = review["candidate_id"]
    if len(reply.strip()) < 2:
        raise ValueError("請填寫回覆")
    if decision is not None:
        before = final_decisions(state).get(cid)
        if not before:
            raise ValueError("這位候選人還沒有最終決定，無法更改")
        if decision not in DECISIONS or decision == before["decision"]:
            raise ValueError("請選擇與原本不同的決定")
        if decision == "hire" and has_confirmed_concern(state, cid) and not acknowledged:
            raise ValueError("有已確認的合規疑慮，錄用前請勾選知悉")
    store.reply_review(number, reply.strip(), decision)
    store.write_audit(
        state["case_id"], _actor(who), "review_closed", f"review:{cid}",
        {"review": number, "decision": decision or "unchanged", "reason": reply.strip()},
    )
