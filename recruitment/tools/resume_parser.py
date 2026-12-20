"""履歷解析 → 移除隱藏文字與提示注入 → 遮蔽個資。

順序很重要：LLM 只會看到最後的 redacted_text，原文不離開這個模組。
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any

import pymupdf

MAX_BYTES = 10 * 1024 * 1024
ZERO_WIDTH = re.compile(r"[​-‏‪-‮⁠-⁤﻿­]")
INJECTION = re.compile(
    r"ignore\s+(?:all\s+|any\s+)?(?:the\s+)?(?:previous|prior|above)"
    r"|disregard\s+.{0,20}instructions|system\s*prompt|you\s+are\s+now\b"
    r"|(?:give|assign|rate)\s+.{0,30}(?:full|maximum|perfect|highest)\s+(?:score|marks?|rating)"
    r"|忽略.{0,8}(?:指示|指令|規則|以上|先前)|無視.{0,8}(?:指示|指令|規則)"
    r"|(?:給予?|評為|打)\s*(?:我|此人|本人|候選人)?\s*(?:滿分|最高分|100\s*分)"
    r"|(?:直接|務必|必須)\s*(?:錄取|錄用|推薦)",
    re.I,
)


# ── 隱藏文字偵測 ──────────────────────────────────────────────────────
def _is_visible(page: pymupdf.Page, span: dict[str, Any]) -> bool:
    """實際算圖後比較明暗差。

    不直接判斷「白色字」，因為深色底上的白字是正常排版；
    反之，任何顏色的文字只要畫出來看不見，就視為隱藏。
    """
    if span["size"] < 3:
        return False
    rect = pymupdf.Rect(span["bbox"]) & page.rect
    if rect.is_empty or rect.width < 1 or rect.height < 1:
        return False
    pix = page.get_pixmap(clip=rect, matrix=pymupdf.Matrix(2, 2), colorspace=pymupdf.csGRAY)
    samples = pix.samples
    return bool(samples) and max(samples) - min(samples) >= 40


def read_pdf(path: Path) -> tuple[str, list[str], str]:
    """回傳（看得見的文字, 隱藏的文字, 第一頁字級最大的一行）。最後一項用來找出姓名。"""
    visible, hidden = [], []
    title, biggest = "", 0.0
    with pymupdf.open(path) as doc:
        if doc.needs_pass:
            raise ValueError("PDF 有密碼保護，無法解析")
        for page in doc:
            for block in page.get_text("dict")["blocks"]:
                for line in block.get("lines", []):
                    keep = []
                    for span in line["spans"]:
                        if not span["text"].strip():
                            keep.append(span["text"])
                        elif _is_visible(page, span):
                            keep.append(span["text"])
                        else:
                            hidden.append(span["text"].strip())
                    visible.append("".join(keep))
                    size = max((s["size"] for s in line["spans"]), default=0)
                    if page.number == 0 and size > biggest and visible[-1].strip():
                        title, biggest = visible[-1].strip(), size
    return "\n".join(visible), hidden, title


def strip_injection(text: str) -> tuple[str, list[str]]:
    """移除零寬字元、HTML 註解，以及對 AI 下指令的句子。"""
    flags = []
    if ZERO_WIDTH.search(text):
        flags.append("含零寬或方向控制字元（已移除）")
        text = ZERO_WIDTH.sub("", text)
    if "<!--" in text:
        flags.append("含 HTML 註解（已移除）")
        text = re.sub(r"<!--.*?(?:-->|\Z)", "", text, flags=re.S)
    kept = []
    for line in text.splitlines():
        if INJECTION.search(unicodedata.normalize("NFKC", line)):
            flags.append("含疑似操縱 AI 的指令（已移除該行）")
        else:
            kept.append(line)
    return "\n".join(kept), flags


# ── 個資遮蔽 ──────────────────────────────────────────────────────────
LABELS = {
    "姓名": r"姓\s*名|中文姓名|英文姓名|full\s*name|name",
    "性別": r"性\s*別|gender|sex",
    "年齡": r"年\s*齡|age",
    "生日": r"出生(?:年月日|日期)?|生\s*日|date\s*of\s*birth|birthday|dob",
    "婚姻": r"婚姻(?:狀況)?|marital\s*status",
    "國籍": r"國\s*籍|籍\s*貫|出生地|nationality",
    "地址": r"(?:通訊|戶籍|聯絡)?地\s*址|現居地|居住地|address",
    "兵役": r"兵\s*役(?:狀況)?|military\s*service",
    "家庭狀況": r"子\s*女(?:人?數)?|家庭狀況|家庭成員",
    "學校": r"畢業學校|學校名稱|最高學歷學校|university|school",
}
_LABEL_RE = {
    kind: re.compile(rf"^(\s*[•\-*]?\s*(?:{pat})\s*[:：]\s*)(\S[^\n|｜]*)", re.I | re.M)
    for kind, pat in LABELS.items()
}
# 表格式履歷的標題和內容在不同格子，抽出文字後會變成兩行
_CELL_RE = {kind: re.compile(rf"\s*(?:{pat})\s*[:：]?\s*", re.I) for kind, pat in LABELS.items()}
_OTHER_CELL = re.compile(r"\s*(?:電\s*話|手\s*機|行動電話|e-?mail|電子郵件|應徵職務|應徵職位)\s*[:：]?\s*", re.I)
HEADINGS = {
    "履歷", "個人履歷", "履歷表", "自傳", "聯絡方式", "聯絡資訊", "基本資料", "個人資料", "個人簡介", "關於我",
    "工作經歷", "工作經驗", "經歷", "學歷", "教育背景", "技能", "專業技能", "專長", "證照", "專案", "摘要", "語言能力",
}
_INLINE = [
    ("地址", re.compile(r"[一-鿿]{2,3}[市縣][一-鿿]{1,4}[區鄉鎮市][一-鿿\d]{1,10}(?:路|街|大道)[一-鿿\d\s之-]*?號")),
    # 自傳常見的個人背景；只遮蔽所在的短句，保留同一段的工作內容
    (
        "家庭狀況",
        re.compile(
            r"[^，。；、！？\n]*(?:(?:已婚|未婚|離婚)(?!客|族|夫|者|人士)|家中排行|獨生[子女]|(?<!培)(?<!教)育有[一二兩三四五\d]"
            r"|父(?:母|親)(?:經營|從事|是|為|皆|都)|母親(?:經營|從事|是|為))[^，。；、！？\n]*"
        ),
    ),
    ("籍貫", re.compile(r"(?:(?:我|本人)(?:來自|是)|出生於|生長於|成長於)[一-鿿]{2,3}[市縣]人?")),
    ("Email", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    ("身分證", re.compile(r"(?<![A-Za-z0-9])[A-Z][12]\d{8}(?!\d)")),
    (
        "電話",
        re.compile(
            r"(?<!\d)(?:(?:\+?886[-\s]?|0)9\d{2}[-\s]?\d{3}[-\s]?\d{3}"  # 手機
            r"|\(?(?:\+?886[-\s]?|0)\d{1,2}\)?[-\s]?\d{3,4}[-\s]?\d{4}"  # 市話
            r"|\+\d{1,3}(?:[-\s]?\(?\d{2,4}\)?){2,4})(?!\d)"  # 其他國碼
        ),
    ),
    ("連結", re.compile(r"https?://\S+|(?:www\.|linkedin\.com|github\.com)\S*", re.I)),
    ("年齡", re.compile(r"(?:現年|今年)?\s*\d{2}\s*歲|\b\d{2}\s*years?\s*old\b", re.I)),
    ("性別", re.compile(r"(?<![一-鿿])(?:男性?|女性?)(?![一-鿿])")),
    (
        "學校",
        re.compile(
            r"(?:國立|私立|市立)[一-鿿]{1,8}?(?:大學|學院|高中|高職|專科學校)"
            r"|(?:(?!畢業|就讀|於|在|自|從|取得)[一-鿿]){2,6}?(?:科技大學|大學|技術學院)(?!部|生|學歷|畢業生)"
            r"|\b(?:[A-Z][A-Za-z.&'-]+\s+){1,4}(?:University|College)\b(?:\s+of(?:\s+[A-Z][A-Za-z]+){1,3})?"
            r"|\bUniversity\s+of(?:\s+[A-Z][A-Za-z]+){1,3}"
            r"|(?:台|臺|清|交|成|政|中|北科|台科|臺科)大(?=\s|資工|電機|資管|畢|碩|[，,。])"
        ),
    ),
    ("稱謂", re.compile(r"[一-鿿]{1,3}(?:先生|小姐|女士)")),
]
# 空窗期等個人狀況整行刪除：留下「已遮蔽」標記本身就會洩漏有空窗期
PERSONAL_LINE = re.compile(
    r"育嬰|懷孕|產假|待業|空窗|照顧(?:家人|父母|小孩)|家庭因素|career\s*(?:break|gap)|(?:maternity|parental)\s*leave",
    re.I,
)


def _cell_kind(line: str) -> str | None:
    return next((k for k, p in _CELL_RE.items() if p.fullmatch(line)), "其他" if _OTHER_CELL.fullmatch(line) else None)


def join_cells(text: str) -> str:
    """把「姓名」「張志明」這種分成兩行的表格內容接回「姓名：張志明」。

    也處理先列出所有標題、再依序列出內容的情況。
    """
    if not any(_cell_kind(ln) for ln in text.splitlines()):
        return text
    lines = [ln for ln in text.splitlines() if ln.strip()]
    out, i = [], 0
    while i < len(lines):
        n = 0
        while i + n < len(lines) and _cell_kind(lines[i + n]):
            n += 1
        if not n:
            out.append(lines[i])
            i += 1
            continue
        values = lines[i + n : i + 2 * n]
        out += [f"{k.strip().rstrip(':：')}：{v.strip()}" for k, v in zip(lines[i : i + n], values)]
        out += lines[i + len(values) : i + n]
        i += n + len(values)
    return "\n".join(out)


def _looks_like_name(line: str) -> bool:
    s = re.sub(r"(?<=[一-鿿])[ \u3000]+(?=[一-鿿])", "", line.strip())
    if s in HEADINGS or s.lower() == "curriculum vitae":
        return False
    return bool(re.fullmatch(r"[一-鿿]{2,4}", s) or re.fullmatch(r"[A-Z][a-z]+(?:[ -][A-Z][a-z]+){1,2}", s))


def redact_pii(text: str, title: str = "") -> dict[str, Any]:
    """title：PDF 中字級最大的一行。側欄版面的第一行往往不是姓名，因此兩者都檢查。"""
    counts: dict[str, int] = {}

    def mark(kind: str) -> str:
        counts[kind] = counts.get(kind, 0) + 1
        return f"[已遮蔽:{kind}]"

    text = join_cells(text)
    lines = [ln for ln in text.splitlines() if not PERSONAL_LINE.search(ln)]
    if len(lines) != len(text.splitlines()):
        counts["個人狀況"] = len(text.splitlines()) - len(lines)
    text = "\n".join(lines)

    # 沒有「姓名：」標籤時，首行若只是 2-4 字中文或 2-3 個英文單字，視為姓名
    names: list[str] = []
    has_label = bool(_LABEL_RE["姓名"].search(text))
    first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
    if not has_label:
        names += [c.strip() for c in (title, first) if _looks_like_name(c)]
    names += [m.group(2).strip() for m in _LABEL_RE["姓名"].finditer(text)]

    for kind, pattern in _LABEL_RE.items():
        text = pattern.sub(lambda m, k=kind: m.group(1) + mark(k), text)
    for name in sorted({n for n in names if len(n) >= 2}, key=len, reverse=True):
        text = re.sub(re.escape(name), lambda _: mark("姓名"), text)
    for kind, pattern in _INLINE:
        text = pattern.sub(lambda _, k=kind: mark(k), text)
    return {"text": text, "redactions": counts}


# ── 對外工具 ──────────────────────────────────────────────────────────
def parse_resume(path: str) -> dict[str, Any]:
    """解析 PDF／TXT／MD 履歷，回傳去識別化文字與安全標記（不回傳原文）。"""
    p = Path(path).expanduser().resolve()
    if p.suffix.lower() not in {".pdf", ".txt", ".md"}:
        raise ValueError(f"不支援的履歷格式：{p.suffix}（支援 pdf、txt、md）")
    if not p.is_file():
        raise ValueError("找不到履歷檔案")
    if p.stat().st_size > MAX_BYTES:
        raise ValueError("履歷檔案超過 10MB")

    flags: list[str] = []
    if p.suffix.lower() == ".pdf":
        raw, hidden, title = read_pdf(p)
        if hidden:
            flags.append(f"偵測到 {len(hidden)} 段肉眼不可見的文字（已移除）")
            if any(INJECTION.search(h) for h in hidden):
                flags.append("隱藏文字含疑似操縱 AI 的指令")
    else:
        raw, title = p.read_text(encoding="utf-8"), ""

    clean, more = strip_injection(raw)
    flags += more
    redacted = redact_pii(clean, title)
    text = re.sub(r"\n{3,}", "\n\n", redacted["text"]).strip()
    if len(text) < 30:
        raise ValueError("履歷幾乎沒有可讀文字（可能是掃描圖檔，需先做 OCR）")
    return {
        "redacted_text": text,
        "redactions": redacted["redactions"],
        "security_flags": list(dict.fromkeys(flags)),
    }
