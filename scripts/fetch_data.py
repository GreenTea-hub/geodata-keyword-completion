# -*- coding: utf-8 -*-
"""准备原始数据包（clone 之后跑一次）。

数据包以 zip 形式随仓库提供（data/_archive/geodata-teaching-v1.0.zip，8.6MB），
避免把 43MB 的 SQLite 和 54MB 的 flat/ 直接塞进 Git 历史。

用法：
    python scripts/fetch_data.py                  # 解压到 data/geodata-teaching/
    python scripts/fetch_data.py --check          # 只校验，不解压
    python scripts/fetch_data.py --force          # 强制重新解压
    python scripts/fetch_data.py --url <zip URL>  # 从网络下载后再解压（备用路径）

设计要点：
    1. 幂等：数据已就绪时立刻返回（~5ms），所以可以放进 post-checkout 钩子。
    2. 强校验：解压后比对 geodata-teaching.db 的 SHA256，不符直接失败。
    3. 离线可用：默认从仓库内的 zip 解压，不依赖网络。
    4. 不覆盖：data/geodata-teaching/ 已存在且校验通过时不重复解压。
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ARCHIVE = ROOT / "data" / "_archive" / "geodata-teaching-v1.0.zip"
DEST = ROOT / "data" / "geodata-teaching"
DB_NAME = "geodata-teaching.db"

# 与 db/snapshot.py 的 SHA256_EXPECTED 必须一致
DB_SHA256 = "fd0e8ff31057f2d86248d8eb243cf41f2625f51d2e3b6f744091cb8e7f6967ca"
DB_SIZE = 43175936
ZIP_SHA256 = "9386ef8a1846a5278894d3439c07fa3e7d0af8d01ab8b721c01c860b874fbebc"


def log(m: str) -> None:
    print(m, flush=True)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def human(n: int) -> str:
    return f"{n / 1e6:.1f}MB"


def check_ready(quiet: bool = False, full: bool = True) -> bool:
    """数据是否已就绪。

    full=False 时只比文件大小就放行——post-checkout 钩子每次切分支都会调，
    不能每次都去算 43MB 的 SHA256。真正校验用默认的 full=True（约 0.6s）。
    """
    db = DEST / DB_NAME
    if not db.exists():
        return False
    size = db.stat().st_size
    if size != DB_SIZE:
        if not quiet:
            log(f"[warn] {db} 大小不符（{size} != {DB_SIZE}），需要重新解压")
        return False
    if full and sha256(db) != DB_SHA256:
        if not quiet:
            log(f"[warn] {db} SHA256 不符，需要重新解压")
        return False
    if not quiet:
        log(f"[ok] 数据已就绪：{db.relative_to(ROOT)}  {human(size)}")
        log(f"     后续：python db/snapshot.py")
    return True


def download(url: str) -> None:
    ARCHIVE.parent.mkdir(parents=True, exist_ok=True)
    tmp = ARCHIVE.with_suffix(".part")
    log(f"[1/3] 下载 {url}")
    with urllib.request.urlopen(url, timeout=120) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f)
    got = sha256(tmp)
    if ZIP_SHA256 and got != ZIP_SHA256:
        tmp.unlink()
        sys.exit(f"[fail] zip 校验失败\n  期望 {ZIP_SHA256}\n  实际 {got}")
    tmp.replace(ARCHIVE)
    log(f"      {human(ARCHIVE.stat().st_size)} -> {ARCHIVE.relative_to(ROOT)}")


def extract(force: bool = False) -> None:
    if not ARCHIVE.exists():
        sys.exit(f"[fail] 找不到 {ARCHIVE.relative_to(ROOT)}\n"
                 f"       请确认 clone 完整，或用 --url 指定下载地址。")

    got = sha256(ARCHIVE)
    if got != ZIP_SHA256:
        sys.exit(f"[fail] 仓库内 zip 校验失败\n  期望 {ZIP_SHA256}\n  实际 {got}\n"
                 f"       可能是 Git LFS 未拉取，或文件被损坏。")

    if DEST.exists() and force:
        log(f"[2/3] --force：删除旧目录 {DEST.relative_to(ROOT)}")
        shutil.rmtree(DEST)

    log(f"[2/3] 解压 -> {DEST.relative_to(ROOT)}")
    (ROOT / "data").mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(ARCHIVE) as z:
        names = z.namelist()
        z.extractall(ROOT / "data")

    # zip 内顶层目录是 geodata-teaching-v1.0/，统一改名成 geodata-teaching/
    inner = ROOT / "data" / "geodata-teaching-v1.0"
    if inner.exists():
        if DEST.exists():
            shutil.rmtree(DEST)          # 只可能是校验不通过的残留
        inner.rename(DEST)
    log(f"      {len(names)} 个文件")

    log("[3/3] 校验")
    db = DEST / DB_NAME
    if not db.exists():
        sys.exit(f"[fail] 解压后找不到 {db}")
    actual = sha256(db)
    if actual != DB_SHA256:
        sys.exit(f"[fail] 数据库校验失败\n  期望 {DB_SHA256}\n  实际 {actual}")
    log(f"      {DB_NAME} SHA256 匹配")
    log(f"[ok] 数据就绪：{DEST.relative_to(ROOT)}  {human(db.stat().st_size)}")
    log("     下一步：python db/snapshot.py")


def main() -> None:
    ap = argparse.ArgumentParser(description="准备课程数据包")
    ap.add_argument("--url", help="从该 URL 下载 zip（覆盖仓库内副本）")
    ap.add_argument("--check", action="store_true", help="只校验（完整 SHA256）")
    ap.add_argument("--fast", action="store_true",
                    help="只比文件大小，不解压不哈希（供 post-checkout 钩子使用）")
    ap.add_argument("--force", action="store_true", help="强制重新解压")
    a = ap.parse_args()

    if a.fast:
        sys.exit(0 if check_ready(quiet=True, full=False) else 1)

    if a.check:
        sys.exit(0 if check_ready(full=True) else 1)

    if not a.force and check_ready(quiet=True, full=True):
        check_ready(full=True)
        return

    if a.url:
        download(a.url)
    extract(force=a.force)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
