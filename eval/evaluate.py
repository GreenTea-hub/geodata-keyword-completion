# -*- coding: utf-8 -*-
"""三方对比评测（契约 T-C6）。

同一把尺子量三个方案：同一份 gold、同一个 N、同一个 norm_text、一次算完。
归一化必须复用 pipeline.common.norm_text —— 在 eval 里另写一个会让 F1 静默漂移。

口径（docs/metrics.md 是唯一真相）
----------------------------------
评测集（D22，12-10）：R_eval = gold ∩ {主方案有输出的记录}。三方案裁到同一子集，
必报 coverage = |R_eval| / |gold|（现为 127/300 = 0.4233）。未覆盖的 173 条是
D1 主口径不处理的「原本已有词」记录，属业务边界，不是模型缺陷。

G(r) = gold.label_json.keywords 经 norm_text 归一去重（D19 后 free 全空）
P(r) = 预测 keywords_final 的前 N 个，经 norm_text 归一去重
micro_P = Σ|P∩G| / Σ|P|；micro_R = Σ|P∩G| / Σ|G|（空 gold 不进 R 分母）
macro_F1 = 对有 gold 的记录逐条 F1 取均值（A 12-09 定：空 gold 不进均值）
空 gold 不进任何分母，但 n_empty_gold 必须报（不许悄悄丢）

显著性（D21 / metrics.md §7）
----------------------------
bootstrap 1000 次，按记录重采样，**配对**：同一次抽样里同时算两个方案，
delta = F1_本方案 − F1_基线1，取 2.5/97.5 分位；significant = CI 下界 > 0。
禁止用「两条 CI 不重叠」的写法（那是充分非必要条件，会把真实差异误报为不显著）。

预测缺位
--------
三份预测各自按 --pred 传入。main（results_full.csv，T-B9 产物）缺位时，
main = null、missing 列出文件名，**不许拿 baseline 顶替**。
baseline0/baseline1 到位即可跑通全部逻辑；main 到位后换 --pred 重跑即终稿，不改代码。

用法
----
    python eval/evaluate.py --gold output/gold_300.csv \
        --pred baseline0=output/baseline0.csv \
        --pred baseline1=output/baseline1.csv \
        --pred main=output/results_full.csv \
        --n 5 --out output/metrics_main.json
    python eval/evaluate.py --selftest      # 手算 3 条样例
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import random
import sys
from typing import Callable

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from pipeline.common import norm_text  # 唯一归一化口径，禁止在 eval 重写

DEFAULT_GOLD = os.path.join(ROOT, "output", "gold_300.csv")
DEFAULT_OUT = os.path.join(ROOT, "output", "metrics_main.json")
N_DEFAULT = 5
N_BOOT = 1000
SEED = 20261203
BASELINE_HIT_RATE = 0.087
PRED_NAMES = ("main", "baseline0", "baseline1")


# ---------- 读入 ----------

def load_gold(path: str) -> dict[str, set[str]]:
    """record_id -> 归一化去重后的 gold 受控词集合。"""
    out: dict[str, set[str]] = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            lab = json.loads(row["label_json"])
            words = {norm_text(str(w)) for w in (lab.get("keywords") or [])}
            words.discard("")
            out[row["record_id"]] = words
    return out


def load_pred(path: str, n: int) -> dict[str, set[str]]:
    """record_id -> 前 n 个预测词（归一化去重，保序）。"""
    out: dict[str, set[str]] = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            kws = json.loads(row["keywords_final"])
            picked: list[str] = []
            for w in kws[:n]:
                x = norm_text(str(w))
                if x and x not in picked:
                    picked.append(x)
            out[row["record_id"]] = set(picked)
    return out


def load_vocab(path: str | None = None) -> set[str]:
    """GCMD 全词表（归一化），用于判定受控词命中。"""
    p = path or os.path.join(ROOT, "assets", "gcmd.json")
    with open(p, encoding="utf-8") as f:
        g = json.load(f)
    return {norm_text(t["name"]) for t in g["terms"]} - {""}


# ---------- 指标 ----------

def score_micro(gold: dict[str, set[str]], pred: dict[str, set[str]], ids: list[str]) -> dict:
    """micro P/R/F1 + sum_P/sum_G；ids 已排除空 gold。"""
    hit = sum_p = sum_g = 0
    for rid in ids:
        g, p = gold[rid], pred.get(rid, set())
        hit += len(g & p)
        sum_p += len(p)
        sum_g += len(g)
    precision = hit / sum_p if sum_p else 0.0
    recall = hit / sum_g if sum_g else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    return {"micro_p": round(precision, 6), "micro_r": round(recall, 6),
            "micro_f1": round(f1, 6), "sum_hit": hit, "sum_P": sum_p, "sum_G": sum_g}


def score_macro(gold: dict[str, set[str]], pred: dict[str, set[str]], ids: list[str]) -> float:
    """逐条 F1 均值；只对有 gold 的记录（A 12-09 定）。"""
    vals = []
    for rid in ids:
        g, p = gold[rid], pred.get(rid, set())
        den = len(g) + len(p)
        vals.append(2 * len(g & p) / den if den else 0.0)
    return round(sum(vals) / len(vals), 6) if vals else 0.0


def controlled_hit(pred: dict[str, set[str]], vocab: set[str],
                   ids: list[str]) -> tuple[float, float]:
    """口径 A（词级）/ B（记录级）。分母 = 有补全结果的记录（本次为全部评测记录）。"""
    total = hit = 0
    recs_with = recs_hit = 0
    for rid in ids:
        words = pred.get(rid, set())
        if not words:
            continue
        recs_with += 1
        h = sum(1 for w in words if w in vocab)
        total += len(words)
        hit += h
        if h:
            recs_hit += 1
    a = hit / total if total else 0.0
    b = recs_hit / recs_with if recs_with else 0.0
    return round(a, 6), round(b, 6)


def bootstrap_ci(gold: dict[str, set[str]], pred: dict[str, set[str]],
                 ids: list[str], n_boot: int, seed: int) -> dict:
    """按记录重采样算 micro_F1 的 95% CI。"""
    rng = random.Random(seed)
    vals = []
    for _ in range(n_boot):
        sample = [rng.choice(ids) for _ in ids]
        vals.append(score_micro(gold, pred, sample)["micro_f1"])
    vals.sort()
    lo = vals[int(0.025 * n_boot)]
    hi = vals[min(n_boot - 1, int(0.975 * n_boot))]
    return {"ci95": [round(lo, 6), round(hi, 6)], "n_boot": n_boot, "seed": seed}


def paired_delta(gold: dict[str, set[str]], pred_a: dict[str, set[str]],
                 pred_b: dict[str, set[str]], ids: list[str],
                 n_boot: int, seed: int) -> dict:
    """配对 bootstrap：同一次抽样同时算两个方案的 micro_F1 差值。

    判据写死：差值 CI 下界 > 0（D21）。禁止拿两条边际 CI 比上下界。
    """
    rng = random.Random(seed)
    diffs = []
    for _ in range(n_boot):
        sample = [rng.choice(ids) for _ in ids]
        fa = score_micro(gold, pred_a, sample)["micro_f1"]
        fb = score_micro(gold, pred_b, sample)["micro_f1"]
        diffs.append(fa - fb)
    diffs.sort()
    lo = diffs[int(0.025 * n_boot)]
    hi = diffs[min(n_boot - 1, int(0.975 * n_boot))]
    point_a = score_micro(gold, pred_a, ids)["micro_f1"]
    point_b = score_micro(gold, pred_b, ids)["micro_f1"]
    return {
        "delta": round(point_a - point_b, 6),
        "ci95": [round(lo, 6), round(hi, 6)],
        "paired": True,
        "significant": bool(lo > 0),
        "n_boot": n_boot,
        "seed": seed,
    }


# ---------- 组装 ----------

def build(gold: dict[str, set[str]], preds: dict[str, dict[str, set[str]]],
          n: int, n_boot: int, seed: int, pred_paths: dict[str, str]) -> dict:
    """主口径只在 R_eval 上算（D22）：R_eval = gold 与「主方案有输出」的交集。

    三个方案裁到同一子集，coverage = |R_eval| / |gold| 必报。
    main 缺位时不构造 R_eval（禁止拿 baseline 顶替），退回全 300 条仅作脚本自检。
    """
    all_ids = sorted(gold)
    missing = [os.path.basename(pred_paths[k]) for k in PRED_NAMES if k not in preds]

    if "main" in preds:
        # D22：主方案有输出的记录（有非空预测词）才算进评测集
        main_out = {r for r, words in preds["main"].items() if words}
        eval_ids = [r for r in all_ids if r in main_out]
        provisional = False
    else:
        # main 缺位：仅跑通逻辑用，标记 provisional，禁止当终稿
        eval_ids = all_ids
        provisional = True

    valid_ids = [r for r in eval_ids if gold[r]]          # 空 gold 不进 R 分母
    empty_ids = [r for r in eval_ids if not gold[r]]
    coverage = len(eval_ids) / len(all_ids) if all_ids else 0.0

    out: dict = {
        "n_records": len(eval_ids),
        "coverage": round(coverage, 6),
        "n_gold_total": len(all_ids),
        "n_evaluated": len(valid_ids),
        "n_empty_gold": len(empty_ids),
        "N": n,
        "sum_G": sum(len(gold[r]) for r in valid_ids),
        "granularity": "keyword-level-micro-primary",
        "normalization": "pipeline.common.norm_text",
        "label_set": "gold keywords (controlled only, D19)",
        "eval_set": "R_eval (records where main has output, D22)" if not provisional
                    else "all gold (provisional: main missing)",
        "provisional": provisional,
        "missing": missing,
        "empty_gold_ids": empty_ids,
    }

    for name in PRED_NAMES:
        if name not in preds:
            out[name] = None
            continue
        p = preds[name]
        rec = score_micro(gold, p, valid_ids)
        rec["macro_f1"] = score_macro(gold, p, valid_ids)
        rec.update(bootstrap_ci(gold, p, valid_ids, n_boot, seed))
        rec["n_records"] = len(valid_ids)
        out[name] = rec

    # 受控词命中率是本方案（main）的指标；main 缺位时记 null，禁止拿 0.0
    # 冒充「命中率为零」——那是危险的无声误读。
    if "main" in preds:
        vocab = load_vocab()
        hit_a, hit_b = controlled_hit(preds["main"], vocab, eval_ids)
    else:
        hit_a = hit_b = None
    out["controlled_hit_rate_A"] = hit_a
    out["controlled_hit_rate_B"] = hit_b
    out["baseline_hit_rate"] = BASELINE_HIT_RATE

    # 配对：本方案 vs 基线1，在 R_eval 上算（D22）。
    # main 缺位时用 baseline1 vs baseline0 跑通逻辑，标明 provisional，禁止当终稿。
    if "main" in preds and "baseline1" in preds:
        out["paired_delta"] = paired_delta(gold, preds["main"], preds["baseline1"],
                                            valid_ids, n_boot, seed)
        out["paired_delta"]["a"] = "main"
        out["paired_delta"]["b"] = "baseline1"
    elif "baseline1" in preds and "baseline0" in preds:
        d = paired_delta(gold, preds["baseline1"], preds["baseline0"],
                         valid_ids, n_boot, seed)
        d.update({"a": "baseline1", "b": "baseline0", "provisional": True})
        out["paired_delta"] = d
    else:
        out["paired_delta"] = None
    return out


# ---------- 手算自检 ----------

def selftest() -> int:
    """3 条记录手算对照：证明 micro/macro 与空 gold 处理正确。"""
    gold = {"r1": {"sea ice", "arctic"}, "r2": {"snow"}, "r3": set()}
    pred = {"r1": {"sea ice", "wrong"}, "r2": set(), "r3": {"ghost"}}
    valid = ["r1", "r2"]

    # 手算：命中 1（r1 的 sea ice）；Σ|P|=2，Σ|G|=3
    # micro_P=1/2=0.5, micro_R=1/3≈0.333333, F1=2*0.5*0.333333/(0.833333)=0.4
    # r1 F1=2*1/(2+2)=0.5；r2 F1=0 → macro=(0.5+0)/2=0.25
    s = score_micro(gold, pred, valid)
    assert s["sum_hit"] == 1 and s["sum_P"] == 2 and s["sum_G"] == 3, s
    assert abs(s["micro_p"] - 0.5) < 1e-9, s
    assert abs(s["micro_r"] - 1 / 3) < 1e-6, s
    assert abs(s["micro_f1"] - 0.4) < 1e-6, s
    m = score_macro(gold, pred, valid)
    assert abs(m - 0.25) < 1e-9, m
    # 配对差值符号：pred 与自身比 delta=0，CI 含 0 → 不显著
    d = paired_delta(gold, pred, pred, valid, 100, SEED)
    assert d["delta"] == 0 and not d["significant"], d
    print("[ok] 手算 3 条：命中1/ΣP=2/ΣG=3 → P=0.5 R=0.3333 F1=0.4；macro=0.25")
    print("[ok] 配对自检：同方案 delta=0，CI 含 0 → significant=false")
    return 0


def parse_pred(s: str) -> tuple[str, str]:
    """接受 name=path 或裸 path（按文件名推断）。"""
    if "=" in s:
        name, path = s.split("=", 1)
        if name not in PRED_NAMES:
            raise ValueError(f"预测名必须是 {PRED_NAMES} 之一，当前 {name!r}")
        return name, path
    base = os.path.basename(s)
    if "baseline0" in base:
        return "baseline0", s
    if "baseline1" in base:
        return "baseline1", s
    return "main", s


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="三方对比评测（T-C6）")
    ap.add_argument("--gold", default=DEFAULT_GOLD)
    ap.add_argument("--pred", action="append", default=[],
                    help="name=path，可重复；name ∈ main/baseline0/baseline1")
    ap.add_argument("--n", type=int, default=N_DEFAULT)
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--n-boot", type=int, default=N_BOOT)
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)

    if a.selftest:
        return selftest()
    if not os.path.exists(a.gold):
        sys.exit(f"[fail] 找不到 gold：{a.gold}")
    if not a.pred:
        sys.exit("[fail] 至少要传一份 --pred（如 --pred baseline0=output/baseline0.csv）")

    pred_paths = dict(parse_pred(x) for x in a.pred)
    preds = {}
    for name, path in pred_paths.items():
        if not os.path.exists(path):
            print(f"[warn] {name} 的预测文件不存在：{path}（该方案记为 null）")
            continue
        preds[name] = load_pred(path, a.n)

    result = build(load_gold(a.gold), preds, a.n, a.n_boot, a.seed, pred_paths)
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
        f.write("\n")

    print(f"[ok] {a.out}")
    print(f"  R_eval {result['n_records']} / gold {result['n_gold_total']} "
          f"（coverage={result['coverage']:.4f}）"
          f"｜有效 {result['n_evaluated']} / 空 gold {result['n_empty_gold']}"
          f"｜ΣG={result['sum_G']}｜N={a.n}")
    if result["provisional"]:
        print("  [warn] main 缺位，当前是全 gold 的 provisional 结果，不是终稿")
    for name in PRED_NAMES:
        r = result[name]
        if r is None:
            print(f"  {name:<10} null（缺位）")
        else:
            print(f"  {name:<10} P={r['micro_p']:.4f} R={r['micro_r']:.4f} "
                  f"F1={r['micro_f1']:.4f} macro={r['macro_f1']:.4f} CI={r['ci95']}")
    if result["paired_delta"]:
        d = result["paired_delta"]
        print(f"  paired {d['a']}-{d['b']}: delta={d['delta']:.4f} CI={d['ci95']} "
              f"significant={d['significant']}{'（provisional）' if d.get('provisional') else ''}")
    if result["missing"]:
        print(f"  missing: {result['missing']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
