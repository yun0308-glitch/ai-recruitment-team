"""技能同義詞對照表與技能比對。"""
from __future__ import annotations

import re
from typing import Any

from .textutil import similarity

# 標準名稱 -> 同義詞。要支援新職缺時在此擴充。
SKILLS: dict[str, list[str]] = {
    "Python": ["python", "django", "flask", "fastapi"],
    "Java": ["java", "spring boot", "spring"],
    "SQL": ["sql", "postgresql", "postgres", "mysql", "mssql", "關聯式資料庫"],
    "REST API": ["rest api", "restful", "api 設計", "api設計", "api 開發", "api開發"],
    "Docker": ["docker", "容器化"],
    "Kubernetes": ["kubernetes", "k8s"],
    "AWS": ["aws", "amazon web services"],
    "GCP": ["gcp", "google cloud"],
    "Redis": ["redis"],
    "Kafka": ["kafka", "訊息佇列", "message queue"],
    "CI/CD": ["ci/cd", "github actions", "gitlab ci", "jenkins", "持續整合"],
    "單元測試": ["單元測試", "unit test", "pytest", "自動化測試"],
    "金融領域知識": ["金融領域", "金融業", "支付", "風控", "銀行", "證券", "fintech"],
    "溝通協作": ["溝通", "協作", "跨部門", "跨團隊"],
    "機器學習": ["機器學習", "machine learning", "scikit-learn", "xgboost"],
    "資料分析": ["資料分析", "數據分析", "data analysis", "pandas"],
    "Tableau": ["tableau", "power bi", "資料視覺化"],
    "Excel": ["excel", "試算表"],
    "客戶開發與維護": ["客戶開發", "開發客戶", "高資產客戶", "客戶經營", "陌生開發"],
    "理財規劃": ["理財規劃", "理財業務", "資產配置", "投資組合"],
    "信託證照": ["信託"],
    "保險證照": ["保險證照", "保險業務員", "壽險證照"],
    "KYC 與風險評估": ["kyc", "風險屬性", "適合度評估"],
    "法規遵循": ["法遵", "法規遵循", "洗錢防制"],
    "投資型商品": ["投資型保單", "投資型商品", "結構型商品", "基金"],
    "英文": ["英文", "英語", "toeic", "多益"],
}
# 離線規則引擎看不懂部分條件時，JD 的 warnings 會以此開頭；此時不計算適配度
UNREAD = "離線模式看不懂這些條件"


def _pattern(alias: str) -> re.Pattern[str]:
    body = re.escape(alias)
    # 英文同義詞要求邊界，避免 "java" 命中 "javascript"
    if re.match(r"^[\x00-\x7f]+$", alias):
        body = rf"(?<![a-z0-9]){body}(?![a-z0-9])"
    return re.compile(body, re.I)


_PATTERNS = {name: [_pattern(a) for a in aliases] for name, aliases in SKILLS.items()}


def patterns_for(skill: str) -> list[re.Pattern[str]]:
    return _PATTERNS.get(canonical(skill)) or [_pattern(skill)]


def canonical(skill: str) -> str:
    """把技能名稱統一成標準名稱；不在表內的原樣保留。"""
    s = skill.strip()
    for name, pats in _PATTERNS.items():
        if s.lower() == name.lower() or any(p.fullmatch(s) for p in pats):
            return name
    return s


def find_skills(text: str) -> list[str]:
    return [name for name, pats in _PATTERNS.items() if any(p.search(text) for p in pats)]


def expand_skills(skills: list[str]) -> dict[str, Any]:
    """查詢每項技能的同義詞；不在對照表內的只回傳原名稱。"""
    return {"synonyms": {s: SKILLS.get(canonical(s), [s]) for s in skills}}


# 只表示「碰過」的說法。「了解客戶需求」這種工作描述不算，因此「了解」前後要有程度詞
SHALLOW = re.compile(
    r"接觸過|略懂|略知|初學|剛開始學|學習中|(?:正在|目前|持續)(?:自學|學習)|只有看過|看過文件|入門"
    r"|(?:初步|基本|基礎|概略|大致|稍微)(?:的)?(?:了解|認識|概念)|了解(?:基本|基礎)"
    r"|\b(?:basic|beginner|learning|exposure\s+to|familiar\s+with\s+the\s+basics)\b",
    re.I,
)
_CLAUSE = re.compile(r"[，,；;。！？!?\n｜|]")


def only_shallow(quote: str, lines: list[str], aliases: list[str]) -> bool:
    """履歷提到這項技能的每一個短句，是否都只說「接觸過」。

    以短句判斷：「精通 Python，接觸過 Docker」只影響 Docker。找不到技能名稱時不判斷，保留 AI 的結論。
    """
    pats = [_pattern(a) for a in aliases]
    clauses = {c.strip() for ln in [quote, *lines] for c in _CLAUSE.split(ln) if any(p.search(c) for p in pats)}
    return bool(clauses) and all(SHALLOW.search(c) for c in clauses)


def match_skills(skills: list[str], text: str, synonyms: dict[str, list[str]]) -> dict[str, Any]:
    """為每項技能找出履歷中最相關的原句，供 LLM 判斷（提示，不是結論）。"""
    lines = [ln.strip() for ln in text.splitlines() if len(ln.strip()) > 1]
    hints = []
    for skill in skills:
        pats = [_pattern(a) for a in synonyms.get(skill) or [skill]]
        exact = [ln for ln in lines if any(p.search(ln) for p in pats)]
        # 有動詞或較長的描述比單純技能清單更能佐證經驗
        exact.sort(key=len, reverse=True)
        near = max(lines, key=lambda ln: similarity(skill, ln), default="")
        hints.append(
            {
                "skill": skill,
                "exact_lines": exact[:3],
                "nearest_line": near,
                "similarity": round(similarity(skill, near), 3) if near else 0.0,
            }
        )
    return {"hints": hints}
