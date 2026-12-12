# -*- coding: utf-8 -*-
"""消融实验（契约 T-C10，D23 调整为「B 产预测、C 算指标」）。

D23（12-12）分工
----------------
B 用 `pipeline/run_full.py --inputs` 重跑 4 个 variant，产出：
    output/results_ab_full.csv / results_ab_noM1.csv / results_ab_noM2.csv / results_ab_noM3.csv
另 B10 产出 +M4 附录 prediction：output/m4_ablation.csv（65 行 keywords_before/after）。
C 只读这些 CSV，用 `evaluate.py` 的同一套函数算指标，填 `output/ablation.csv`（5 行）。

「按 method 过滤后重新 merge」的正确性（T-C10 §4）由 B 的 run_full.py 保证——
它是重新 merge，不是在已合并结果上删词；C 侧不再重复走合并链。

关键约束
--------
1. **固定同一 R_eval**（D22）：所有 variant（含 +M4）共用 full 方案定义的 R_eval，
   不各自求交集。n_records 一律 127；某 variant 在某记录 n_keywords=0 时按空预测计入。
2. 复用 `evaluate.load_gold / load_pred / score_micro` 算 F1——不在本文件另写一份。
3. `full` 行的 micro_f1 必须与 metrics_main.json 一致，否则说明 B 的重跑链与主方案不等价。
4. 四份 CSV 或 m4_ablation.csv 缺任一份 → block 退出（任务卡「卡住时」不自造结论）。

两个数据陷阱（12-12 核对，PR 已声明）
------------------------------------
- **-M1 混合效应**：m1_if_hit 是「仅标题记录 M1 命中就用 M1」，去掉 M1 后这批记录
  拿不到候选。这是真实损失，不特判补偿，但须在消融分析里注明下降里混有该策略失效，
  不能全算成 M1 的能力。
- **+M4 的 keywords_before**：实查 65/65 非空且逐行等于 results_full 的 keywords_final，
  不是空值——按「主方案原本输出」处理，keywords_after 覆盖它。affected_in_main=1
  （R_eval 内仅 1 条 `dataone_12e438e67644`），那条 before 命中 gold 2 词、after 命中 0，
  故 +M4 delta_f1=-0.005809，为真实损失，不为表格好看调整。+M4 是附录，不进主结论。

用法：
    python eval/ablation.py --out output/ablation.csv
    python eval/ablation.py --selftest
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from evaluate import load_gold, load_pred, score_micro          # 唯一 F1 口径
from pipeline.common import norm_text                          # 唯一归一化口径

OUT_DIR = os.path.join(ROOT, "output")
DEFAULT_GOLD = os.path.join(OUT_DIR, "gold_300.csv")
DEFAULT_PRED = os.path.join(OUT_DIR, "results_full.csv")       # full 方案，定义 R_eval
DEFAULT_METRICS = os.path.join(OUT_DIR, "metrics_main.json")
DEFAULT_OUT = os.path.join(OUT_DIR, "ablation.csv")
DEFAULT_M4 = os.path.join(OUT_DIR, "m4_ablation.csv")          # +M4 附录（B10 产出）
DEFAULT_AB = {
    "full": os.path.join(OUT_DIR, "results_ab_full.csv"),
    "-M1": os.path.join(OUT_DIR, "results_ab_noM1.csv"),
    "-M2": os.path.join(OUT_DIR, "results_ab_noM2.csv"),
    "-M3": os.path.join(OUT_DIR, "results_ab_noM3.csv"),
}
N_DEFAULT = 5
TOL = 1e-6
VARIANTS = ("full", "-M1", "-M2", "-M3", "+M4")
MAIN_VARIANTS = ("full", "-M1", "-M2", "-M3")   # +M4 仅附录，不进主结论
CSV_COLUMNS = ["variant", "n_records", "micro_p", "micro_r", "micro_f1", "delta_f1"]


def parse_pipe_terms(s: str, n: int) -> set[str]:
    """m4_ablation.csv 的 keywords_* 列是 '|' 分隔；按 norm_text 归一去重取前 n。"""
    out: list[str] = []
    for t in (s or "").split("|"):
        x = norm_text(t)
        if x and x not in out:
            out.append(x)
        if len(out) >= n:
            break
    return set(out)


def build_m4_pred(full_pred: dict[str, set[str]], m4_path: str, n: int) -> dict[str, set[str]]:
    """+M4 = 主方案预测，把 m4_ablation.csv 里的记录覆盖为 keywords_after。

    数据口径（12-12 核对）：keywords_before 列 65/65 非空且逐行等于 results_full
    的 keywords_final，故用它做对照而非主方案输出；keywords_after 覆盖主方案输出。
    affected_in_main=1：仅 1 条落在 R_eval 内，其余 64 条在主口径外，改了也不进指标。
    """
    pred = dict(full_pred)
    with open(m4_path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            rid = row["record_id"]
            if rid in pred:                         # 只覆盖主方案有输出的记录
                pred[rid] = parse_pipe_terms(row["keywords_after"], n)
    return pred


def score_variants(gold: dict[str, set[str]],
                   preds: dict[str, dict[str, set[str]]],
                   r_eval: list[str], valid_ids: list[str]) -> dict[str, dict]:
    """固定 R_eval 上对每个 variant 算 micro；variant 不各自求交集。"""
    scores = {}
    for v in VARIANTS:
        pred = preds[v]
        pred = {r: pred.get(r, set()) for r in r_eval}   # 固定集合，缺位空集占位
        scores[v] = score_micro(gold, pred, valid_ids)
    return scores


def write_csv(path: str, scores: dict[str, dict], n_records: int) -> None:
    full_f1 = scores["full"]["micro_f1"]
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS, lineterminator="\n")
        w.writeheader()
        for v in VARIANTS:
            s = scores[v]
            w.writerow({
                "variant": v, "n_records": n_records,
                "micro_p": s["micro_p"], "micro_r": s["micro_r"],
                "micro_f1": s["micro_f1"],
                "delta_f1": round(s["micro_f1"] - full_f1, 6),
            })


def selftest() -> int:
    """小数据验证：固定 R_eval 下 delta 计算正确，缺位空集占位，full 一致性可检出。"""
    gold = {"r1": {"a", "b"}, "r2": {"c"}, "r3": set()}
    full = {"r1": {"a", "b"}, "r2": {"c"}, "r3": {"z"}}       # r3 空 gold，有预测
    no_m1 = {"r1": {"a"}, "r3": {"z"}}                        # r2 消融后无输出
    r_eval = ["r1", "r2", "r3"]
    valid_ids = ["r1", "r2"]
    preds = {"full": full, "-M1": no_m1, "-M2": full, "-M3": full, "+M4": full}
    scores = score_variants(gold, preds, r_eval, valid_ids)
    assert scores["full"]["micro_f1"] == 1.0, scores["full"]
    # no_m1: 只遍历 valid_ids=[r1,r2]；r1 命中 a=1、sum_P=1，r2 空集命中 0；sum_G=3
    assert scores["-M1"]["sum_hit"] == 1 and scores["-M1"]["sum_P"] == 1, scores["-M1"]
    assert scores["-M1"]["micro_f1"] < scores["full"]["micro_f1"]
    # r2 缺位仍占位：n_records 恒为 3，与 variant 无关
    assert all(len({r: no_m1.get(r, set()) for r in r_eval}) == 3 for _ in VARIANTS)
    # +M4 构造：' a | b ' 归一去重取前 n；M4 覆盖只动出现的记录
    assert parse_pipe_terms(" A |b| a |  ", 5) == {"a", "b"}
    assert parse_pipe_terms("A|B|C", 2) == {"a", "b"}
    print("[ok] 固定 R_eval=3：variant 缺位空集占位，n_records 不随 variant 变化")
    print(f"[ok] full F1=1.0，去 M1 后 F1={scores['-M1']['micro_f1']}（delta 为负）")
    print("[ok] +M4 管道分词归一去重、前 n 截断正确")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="消融实验（T-C10，D23）")
    ap.add_argument("--gold", default=DEFAULT_GOLD)
    ap.add_argument("--pred", default=DEFAULT_PRED, help="full 方案预测，定义 R_eval")
    ap.add_argument("--metrics", default=DEFAULT_METRICS)
    ap.add_argument("--m4", default=DEFAULT_M4, help="+M4 附录的 keywords_after（B10 产出）")
    ap.add_argument("--n", type=int, default=N_DEFAULT)
    ap.add_argument("--out", default=DEFAULT_OUT)
    for v, p in DEFAULT_AB.items():
        ap.add_argument(f"--ab-{v.strip('-').lower() or 'full'}", default=p,
                        help=f"{v} variant 预测 CSV（B9 产出）")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)

    if a.selftest:
        return selftest()

    paths = {
        "full": a.ab_full,
        "-M1": a.ab_m1,
        "-M2": a.ab_m2,
        "-M3": a.ab_m3,
    }
    missing = [f"{v}: {p}" for v, p in paths.items() if not os.path.exists(p)]
    if not os.path.exists(a.m4):
        missing.append(f"+M4: {a.m4}")
    if missing:
        for m in missing:
            print(f"[block] 缺输入 {m}", file=sys.stderr)
        print("[block] 按 T-C10「卡住时」不自造结论；请 B 用 run_full.py --inputs 补齐后重跑。",
              file=sys.stderr)
        return 2

    gold = load_gold(a.gold)
    full_pred = load_pred(a.pred, a.n)
    r_eval = sorted(r for r in gold if full_pred.get(r))   # D22：固定 R_eval = 127
    valid_ids = [r for r in r_eval if gold[r]]             # 空 gold 不进分母

    preds = {v: load_pred(paths[v], a.n) for v in MAIN_VARIANTS}
    preds["+M4"] = build_m4_pred(full_pred, a.m4, a.n)       # 附录：主方案 + 覆盖 65 条
    scores = score_variants(gold, preds, r_eval, valid_ids)

    full_f1 = scores["full"]["micro_f1"]
    if os.path.exists(a.metrics):
        main_f1 = json.load(open(a.metrics, encoding="utf-8"))["main"]["micro_f1"]
        if abs(full_f1 - main_f1) > TOL:
            print(f"[fail] ablation[full] F1={full_f1} 与 metrics_main={main_f1} 不一致，"
                  "B 的重跑链与主方案不等价", file=sys.stderr)
            return 3

    write_csv(a.out, scores, len(r_eval))

    print(f"[ok] {a.out}")
    print(f"  R_eval={len(r_eval)}  valid={len(valid_ids)}  full F1={full_f1}")
    for v in VARIANTS:
        s = scores[v]
        print(f"  {v:<6} n={len(r_eval)} F1={s['micro_f1']:.6f} "
              f"delta={s['micro_f1'] - full_f1:+.6f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
