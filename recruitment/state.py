"""LangGraph State（短期記憶）：單一招募案的所有執行狀態。

以「單位 unit」作為鍵，例如 jd:case、screening:C01、plan:C01，
讓每位候選人可以平行處理、各自重試。
"""
from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict


def merge(old: dict[str, Any] | None, new: dict[str, Any] | None) -> dict[str, Any]:
    """合併更新；值為 None 代表刪除該鍵。平行節點可同時寫入不同鍵。"""
    out = {**(old or {}), **(new or {})}
    return {k: v for k, v in out.items() if v is not None}


Dict = Annotated[dict[str, Any], merge]


class RecruitmentState(TypedDict, total=False):
    case_id: str
    raw_request: str
    resumes: dict[str, dict[str, str]]  # {C01: {path, filename}}

    clarifications: Annotated[list[dict[str, str]], operator.add]
    outbox: Dict  # Agent 剛交回、尚未經 Coordinator 檢查的結果
    artifacts: Dict  # 已通過檢查的產出
    contexts: Dict  # 檢查用附帶資料（如去識別化履歷）
    feedback: Dict  # 退回重做的原因
    attempts: Dict  # 各單位已嘗試次數
    open_issues: Dict  # 等待 HR 處理的例外
    approved: Dict  # 已通過的人工關卡
    selected: list[str]
    withdrawn: Dict  # 由 HR 決定退出流程的候選人
    interviews: Dict  # 面試逐字稿與同意狀態
    decisions: Annotated[list[dict[str, Any]], operator.add]  # 所有人工決策
    escalations: Annotated[list[dict[str, Any]], operator.add]  # 例外轉交紀錄
    aborted: str


DICT_FIELDS = {"outbox", "artifacts", "contexts", "feedback", "attempts", "open_issues", "approved", "withdrawn", "interviews"}


def preview(state: dict[str, Any], update: dict[str, Any]) -> dict[str, Any]:
    """套用更新後的 state 長相，供同一節點內決定下一步。"""
    out = dict(state)
    for k, v in update.items():
        if k in DICT_FIELDS:
            out[k] = merge(out.get(k), v)
        elif k in ("clarifications", "decisions", "escalations"):
            out[k] = out.get(k, []) + v
        else:
            out[k] = v
    return out
