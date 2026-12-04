# -*- coding: utf-8 -*-
"""导出某位标注人的标注结果（T-S1 的交付物）。

为什么需要它：`service/app.py` 把标注写进 `derived/kw.sqlite` 的 `annotations` 表，
而 T-S1 要求每人交一份 `output/labels_<角色>.csv`。没有这个脚本，三个人只能手抄
SQLite 查询结果——既容易漏行，也容易把 label_json 的引号弄坏。

用法：
    python scripts/export_labels.py --annotator QRF
    # -> output/labels_qrf.csv（200 行 + 表头）

    python scripts/export_labels.py --annotator XJH WWT QRF   # 三个都导，本地核对用

输出列严格照 tasks/T-S1.md 第 5 节：
    record_id,label_json,seconds,ts

只导出「属于该标注人队列」的记录（`v_pending.annotators` 含他），
防止误标别的区间的记录混进金标。
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DB = os.path.join(ROOT, "derived", "kw.sqlite")
ANNOTATORS = ("XJH", "WWT", "QRF")
EXPECTED_SELF = 200          # 每人 200 条（T-S1）


def export_one(con: sqlite3.Connection, annotator: str, out: str) -> dict:
    rows = con.execute(
        "SELECT a.record_id, a.label_json, a.seconds, a.ts, s.seq "
        "FROM annotations a JOIN sample_list s ON s.record_id = a.record_id "
        "WHERE a.annotator = ? AND instr('+' || s.annotators || '+', ?) > 0 "
        "ORDER BY s.seq",
        (annotator, annotator),
    ).fetchall()

    total = con.execute(
        "SELECT COUNT(*) FROM sample_list WHERE instr('+' || annotators || '+', ?) > 0",
        (annotator,),
    ).fetchone()[0]

    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    bad_json = 0
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["record_id", "label_json", "seconds", "ts"])
        for rid, label, seconds, ts, _seq in rows:
            try:
                obj = json.loads(label)
                if not isinstance(obj, dict) or "keywords" not in obj:
                    bad_json += 1
            except (TypeError, ValueError):
                bad_json += 1
            w.writerow([rid, label, "" if seconds is None else seconds, ts])

    secs = [r[2] for r in rows if r[2] is not None]
    return {
        "annotator": annotator, "out": out, "rows": len(rows), "queue": total,
        "missing": total - len(rows),
        "avg_seconds": round(sum(secs) / len(secs), 1) if secs else None,
        "bad_json": bad_json,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="导出标注结果（T-S1）")
    ap.add_argument("--annotator", nargs="+", required=True, choices=ANNOTATORS)
    ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--out-dir", default=os.path.join(ROOT, "output"))
    ap.add_argument("--strict", action="store_true",
                    help="行数不等于队列条数时非零退出（交接前用）")
    a = ap.parse_args()

    if not os.path.exists(a.db):
        sys.exit(f"[fail] 找不到派生库 {a.db}；先 python db/snapshot.py")

    con = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
    results = []
    for name in a.annotator:
        out = os.path.join(a.out_dir, f"labels_{name.lower()}.csv")
        results.append(export_one(con, name, out))
    con.close()

    print("=" * 62)
    for r in results:
        print(f"{r['annotator']}: {r['rows']}/{r['queue']} 条 -> {r['out']}")
        if r["avg_seconds"] is not None:
            print(f"  平均耗时 {r['avg_seconds']}s/条；未标 {r['missing']} 条")
        if r["bad_json"]:
            print(f"  [warn] {r['bad_json']} 行 label_json 解析异常")
    print("=" * 62)

    bad = [r for r in results if r["missing"] or r["bad_json"]]
    if a.strict and bad:
        sys.exit(f"[fail] 未达成交付标准：{[r['annotator'] for r in bad]}")
    if bad:
        print("[warn] 有人还没标完或存在异常行；这份 CSV 不能当最终交付物")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
