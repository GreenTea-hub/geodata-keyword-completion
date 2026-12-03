# -*- coding: utf-8 -*-
"""把课程数据包打成仓库内可分发的 zip。

为什么打成 zip 而不是直接提交原始文件：
    geodata-teaching.db  43.2MB
    flat/                54.0MB  <- 与 DB 内容重复，本项目不需要
    合计                 96.2MB  <- 进 Git 历史后每个 clone 都要拖一遍

    zip（deflate）之后 8.6MB，SQLite 的文本压缩率很高。

为什么用 zip 而不是课程原始分发用的 rar：
    Python 标准库能解 zip，解 rar 需要 unrar 命令，三个人三台机器不一定都有。
    少一个外部依赖 = 少一类“我这儿跑不起来”。

用法：
    python scripts/pack_data.py --src /path/to/工程实训数据包-v1.0

产出：
    data/_archive/geodata-teaching-v1.0.zip

注意：产出后需要更新 scripts/fetch_data.py 里的 ZIP_SHA256 常量。
"""
from __future__ import annotations

import argparse
import hashlib
import os
import sys
import zipfile
from pathlib import Path

# 与 db/、flat/ 一起分发时不带的目录（体积大且与 DB 重复）
SKIP_DIRS = {"flat"}
TOP = "geodata-teaching-v1.0"


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, help="数据包目录（含 geodata-teaching.db）")
    ap.add_argument("--out", default="data/_archive/geodata-teaching-v1.0.zip")
    a = ap.parse_args()

    src = Path(a.src).resolve()
    if not (src / "geodata-teaching.db").exists():
        sys.exit(f"[fail] {src} 下找不到 geodata-teaching.db")

    files = []
    for root, dirs, fs in os.walk(src):
        rel_root = os.path.relpath(root, src)
        if rel_root.split(os.sep)[0] in SKIP_DIRS:
            dirs[:] = []
            continue
        for f in fs:
            p = Path(root) / f
            files.append((p.relative_to(src).as_posix(), p))
    files.sort()

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for arc, p in files:
            # 固定时间戳：同一输入重跑得到同一个 zip（Git 里不会无故产生 diff）
            zi = zipfile.ZipInfo(f"{TOP}/{arc}", date_time=(2026, 11, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            zi.create_system = 3           # 固定为 Unix，避免跨平台差异
            with open(p, "rb") as fh:
                z.writestr(zi, fh.read())

    raw = sum(p.stat().st_size for _, p in files)
    print(f"文件数 {len(files)}｜原始 {raw / 1e6:.1f}MB ｜ zip {out.stat().st_size / 1e6:.1f}MB")
    print(f"ZIP_SHA256 = {sha256(out)}")
    print(f"\n记得把上面的 ZIP_SHA256 更新到 scripts/fetch_data.py")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
