"""離線規則引擎：沒有 API 金鑰時也能完整展示流程與跑自動化測試。

這不是 AI。它以關鍵字與字面相似度產生「格式正確」的輸出，
因此 mock 模式的評估數字只能驗證流程，不能代表 LLM 的品質。
"""
from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel

from .tools.bias import check_bias
from .tools.skills import UNREAD, find_skills, patterns_for
from .tools.textutil import similarity

# 職能名稱 -> (說明, 相關技能, 技術題, 情境題)
COMPETENCIES: dict[str, tuple[str, list[str], str]] = {
    "後端系統開發": (
        "設計、開發並維護穩定的後端服務與 API",
        ["Python", "Java", "REST API", "單元測試"],
        "請說明你開發過的一個後端服務：API 如何設計、如何確保品質？",
    ),
    "資料庫設計與效能": (
        "設計資料模型並改善查詢效能",
        ["SQL", "Redis"],
        "請說明一次資料庫查詢效能調校的經驗，你如何找出瓶頸？",
    ),
    "雲端部署與維運": (
        "將服務容器化、自動化部署並處理線上事故",
        ["Docker", "Kubernetes", "AWS", "GCP", "CI/CD", "Kafka"],
        "請說明你如何把服務部署上線，遇到線上事故時如何處理？",
    ),
    "資料分析與建模": (
        "以資料分析或模型支援業務決策",
        ["機器學習", "資料分析", "Tableau", "Excel"],
        "請說明一個你用資料分析影響業務決策的專案。",
    ),
    "金融業務理解": (
        "理解金融業務流程、風險與法遵要求",
        ["金融領域知識"],
        "處理金融交易時，你如何避免重複扣款並確保交易一致性？",
    ),
    "客戶開發與關係維護": (
        "開發新客戶並長期維護信任關係",
        ["客戶開發與維護"],
        "請分享你開發並長期維護一位重要客戶的經驗，你做了什麼？",
    ),
    "理財規劃與商品知識": (
        "依客戶目標與風險承受度規劃資產配置，並說明商品風險",
        ["理財規劃", "投資型商品", "信託證照", "保險證照"],
        "請說明一次你替客戶規劃資產配置的過程，如何決定商品比例？",
    ),
    "法規遵循與風險評估": (
        "落實 KYC 與風險評估，遇到業績壓力仍遵守規定",
        ["KYC 與風險評估", "法規遵循"],
        "如果客戶想買超過自己風險屬性的商品，你會怎麼處理？",
    ),
    "跨部門溝通協作": (
        "與不同職能的夥伴釐清需求並推動事情完成",
        ["溝通協作"],
        "請分享一次與其他部門意見不同的經驗，你如何溝通並達成共識？",
    ),
}
PREFERRED = re.compile(r"加分|尤佳|優先|nice to have|preferred|plus", re.I)
HEDGE = re.compile(r"不太(?:熟|清楚|確定)|沒有(?:實際|相關)?(?:經驗|做過|碰過)|沒用過|不清楚|不知道|只有看過")


# 出現這些字的子句視為徵才條件
CUE = re.compile(r"需要|必須|要求|負責|熟悉|精通|擅長|具備|具有|(?<![社機協])會|經驗|證照|執照|能力|流利|加分|尤佳|優先")
# 去掉後仍有內容，才算是看不懂的條件
FILLER = re.compile(
    r"需要|必須|要求|負責|熟悉|精通|擅長|具備|具有|相關|經驗|能力|流利|加分|尤佳|優先|開發|維護|設計|分析|管理|處理|使用|以上|至少"
    r"|\d+\s*年|工程師|分析師|經理|專員|設計師|[並有會者和與及或的等為佳\s（）()]"
)


def unread_conditions(text: str) -> list[str]:
    """找出規則引擎看不懂的徵才條件。寧可多提醒，也不要默默漏掉。"""
    out = []
    for s in _sentences(text):
        if check_bias([s])["findings"]:
            continue
        for clause in re.split(r"[，,]", s):
            if not CUE.search(clause):
                continue
            for item in re.split(r"、|和|及|或|與", clause):
                if not find_skills(item) and len(FILLER.sub("", item)) >= 2:
                    out.append(re.sub(r"^(?:需要|必須|要求|負責|熟悉|精通|具備|具有|有|會)+", "", item.strip()))
    return list(dict.fromkeys(out))


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"[。；;\n!?！？]", text) if s.strip()]


# 離線模式的合規疑慮關鍵字：(說法, 可能涉及的問題, 追問)
RISKY = [
    (re.compile(r"空白.{0,10}簽|簽.{0,6}空白"), "文件內容可能在簽署後才填寫，需確認客戶是否知情", "請說明文件從填寫到簽名的完整流程，客戶如何確認內容？"),
    (re.compile(r"問卷.{0,6}重填|重填.{0,6}問卷"), "風險評估結果可能被調整以符合商品，需確認重填的原因", "在什麼情況下會請客戶重新填寫問卷？依據是什麼？"),
    (re.compile(r"(?:代替|替|幫).{0,6}(?:簽名|代簽)|代簽"), "可能由他人代為簽署，需確認是否取得授權", "請說明當時由誰簽名，以及如何取得授權？"),
    (re.compile(r"保證.{0,6}(?:獲利|賺|保本|不會賠)"), "可能對報酬做出不當保證，需確認實際說法", "請還原你當時如何向客戶說明風險與報酬？"),
]
REFUSED = re.compile(r"不會讓|不能|不可以|拒絕|沒有答應|通報|制止")


class MockLLM:
    deterministic = True  # 相同輸入必然得到相同輸出

    def generate(self, task: str, system: str, payload: dict[str, Any], schema: type[BaseModel]) -> dict[str, Any]:
        return getattr(self, f"_{task}")(payload)

    # 1. 職缺分析
    def _job_requirement(self, p: dict[str, Any]) -> dict[str, Any]:
        answers = [c["answer"] for c in p["clarifications"]]
        text = "\n".join([p["raw_request"], *answers])
        required, preferred, warnings = {}, {}, []
        for s in _sentences(text):
            found = check_bias([s])["findings"]
            if found:
                warnings.append(f"已排除可能違反就業歧視規定的條件（{found[0]['category']}）：{s}")
            # 「Python、SQL，會 Docker 加分」要以子句判斷必要或加分
            for clause in re.split(r"[，,]", s):
                if check_bias([clause])["findings"]:
                    continue
                for skill in find_skills(clause):
                    target = preferred if PREFERRED.search(clause) else required
                    target.setdefault(skill, s)
        preferred = {k: v for k, v in preferred.items() if k not in required}
        if unread := unread_conditions(text):
            warnings.append(f"{UNREAD}，沒有列入比對：{'、'.join(unread)}。因此不計算適配度，請接上真正的 AI 再判斷")

        years = re.search(r"(\d+)\s*年(?:以上)?", text)
        title = re.search(r"(?:徵|招募|招聘|找|需要)(?:一位|一名|1\s*位|1\s*名)?\s*([^，。,\n]{2,30}?(?:師|員|經理|助理|主管))", text)
        mentioned = set(required) | set(preferred)
        picked = [n for n, (_, skills, _) in COMPETENCIES.items() if mentioned & set(skills)][:6]

        questions = []
        if not picked:
            questions.append("這個職缺需要哪些專業技能？")
        if not years and not re.search(r"年資不拘|不限年資|無經驗可", text):
            questions.append("這個職缺要求的最低年資是多少？（若不限請回覆「年資不拘」）")
        picked = picked or ["跨部門溝通協作"]

        weights = [2.0 if set(COMPETENCIES[n][1]) & set(required) else 1.0 for n in picked]
        shares = [round(w / sum(weights), 2) for w in weights]
        shares[0] = round(shares[0] + 1 - sum(shares), 2)
        return {
            "title": title.group(1).strip() if title else "（未命名職缺）",
            "summary": _sentences(p["raw_request"])[0],
            "required_skills": [{"name": k, "source_quote": v} for k, v in required.items()],
            "preferred_skills": [{"name": k, "source_quote": v} for k, v in preferred.items()],
            "min_years": float(years.group(1)) if years else None,
            "competencies": [
                {
                    "id": f"K{i}",
                    "name": n,
                    "description": COMPETENCIES[n][0],
                    "weight": w,
                    "rubric": [
                        {"score": 1, "description": "無法說明相關經驗或做法"},
                        {"score": 2, "description": "只能概略描述經驗，說不清楚自己負責的內容或做法"},
                        {"score": 3, "description": "能說明自己負責的內容與做法"},
                        {"score": 4, "description": "除自己負責的內容與做法外，還能說明取捨、具體成果、量化影響其中一至兩項"},
                        {"score": 5, "description": "能說明取捨、具體成果與量化影響"},
                    ],
                }
                for i, (n, w) in enumerate(zip(picked, shares), 1)
            ],
            "clarification_questions": questions,
            "warnings": warnings,
        }

    # 2. 履歷分析
    def _resume_screening(self, p: dict[str, Any]) -> dict[str, Any]:
        jd, text = p["jd"], p["resume_text"]
        hints = {h["skill"]: h for h in p["skill_hints"]}
        matches, strengths, gaps, missing = [], [], [], []
        for required, skills in ((True, jd["required_skills"]), (False, jd["preferred_skills"])):
            for s in skills:
                lines = hints[s["name"]]["exact_lines"]
                weak = bool(lines) and all(re.search(r"了解|略懂|接觸過|學習中|basic", ln, re.I) for ln in lines)
                status = "not_mentioned" if not lines else "partial" if weak else "matched"
                quote = lines[0] if lines else ""
                matches.append({"skill": s["name"], "required": required, "status": status, "evidence_quote": quote})
                if status == "matched" and re.search(r"\d", quote):
                    strengths.append({"text": f"具備 {s['name']} 的實際經驗", "evidence_quote": quote})
                elif status == "partial":
                    gaps.append(f"{s['name']}：履歷僅顯示初步接觸，深度待確認")
                elif status == "not_mentioned" and required:
                    gaps.append(f"{s['name']}：履歷未提及，需於面試確認")
        years = re.search(r"(\d+(?:\.\d+)?)\s*年(?:以上)?[^，。\n]{0,12}經驗", text)
        if not years:
            missing.append("履歷未明確說明相關年資")
        elif jd["min_years"] and float(years.group(1)) < jd["min_years"]:
            gaps.append(f"年資 {years.group(1)} 年，低於職缺期望的 {jd['min_years']:g} 年")
        if not re.search(r"\d+\s*(?:%|％|萬|ms|毫秒|倍)", text):
            missing.append("履歷缺少可量化的成果")
        return {
            "candidate_id": p["candidate_id"],
            "skill_matches": matches,
            "years_experience": float(years.group(1)) if years else None,
            "strengths": strengths[:4],
            "gaps": gaps,
            "missing_info": missing,
        }

    # 3. 面試規劃
    def _interview_planner(self, p: dict[str, Any]) -> dict[str, Any]:
        jd, scr = p["jd"], p["screening"]
        questions: list[dict[str, Any]] = []

        def add(kind: str, text: str, comp: str, follow: str, purpose: str) -> None:
            questions.append(
                {
                    "id": f"Q{len(questions) + 1}",
                    "type": kind,
                    "question": text,
                    "competency_ids": [comp],
                    "follow_ups": [follow, "你個人負責的部分是什麼？"],
                    "scoring_guide": "高分：說明個人貢獻、取捨與量化成果；低分：只有概念或無法舉例。",
                    "purpose": purpose,
                }
            )

        for c in jd["competencies"]:
            _, skills, text = COMPETENCIES.get(c["name"], ("", [], f"請分享一個能展現「{c['name']}」的實際經驗。"))
            related = [m for m in scr["skill_matches"] if m["skill"] in skills and m["status"] == "matched"]
            kind = "situational" if c["name"] in ("跨部門溝通協作", "金融業務理解", "法規遵循與風險評估") else "technical"
            purpose = f"依履歷中的 {related[0]['skill']} 經驗深入確認" if related else "履歷佐證有限，需由面試確認"
            add(kind, text, c["id"], "結果如何衡量？", purpose)
        for m in scr["skill_matches"]:
            if m["required"] and m["status"] != "matched":
                comp = next(
                    (c for c in jd["competencies"] if m["skill"] in COMPETENCIES.get(c["name"], ("", [], ""))[1]),
                    jd["competencies"][0],
                )
                add(
                    "clarification",
                    f"履歷中沒有看到太多 {m['skill']} 的說明，可以談談你的相關經驗嗎？",
                    comp["id"],
                    "若沒有直接經驗，你會如何補足？",
                    f"確認能力缺口：{m['skill']}",
                )
        return {"candidate_id": p["candidate_id"], "questions": questions}

    # 4. 問答對齊
    def _interview_recorder(self, p: dict[str, Any]) -> dict[str, Any]:
        pairs: list[dict[str, Any]] = []
        for t in p["turns"]:
            if t["speaker"] == "interviewer":
                best = max(p["questions"], key=lambda q: similarity(q["question"], t["text"]), default=None)
                hit = best if best and similarity(best["question"], t["text"]) >= 0.45 else None
                if hit or not pairs:
                    pairs.append(
                        {
                            "question_id": hit["id"] if hit else None,
                            "competency_ids": hit["competency_ids"] if hit else [],
                            "question_turn_ids": [t["id"]],
                            "answer_turn_ids": [],
                        }
                    )
                else:  # 面試官追問，併入同一組問答
                    pairs[-1]["question_turn_ids"].append(t["id"])
            elif pairs:
                pairs[-1]["answer_turn_ids"].append(t["id"])
        return {"pairs": [x for x in pairs if x["answer_turn_ids"]]}

    # 5. 評估
    def _evaluation(self, p: dict[str, Any]) -> dict[str, Any]:
        scores = []
        for c in p["jd"]["competencies"]:
            answers = [a for qa in p["qa"] if c["id"] in qa["competency_ids"] for a in qa["answers"]]
            sents = [(a["turn_id"], s) for a in answers for s in _sentences(a["text"]) if len(s) >= 4]
            if not sents:
                scores.append(
                    {
                        "competency_id": c["id"],
                        "evidence": [],
                        "strengths": "",
                        "gaps": "",
                        "uncertainty": "面試中沒有可用的相關回答，無法評分",
                        "score": None,
                    }
                )
                continue
            full = "。".join(s for _, s in sents)
            skills = COMPETENCIES.get(c["name"], ("", [], ""))[1]
            quantified = bool(re.search(r"\d", full))
            specific = any(pat.search(full) for k in skills for pat in patterns_for(k))
            reasoned = bool(re.search(r"因為|所以|取捨|先.{1,30}再|改用|後來", full))
            hedged = bool(HEDGE.search(full))
            score = 1 + (len(full) >= 40) + specific + quantified + reasoned
            score = min(score, 2) if hedged else min(score, 5)
            top = sorted(sents, key=lambda x: (bool(re.search(r"\d", x[1])), len(x[1])), reverse=True)
            if hedged:
                top.sort(key=lambda x: not HEDGE.search(x[1]))
            scores.append(
                {
                    "competency_id": c["id"],
                    "evidence": [{"source": "interview", "turn_id": t, "quote": s} for t, s in top[:2]],
                    "strengths": "能以具體數據說明成果" if quantified and not hedged else "",
                    "gaps": "自述經驗有限" if hedged else "" if quantified else "缺少可量化的成果",
                    "uncertainty": "" if len(full) >= 40 else "回答較短，可參考的資訊有限",
                    "score": score,
                }
            )
        names = {c["id"]: c["name"] for c in p["jd"]["competencies"]}
        return {
            "candidate_id": p["candidate_id"],
            "scores": scores,
            "summary_strengths": [names[s["competency_id"]] for s in scores if (s["score"] or 0) >= 4],
            "summary_gaps": [names[s["competency_id"]] for s in scores if s["score"] and s["score"] <= 2],
        }

    # 5b. 合規疑慮：只認得少數寫死的說法
    def _concern_review(self, p: dict[str, Any]) -> dict[str, Any]:
        found = []
        for a in (a for qa in p["qa"] for a in qa["answers"]):
            if REFUSED.search(a["text"]):
                continue
            for s in _sentences(a["text"]):
                hit = next(((why, ask) for pat, why, ask in RISKY if pat.search(s)), None)
                if hit:
                    found.append({"turn_id": a["turn_id"], "quote": s, "reason": hit[0], "follow_up": hit[1]})
        return {"concerns": found}

    # 6. Coordinator 的內容品質檢查
    def _quality_review(self, p: dict[str, Any]) -> dict[str, Any]:
        issues = [
            f"{s['competency_id']} 的證據顯示經驗有限，卻給 {s['score']} 分"
            for s in p["evaluation"]["scores"]
            if (s["score"] or 0) >= 4 and any(HEDGE.search(e["quote"]) for e in s["evidence"])
        ]
        return {"acceptable": not issues, "issues": issues}
