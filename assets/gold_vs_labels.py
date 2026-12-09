# -*- coding: utf-8 -*-
"""gold 与标注者的一致性（描述性记录，不作验收指标）。

为什么单独一个脚本
------------------
`assets/verify_kappa.py` 算的是**标注者之间**的一致性（B-C / A-B / A-C），
用来决定要不要进第三轮对齐。这里算的是 **gold 与标注者**之间的一致性，
回答的是另一个问题：仲裁把标注改动了多少、往哪个方向改。

**这个数不能当验收指标。** gold 是在 B/C 的分歧上人工二选一来的，
它的词集合基本就是「B∪C 的候选里被采纳的那些」，因此它衡量的是
**采纳率**，不是**准确率**——不存在独立于被测对象的真值。
用途仅限：说明 gold 相对标注群体的偏离方向与幅度。

口径与 D17 一致
---------------
- 逐 (记录, 词) 二值判定，词域取**全词表**（|V| = gcmd.json 归一化词名去重）
- 只算 keywords，free_keywords 不进（D19）
- n00 = |V| − n11 − n10 − n01

用法
----
    python assets/gold_vs_labels.py
    python assets/gold_vs_labels.py --json output/gold_vs_labels.json
"""

from __future__ import annotations

import argparse
import collections
import csv
import json
from pathlib import Path

from verify_kappa import kappa, load_labels, load_vocab, norm

ROOT = Path(__file__).resolve().parents[1]
GOLD = ROOT / "output" / "gold_300.csv"


def load_gold() -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    with GOLD.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            lab = json.loads(row["label_json"])
            out[row["record_id"]] = {norm(k) for k in lab.get("keywords") or [] if k.strip()}
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--labels-dir", default=str(ROOT / "output"))
    ap.add_argument("--json", default="")
    a = ap.parse_args()

    vocab = load_vocab()
    gold = load_gold()
    ldir = Path(a.labels_dir)

    people = {
        "B": ldir / "labels_wwt.csv",
        "C": ldir / "labels_qrf.csv",
    }

    report: dict = {"vocab": len(vocab), "gold_records": len(gold), "pairs": {}}

    print(f"词域 |V| = {len(vocab)}   gold 记录 = {len(gold)}")
    print(f"{'对照':<10}{'条数':>6}{'n11':>7}{'n10':>7}{'n01':>7}{'kappa':>8}")
    print("-" * 46)

    loaded = {}
    for who, path in people.items():
        if not path.exists():
            print(f"{who}: 缺文件 {path.name}")
            continue
        loaded[who] = load_labels(path)
        common = sorted(set(gold) & set(loaded[who]))
        pairs = [(gold[r], loaded[who][r][0]) for r in common]
        m = kappa(pairs, vocab)
        report["pairs"][f"gold-{who}"] = dict(m, records=len(common))
        print(f"gold-{who:<5}{m['n']:>6}{m['n11']:>7}{m['n10']:>7}{m['n01']:>7}{m['kappa']:>8.3f}")

    # 对照：B 与 C 之间（D17 主口径值，应复现 0.478/0.585 一线）
    if len(loaded) == 2:
        common = sorted(set(loaded["B"]) & set(loaded["C"]))
        m = kappa([(loaded["B"][r][0], loaded["C"][r][0]) for r in common], vocab)
        report["pairs"]["B-C"] = dict(m, records=len(common))
        print(f"{'B-C':<10}{m['n']:>6}{m['n11']:>7}{m['n10']:>7}{m['n01']:>7}{m['kappa']:>8.3f}")

    print("\n改动方向（gold 相对标注者）")
    for who in loaded:
        common = sorted(set(gold) & set(loaded[who]))
        tightened = added = 0
        only_this_keep_gold_drop = only_this_keep_gold_keep = 0
        rec_multi = collections.Counter()
        for r in common:
            g, p = gold[r], loaded[who][r][0]
            keep_gold = g - p                       # gold 收、标注者没标
            drop = p - g                           # 标注者标了、gold 删
            tightened += len(drop)
            added += len(keep_gold)
            if keep_gold:
                rec_multi[r] = len(keep_gold)
        print(
            f"  {who}: 标注者标了而 gold 删掉 {tightened} 词／"
            f"gold 新增标注者没标的 {added} 词（涉及 {len(rec_multi)} 条记录）"
        )

    if a.json:
        Path(a.json).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n[ok] {a.json}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
