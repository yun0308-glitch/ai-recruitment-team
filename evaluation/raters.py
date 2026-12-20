"""比較組員與 AI 的評分。

    python -m evaluation.raters make          # 產生空白評分表
    python -m evaluation.raters ai --yes      # 讓 AI 評同一批面試（使用 .env 設定的真實 LLM，會產生費用）
    python -m evaluation.raters report        # 讀取組員填好的評分表並比較

組員要先評完分，才能看 AI 的分數，否則會受影響。因此 ai 指令只儲存結果，不顯示分數。
"""
from __future__ import annotations

import argparse
import itertools
import json
import os
import re
import statistics
import sys
import tempfile
from pathlib import Path
from typing import Any, NamedTuple

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.datavalidation import DataValidation

from recruitment.config import ROOT, Settings
from recruitment.demo import SAMPLES, sample_case
from recruitment.llm import build_llm
from recruitment.tools.resume_parser import parse_resume
from recruitment.tools.speech import parse_transcript

from .run_eval import DATA, Bench, ResumableLLM

FOLDER = ROOT / "評分表"
BLANK = "評分表_空白.xlsx"
UNSURE = "證據不足"
RATED = ("C01", "C02")  # 評分表已固定這兩位；之後新增的示範逐字稿不列入
CHOICES = [1, 2, 3, 4, 5, UNSURE]
JDS = {"engineer": DATA["jd"], "advisor": json.loads((ROOT / "data/eval/advisor_jd.json").read_text(encoding="utf-8"))}

Scores = dict[str, int | None]  # 題目編號 -> 分數；None 代表證據不足


class Item(NamedTuple):
    key: str  # 例如 advisor/C02/K3
    label: str


def cases() -> list[tuple[str, str, str, str]]:
    """[(職缺代號, 候選人, 履歷路徑, 逐字稿)]。使用固定的履歷，示範履歷更新後，人與 AI 的評分依據仍相同。"""
    out = []
    for name, sample in SAMPLES.items():
        _, resumes = sample_case(name)
        fixed = ROOT / "data/eval/resumes" / name
        out += [(name, cid, str(fixed / resumes[cid]["filename"]), text) for cid, text in sample.transcripts().items() if cid in RATED]
    return out


def items() -> list[Item]:
    return [
        Item(f"{name}/{cid}/{c['id']}", f"{SAMPLES[name].title} {cid}：{c['name']}")
        for name, cid, _, _ in cases() for c in JDS[name]["competencies"]
    ]


# ── 空白評分表 ────────────────────────────────────────────────────────
FONT = "Arial"
HEAD, INPUT, SOFT = (PatternFill("solid", fgColor=c) for c in ("1F3A8A", "FFF2CC", "F2F2F0"))
LINE = Border(*[Side(style="thin", color="C9C9C4")] * 4)


def put(ws, row: int, col: int, value: Any, *, bold=False, color="000000", fill=None, size=11, line=False, center=False):
    c = ws.cell(row, col, value)
    c.font = Font(name=FONT, size=size, bold=bold, color=color)
    c.alignment = Alignment(wrap_text=True, vertical="center" if center else "top", horizontal="center" if center else None)
    if fill:
        c.fill = fill
    if line:
        c.border = LINE
    return c


def height(*cells: tuple[str, float]) -> float:
    """合併儲存格不會自動調整列高，因此依字數估算。cells：(文字, 每行約可容納的中文字數)"""
    lines = max(sum(-(-max(len(part), 1) // int(width)) for part in text.split("\n")) for text, width in cells)
    return max(20, lines * 16 + 6)


def make(path: Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "說明"
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 16, 78
    put(ws, 1, 1, "面試評分表", bold=True, size=16)
    put(ws, 3, 1, "你的名字", bold=True, center=True)
    put(ws, 3, 2, None, fill=INPUT, line=True)
    ws.row_dimensions[3].height = 24
    steps = [
        ("先獨立評分", "評完之前，請不要看系統給的分數，也不要和其他組員討論。"),
        ("要填哪裡", "只填黃色格子。後面四個分頁各有一位候選人，從上往下讀，最後評分。"),
        ("怎麼給分", "對照每個職能的 1 到 5 分說明，選最接近的一級。面試沒有問到，或看不出來，請選「證據不足」，不要猜。"),
        ("依據", "寫下你根據哪幾句給分，例如 T4、T6。可以不填，但討論差異時會很有用。"),
        ("填完以後", "檔名改成「評分表_你的名字.xlsx」，再傳給組長。"),
        ("資料來源", "候選人都是虛構的。「已遮蔽」的文字和 AI 看到的相同，確保雙方依據一樣的內容評分。"),
    ]
    for r, (a, b) in enumerate(steps, 5):
        put(ws, r, 1, a, bold=True)
        put(ws, r, 2, b)
        ws.row_dimensions[r].height = height((b, 38))
    put(ws, 12, 1, "填寫範例", bold=True)
    put(ws, 12, 2, "你的分數：3　　依據：T4、T6　　備註：有說明自己的做法，但沒有提到成果")

    for name, cid, resume, transcript in cases():
        candidate_sheet(wb.create_sheet(f"{SAMPLES[name].title} {cid}"), name, cid, resume, transcript)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def candidate_sheet(ws, name: str, cid: str, resume: str, transcript: str) -> None:
    ws.sheet_view.showGridLines = False
    for col, width in zip("ABCDEFGHIJK", (30, 20, 20, 20, 20, 20, 12, 16, 30, 4, 4)):
        ws.column_dimensions[col].width = width
    ws.column_dimensions["K"].hidden = True  # 題目編號，讀取時使用
    put(ws, 1, 1, ws.title, bold=True, size=16)
    ws.merge_cells("A1:F1")
    ws.row_dimensions[1].height = 26
    row = 3

    def heading(text: str) -> None:
        nonlocal row
        put(ws, row, 1, text, bold=True, size=13)
        row += 1

    def wide(first: str, text: str, fill=None) -> None:
        nonlocal row
        put(ws, row, 1, first, fill=fill)
        ws.merge_cells(start_row=row, start_column=2, end_row=row, end_column=9)
        put(ws, row, 2, text, fill=fill)
        ws.row_dimensions[row].height = height((text, 75))
        row += 1

    heading("1. 履歷")
    wide("", parse_resume(resume)["redacted_text"].strip())
    row += 1
    heading("2. 面試逐字稿")
    for t in parse_transcript(transcript)["turns"]:
        who = {"interviewer": "面試官", "candidate": "候選人"}.get(t["speaker"], "不確定")
        wide(f"{t['id']}　{who}", t["text"], SOFT if who == "候選人" else None)
    row += 1
    heading("3. 評分")
    for col, text in enumerate(["職能", "1 分", "2 分", "3 分", "4 分", "5 分", "你的分數", "依據哪幾句", "備註（選填）"], 1):
        put(ws, row, col, text, bold=True, color="FFFFFF", fill=HEAD, line=True, center=True)
    rule = DataValidation(type="list", formula1='"' + ",".join(map(str, CHOICES)) + '"', allow_blank=True, showErrorMessage=True)
    rule.errorTitle, rule.error = "分數不正確", f"請選 1 到 5，或「{UNSURE}」"
    ws.add_data_validation(rule)
    for c in JDS[name]["competencies"]:
        row += 1
        texts = [r["description"] for r in sorted(c["rubric"], key=lambda r: r["score"])]
        put(ws, row, 1, f"{c['name']}\n{c['description']}", bold=True, line=True)
        for col, text in enumerate(texts, 2):
            put(ws, row, col, text, line=True)
        for col in (7, 8, 9):
            put(ws, row, col, None, fill=INPUT, line=True, center=col == 7)
        put(ws, row, 11, f"{name}/{cid}/{c['id']}")
        rule.add(ws.cell(row, 7))
        ws.row_dimensions[row].height = height((f"{c['name']}\n{c['description']}", 12), *((t, 9) for t in texts))
    ws.page_setup.orientation, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = "landscape", 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True


# ── 讀取組員的評分 ────────────────────────────────────────────────────
def read(path: Path) -> tuple[str, Scores, list[str]]:
    """回傳 (姓名, 分數, 尚未填寫或無法辨識的題目)。"""
    wb = load_workbook(path, data_only=True)
    label = {i.key: i.label for i in items()}
    name = str(wb["說明"]["B3"].value or "").strip() if "說明" in wb.sheetnames else ""
    scores: Scores = {}
    for ws in wb.worksheets:
        for row in ws.iter_rows(min_col=7, max_col=11):
            key, value = row[4].value, row[0].value
            if key not in label or value is None:
                continue
            text = str(value).strip().removesuffix("分").strip()
            if text == UNSURE:
                scores[key] = None
            elif re.fullmatch(r"[1-5](?:\.0)?", text):
                scores[key] = int(float(text))
    return name or path.stem.removeprefix("評分表_"), scores, [v for k, v in label.items() if k not in scores]


# ── AI 評分 ───────────────────────────────────────────────────────────
def ai_file(settings: Settings) -> Path:
    model = re.sub(r"[^\w.-]", "_", settings.llm_model or settings.llm_provider)
    return settings.var_dir / "raters" / model / "ai_scores.json"


def score_with_ai(settings: Settings, repeats: int) -> None:
    target = ai_file(settings)
    target.parent.mkdir(parents=True, exist_ok=True)
    runs: list[Scores] = []
    with tempfile.TemporaryDirectory() as tmp:  # 隔離長期記憶，避免先前的人工修正影響評分
        before = os.environ.get("VAR_DIR")
        os.environ["VAR_DIR"] = tmp
        try:
            local = Settings()
            llm = ResumableLLM(build_llm(local), target.parent / "cache.jsonl")
            bench = Bench(local, Path(tmp), llm)
            try:
                for n in range(1, repeats + 1):
                    bench.label, run = f"組員比較 {n}", {}
                    for name, cid, resume, transcript in cases():
                        state = bench.interview_to_evaluation(cid, parse_resume(resume)["redacted_text"], transcript, JDS[name])
                        ev = state["artifacts"].get(f"evaluation:{cid}")
                        if ev is None:
                            print(f"第 {n} 次：{name} {cid} 沒有通過檢查，略過", file=sys.stderr)
                            continue
                        run |= {f"{name}/{cid}/{s['competency_id']}": s["score"] for s in ev["scores"]}
                    runs.append(run)
                    print(f"完成第 {n} / {repeats} 次")
            finally:
                bench.system.close()
        finally:
            if before is None:
                os.environ.pop("VAR_DIR", None)
            else:
                os.environ["VAR_DIR"] = before
    target.write_text(json.dumps({"model": settings.model_label, "runs": runs}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"AI 的分數已存到 {target}。為了公平，請等組員都評完再打開。")


# ── 一致程度 ──────────────────────────────────────────────────────────
def kappa(pairs: list[tuple[int, int]]) -> float | None:
    """二次加權 kappa：扣除碰巧相同的部分。1 是完全一致，0 等於碰運氣；分數沒有變化時無法計算。"""
    n = len(pairs)
    seen = sum((a - b) ** 2 for a, b in pairs) / n if n else 0
    chance = sum((a - b) ** 2 for a, _ in pairs for _, b in pairs) / n**2 if n else 0
    return 1 - seen / chance if chance else None


def agree(pairs: list[tuple[int | None, int | None]]) -> dict[str, Any]:
    """比較兩方評分。證據不足另外計算，不當成 0 分。"""
    both = [(a, b) for a, b in pairs if a is not None and b is not None]
    n = len(both)
    return {
        "n": n,
        "exact": sum(a == b for a, b in both) / n if n else None,
        "near": sum(abs(a - b) <= 1 for a, b in both) / n if n else None,
        "gap": statistics.mean(abs(a - b) for a, b in both) if n else None,
        "bias": statistics.mean(a - b for a, b in both) if n else None,
        "kappa": kappa(both),
        "unsure": sum((a is None) != (b is None) for a, b in pairs),
    }


def pair(a: Scores, b: Scores) -> list[tuple[int | None, int | None]]:
    return [(a[k], b[k]) for k in a if k in b]


def middle(values: list[int | None]) -> float | None:
    nums = [v for v in values if v is not None]
    return statistics.median(nums) if nums else None


def show(v: float | None) -> str:
    return UNSURE if v is None else f"{v:g}"


def report(people: dict[str, Scores], ai: dict[str, Any]) -> str:
    def row(title: str, m: dict[str, Any], directed: bool = True) -> str:
        pct = lambda x: "無" if x is None else f"{x:.0%}"  # noqa: E731
        num = lambda x, f: "無法計算" if x is None else format(x, f)  # noqa: E731
        return (
            f"| {title} | {m['n']} | {pct(m['exact'])} | {pct(m['near'])} | {num(m['gap'], '.2f')} | "
            f"{num(m['bias'], '+.2f') if directed else '不適用'} | {num(m['kappa'], '.2f')} | {m['unsure']} |"
        )

    runs = ai["runs"]
    humans = [p for a, b in itertools.combinations(people.values(), 2) for p in pair(a, b)]
    versus = {n: [p for run in runs for p in pair(run, s)] for n, s in people.items()}
    everyone = agree([p for v in versus.values() for p in v])
    lines = [
        "# 組員與 AI 的評分比較", "",
        f"- 評分者：{len(people)} 人（{'、'.join(people)}）", f"- AI：{ai['model']}，重複 {len(runs)} 次", "",
        "| 比較 | 比較次數 | 完全相同 | 差 1 分以內 | 平均差距 | 平均高低 | 加權 kappa | 一方認為證據不足 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    if humans:
        lines.append(row("組員彼此", agree(humans), directed=False))
    lines.append(row("AI 與全部組員", everyone))
    lines += [row(f"AI 與 {n}", agree(v)) for n, v in versus.items()]
    lines += ["", "「平均高低」為正，代表 AI 給分比人高。「比較次數」包含每位組員與每次 AI 評分的組合，不是獨立樣本數。", ""]

    if humans and (h := agree(humans))["gap"] is not None and everyone["gap"] is not None:
        more = everyone["gap"] - h["gap"]
        verdict = (
            "AI 與組員的差距，沒有比組員彼此的差距大。" if more <= 0
            else f"AI 與組員的差距，比組員彼此的差距多 {more:.2f} 分。"
        )
        lines += ["## 怎麼解讀", "", f"組員彼此平均差 {h['gap']:.2f} 分，AI 與組員平均差 {everyone['gap']:.2f} 分。{verdict}", ""]
    else:
        lines += ["只有一位評分者時，無法判斷差距是 AI 造成的，還是人本來就會有不同看法。建議至少兩人。", ""]

    rows = []
    for i in items():
        given = [s[i.key] for s in people.values() if i.key in s]
        auto = [r[i.key] for r in runs if i.key in r]
        if given and auto:
            h, a = middle(given), middle(auto)
            split = (h is None) != (a is None)
            rows.append((9.0 if split else abs((h or 0) - (a or 0)), i.label, given, auto))
    rows.sort(key=lambda r: -r[0])
    lines += ["## 每一項的分數", "", "依差距由大到小排列，最上面的最值得討論。", "", "| 項目 | 組員 | AI 每次的分數 |", "|---|---|---|"]
    lines += [f"| {label} | {'、'.join(map(show, g))} | {'、'.join(map(show, a))} |" for _, label, g, a in rows]
    lines += [
        "", "## 限制", "",
        f"- 只有 {len({i.key.rsplit('/', 1)[0] for i in items()})} 位虛構候選人、{len(items())} 個評分項目，只能視為初步結果。",
        "- 逐字稿由開發者撰寫，好壞差異比真實面試明顯，一致程度可能偏高。",
        "- AI 使用和評分表相同的固定評分標準；網頁上的評分標準由 AI 依職缺產生，結果可能不同。",
        "- 評分者是組員，不是人資專業人員；分數相近不代表分數正確。",
    ]
    return "\n".join(lines) + "\n"


def cmd_report(settings: Settings) -> None:
    people: dict[str, Scores] = {}
    for path in sorted(FOLDER.glob("*.xlsx")):
        if path.name == BLANK or path.name.startswith("~$"):
            continue
        name, scores, missing = read(path)
        if not scores:
            print(f"略過 {path.name}：還沒有填寫分數")
            continue
        if name in people:
            sys.exit(f"有兩份評分表的名字都是「{name}」，請先修改其中一份")
        if missing:
            print(f"{name} 還有 {len(missing)} 項沒填或看不懂：{'、'.join(missing)}")
        people[name] = scores
    if not people:
        sys.exit(f"還沒有填好的評分表。請把組員的檔案放進 {FOLDER}")
    found = sorted(settings.var_dir.glob("raters/*/ai_scores.json"), key=lambda f: f.stat().st_mtime)
    source = ai_file(settings) if ai_file(settings).exists() else found[-1] if found else None  # 離線時採用最近一次的結果
    if source is None:
        sys.exit("還沒有 AI 的分數，請先執行 python -m evaluation.raters ai --yes")
    text = report(people, json.loads(source.read_text(encoding="utf-8")))
    target = FOLDER / "比較結果.md"
    target.write_text(text, encoding="utf-8")
    print(f"\n{text}\n已寫入 {target}")


def main() -> None:
    p = argparse.ArgumentParser(description="比較組員與 AI 的評分")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("make", help="產生空白評分表")
    a = sub.add_parser("ai", help="讓 AI 評同一批面試")
    a.add_argument("--repeats", type=int, default=3)
    a.add_argument("--yes", action="store_true", help="確認使用真實 LLM 並接受費用")
    sub.add_parser("report", help="比較組員與 AI 的評分")
    args = p.parse_args()
    settings = Settings()
    if args.cmd == "make":
        make(FOLDER / BLANK)
        print(f"已產生 {FOLDER / BLANK}")
    elif args.cmd == "ai":
        if settings.llm_provider == "mock":
            sys.exit("離線模式不是 AI，和它比較沒有意義。請先在 .env 設定真實的 LLM")
        if args.repeats < 1:
            sys.exit("--repeats 至少為 1")
        if not args.yes:
            sys.exit(f"將以 {settings.model_label} 執行約 {len(cases()) * 5 * args.repeats} 次以上的 LLM 呼叫，可能產生費用。確認請加上 --yes")
        score_with_ai(settings, args.repeats)
    else:
        cmd_report(settings)


if __name__ == "__main__":
    main()
