# -*- coding: utf-8 -*-
"""消融实验（契约 T-C10）。

正确做法（任务卡 §4）：从候选池按 method 过滤 → 重走 merge → 重取 Top-N → 评测。
禁止在已合并的 results 上删词——那会让某条记录从 5 个词变 3 个，N 变了，指标不可比。

关键约束
--------
1. **固定同一 R_eval**（D22）：所有 variant 共用 full 方案定义的 R_eval，不各自求交集。
   n_records 一律 127，不许每个 variant 各自变。
2. 复用 `merge.merge_rows` + `run_full.build_record_labels` 重走合并链，
   复用 `evaluate.load_gold / score_micro` 算 F1——不在本文件另写一份。
3. `full` 行的 micro_f1 必须与 metrics_main.json 一致，否则说明重跑链与主方案不等价。

候选来源（按顺序尝试）
---------------------
- `--candidates` 指向的 JSONL（可多份，形如 m1_full.jsonl / m2_full.jsonl / m3_full.jsonl）
- `derived/kw.sqlite` 的 `candidates` 表（schema 见 docs/candidate-schema.md）

两者都没有时**不硬跑出一个数**：明确报缺数据并退出（任务卡「卡住时」要求 block，不自造结论）。

用法：
    python eval/ablation.py --db derived/kw.sqlite --gold output/gold_300.csv \
        --n 5 --out output/ablation.csv \
        --candidates output/m1_full.jsonl output/m2_full.jsonl output/m3_full.jsonl
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sqlite3
import sys
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "pipeline")):
    if p not in sys.path:
        sys.path.insert(0, p)

from evaluate import load_gold, load_pred, score_micro          # 唯一 F1 口径
from merge import load_jsonl, merge_rows, load_mapping, load_title_only_ids, METHOD_ORDER
from run_full import build_record_labels, filter_title_only

DEFAULT_DB = os.path.join(ROOT, "derived", "kw.sqlite")
DEFAULT_GOLD = os.path.join(ROOT, "output", "gold_300.csv")
DEFAULT_PRED = os.path.join(ROOT, "output", "results_full.csv")
DEFAULT_METRICS = os.path.join(ROOT, "output", "metrics_main.json")
DEFAULT_OUT = os.path.join(ROOT, "output", "ablation.csv")
DEFAULT_MAPPING = os.path.join(ROOT, "assets", "mapping.csv")
N_DEFAULT = 5
VARIANTS = ("full", "-M1", "-M2", "-M3")
FIELDS = ("M1", "M2", "M3")
CSV_COLUMNS = ["variant", "n_records", "micro_p", "micro_r", "micro_f1", "delta_f1"]


def load_candidates(db: str, paths: list[str]) -> list[dict]:
    """优先 JSONL；没有则从 candidates 表读。都空则返回 []。"""
    if paths:
        rows = []
        for p in paths:
            if not os.path.exists(p):
                sys.exit(f"[fail] 候选文件不存在：{p}")
            rows.extend(load_jsonl(Path(p)))
        return rows
    con = sqlite3.connect(db)
    try:
        cur = con.execute("SELECT record_id, method, keyword, score, evidence FROM candidates")
        rows = [{"record_id": r[0], "method": r[1], "keyword": r[2],
                 "score": r[3], "evidence": json.loads(r[4] or "{}")} for r in cur]
    except sqlite3.OperationalError:
        rows = []
    finally:
        con.close()
    return rows


def variant_pred(rows: list[dict], drop: str | None, topn: int,
                 mapping: dict, title_only_ids: set[str]) -> dict[str, set[str]]:
    """按 method 过滤后重走完整 merge 链，返回 record_id -> 预测词集合。"""
    kept = [r for r in rows if r["method"] != drop] if drop else list(rows)
    kept, _ = filter_title_only(kept, title_only_ids, "m1_if_hit")
    merged = merge_rows(kept, topn)
    labels = build_record_labels(merged, mapping, topn)
    return {rid: set(words) for rid, (words, _methods) in labels.items() if words}


def selftest() -> int:
    """小数据验证：按 method 过滤确实改变 Top-N，且 R_eval 固定不随 variant 变。

    不用真实候选池——那是 B9 的产物，缺失时不应阻塞逻辑自检。
    """
    rows = [
        # r1: M1 有高分词 A，M2 有 B，M3 有 C
        {"record_id": "r1", "method": "M1", "keyword": "alpha", "score": 0.9, "evidence": {}},
        {"record_id": "r1", "method": "M2", "keyword": "beta", "score": 0.8, "evidence": {}},
        {"record_id": "r1", "method": "M3", "keyword": "gamma", "score": 0.7, "evidence": {}},
        # r2: 只有 M1
        {"record_id": "r2", "method": "M1", "keyword": "delta", "score": 0.6, "evidence": {}},
    ]
    # 用空 mapping：词即自身，直接验证 merge 链
    full = variant_pred(rows, None, 2, {}, set())
    no_m1 = variant_pred(rows, "M1", 2, {}, set())
    assert full["r1"] == {"alpha", "beta"}, full      # Top-2 取分数最高的两个
    assert no_m1["r1"] == {"beta", "gamma"}, no_m1   # 去掉 M1 后 Top-2 变了
    assert "r2" in full and "r2" not in no_m1, (full, no_m1)  # r2 只有 M1，消融后无输出
    # 固定 R_eval 的效果：即使 variant 没输出，也用空集合占位，n_records 不变
    r_eval = ["r1", "r2"]
    fixed = {r: no_m1.get(r, set()) for r in r_eval}
    assert len(fixed) == 2 and fixed["r2"] == set(), fixed
    print("[ok] 按 method 过滤重走 merge：full r1={alpha,beta}，去 M1 后 r1={beta,gamma}")
    print("[ok] 固定 R_eval：r2 消融后无输出仍占位，n_records 不随 variant 变化")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="消融实验（T-C10）")
    ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--gold", default=DEFAULT_GOLD)
    ap.add_argument("--pred", default=DEFAULT_PRED, help="full 方案预测，定义 R_eval")
    ap.add_argument("--metrics", default=DEFAULT_METRICS)
    ap.add_argument("--mapping", default=DEFAULT_MAPPING)
    ap.add_argument("--candidates", nargs="+", default=[], help="M1/M2/M3 候选 JSONL")
    ap.add_argument("--n", type=int, default=N_DEFAULT)
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)

    if a.selftest:
        return selftest()

    gold = load_gold(a.gold)
    full_pred = load_pred(a.pred, a.n)
    r_eval = sorted(r for r in gold if full_pred.get(r))   # D22：固定同一 R_eval = 127
    valid_ids = [r for r in r_eval if gold[r]]             # 空 gold 不进分母

    rows = load_candidates(a.db, a.candidates)
    if not rows:
        print("[block] 候选池为空：candidates 表 0 行且未提供 m1/m2/m3_full.jsonl。",
              file=sys.stderr)
        print("[block] 按 T-C10「卡住时」不自造结论；请 B9 补 candidates 数据后重跑。",
              file=sys.stderr)
        return 2

    con = sqlite3.connect(a.db)
    mapping, _ = load_mapping(con, Path(a.mapping))
    title_only_ids = load_title_only_ids(con)
    con.close()

    scores = {}
    for v in VARIANTS:
        drop = v[1:] if v.startswith("-") else None
        pred = variant_pred(rows, drop, a.n, mapping, title_only_ids)
        # 固定 R_eval：只取该集合上的结果，variant 不各自求交集
        pred = {r: pred.get(r, set()) for r in r_eval}
        scores[v] = score_micro(gold, pred, valid_ids)

    full_f1 = scores["full"]["micro_f1"]
    if os.path.exists(a.metrics):
        main_f1 = json.load(open(a.metrics, encoding="utf-8"))["main"]["micro_f1"]
        if abs(full_f1 - main_f1) > 1e-6:
            print(f"[fail] full 行 F1={full_f1} 与 metrics_main={main_f1} 不一致，"
                  "重跑链与主方案不等价", file=sys.stderr)
            return 3

    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    with open(a.out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS, lineterminator="\n")
        w.writeheader()
        for v in VARIANTS:
            s = scores[v]
            w.writerow({
                "variant": v, "n_records": len(r_eval),
                "micro_p": s["micro_p"], "micro_r": s["micro_r"],
                "micro_f1": s["micro_f1"],
                "delta_f1": round(s["micro_f1"] - full_f1, 6),
            })

    print(f"[ok] {a.out}")
    for v in VARIANTS:
        s = scores[v]
        print(f"  {v:<6} n={len(r_eval)} F1={s['micro_f1']:.4f} "
              f"delta={s['micro_f1'] - full_f1:+.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
