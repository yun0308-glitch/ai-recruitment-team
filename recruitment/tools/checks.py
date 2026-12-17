"""Coordinator 使用的規則式檢查：Schema 驗證、證據引用、雷達圖資料。"""
from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from ..schemas import SCHEMAS
from .textutil import contains_quote


def validate_schema(schema: str, data: dict[str, Any]) -> dict[str, Any]:
    try:
        model = SCHEMAS[schema].model_validate(data)
    except ValidationError as e:
        errors = [f"{'.'.join(map(str, x['loc'])) or '(root)'}：{x['msg']}" for x in e.errors()[:10]]
        return {"valid": False, "errors": errors, "data": None}
    return {"valid": True, "errors": [], "data": model.model_dump()}


def check_quotes(items: list[dict[str, str]]) -> dict[str, Any]:
    """items: [{label, source, quote}]，回傳原文中找不到引用的 label。"""
    return {"missing": [i["label"] for i in items if not contains_quote(i["source"], i["quote"])]}


def build_radar(jd: dict[str, Any], evaluation: dict[str, Any]) -> dict[str, Any]:
    scores = {s["competency_id"]: s["score"] for s in evaluation["scores"]}
    return {
        "axes": [c["name"] for c in jd["competencies"]],
        # 證據不足維持 null，不以 0 分呈現，避免被誤讀成表現差
        "values": [scores.get(c["id"]) for c in jd["competencies"]],
    }
