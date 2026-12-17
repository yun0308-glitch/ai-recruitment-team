"""歧視性條件檢查：依《就業服務法》第 5 條列舉的項目設計的關鍵字規則。"""
from __future__ import annotations

import re
from typing import Any

# 英文單字要看上下文：race condition、cache age、children nodes 都是正常的技術用語
RULES: dict[str, str] = {
    "年齡": r"\d{2}\s*歲|年齡|年輕|應屆限定|\b(?:under|below)\s+\d{2}\s*(?:years?|yrs?)\b|\byears?\s+old\b|\byour\s+age\b|\bage\s*(?:limit|under|below)\b",
    "性別": r"限男|限女|男性|女性|男士|女士|性別|\b(?:male|female|gender)\b",
    "婚育": r"已婚|未婚|婚姻|結婚|懷孕|生育|生小孩|小孩|育嬰|\b(?:married|pregnan\w*|(?:have|your)\s+children)\b",
    "容貌": r"外貌|容貌|五官|面貌|身高|體重|長相|相貌",
    "宗教／黨派": r"宗教|信仰|黨派|黨籍|政黨|\b(?:religion|political party)\b",
    "身心障礙": r"身心障礙|殘障|殘疾|\bdisabilit\w*\b",
    "籍貫／出生地": r"籍貫|出生地|省籍|種族|國籍|\b(?:ethnicity|nationality|racial|your\s+race)\b",
    "星座／血型": r"星座|血型",
    "畢業學校": r"(?:限|僅限|只收)[^，。；\n]{0,8}(?:大學|大畢|名校)|國立大學(?:以上|優先)|名校",
}


def check_bias(texts: list[str]) -> dict[str, Any]:
    findings = []
    for text in texts:
        for category, pattern in RULES.items():
            m = re.search(pattern, text, re.I)
            if m:
                findings.append({"category": category, "matched": m.group(0), "text": text})
    return {"ok": not findings, "findings": findings}
