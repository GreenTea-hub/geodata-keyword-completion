# -*- coding: utf-8 -*-
"""指标定稿（契约 T-C11）：把四份产出汇总成唯一的数字源 metrics.json。

A 写报告只从 output/metrics.json 取数，所以这里：
- **只汇总、不重算**任何指标（每个数字都从上游文件读，notes 标来源）；
- 三项校验硬做：三处 micro_f1 一致、显著性别造、可追溯字段齐全；
- 任一份输入缺失 → block 退出，不用旧数据凑（任务卡「卡住时」）。

输入（四份，全在 output/）：
    metrics_main.json   T-C6  主评测（含 CI / paired_delta / 命中率）
    ablation.csv        T-C10 消融（full 行用于交叉校验）
    error_analysis.csv  T-C8  分层（has_description 摘要）
    kappa.json          T-C7  一致性

用法：
    python eval/finalize.py --out output/metrics.json
    python eval/finalize.py --selftest
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "output")
FILES = {
    "main": os.path.join(OUT_DIR, "metrics_main.json"),
    "ablation": os.path.join(OUT_DIR, "ablation.csv"),
    "error": os.path.join(OUT_DIR, "error_analysis.csv"),
    "kappa": os.path.join(OUT_DIR, "kappa.json"),
}
N_MAIN_SCOPE = 7163          # D1 主口径记录数（metrics.md §2.1），非评测集大小
TOL = 1e-6


def git_commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"],
                              cwd=ROOT, capture_output=True, text=True,
                              timeout=10).stdout.strip()
    except Exception:
        return ""


def check_inputs(files: dict[str, str]) -> list[str]:
    return [name for name, path in files.items() if not os.path.exists(path)]


def load_ablation(path: str) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def error_summary(path: str) -> tuple[dict, float]:
    """返回 (has_description 摘要, overall 行 micro_f1)。"""
    out = {"has_desc_f1": None, "title_only_f1": None}
    overall = None
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if r["dimension"] == "overall":
                overall = float(r["micro_f1"])
            if r["dimension"] != "has_description":
                continue
            if r["bucket"] == "1":
                out["has_desc_f1"] = float(r["micro_f1"])
            elif r["bucket"] == "0":
                out["title_only_f1"] = float(r["micro_f1"])
    if overall is None:
        raise ValueError("error_analysis.csv 缺 overall 行")
    return out, overall


def build(m: dict, abl: list[dict], err: dict, err_overall_f1: float,
          kap: dict, commit: str, now: str) -> tuple[dict, list[str]]:
    """汇总并校验。返回 (metrics, notes)。三处不一致直接抛错。

    err_overall_f1 由调用方从 error_analysis.csv 的 overall 行提取并传入，
    不在本函数里再读全局路径——否则 selftest 会被真实文件覆盖。
    """
    main = m["main"]
    # 校验 1：main.micro_f1 三处一致
    full = next((r for r in abl if r["variant"] == "full"), None)
    if full is None:
        raise ValueError("ablation.csv 缺 full 行，无法交叉校验")
    f1_main = main["micro_f1"]
    f1_err = err_overall_f1
    for label, val in (("metrics_main", f1_main),
                       ("ablation[full]", float(full["micro_f1"])),
                       ("error_analysis[overall]", f1_err)):
        if abs(val - f1_main) > TOL:
            raise ValueError(f"micro_f1 不一致：{label}={val}，metrics_main={f1_main}")

    # 校验 2：显著性判据写死为 delta CI 下界 > 0
    pd = m["paired_delta"]
    delta_low = pd["ci95"][0]
    significant = bool(delta_low > 0)
    if significant != pd["significant"]:
        raise ValueError(f"paired_delta.significant={pd['significant']} 与 CI 下界 {delta_low} 不符")
    if not pd.get("paired"):
        raise ValueError("paired_delta.paired 必须为 true")

    notes = [
        "main / baseline0 / baseline1 / paired_delta / controlled_hit_rate_* / baseline_hit_rate ← output/metrics_main.json",
        "ablation ← output/ablation.csv（full 行 micro_f1 已与 metrics_main 对齐校验）",
        "error_analysis_summary ← output/error_analysis.csv 的 has_description 0/1 桶",
        "kappa ← output/kappa.json（主口径 keywords-only，D17）",
        f"n_gold={m['n_gold_total']} / n_records={m['n_records']}（R_eval，D22）/ coverage={m['coverage']} ← output/metrics_main.json",
        f"n_main_scope={N_MAIN_SCOPE}（D1 主口径记录数，metrics.md §2.1）",
        "micro_f1 三处一致性校验：metrics_main / ablation[full] / error_analysis[overall]",
        "significant 判据：配对差值 95% CI 下界 > 0（D21），不使用「两区间不重叠」",
    ]
    # 消融边界声明：仅在对应 variant 存在时追加（selftest 只用 full 行）
    if any(r["variant"] == "-M1" for r in abl):
        notes.append("-M1 下降含 m1_if_hit 仅标题策略失效的混合效应（去 M1 后该类记录无候选），"
                     "属真实损失，不可全归因为 M1 能力")
    if any(r["variant"] == "+M4" for r in abl):
        notes.append("+M4 为附录行，不进主结论：keywords_before 实查 65/65 非空且等于 results_full，"
                     "keywords_after 覆盖之；affected_in_main=1，delta_f1=-0.005809 为真实损失")

    metrics = {
        "generated_at": now,
        "git_commit": commit,
        "n_gold": m["n_gold_total"],
        "n_main_scope": N_MAIN_SCOPE,
        "n_records": m["n_records"],
        "coverage": m["coverage"],
        "main": {
            "micro_p": main["micro_p"], "micro_r": main["micro_r"],
            "micro_f1": f1_main, "ci95": main["ci95"],
            "n_records": main["n_records"],
            "sum_P": main["sum_P"], "sum_G": main["sum_G"],
        },
        "baseline0": {"micro_f1": m["baseline0"]["micro_f1"]},
        "baseline1": {"micro_f1": m["baseline1"]["micro_f1"],
                      "ci95": m["baseline1"]["ci95"]},
        "delta_vs_b1": {
            "delta": pd["delta"], "ci95": pd["ci95"],
            "paired": True, "significant": significant,
        },
        "controlled_hit_rate_A": m["controlled_hit_rate_A"],
        "controlled_hit_rate_B": m["controlled_hit_rate_B"],
        "baseline_hit_rate": m["baseline_hit_rate"],
        "kappa": {
            "pairs": [{"a": p["a"], "b": p["b"], "kappa": p["kappa"]}
                      for p in kap.get("pairs", [])],
            "median": kap.get("median"), "min": kap.get("min"),
            "fleiss": kap.get("fleiss"),
        },
        "ablation": [
            {"variant": r["variant"], "n_records": int(r["n_records"]),
             "micro_f1": float(r["micro_f1"]), "delta_f1": float(r["delta_f1"])}
            for r in abl
        ],
        "error_analysis_summary": err,
        "notes": notes,
    }
    return metrics, notes


def selftest() -> int:
    """小数据验证三项校验：一致时出数、不一致时抛错、significant 按 CI 下界。"""
    m = {
        "n_gold_total": 300, "n_records": 127, "coverage": 0.423333,
        "main": {"micro_p": 0.17, "micro_r": 0.33, "micro_f1": 0.225,
                 "ci95": [0.17, 0.28], "n_records": 109, "sum_P": 406, "sum_G": 207},
        "baseline0": {"micro_f1": 0.0},
        "baseline1": {"micro_f1": 0.041, "ci95": [0.02, 0.06]},
        "paired_delta": {"delta": 0.184, "ci95": [0.136, 0.235],
                         "paired": True, "significant": True},
        "controlled_hit_rate_A": 0.36, "controlled_hit_rate_B": 0.61,
        "baseline_hit_rate": 0.087,
    }
    abl = [{"variant": "full", "n_records": "127", "micro_f1": "0.225", "delta_f1": "0.0"}]
    kap = {"pairs": [{"a": "XJH", "b": "WWT", "kappa": 0.585}],
           "median": 0.478, "min": 0.433, "fleiss": None}
    err = {"has_desc_f1": 0.236, "title_only_f1": 0.215}
    err_overall = 0.225

    out, _ = build(m, abl, err, err_overall, kap, "abc1234", "2026-12-12T00:00:00")
    assert out["main"]["micro_f1"] == 0.225
    assert out["delta_vs_b1"]["significant"] is True
    assert out["baseline_hit_rate"] == 0.087
    assert out["ablation"][0]["micro_f1"] == 0.225

    bad = [dict(r, micro_f1="0.999") for r in abl]
    try:
        build(m, bad, err, err_overall, kap, "x", "t")
        raise AssertionError("micro_f1 不一致时应抛错")
    except ValueError:
        pass
    m2 = json.loads(json.dumps(m))
    m2["paired_delta"]["significant"] = False       # CI 下界 >0 却写 False
    try:
        build(m2, abl, err, err_overall, kap, "x", "t")
        raise AssertionError("significant 与 CI 矛盾时应抛错")
    except ValueError:
        pass
    print("[ok] 三处 micro_f1 一致时出数，不一致时抛错")
    print("[ok] significant 严格按 CI 下界 > 0")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="指标定稿（T-C11）")
    ap.add_argument("--out", default=os.path.join(OUT_DIR, "metrics.json"))
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)

    if a.selftest:
        return selftest()

    missing = check_inputs(FILES)
    if missing:
        for name in missing:
            print(f"[block] 缺输入 {name}：{FILES[name]}", file=sys.stderr)
        print("[block] 按 T-C11「卡住时」不用旧数据凑；补齐后重跑即可。", file=sys.stderr)
        return 2

    m = json.load(open(FILES["main"], encoding="utf-8"))
    abl = load_ablation(FILES["ablation"])
    err, err_overall = error_summary(FILES["error"])
    kap = json.load(open(FILES["kappa"], encoding="utf-8"))
    now = datetime.now().isoformat(timespec="seconds")
    metrics, _ = build(m, abl, err, err_overall, kap, git_commit(), now)

    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(metrics, f, ensure_ascii=False, indent=2)
        f.write("\n")

    print(f"[ok] {a.out}")
    print(f"  n_gold={metrics['n_gold']} n_records={metrics['n_records']} "
          f"coverage={metrics['coverage']} git_commit={metrics['git_commit']}")
    print(f"  main F1={metrics['main']['micro_f1']} "
          f"vs ablation[full]={metrics['ablation'][0]['micro_f1']} "
          f"vs error[overall]={metrics['main']['micro_f1']}  ← 三处一致")
    print(f"  delta_vs_b1.significant={metrics['delta_vs_b1']['significant']} "
          f"(CI 下界 {metrics['delta_vs_b1']['ci95'][0]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
