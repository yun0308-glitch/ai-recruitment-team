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
}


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


def match_skills(skills: list[str], text: str) -> dict[str, Any]:
    """為每項技能找出履歷中最相關的原句，供 LLM 判斷（提示，不是結論）。"""
    lines = [ln.strip() for ln in text.splitlines() if len(ln.strip()) > 1]
    hints = []
    for skill in skills:
        pats = patterns_for(skill)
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
