# -*- coding: utf-8 -*-
"""建库 + 快照 + 抽样清单落库（契约 C1）。

运行：
    python scripts/fetch_data.py        # 先解压数据包（clone 后只需一次）
    python db/snapshot.py --src <数据包目录> --db derived/kw.sqlite
    # --src 默认 data/geodata-teaching，也就是 fetch_data.py 的解压位置

它做四件事，任何一步失败都必须中断：
    1. 校验原始库 SHA256 与本文件 SHA256_EXPECTED 一致
    2. 校验记录数 = 20000
    3. 按 db/schema.sql 建派生库
    4. 写 records 快照 + sample_list（从 data/sample_300.csv 读）

设计约束（见 docs/decision-log.md）：
    - 原始库只读打开（mode=ro），不做任何写入
    - 派生控制变量在此统一计算，下游脚本不得重算
    - 同一输入重复运行，records 表内容必须逐行一致
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import sqlite3
import sys
from datetime import datetime

# 原始库校验和，由 scripts/build_assets.py 输出。第一次运行后确认无误再固定。
SHA256_EXPECTED = "fd0e8ff31057f2d86248d8eb243cf41f2625f51d2e3b6f744091cb8e7f6967ca"
EXPECTED_ROWS = 20000

# 与 docs/metrics.md 第 4 节保持一致的判定口径
HTML_TAG_LIMIT = 1000          # description 硬截断长度
TRUNC_THRESHOLD = 1000


def log(m: str) -> None:
    print(m, flush=True)


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def derive_flags(title: str, desc: str, kw_raw: str) -> dict:
    """派生控制变量。判定口径改动必须同步 docs/metrics.md，否则指标不可比。"""
    desc = desc or ""
    title = title or ""
    kw = kw_raw or ""
    kw_missing = kw.strip() in ("", "[]")
    return {
        "has_description": 1 if desc.strip() else 0,
        "has_html": 1 if ("<" in desc and ">" in desc) else 0,
        "has_newline": 1 if ("\n" in desc or "\r" in desc) else 0,
        "is_truncated": 1 if len(desc) >= TRUNC_THRESHOLD else 0,
        "desc_len": len(desc),
        "title_len": len(title),
        "n_keywords": 0 if kw_missing else len(json.loads(kw)) if kw.strip().startswith("[") else 0,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="data/geodata-teaching",
                    help="数据包目录（含 geodata-teaching.db）。默认用 fetch_data.py 解压出的位置")
    ap.add_argument("--db", default="derived/kw.sqlite", help="派生库输出路径")
    ap.add_argument("--schema", default="db/schema.sql")
    ap.add_argument("--sample", default="data/sample_300.csv")
    ap.add_argument("--skip-sha", action="store_true", help="跳过 SHA256 校验（仅首次建库调试用）")
    a = ap.parse_args()

    src_db = os.path.join(a.src, "geodata-teaching.db")
    if not os.path.exists(src_db):
        sys.exit(f"[fail] 找不到原始库：{src_db}")

    # ---- 1. 校验 ----
    actual_sha = sha256_file(src_db)
    log(f"[1/4] 原始库 SHA256 = {actual_sha}")
    if not a.skip_sha and actual_sha != SHA256_EXPECTED:
        sys.exit(f"[fail] SHA256 不匹配\n  期望 {SHA256_EXPECTED}\n  实际 {actual_sha}\n"
                 f"  数据包被改过，或用了错误版本。不要用 --skip-sha 绕过，先查清楚。")

    src = sqlite3.connect(f"file:{src_db}?mode=ro", uri=True)
    n = src.execute("SELECT COUNT(*) FROM datasets").fetchone()[0]
    log(f"[2/4] 记录数 = {n}")
    if n != EXPECTED_ROWS:
        sys.exit(f"[fail] 记录数应为 {EXPECTED_ROWS}，实际 {n}")

    # ---- 2. 建库 ----
    os.makedirs(os.path.dirname(a.db) or ".", exist_ok=True)
    if os.path.exists(a.db):
        log(f"[warn] {a.db} 已存在，将被重建（原文件先备份为 .bak）")
        os.replace(a.db, a.db + ".bak")
    con = sqlite3.connect(a.db)
    with open(a.schema, encoding="utf-8") as f:
        con.executescript(f.read())
    log(f"[3/4] schema 已应用 -> {a.db}")

    # ---- 3. 写快照 ----
    cols = ("id, title, description, keywords, doi, data_type, source_adapter, "
            "spatial_bbox, temporal_start, temporal_end, license, accessibility, "
            "distributions, is_deleted")
    rows = src.execute(f"SELECT {cols} FROM datasets ORDER BY id").fetchall()
    payload = []
    for r in rows:
        f = derive_flags(r[1], r[2], r[3])
        payload.append((r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], r[9],
                        r[10], r[11], r[12], r[13],
                        f["has_description"], f["has_html"], f["has_newline"],
                        f["is_truncated"], f["desc_len"], f["title_len"],
                        f["n_keywords"], actual_sha))
    con.executemany(
        "INSERT INTO records (record_id,title,description,keywords_raw,doi,data_type,"
        "source_adapter,spatial_bbox,temporal_start,temporal_end,license,accessibility,"
        "distributions,is_deleted,has_description,has_html,has_newline,is_truncated,"
        "desc_len,title_len,n_keywords,snapshot_sha) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        payload)

    # ---- 4. 抽样清单落库 ----
    n_sample = 0
    if os.path.exists(a.sample):
        with open(a.sample, encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                con.execute(
                    "INSERT INTO sample_list (seq, record_id, stratum, annotators, seed) "
                    "VALUES (?,?,?,?,?)",
                    (int(row["seq"]), row["record_id"], row["stratum"],
                     row["annotators"], 20261203))
                n_sample += 1
    con.execute("INSERT INTO meta (key,value) VALUES (?,?)",
                ("built_at", datetime.now().isoformat(timespec="seconds")))
    con.execute("INSERT INTO meta (key,value) VALUES (?,?)", ("src_sha256", actual_sha))
    con.execute("INSERT INTO meta (key,value) VALUES (?,?)", ("src_rows", str(n)))
    con.commit()

    # ---- 校验结果 ----
    got = con.execute("SELECT COUNT(*) FROM records").fetchone()[0]
    log(f"[4/4] records={got}  sample_list={n_sample}")
    con.close()
    src.close()

    if got != EXPECTED_ROWS:
        sys.exit(f"[fail] 快照行数 {got} != {EXPECTED_ROWS}")
    log("[ok] 快照完成。下游所有脚本只读这个库。")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
