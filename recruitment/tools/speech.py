"""面試逐字稿處理：文字稿與會議字幕檔解析，以及選用的 Whisper 語音轉文字。"""
from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

from .resume_parser import redact_pii, strip_injection
from .skills import SKILLS

SPEAKERS = {
    "interviewer": r"面試官|主考官|interviewer",
    "candidate": r"候選人|應徵者|受試者|candidate",
    "unknown": r"未知|不明|unknown|speaker\s*\d*",
}
_LINE = re.compile(
    r"^\s*(?:\[[\d:.]+\]\s*)?(?P<who>"
    + "|".join(SPEAKERS.values())
    + r")\s*(?:[（(]\s*(?:信心|conf(?:idence)?)\s*[:：=]?\s*(?P<conf>[01](?:\.\d+)?)\s*[)）])?\s*[:：]\s*(?P<text>.*)$",
    re.I,
)
UNCLEAR = re.compile(r"\[(?:聽不清|無法辨識|雜音|inaudible)[^\]]*\]", re.I)


def _speaker(label: str) -> str:
    return next(k for k, pat in SPEAKERS.items() if re.fullmatch(pat, label.strip(), re.I))


def _finalize(segments: list[dict[str, Any]], min_confidence: float) -> dict[str, Any]:
    turns, doubts = [], []
    for i, seg in enumerate(segments, 1):
        tid = f"T{i}"
        turns.append({"id": tid, **seg})
        if seg["speaker"] == "unknown":
            doubts.append({"turn_id": tid, "reason": "無法辨識發言者"})
        if UNCLEAR.search(seg["text"]):
            doubts.append({"turn_id": tid, "reason": "含聽不清楚的片段"})
        if seg["confidence"] < min_confidence:
            doubts.append({"turn_id": tid, "reason": f"轉錄信心偏低（{seg['confidence']:.2f}）"})
    return {"turns": turns, "doubts": doubts}


# ── 會議軟體匯出的逐字稿（Teams、Zoom、Meet）─────────────────────────────
_CUE = re.compile(r"^\s*(?:\d+:)?\d{1,2}:\d{2}[.,]\d{1,3}\s*-->")
_VOICE = re.compile(r"^<v\s+([^>]+)>(.*?)(?:</v>)?$")
_NAMED = re.compile(r"^(?P<who>[^\s:：，。、,.!?！？「」()（）\[\]<>]{1,20}(?:[ \u3000][^\s:：，。、,.!?！？]{1,20})?)\s*[:：]\s*(?P<text>\S.*)$")
_ROLE = {"interviewer": "面試官", "candidate": "候選人", "unknown": "未知"}


def _lines(text: str) -> tuple[list[str], bool]:
    """去掉字幕檔的標頭、序號與時間，並把 <v 名字> 轉成「名字：」。回傳 (各行, 是否為字幕檔)。"""
    raw = [ln.strip() for ln in text.splitlines()]
    if not any(_CUE.match(ln) for ln in raw):
        return [ln for ln in text.splitlines()], False
    out = []
    for ln in raw:
        if not ln or _CUE.match(ln) or ln.isdigit() or ln.upper().startswith(("WEBVTT", "NOTE")):
            continue
        if m := _VOICE.match(ln):
            ln = f"{m[1].strip()}：{m[2].strip()}"
        out.append(re.sub(r"</?[a-zA-Z][^>]*>", "", ln))
    return out, True


def _speakers(lines: list[str], subtitle: bool) -> list[str]:
    """以姓名標示的發言者。已使用「面試官／候選人」標示時回傳空清單。"""
    if any(_LINE.match(ln) for ln in lines):
        return []
    seen: dict[str, int] = {}
    for ln in lines:
        if m := _NAMED.match(ln.strip()):
            seen[m["who"]] = seen.get(m["who"], 0) + 1
    # 一般文字稿裡只出現一次的「某某：」多半是內文（例如「我的做法是：」），不當成發言者
    return [who for who, n in seen.items() if subtitle or n >= 2]


def list_speakers(text: str) -> list[str]:
    """逐字稿裡的發言者姓名，供使用者指定誰是面試官。"""
    lines, subtitle = _lines(strip_injection(text)[0])
    return _speakers(lines, subtitle)


def _normalize(text: str, interviewers: list[str] | None) -> str:
    """把姓名標示改成「面試官：／候選人：」，並遮蔽內文中出現的發言者姓名。

    沒有指定誰是面試官時，一律標為未知交給人工確認，不猜測。
    """
    lines, subtitle = _lines(text)
    names = _speakers(lines, subtitle)
    if not names:
        return "\n".join(lines)
    asked = {n.strip() for n in interviewers or []}
    out = []
    for ln in lines:
        m = _NAMED.match(ln.strip())
        body = m["text"] if m and m["who"] in names else ln
        for n in sorted(names, key=len, reverse=True):
            if len(n) >= 2:
                body = body.replace(n, "[已遮蔽:姓名]")
        if m and m["who"] in names:
            role = "unknown" if not asked else "interviewer" if m["who"] in asked else "candidate"
            out.append(f"{_ROLE[role]}：{body}")
        else:
            out.append(body)
    return "\n".join(out)


def parse_transcript(text: str, min_confidence: float = 0.7, interviewers: list[str] | None = None) -> dict[str, Any]:
    """解析逐字稿。每行以「面試官：／候選人：」開頭，可用「候選人（信心0.45）：」標示信心值；

    也接受會議軟體匯出的字幕檔或「姓名：內容」格式，此時以 interviewers 指定哪些名字是面試官。
    """
    text, flags = strip_injection(text)
    text = redact_pii(_normalize(text, interviewers))["text"]
    segments: list[dict[str, Any]] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        m = _LINE.match(line)
        if m:
            segments.append(
                {
                    "speaker": _speaker(m["who"]),
                    "text": m["text"].strip(),
                    "confidence": float(m["conf"]) if m["conf"] else 1.0,
                }
            )
        elif segments:
            segments[-1]["text"] += " " + line.strip()
        else:
            segments.append({"speaker": "unknown", "text": line.strip(), "confidence": 1.0})
    if not segments:
        raise ValueError("逐字稿沒有內容")
    return {**_finalize(segments, min_confidence), "security_flags": flags}


def transcribe_audio(path: str, min_confidence: float = 0.7, model_size: str = "small") -> dict[str, Any]:
    """以 faster-whisper 轉錄。沒有講者分離時，發言者一律標為 unknown 交由人工確認，不猜測。"""
    try:
        from faster_whisper import WhisperModel
    except ImportError as e:
        raise ValueError("尚未安裝 faster-whisper，請改用文字逐字稿，或執行 pip install faster-whisper") from e
    p = Path(path).expanduser().resolve()
    if not p.is_file():
        raise ValueError("找不到錄音檔")
    glossary = "、".join(SKILLS)  # 專業術語詞彙表，提高專有名詞辨識率
    raw, _ = WhisperModel(model_size, compute_type="int8").transcribe(
        str(p), initial_prompt=f"以下是繁體中文的工作面試，可能提到：{glossary}。"
    )
    segments = []
    for s in raw:
        clean, _flags = strip_injection(s.text.strip())
        if clean:
            segments.append(
                {
                    "speaker": "unknown",
                    "text": redact_pii(clean)["text"],
                    "confidence": round(min(1.0, math.exp(s.avg_logprob)), 3),
                }
            )
    if not segments:
        raise ValueError("錄音中沒有辨識到語音")
    return {**_finalize(segments, min_confidence), "security_flags": []}
