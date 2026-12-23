"""把專案打包成 Hugging Face Space（Docker）要上傳的資料夾。

用法：.venv/bin/python scripts/build_hf_space.py
產出：dist/hf-space/，再用 `hf upload` 上傳（見 deploy/huggingface/部署步驟.md）。

- 程式碼：git 追蹤與尚未追蹤（但沒被 .gitignore 排除）的檔案，所以本機還沒 commit 的改動也會帶上；.env 與 var/ 不會帶上。
- 示範案件：把本機 var/ 裡準備好的案件複製成 seed/，Space 每次啟動都從這裡還原。
"""
from __future__ import annotations

import shutil
import sqlite3
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "dist" / "hf-space"
SKIP = ("deploy/", "dist/", "stitch_", "docs/", "評分表/", "evaluation/", "tests/")


def main() -> None:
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
    (OUT / "Dockerfile").write_text(docker.replace("__LOCAL_ROOT__", str(ROOT)), encoding="utf-8")

    # 用 SQLite 備份 API 複製，WAL 裡還沒寫回的資料也會一起帶上
    var, seed = ROOT / "var", OUT / "seed"
    seed.mkdir()
    for name in ("checkpoints.sqlite", "recruitment.sqlite"):
        if (var / name).exists():
            with sqlite3.connect(var / name) as src, sqlite3.connect(seed / name) as dst:
                src.backup(dst)
    if (var / "demo_mode").exists():
        shutil.copy2(var / "demo_mode", seed / "demo_mode")
    for up in var.iterdir() if var.exists() else []:  # 上傳的履歷等檔案
        if up.is_dir():
            shutil.copytree(up, seed / up.name)

    size = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file()) / 1e6
    print(f"已產生 {OUT}：{n} 個程式檔，含示範案件 seed/，共 {size:.1f} MB")


if __name__ == "__main__":
    main()
