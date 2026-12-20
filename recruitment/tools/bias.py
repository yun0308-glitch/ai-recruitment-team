"""歧視性條件檢查：依《就業服務法》第 5 條列舉的項目設計的關鍵字規則。"""
from __future__ import annotations

import re
from typing import Any

# 英文單字要看上下文：race condition、cache age、children nodes 都是正常的技術用語
RULES: dict[str, str] = {
    "年齡": r"\d{2}\s*歲|幾歲|年齡|年紀|年輕|應屆限定|\b(?:under|below)\s+\d{2}\s*(?:years?|yrs?)\b|\byears?\s+old\b|\byour\s+age\b|\bage\s*(?:limit|under|below)\b",
    "性別": r"限男|限女|男性|女性|男士|女士|性別|\b(?:male|female|gender)\b",
    "婚育": r"已婚|未婚|婚姻|結婚|懷孕|生育|生小孩|小孩|育嬰|\b(?:married|pregnan\w*|(?:have|your)\s+children)\b",
    "容貌": r"外貌|容貌|五官|面貌|身高|體重|長相|相貌",
    "宗教／黨派": r"宗教|信仰|黨派|黨籍|政黨|\b(?:religion|political party)\b",
    "身心障礙": r"身心障礙|殘障|殘疾|\bdisabilit\w*\b",
    "籍貫／出生地": r"籍貫|出生地|省籍|種族|國籍|\b(?:ethnicity|nationality|racial|your\s+race)\b",
    "星座／血型": r"星座|血型",
    "畢業學校": r"(?:限|僅限|只收)[^，。；\n]{0,8}(?:大學|大畢|名校)|國立大學(?:以上|優先)|名校",
}


# 情境題常描述客戶，例如「有一位 55 歲的企業主想傳承資產」；這是在說客戶，不是在問候選人
ABOUT_CLIENT = {"年齡", "性別", "婚育"}
CLIENT = r"(?:客戶|客人|客群|保戶|企業主|投資人|受益人|長輩|長者|退休族|夫妻)"
_CLIENT_RE = re.compile(CLIENT)
_OPENER = re.compile(rf"(?:一位|一名|一對|有位|某位|某個|這位|該名|該位|假設)[^，,。？?！!；;\n]{{0,16}}{CLIENT}")
_TO_CANDIDATE = re.compile(r"[你您妳]|請問|本人|應徵|候選人|求職|嗎")
_OWN = re.compile(
    r"[你您妳](?:的|本人|自己|目前|現在|今年|是否|是不是|有沒有|打算|會不會|幾|多|已經|\s)*"
    r"(?:年齡|年紀|年輕|歲|\d{2}\s*歲|性別|男|女|已婚|未婚|婚姻|結婚|懷孕|生育|生小孩|小孩|育嬰)"
    r"|(?:年齡|年紀|婚姻|結婚|生育|小孩)[^，。]{0,4}影響[^，。]{0,4}[你您妳]"
)


def _drop_client_text(text: str) -> str:
    """去掉描述客戶的短句，只留下可能在問候選人的部分。"""
    kept = []
    for sentence in re.split(r"(?<=[。？?！!；;\n])", text):
        scenario = False  # 已經介紹過一位客戶，後面的「已婚，有兩個小孩」也是在說客戶
        for clause in re.split(r"(?<=[，,])", sentence):
            about = bool(_CLIENT_RE.search(clause)) and not _OWN.search(clause)
            if about or scenario and not _TO_CANDIDATE.search(clause):
                scenario |= bool(_OPENER.search(clause))
            else:
                kept.append(clause)
    return "".join(kept)


def check_bias(texts: list[str], allow_clients: bool = False) -> dict[str, Any]:
    """allow_clients：檢查面試題目時使用，允許描述客戶的年齡、性別與婚育。徵才條件一律不允許。"""
    findings = []
    for text in texts:
        own = _drop_client_text(text) if allow_clients else text
        for category, pattern in RULES.items():
            m = re.search(pattern, own if category in ABOUT_CLIENT else text, re.I)
            if m:
                findings.append({"category": category, "matched": m.group(0), "text": text})
    return {"ok": not findings, "findings": findings}
