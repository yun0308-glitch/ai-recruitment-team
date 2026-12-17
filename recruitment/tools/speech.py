"""面試逐字稿處理：文字稿解析，以及選用的 Whisper 語音轉文字。"""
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


def parse_transcript(text: str, min_confidence: float = 0.7) -> dict[str, Any]:
    """解析「面試官：…／候選人：…」格式，可用「候選人（信心0.45）：」標示信心值。"""
    text, flags = strip_injection(text)
    text = redact_pii(text)["text"]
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
