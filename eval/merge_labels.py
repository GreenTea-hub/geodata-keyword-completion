# -*- coding: utf-8 -*-
"""S2 仲裁的第一步：机械合并（T-S2 步骤 1）。

只做规范能直接判的两件事，不做相关性判断：
  1. 父子关系取子节点（annotation-guide §5.1）
  2. 大小写 / 标点差异在归一化阶段已经消掉（eval/kappa.py 的 norm）

其余一律留给人工：输出 `output/arbitration_300.csv`，每行一条记录，
`status` 为 `agree` / `mechanical` / `manual`，`unresolved` 列出仍需人判的词。

用法：
    python eval/merge_labels.py                 # 生成仲裁工作单
    python eval/merge_labels.py --stats         # 只看统计
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "eval"))
from kappa import load_labels, load_vocab, _is_ancestor, norm  # noqa: E402

OUT = os.path.join(ROOT, "output", "arbitration_300.csv")


def main() -> None:
    ap = argparse.ArgumentParser(description="S2 机械合并")
    ap.add_argument("--labels-dir", default=os.path.join(ROOT, "output"))
    ap.add_argument("--sample", default=os.path.join(ROOT, "data", "sample_300.csv"))
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--stats", action="store_true")
    a = ap.parse_args()

    _, paths = load_vocab()
    recs = {}
    for who in ("xjh", "wwt", "qrf"):
        recs[who.upper()] = load_labels(os.path.join(a.labels_dir, f"labels_{who}.csv"))

    rows = []
    with open(a.sample, encoding="utf-8-sig") as f:
        for s in csv.DictReader(f):
            rid, seq, anns = s["record_id"], s["seq"], s["annotators"].split("+")
            x, y = anns[0].strip(), anns[1].strip()
            A, B = recs[x].get(rid), recs[y].get(rid)
            if A is None or B is None:
                sys.exit(f"[fail] {rid} 缺 {x} 或 {y} 的标注")
            sa, sb = set(A["kw"]), set(B["kw"])
            agreed = sa & sb
            da, db = sa - sb, sb - sa
            # 父子：x 是 y 的祖先 → 丢 x 留 y；反之亦然
            drop_a = {p for p in da if any(_is_ancestor(p, c, paths) for c in db)}
            drop_b = {p for p in db if any(_is_ancestor(p, c, paths) for c in da)}
            kept = (da - drop_a) | (db - drop_b)
            # 被丢掉的父节点对应的子节点算「已解决」，其余才是真分歧
            dropped = drop_a | drop_b
            unresolved = {w for w in kept if not any(_is_ancestor(d, w, paths) for d in dropped)}
            resolved = agreed | (kept - unresolved)
            if not da and not db:
                status, reason = "agree", "两人一致"
            elif not unresolved:
                status, reason = "mechanical", "粒度分歧，取更具体的一层（§5.1）"
            else:
                status, reason = "manual", ""
            rows.append({
                "seq": seq, "record_id": rid, "谁": f"{x}|{y}",
                "标了什么": "; ".join(sorted(sa)), "另一边标了什么": "; ".join(sorted(sb)),
                "机械合并后": "; ".join(sorted(resolved)),
                "仍需人判": "; ".join(sorted(unresolved)),
                "status": status, "reason": reason,
            })

    counts = {k: sum(1 for r in rows if r["status"] == k) for k in ("agree", "mechanical", "manual")}
    print(f"共 {len(rows)} 条：agree {counts['agree']} / mechanical {counts['mechanical']} / "
          f"manual {counts['manual']}（机械可解 {counts['agree'] + counts['mechanical']} 条）")
    if a.stats:
        return

    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    with open(a.out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print(f"[ok] {a.out}")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
