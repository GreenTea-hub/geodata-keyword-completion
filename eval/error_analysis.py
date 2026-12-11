# -*- coding: utf-8 -*-
"""分层错误分析（契约 T-C8）。

只出事实，不解释原因——解释是 A10 报告的事。

评测集合与 T-C6 完全一致（D22）：
    R_eval = gold ∩ {main 有输出的记录}
分层只在有 gold 的记录上做（空 gold 18 条 0/0 未定义，不进任何分母；
n_empty_gold 由 metrics_main.json 单列，这里不重复报）。

维度固定 6 个（metrics.md §9）：data_type / source_adapter / has_html /
is_truncated / has_description / title_len。n < 10 的桶合并为 `other` 并保留一行，
不删不隐藏。另出一行 dimension=overall 作对照。

F1 计算复用 eval/evaluate.py 的 score_micro，不在本文件另写一份。

用法：
    python eval/error_analysis.py --gold output/gold_300.csv \
        --pred output/results_full.csv --out output/error_analysis.csv
"""
from __future__ import annotations

import argparse
import csv
import os
import sqlite3
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from evaluate import load_gold, load_pred, score_micro  # 唯一 F1 口径

DEFAULT_DB = os.path.join(ROOT, "derived", "kw.sqlite")
DEFAULT_GOLD = os.path.join(ROOT, "output", "gold_300.csv")
DEFAULT_PRED = os.path.join(ROOT, "output", "results_full.csv")
DEFAULT_OUT = os.path.join(ROOT, "output", "error_analysis.csv")
N_DEFAULT = 5
MIN_BUCKET = 10
DIMENSIONS = ("data_type", "source_adapter", "has_html",
              "is_truncated", "has_description", "title_len")
COLUMNS = ["dimension", "bucket", "n", "micro_p", "micro_r", "micro_f1",
           "mean_pred_len", "mean_gold_len"]


def load_meta(db: str, ids: list[str]) -> dict[str, dict]:
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    cols = "record_id,data_type,source_adapter,has_description,has_html,is_truncated,title_len"
    out = {}
    for r in con.execute(f"SELECT {cols} FROM records"):
        if r["record_id"] in ids:
            out[r["record_id"]] = dict(r)
    con.close()
    return out


def bucket_of(meta: dict, dim: str) -> str:
    v = meta.get(dim)
    if dim == "title_len":
        n = int(v or 0)
        return "<=40" if n <= 40 else "41-80" if n <= 80 else ">80"
    return str(v if v is not None else "")


def row_for(dim: str, bucket: str, ids: list[str],
            gold: dict, pred: dict) -> dict:
    s = score_micro(gold, pred, ids)          # 复用 evaluate.py
    n = len(ids)
    return {
        "dimension": dim, "bucket": bucket, "n": n,
        "micro_p": s["micro_p"], "micro_r": s["micro_r"], "micro_f1": s["micro_f1"],
        "mean_pred_len": round(sum(len(pred.get(r, set())) for r in ids) / n, 4) if n else 0.0,
        "mean_gold_len": round(sum(len(gold[r]) for r in ids) / n, 4) if n else 0.0,
    }


def build(gold: dict, pred: dict, meta: dict, r_eval: list[str]) -> list[dict]:
    valid = [r for r in r_eval if gold[r]]      # 空 gold 不进分母
    rows = [dict(row_for("overall", "all", valid, gold, pred), dimension="overall")]

    for dim in DIMENSIONS:
        groups: dict[str, list[str]] = {}
        for rid in valid:
            b = bucket_of(meta.get(rid, {}), dim)
            groups.setdefault(b, []).append(rid)

        # n < 10 的桶合并到 other；other 本身若也 <10 仍保留（不许隐藏）
        big, small = {}, []
        for b, ids in sorted(groups.items()):
            if len(ids) >= MIN_BUCKET:
                big[b] = ids
            else:
                small.extend(ids)
        if small:
            big["other"] = small

        for b in sorted(big):
            rows.append(row_for(dim, b, big[b], gold, pred))
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="分层错误分析（T-C8）")
    ap.add_argument("--gold", default=DEFAULT_GOLD)
    ap.add_argument("--pred", default=DEFAULT_PRED)
    ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--n", type=int, default=N_DEFAULT)
    ap.add_argument("--out", default=DEFAULT_OUT)
    a = ap.parse_args(argv)

    gold = load_gold(a.gold)
    pred = load_pred(a.pred, a.n)
    r_eval = sorted(r for r in gold if pred.get(r))   # D22：main 有输出
    valid = [r for r in r_eval if gold[r]]
    meta = load_meta(a.db, valid)
    missing = [r for r in valid if r not in meta]
    if missing:
        sys.exit(f"[fail] records 表缺少 {len(missing)} 条评测记录的维度信息，例：{missing[:3]}")

    rows = build(gold, pred, meta, r_eval)
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    with open(a.out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

    print(f"[ok] {a.out}（{len(rows)} 行）")
    print(f"  R_eval={len(r_eval)} / 有 gold={len(valid)} / 空 gold={len(r_eval) - len(valid)}")
    for dim in ("overall",) + DIMENSIONS:
        sub = [r for r in rows if r["dimension"] == dim]
        print(f"  {dim:<17} Σn={sum(r['n'] for r in sub):>3}  桶数={len(sub)}")
    # 主轴检查
    hd = {r["bucket"]: r for r in rows if r["dimension"] == "has_description"}
    if "0" in hd and "1" in hd:
        print(f"  has_description: 0 → F1={hd['0']['micro_f1']:.4f} / "
              f"1 → F1={hd['1']['micro_f1']:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
