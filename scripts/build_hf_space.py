"""把專案打包成 Hugging Face Space（Docker）要上傳的資料夾。

用法：.venv/bin/python scripts/build_hf_space.py            # 打包本機 var/ 準備好的案件（真的 AI）
      .venv/bin/python scripts/build_hf_space.py --offline  # 離線示範版：不連 AI、不需金鑰，自動產生示範案件
產出：dist/hf-space/，再用 `hf upload` 上傳（見 deploy/huggingface/部署步驟.md）。

- 程式碼：git 追蹤與尚未追蹤（但沒被 .gitignore 排除）的檔案，所以本機還沒 commit 的改動也會帶上；.env 與 var/ 不會帶上。
- 示範案件：把本機 var/ 裡準備好的案件複製成 seed/，Space 每次啟動都從這裡還原。
"""
from __future__ import annotations

import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "dist" / "hf-space"
SKIP = ("deploy/", "dist/", "stitch_", "docs/", "評分表/", "evaluation/", "tests/")


# 離線示範版的案件：和網頁上「跳到重點」一樣，由模擬審核者走完前五步，停在「檢查 AI 的評分」
SEED_OFFLINE = """
import uuid
from recruitment.demo import SAMPLES, SimulatedReviewer, sample_case
from recruitment.graph import RecruitmentSystem
system = RecruitmentSystem()
for name in ("engineer", "advisor"):
    reviewer, case_id = SimulatedReviewer(sample=name), SAMPLES[name].prefix + uuid.uuid4().hex[:8]
    gate = system.start(case_id, *sample_case(name))
    while gate and gate["gate"] not in ("gate_evaluation", "escalation"):
        gate = system.resume(case_id, reviewer.respond(gate))
    print(case_id, gate and gate["gate"])
"""


def offline_seed(seed: Path) -> None:
    with tempfile.TemporaryDirectory() as var:
        env = {**os.environ, "VAR_DIR": var, "LLM_PROVIDER": "mock", "LLM_MODEL": "", "TOOL_BACKEND": "local", "AGENT_BACKEND": "local"}
        subprocess.run([sys.executable, "-c", SEED_OFFLINE], cwd=ROOT, env=env, check=True)
        copy_var(Path(var), seed)


def copy_var(var: Path, seed: Path) -> None:
    # 用 SQLite 備份 API 複製，WAL 裡還沒寫回的資料也會一起帶上
    for name in ("checkpoints.sqlite", "recruitment.sqlite"):
        if (var / name).exists():
            with sqlite3.connect(var / name) as src, sqlite3.connect(seed / name) as dst:
                src.backup(dst)
    if (var / "demo_mode").exists():
        shutil.copy2(var / "demo_mode", seed / "demo_mode")
    for up in var.iterdir() if var.exists() else []:  # 上傳的履歷等檔案
        if up.is_dir():
            shutil.copytree(up, seed / up.name)


def main() -> None:
    offline = "--offline" in sys.argv
    files = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        cwd=ROOT, capture_output=True, check=True,
    ).stdout.decode().split("\0")
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    n = 0
    for f in filter(None, files):
        if f.startswith(SKIP) or f == "README.md" or not (ROOT / f).is_file():
            continue
        dest = OUT / f
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / f, dest)
        n += 1
    for f in ("start.sh", "README.md"):
        shutil.copy2(ROOT / "deploy" / "huggingface" / f, OUT / f)
    docker = (ROOT / "deploy" / "huggingface" / "Dockerfile").read_text(encoding="utf-8")
    docker = docker.replace("__LOCAL_ROOT__", str(ROOT))
    if offline:  # 固定使用離線規則，Space 不需要任何金鑰
        docker = docker.replace("PYTHONUNBUFFERED=1 \\", "PYTHONUNBUFFERED=1 \\\n    LLM_PROVIDER=mock \\")
    (OUT / "Dockerfile").write_text(docker, encoding="utf-8")

    seed = OUT / "seed"
    seed.mkdir()
    offline_seed(seed) if offline else copy_var(ROOT / "var", seed)

    size = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file()) / 1e6
    print(f"已產生 {OUT}（{'離線示範版' if offline else '真的 AI'}）：{n} 個程式檔，含示範案件 seed/，共 {size:.1f} MB")


if __name__ == "__main__":
    main()
