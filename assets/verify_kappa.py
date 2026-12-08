# -*- coding: utf-8 -*-
"""Kappa 复算脚本（A 侧独立实现，用于核对 eval/kappa.py 的口径）。

为什么要有这个脚本
------------------
12-08 我给 C 的两组参考值（0.463/0.356/0.301）复现不出来，原因是**我的算法错了**：
把 `free_keywords` 里的词并进标签集合，但词域仍然是 GCMD 全词表（|V| = 2775）——
这些自由词不在词表里，没有对应的列，却被算进了 n10/n01，而 n00 仍按 |V| 扣减，
行列和与 N 不相等，Kappa 被人为压低。这是我的错，不是 C 的实现问题。

正确做法有两种，本脚本都输出：
  ① 主口径：判定域 = GCMD 词表，标签集合只取 `keywords`（自由词按定义不在词域内，无列可判）
  ② 敏感性：把词域扩到 |V ∪ 全部标注词|，自由词获得自己的列，再算一次
两者之差 = "自由词造成的分歧"，这个差本身是可解释的发现，不是误差。

用法
----
    python assets/verify_kappa.py
    python assets/verify_kappa.py --labels-dir output --json /tmp/k.json
"""

from __future__ import annotations

import argparse
import itertools
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def norm(s: str) -> str:
    """与 tasks/T-C7.md §5 逐字一致：小写 → 非字母数字/斜杠换空格 → 压缩空白。"""
    s = s.lower()
    s = re.sub(r"[^a-z0-9\s/]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def load_vocab() -> set[str]:
    g = json.loads((ROOT / "assets" / "gcmd.json").read_text(encoding="utf-8"))
    return {norm(t["name"]) for t in g["terms"]}


def load_labels(path: Path) -> dict[str, tuple[set[str], set[str]]]:
    """record_id -> (受控词集合, 自由词集合)，均已归一化。"""
    import csv

    out: dict[str, tuple[set[str], set[str]]] = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            lab = json.loads(row["label_json"])
            kw = {norm(k) for k in lab.get("keywords") or [] if k.strip()}
            fr = {norm(x) for x in lab.get("free_keywords") or [] if x.strip()}
            out[row["record_id"]] = (kw, fr)
    return out


def kappa(pairs: list[tuple[set[str], set[str]]], vocab: set[str]) -> dict:
    """逐 (记录, 词) 二值判定累加成 2×2 表后算 Cohen's Kappa。"""
    n11 = n10 = n01 = 0
    for a, b in pairs:
        n11 += len(a & b)
        n10 += len(a - b)
        n01 += len(b - a)
    n = len(pairs) * len(vocab)
    n00 = n - n11 - n10 - n01
    if n00 < 0:  # 标签集合里有词不在词域内 -> 算术不成立，直接报错而不是静默出错数
        raise ValueError(
            f"标签集合含词域外的词：n11+n10+n01={n11 + n10 + n01} > N={n}。"
            "主口径请只取 keywords；若要含自由词，词域必须扩到 V∪标注词。"
        )
    po = (n11 + n00) / n
    pa = (n11 + n10) / n
    pb = (n11 + n01) / n
    pe = pa * pb + (1 - pa) * (1 - pb)
    return {
        "n": len(pairs),
        "units": n,
        "n11": n11,
        "n10": n10,
        "n01": n01,
        "po": round(po, 6),
        "pe": round(pe, 6),
        "kappa": round((po - pe) / (1 - pe), 4),
    }


def jaccard_mean(pairs: list[tuple[set[str], set[str]]]) -> float:
    vals = []
    for a, b in pairs:
        u = a | b
        vals.append(len(a & b) / len(u) if u else 1.0)
    return round(sum(vals) / len(vals), 4)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--labels-dir", default=str(ROOT / "output"))
    ap.add_argument("--json", default="")
    a = ap.parse_args()

    vocab = load_vocab()
    d = Path(a.labels_dir)
    L = {
        "XJH": load_labels(d / "labels_xjh.csv"),
        "WWT": load_labels(d / "labels_wwt.csv"),
        "QRF": load_labels(d / "labels_qrf.csv"),
    }
    print(f"词表 {len(vocab)} 个归一化词名｜标注 " + " / ".join(f"{k} {len(v)}" for k, v in L.items()))
    print()

    out: dict = {"vocab_size": len(vocab), "pairs": [], "sensitivity": {"including_free": []}}
    print(f"{'组':<10}{'n':>4}{'主 κ':>8}{'含 free κ':>11}{'Jaccard(主)':>13}{'Po(主)':>10}")
    for x, y in itertools.combinations(L, 2):
        inter = sorted(set(L[x]) & set(L[y]))
        kw_pairs = [(L[x][r][0], L[y][r][0]) for r in inter]
        all_pairs = [(L[x][r][0] | L[x][r][1], L[y][r][0] | L[y][r][1]) for r in inter]
        v_ext = vocab | {w for p in all_pairs for s in p for w in s}

        m = kappa(kw_pairs, vocab)
        s = kappa(all_pairs, v_ext)
        jm = jaccard_mean(kw_pairs)
        print(f"{x}-{y:<6}{m['n']:>4}{m['kappa']:>8.3f}{s['kappa']:>11.3f}{jm:>13.3f}{m['po']:>10.5f}")
        out["pairs"].append({"a": x, "b": y, **m, "agreement": jm})
        out["sensitivity"]["including_free"].append({"a": x, "b": y, **s})

    ks = sorted(p["kappa"] for p in out["pairs"])
    out["median"] = ks[len(ks) // 2]
    out["min"] = ks[0]
    sks = sorted(p["kappa"] for p in out["sensitivity"]["including_free"])
    out["sensitivity"]["median"] = sks[len(sks) // 2]
    out["sensitivity"]["min"] = sks[0]
    out["threshold"] = 0.75
    out["passed"] = out["median"] >= 0.75
    print()
    print(f"主口径  中位 {out['median']:.3f} / 最小 {out['min']:.3f}"
          f"  → {'过' if out['passed'] else '未过'} 0.75 门槛")
    print(f"含 free 中位 {out['sensitivity']['median']:.3f} / 最小 {out['sensitivity']['min']:.3f}"
          f"（差 {out['median'] - out['sensitivity']['median']:+.3f} = 自由词分歧）")

    if a.json:
        Path(a.json).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[ok] {a.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
