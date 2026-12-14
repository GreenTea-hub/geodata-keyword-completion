# -*- coding: utf-8 -*-
"""一键复现（T-C12）：从干净 clone 跑到 metrics_final.json。

用法：
    python run_all.py                 # 全流程
    python run_all.py --skip-full     # 跳过全量补全（快，用于日常验证）
    python run_all.py --from eval     # 从某一步开始（env/fetch/snapshot/pipeline/eval/finalize）

设计约束（任务卡 §5/§7）
------------------------
1. 所有路径基于 Path(__file__).parent，不依赖当前工作目录，不用相对 ../。
2. 开头 reconfigure(encoding='utf-8')，Windows GBK 控制台打印中文不崩。
3. 每步打印 [n/7] 进度、记耗时；失败立刻停，打印「下一步该做什么」。
4. 不依赖绝对路径；macOS/Windows 都能跑。
5. 只调度已有脚本，不改 pipeline/*.py、eval/*.py、db/snapshot.py。

两个数据源缺口（干净 clone 里没有，必须现场生成）
------------------------------------------------
- 三路 jsonl 按 AGENTS 铁律 3 不入库；生成器默认名 m1.jsonl，run_full 要 m1_full.jsonl，
  故显式 --out 对齐：m1_full / m3_full / m2_full.jsonl（m2 必带 --only-missing，B9 口径）。
- baseline0/1.csv 从不入库；由 eval/baseline.py 现场生成并留档，口径为 T-C5 §5 原命令
  `--limit 300`（300 条金标语料，D24 定稿）——**不是** --scope main（后者得 0.0331，
  前者得 0.0414，B11 已逐位证明；两种口径差异是参数不是 sklearn 版本）。
- 消融读仓库已提交的 results_ab_*.csv（D23），不在此重跑。

可复现校验（本卡的核心，不只是"能跑"）
--------------------------------------
evaluate 重跑到 **output/metrics_main_recomputed.json**（不覆盖入库的 metrics_main.json，
后者是 T-C6 冻结 G4 终稿）。随后逐项比对四项：
    main.micro_f1 / baseline1.micro_f1 / delta_vs_b1.delta / delta_vs_b1.ci95
不一致即 fail，打印冻结值与重算值两侧——这才证明"从数据到数字"真的复现了。

finalize 同时落 metrics.json 与 metrics_final.json（同一份内容，消除仓库里两份不同步）。
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except AttributeError:
    pass

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output"
PY = sys.executable

# (key, 显示名, 失败提示)
STEPS = [
    ("env",       "校验环境",            "检查 python 版本与 requirements.txt 依赖"),
    ("fetch",     "数据包解压",          "python scripts/fetch_data.py"),
    ("snapshot",  "建派生库",            "python db/snapshot.py"),
    ("pipeline",  "流水线 m1→m3→m2→merge", "检查 data/ 是否解压、assets/mapping.csv 是否存在"),
    ("eval",      "评测 baseline / evaluate 重算校验 / ablation / error_analysis", "检查 output/ 下 gold_300.csv 与 results_ab_*.csv"),
    ("finalize",  "指标定稿",            "检查前三步是否都产出"),
]
STEP_TOTAL = len(STEPS)


class Timer:
    def __init__(self) -> None:
        self.rows: list[tuple[str, float]] = []
        self._t = 0.0

    def start(self) -> None:
        self._t = time.monotonic()

    def lap(self, name: str) -> float:
        d = time.monotonic() - self._t
        self.rows.append((name, d))
        self._t = time.monotonic()
        return d

    def report(self) -> None:
        print("\n" + "=" * 56)
        print("耗时表")
        print("-" * 56)
        for name, d in self.rows:
            print(f"  {name:<42} {fmt(d)}")
        total = sum(d for _, d in self.rows)
        print("-" * 56)
        print(f"  {'总计':<42} {fmt(total)}")
        print("=" * 56)


def fmt(sec: float) -> str:
    return f"{sec:.1f}s" if sec < 60 else f"{int(sec // 60)}m{sec % 60:.1f}s"


def run(cmd: list[str], timer: Timer | None = None, label: str | None = None) -> None:
    """跑一条命令；失败立刻 SystemExit，带完整命令与下一步提示。"""
    print(f"    $ {' '.join(cmd)}", flush=True)
    t = time.monotonic()
    r = subprocess.run(cmd, cwd=ROOT)
    if r.returncode != 0:
        print(f"\n[fail] 命令失败（exit {r.returncode}）：{' '.join(cmd)}", file=sys.stderr)
        raise SystemExit(r.returncode)
    if timer is not None and label:
        d = time.monotonic() - t
        timer.rows.append((label, d))


def step_header(i: int, name: str) -> None:
    print(f"\n[{i}/{STEP_TOTAL}] {name} ...", flush=True)


def check_env() -> None:
    if sys.version_info < (3, 10):
        raise SystemExit(f"[fail] 需要 Python >= 3.10，当前 {sys.version.split()[0]}")
    missing: list[str] = []
    for mod in ("pandas", "sklearn", "jieba", "numpy", "flask"):
        try:
            __import__(mod)
        except ImportError:
            missing.append(mod)
    if missing:
        raise SystemExit(
            "[fail] 缺依赖：" + ", ".join(missing) +
            "\n       下一步：pip install -r requirements.txt"
        )
    if not (ROOT / "data" / "_archive" / "geodata-teaching-v1.0.zip").exists():
        raise SystemExit("[fail] 数据包 zip 缺失；确认 clone 完整，git lfs / zip 是否随仓库")
    for f in ("output/metrics_main.json", "output/gold_300.csv",
              "output/results_ab_full.csv", "output/m4_ablation.csv",
              "assets/mapping.csv"):
        if not (ROOT / f).exists():
            raise SystemExit(f"[fail] 入库产物缺失：{f}；确认从 main 完整 clone")


def step_pipeline(timer: Timer) -> None:
    """三路 jsonl 现场生成 + merge；显式 --out 对齐 run_full 的默认输入名。"""
    need = OUT / "results_full.csv"
    jobs = [
        ("m1", [PY, "pipeline/m1_vocab.py", "--out", "output/m1_full.jsonl"]),
        ("m3", [PY, "pipeline/m3_stat.py", "--out", "output/m3_full.jsonl"]),
        ("m2", [PY, "pipeline/m2_similar.py", "--only-missing", "--out", "output/m2_full.jsonl"]),
        ("merge", [PY, "pipeline/run_full.py",
                   "--mapping", "assets/mapping.csv", "--topn", "5",
                   "--title-only-policy", "m1_if_hit", "--sort", "priority",
                   "--out", str(need.relative_to(ROOT))]),
    ]
    for label, cmd in jobs:
        run(cmd, timer, label)


# 可复现校验的四项（D24：从数据到数字，逐字段对齐冻结终稿）
CHECK_FIELDS = (
    ("main.micro_f1",        ("main", "micro_f1")),
    ("baseline1.micro_f1",   ("baseline1", "micro_f1")),
    ("delta_vs_b1.delta",    ("paired_delta", "delta")),
    ("delta_vs_b1.ci95",     ("paired_delta", "ci95")),
)


def verify_recompute(frozen_path: Path, recomputed_path: Path) -> None:
    """比对冻结终稿与重算结果的四项；不一致 fail 并打印两侧值。"""
    frozen = json.loads(frozen_path.read_text(encoding="utf-8"))
    recal = json.loads(recomputed_path.read_text(encoding="utf-8"))
    bad: list[str] = []
    print("    [verify] 冻结值 vs 重算值（四项）：")
    for label, (sec, key) in CHECK_FIELDS:
        fv, rv = frozen[sec][key], recal[sec][key]
        ok = fv == rv
        mark = "一致" if ok else "**不一致**"
        print(f"      {label:<24} {fv}  /  {rv}  {mark}")
        if not ok:
            bad.append(f"{label}: 冻结={fv} 重算={rv}")
    if bad:
        print("\n[fail] 重算与冻结终稿不一致，可复现性校验未通过：", file=sys.stderr)
        for b in bad:
            print(f"  - {b}", file=sys.stderr)
        print("  下一步：核对 baseline 口径是否 --limit 300（D24）、results_full.csv 是否一致。",
              file=sys.stderr)
        raise SystemExit(4)
    print("    [verify] 四项逐字段一致 ✓")


def step_eval(timer: Timer) -> None:
    """baseline 现场生成（--limit 300，D24）→ evaluate 重算并校验 → ablation → error_analysis。"""
    b0, b1 = OUT / "baseline0.csv", OUT / "baseline1.csv"
    # D24：T-C5 §5 原命令 --limit 300（300 条金标语料），不是 --scope main
    run([PY, "eval/baseline.py", "--mode", "b0", "--limit", "300", "--out", str(b0.relative_to(ROOT))],
        timer, "baseline0")
    run([PY, "eval/baseline.py", "--mode", "b1", "--limit", "300", "--out", str(b1.relative_to(ROOT))],
        timer, "baseline1")
    # evaluate 重算到独立文件，不覆盖入库冻结终稿 metrics_main.json
    recal = OUT / "metrics_main_recomputed.json"
    run([PY, "eval/evaluate.py", "--gold", "output/gold_300.csv",
         "--pred", f"baseline0={b0.relative_to(ROOT)}",
         "--pred", f"baseline1={b1.relative_to(ROOT)}",
         "--pred", "main=output/results_full.csv",
         "--n", "5", "--out", str(recal.relative_to(ROOT))], timer, "evaluate")
    verify_recompute(OUT / "metrics_main.json", recal)
    # ablation 读仓库已提交的 results_ab_*.csv（D23），+M4 附录行，不重跑 merge
    run([PY, "eval/ablation.py"], timer, "ablation")
    run([PY, "eval/error_analysis.py"], timer, "error_analysis")


def step_finalize(timer: Timer) -> None:
    # 落 metrics.json，再复制成 metrics_final.json —— 同一次 finalize，两份一致
    run([PY, "eval/finalize.py", "--out", "output/metrics.json"], timer, "finalize")
    src, dst = OUT / "metrics.json", OUT / "metrics_final.json"
    shutil.copyfile(src, dst)
    print(f"    [copy] {src.name} -> {dst.name}（两份一致，消除不同步）")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="一键复现（T-C12）")
    ap.add_argument("--skip-full", action="store_true",
                    help="跳过流水线全量补全，直接用已有 results_full.csv")
    ap.add_argument("--from", dest="start", default="env",
                    choices=[k for k, _, _ in STEPS],
                    help="从某一步开始（用于断点重跑）")
    a = ap.parse_args(argv)

    print("=" * 56)
    print("T-C12 一键复现 run_all")
    print(f"Python {sys.version.split()[0]}  ROOT={ROOT}")
    print("=" * 56)

    order = [k for k, _, _ in STEPS]
    if a.start != "env":
        if a.start not in order:
            raise SystemExit(f"[fail] 未知步骤 {a.start}")
        order = order[order.index(a.start):]

    timer = Timer()
    for i, (key, name, hint) in enumerate(STEPS, 1):
        if key not in order:
            continue
        if key == "pipeline" and a.skip_full:
            print(f"\n[{i}/{STEP_TOTAL}] {name} ... 跳过（--skip-full，使用已有 results_full.csv）")
            continue
        step_header(i, name)
        timer.start()
        try:
            if key == "env":
                check_env()
                timer.rows.append(("env 校验", time.monotonic() - timer._t))
            elif key == "fetch":
                run([PY, "scripts/fetch_data.py"], timer, "fetch_data")
            elif key == "snapshot":
                run([PY, "db/snapshot.py"], timer, "snapshot")
            elif key == "pipeline":
                step_pipeline(timer)
            elif key == "eval":
                step_eval(timer)
            elif key == "finalize":
                step_finalize(timer)
        except SystemExit:
            print(f"\n[下一步] {hint}", file=sys.stderr)
            raise

    timer.report()
    final = OUT / "metrics_final.json"
    print(f"\n[done] 全部完成，定稿：{final}")
    print("  核对：metrics_final.json 与 main 分支版本应逐字段一致（generated_at/git_commit 除外）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
