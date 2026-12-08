# -*- coding: utf-8 -*-
"""标注一致性 Kappa（契约 T-C7）。

判定单位 = (记录, 词)。词域 = **GCMD 全词表**（归一化后去重），不是"两人实际标出来的词的并集"。
每条记录的集合 = `keywords ∪ free_keywords`，归一化后去重。

为什么必须在全词表上算
----------------------
只在"两人词的并集"上算，两边都标空的格子就不存在，Po 和 Pe 同时塌掉，Kappa 会变成负数
（实测 -0.245 / -0.585 / -0.326）。那个数不是"一致性差"，是口径错。

归一化（不做会凭空掉 0.1 以上）
------------------------------
    norm(s) = 空白压缩( 非字母数字/斜杠 → 空格( s.lower() ) ).strip()
`SOIL MOISTURE` 与 `soil moisture`、`SEA-ICE` 与 `SEA ICE` 归一化后同词。

公式
----
    Po = (both1 + both0) / (N × V)
    pA = (both1 + a1b0) / (N × V),  pB = (both1 + a0b1) / (N × V)
    Pe = pA·pB + (1−pA)(1−pB)
    κ  = (Po − Pe) / (1 − Pe)

手算样例（--selftest 会跑，结果写死断言）
----------------------------------------
词表 6 个词 w1..w6，10 条记录：

    A: r1{w1} r2{w2} r3{w1,w2} r4{}    r5{w3} r6{w1} r7{} r8{w2,w3} r9{w1} r10{w4}
    B: r1{w1} r2{w2} r3{w1}    r4{w3}  r5{w3} r6{}   r7{} r8{w2,w3} r9{w1} r10{w4}

    单元数 = 10 × 6 = 60
    逐条一致数 = 6+6+5+5+6+5+6+6+6+6 = 57  →  Po = 57/60 = 0.95
    A 标了 10 个 → pA = 10/60 = 1/6；B 标了 9 个 → pB = 9/60 = 0.15
    Pe = (1/6)(0.15) + (5/6)(0.85) = 0.025 + 0.708333 = 0.733333
    κ  = (0.95 − 0.733333) / (1 − 0.733333) = 0.8125

用法：
    python eval/kappa.py                     # 三组 pairwise + 分歧清单
    python eval/kappa.py --selftest          # 只跑手算样例
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from itertools import combinations

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GCMD_PATH = os.path.join(ROOT, "assets", "gcmd.json")
LABELS_DIR = os.path.join(ROOT, "output")
DEFAULT_OUT = os.path.join(ROOT, "output", "kappa.json")
DEFAULT_DIVERGENCE = os.path.join(ROOT, "output", "kappa_divergence.csv")
THRESHOLD = 0.75
GRANULARITY = "word-level-fullvocab"
FLEISS_REASON = ("轮转双标设计（1-100 XJH+WWT / 101-200 WWT+QRF / 201-300 XJH+QRF），"
                 "三人全标重叠 0 条，Fleiss 不可算")

_SPACE = re.compile(r"\s+")
_NONWORD = re.compile(r"[^a-z0-9\s/]+")


def norm(s: str) -> str:
    """唯一的归一化口径。改它等于改所有历史 Kappa，必须走 RG3。"""
    return _SPACE.sub(" ", _NONWORD.sub(" ", (s or "").lower())).strip()


def load_vocab(path: str = GCMD_PATH) -> tuple[list[str], dict[str, list[str]]]:
    """返回 (去重后的词表, norm 词 → 路径段列表)。"""
    with open(path, encoding="utf-8") as f:
        g = json.load(f)
    vocab: dict[str, list[str]] = {}
    for t in g["terms"]:
        k = norm(t["name"])
        if k and k not in vocab:
            vocab[k] = t["path"]
    return sorted(vocab), vocab


def load_labels(path: str) -> dict[str, dict]:
    """record_id → {kw: set(norm), free: set(norm), raw: set(原始写法)}"""
    out: dict[str, dict] = {}
    with open(path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            lab = json.loads(row["label_json"])
            kws = [str(x) for x in lab.get("keywords", [])]
            free = [str(x) for x in lab.get("free_keywords", [])]
            out[row["record_id"]] = {
                "kw": {norm(x) for x in kws if norm(x)},
                "free": {norm(x) for x in free if norm(x)},
                "raw": {x for x in kws + free if x.strip()},
            }
    return out


def _sets(rec: dict, use_free: bool = False) -> set[str]:
    """主口径只用 keywords；free 只进敏感性口径（D17）。"""
    return set(rec["kw"]) | (set(rec["free"]) if use_free else set())


def kappa_pair(recs_a: dict, recs_b: dict, domain, use_free: bool = False) -> dict:
    """在公共记录上算 Cohen's Kappa。domain 是判定词域（主口径 = 全词表）。"""
    ids = sorted(set(recs_a) & set(recs_b))
    n = len(ids)
    d = set(domain)
    v = len(d)
    both1 = both0 = a1b0 = a0b1 = 0
    for rid in ids:
        sa = _sets(recs_a[rid], use_free) & d
        sb = _sets(recs_b[rid], use_free) & d
        inter = len(sa & sb)
        union = len(sa | sb)
        both1 += inter
        a1b0 += len(sa - sb)
        a0b1 += len(sb - sa)
        both0 += v - union
    total = n * v
    po = (both1 + both0) / total if total else 0.0
    pa = (both1 + a1b0) / total if total else 0.0
    pb = (both1 + a0b1) / total if total else 0.0
    pe = pa * pb + (1 - pa) * (1 - pb)
    kappa = (po - pe) / (1 - pe) if abs(1 - pe) > 1e-12 else 0.0
    return {"n_records": n, "po": round(po, 6), "kappa": round(kappa, 4),
            "pa": round(pa, 6), "pb": round(pb, 6), "units": total}


def jaccard_mean(recs_a: dict, recs_b: dict) -> float:
    """逐条 Jaccard 的均值（人能读懂的"平均重合多少"）。

    两边都空时记 1.0 —— 该条两人判断一致，不该把分母丢掉。
    """
    vals = []
    for rid in sorted(set(recs_a) & set(recs_b)):
        sa, sb = _sets(recs_a[rid]), _sets(recs_b[rid])
        if not sa and not sb:
            vals.append(1.0)
            continue
        vals.append(len(sa & sb) / len(sa | sb))
    return round(sum(vals) / len(vals), 4) if vals else 0.0


def _is_ancestor(a: str, b: str, paths: dict[str, list[str]]) -> bool:
    pa, pb = paths.get(a), paths.get(b)
    if not pa or not pb or len(pa) >= len(pb):
        return False
    return pb[:len(pa)] == pa


def classify(only_a: set[str], only_b: set[str], sa: set[str], sb: set[str],
             paths: dict[str, list[str]]) -> str:
    """分歧类型：one_empty → granularity → different_subtree → spelling → other。"""
    if not sa or not sb:
        return "one_empty"
    for a in only_a:
        for b in only_b:
            if _is_ancestor(a, b, paths) or _is_ancestor(b, a, paths):
                return "granularity"
    for a in only_a:
        for b in only_b:
            pa, pb = paths.get(a), paths.get(b)
            if pa and pb and len(pa) > 1 and len(pb) > 1 and pa[1] != pb[1]:
                return "different_subtree"
    if {x.replace("-", " ") for x in only_a} == {x.replace("-", " ") for x in only_b}:
        return "spelling"
    return "other"


def build(recs: dict[str, dict], vocab: list[str], paths: dict[str, list[str]],
          divergence_rows: list[dict]) -> dict:
    # 敏感性口径的词域：全词表 ∪ 所有出现过的自由词（自由词按定义不在 GCMD 里，必须扩域才有列）
    free_domain = set(vocab) | {w for r in recs.values() for rec in r.values() for w in rec["free"]}
    pairs, sens_pairs = [], []
    for a, b in combinations(sorted(recs), 2):
        res = kappa_pair(recs[a], recs[b], vocab)
        res["agreement"] = jaccard_mean(recs[a], recs[b])
        ids = sorted(set(recs[a]) & set(recs[b]))
        disagree = []
        for rid in ids:
            sa = _sets(recs[a][rid])
            sb = _sets(recs[b][rid])
            if sa == sb:
                continue
            only_a, only_b = sa - sb, sb - sa
            t = classify(only_a, only_b, sa, sb, paths)
            disagree.append({
                "record_id": rid,
                "type": t,
                "a_only": sorted(only_a)[:12],
                "b_only": sorted(only_b)[:12],
            })
            divergence_rows.append({
                "record_id": rid, "组": f"{a}|{b}", "类型": t,
                "只在 A 侧的词": "; ".join(sorted(only_a)),
                "只在 B 侧的词": "; ".join(sorted(only_b)),
                "两侧都有的词": "; ".join(sorted(sa & sb)),
            })
        res.update({"a": a, "b": b, "n": res["n_records"], "disagree": disagree})
        pairs.append(res)
        s = kappa_pair(recs[a], recs[b], free_domain, use_free=True)
        sens_pairs.append({"a": a, "b": b, "kappa": s["kappa"], "po": s["po"]})
    kappas = sorted(p["kappa"] for p in pairs)
    sens_k = sorted(p["kappa"] for p in sens_pairs)
    med = kappas[len(kappas) // 2] if len(kappas) % 2 else \
        round((kappas[len(kappas) // 2 - 1] + kappas[len(kappas) // 2]) / 2, 4)
    return {
        "vocab_size": len(vocab),
        "label_set": "keywords (controlled only)",
        "normalization": "lower + [^a-z0-9\\s/] -> space + collapse-ws",
        "granularity": GRANULARITY,
        "threshold": THRESHOLD,
        "pairs": pairs,
        "median": med,
        "min": min(kappas),
        "passed": min(kappas) >= THRESHOLD,
        "sensitivity": {
            "including_free": {
                "label_set": "keywords ∪ free_keywords",
                "vocab_size": len(free_domain),
                "pairs": sens_pairs,
                "median": sens_k[len(sens_k) // 2],
                "min": min(sens_k),
            }
        },
        "fleiss": None,
        "fleiss_reason": FLEISS_REASON,
    }


def selftest() -> None:
    """手算样例：见模块 docstring。"""
    vocab = [f"w{i}" for i in range(1, 7)]
    def mk(sets):
        return {f"r{i}": {"kw": set(s), "free": set(), "raw": set(s)} for i, s in enumerate(sets, 1)}
    A = mk([{"w1"}, {"w2"}, {"w1", "w2"}, set(), {"w3"}, {"w1"}, set(), {"w2", "w3"}, {"w1"}, {"w4"}])
    B = mk([{"w1"}, {"w2"}, {"w1"}, {"w3"}, {"w3"}, set(), set(), {"w2", "w3"}, {"w1"}, {"w4"}])
    res = kappa_pair(A, B, vocab)
    assert res["po"] == 0.95, res
    assert res["kappa"] == 0.8125, res
    print(f"[ok] 手算样例：Po={res['po']} κ={res['kappa']}（期望 0.95 / 0.8125）")


def main() -> None:
    ap = argparse.ArgumentParser(description="标注一致性 Kappa（T-C7）")
    ap.add_argument("--labels-dir", default=LABELS_DIR)
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--divergence", default=DEFAULT_DIVERGENCE)
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()

    if a.selftest:
        selftest()
        return

    vocab, paths = load_vocab()
    recs = {}
    for who in ("xjh", "wwt", "qrf"):
        p = os.path.join(a.labels_dir, f"labels_{who}.csv")
        if not os.path.exists(p):
            sys.exit(f"[fail] 缺 {p}")
        recs[who.upper()] = load_labels(p)

    rows: list[dict] = []
    result = build(recs, vocab, paths, rows)

    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    with open(a.divergence, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["record_id", "组", "类型",
                                          "只在 A 侧的词", "只在 B 侧的词", "两侧都有的词"],
                           lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

    print(f"词表 {result['vocab_size']} 个词｜门槛 κ≥{THRESHOLD}")
    for p in result["pairs"]:
        print(f"  {p['a']}-{p['b']}  n={p['n_records']}  Po={p['po']:.5f}  κ={p['kappa']:.3f}  "
              f"分歧 {len(p['disagree'])} 条")
    print(f"  中位 {result['median']}  最小 {result['min']}  "
          f"{'通过' if result['passed'] else '未过门槛（需仲裁）'}")
    print(f"[ok] {a.out}｜{a.divergence}（{len(rows)} 行）")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
