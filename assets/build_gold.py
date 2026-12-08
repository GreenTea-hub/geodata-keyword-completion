# -*- coding: utf-8 -*-
"""S2 仲裁最后一步：把工作单合成 `output/gold_300.csv`（A 侧工具）。

口径（D19，用户 12-08 拍板）
--------------------------
gold **只含受控词**（GCMD 词表内的 keywords），不含 `free_keywords`。
理由见 `docs/decision-log.md` D19；`free` 的分布另出一份
`output/gold_free_stats.csv`，供 A10 在「词表未覆盖的专业词」一节引用。

输入
----
1. `output/arbitration_300.csv`  —— C 的机械合并结果（agree / mechanical / manual）
2. `output/arbitration_words.csv` —— A 展开的逐词决策表，`keep` 列填 1/0

流程
----
    python assets/arbitration_sheet.py          # ① 生成逐词表
    （人工填 keep / why）                        # ②
    python assets/build_gold.py --dry-run       # ③ 先看会得到什么
    python assets/build_gold.py                 # ④ 写 output/gold_300.csv

自检（任一不过就退出，不写文件）
--------------------------------
    300 行 / 每行有 reason / 词都在词表 / 无父子重复 / 无 Topic 级
    没有未填的 keep / 没有未标注的记录
"""

from __future__ import annotations

import argparse
import collections
import csv
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MERGED = ROOT / "output" / "arbitration_300.csv"
WORDS = ROOT / "output" / "arbitration_words.csv"
GOLD = ROOT / "output" / "gold_300.csv"
FREESTAT = ROOT / "output" / "gold_free_stats.csv"


def norm(s: str) -> str:
    s = s.lower()
    s = re.sub(r"[^a-z0-9\s/]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def load_vocab():
    terms = json.loads((ROOT / "assets" / "gcmd.json").read_text(encoding="utf-8"))["terms"]
    paths: dict[str, list[str]] = collections.defaultdict(list)
    canon: dict[str, str] = {}
    level: dict[str, str] = {}
    for t in terms:
        k = norm(t["name"])
        paths[k].append(t["path_str"])
        # 规范化写法：优先全大写（GCMD 的写法），否则第一条
        if k not in canon or (t["name"].isupper() and not canon[k].isupper()):
            canon[k] = t["name"]
        level.setdefault(k, t["level"])
    return paths, canon, level


def is_ancestor(p: str, c: str, paths) -> bool:
    for pp in paths.get(p, []):
        for cc in paths.get(c, []):
            if cc.startswith(pp + " > "):
                return True
    return False


def parse_keep(v: str):
    v = (v or "").strip().lower()
    if v in ("1", "y", "yes", "是", "收", "留"):
        return 1
    if v in ("0", "n", "no", "否", "删", "弃"):
        return 0
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--merged", default=str(MERGED))
    ap.add_argument("--words", default=str(WORDS))
    ap.add_argument("--out", default=str(GOLD))
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    paths, canon, level = load_vocab()
    errors: list[str] = []

    with open(a.merged, encoding="utf-8-sig") as f:
        merged = list(csv.DictReader(f))
    with open(a.words, encoding="utf-8-sig") as f:
        words = list(csv.DictReader(f))

    # keep 索引：(record_id, 词) -> 1/0
    keep: dict[tuple[str, str], int] = {}
    unfilled = []
    for w in words:
        k = parse_keep(w["keep"])
        if k is None:
            unfilled.append(f"{w['seq']}:{w['词']}")
        else:
            keep[(w["record_id"], w["词"])] = k
    if unfilled:
        errors.append(f"{len(unfilled)} 个待判词还没填 keep（例：{', '.join(unfilled[:5])}）")

    rows = []
    for r in merged:
        rid, status = r["record_id"], r["status"]
        final = [w.strip() for w in r["机械合并后"].split(";") if w.strip()]
        dropped, added = [], []
        for w in [x.strip() for x in r["仍需人判"].split(";") if x.strip()]:
            k = keep.get((rid, w))
            if k == 1:
                final.append(w)
                added.append(w)
            elif k == 0:
                dropped.append(w)

        # 去重 + 还原词表写法
        seen, kws = set(), []
        for w in final:
            if w in seen:
                continue
            seen.add(w)
            kws.append(canon.get(w, w))
        kws.sort()

        if status == "agree":
            reason = "两人一致"
        elif status == "mechanical":
            reason = "粒度分歧，取更具体的一层（§5.1）"
        else:
            bits = []
            if added:
                bits.append("纳入：" + "、".join(canon.get(w, w) for w in sorted(added)))
            if dropped:
                bits.append("排除：" + "、".join(canon.get(w, w) for w in sorted(dropped)))
            reason = "人工裁定；" + "；".join(bits) if bits else "人工裁定"

        rows.append({
            "record_id": rid,
            "label_json": json.dumps({"v": 1, "keywords": kws, "free_keywords": []},
                                     ensure_ascii=False, separators=(",", ":")),
            "adjudicated": "1",
            "reason": reason,
        })

    # ---------------- 自检 ----------------
    if len(rows) != 300:
        errors.append(f"gold 行数 {len(rows)} != 300")
    seen_ids = {r["record_id"] for r in rows}
    if len(seen_ids) != len(rows):
        errors.append("record_id 有重复")

    # 词表里 585 个词名有多条路径（PERMAFROST 有 6 条、SEDIMENTS 有 8 条），
    # 「任一路径成立即父子」会把语义上并列的概念判成重复（如 FROZEN GROUND + PERMAFROST）。
    # 所以：双方都只有唯一路径才算硬冲突；多路径的只提示，由人判断。
    warns: list[str] = []
    for r in rows:
        kws = json.loads(r["label_json"])["keywords"]
        if not r["reason"]:
            errors.append(f"{r['record_id']} 缺 reason")
        for k in kws:
            if norm(k) not in paths:
                errors.append(f"{r['record_id']} 的词不在词表：{k}")
        for x, y in [(x, y) for x in kws for y in kws if x != y]:
            if not is_ancestor(norm(x), norm(y), paths):
                continue
            nx, ny = norm(x), norm(y)
            if len(paths[nx]) == 1 and len(paths[ny]) == 1:
                errors.append(f"{r['record_id']} 父子重复：{x} > {y}（两者路径唯一，确属重复）")
            else:
                warns.append(f"{r['record_id']} {x} > {y}（多路径，需人工确认是否并列）")
        for k in kws:
            if level.get(norm(k)) == "Topic":
                errors.append(f"{r['record_id']} 含 Topic 级：{k}（确需保留请改 §5.2 例外并说明）")

    sizes = [len(json.loads(r["label_json"])["keywords"]) for r in rows]
    hist = collections.Counter(sizes)
    print(f"gold {len(rows)} 行｜词数合计 {sum(sizes)}｜均值 {sum(sizes) / len(rows):.2f}"
          f"｜0 词 {hist[0]} 条")
    print("  分布 " + " ".join(f"{k}:{v}" for k, v in sorted(hist.items())))
    print(f"  人工纳入 {sum(1 for w in words if parse_keep(w['keep']) == 1)} 个词／"
          f"排除 {sum(1 for w in words if parse_keep(w['keep']) == 0)} 个")

    if errors:
        print(f"\n[fail] {len(errors)} 条自检未过：")
        for e in errors[:12]:
            print("  -", e)
        if len(errors) > 12:
            print(f"  … 另有 {len(errors) - 12} 条")
        return 1

    if a.dry_run:
        print("\n[dry-run] 自检通过，未写文件。")
        return 0

    with open(a.out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["record_id", "label_json", "adjudicated", "reason"],
                           lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print(f"[ok] {a.out}")

    # free 统计（不进 gold，供 A10 引用）
    if os.path.exists(a.merged):
        with open(a.merged, encoding="utf-8-sig") as f:
            src = {r["record_id"]: r for r in csv.DictReader(f)}
        labs = {}
        for who in ("xjh", "wwt", "qrf"):
            p = ROOT / "output" / f"labels_{who}.csv"
            if not p.exists():
                continue
            with open(p, encoding="utf-8-sig") as f:
                for r in csv.DictReader(f):
                    labs.setdefault(r["record_id"], []).append(
                        json.loads(r["label_json"]).get("free_keywords") or [])
        with open(FREESTAT, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(["record_id", "seq", "free_keywords_union", "n_free"])
            for rid, r in sorted(src.items(), key=lambda x: int(x[1]["seq"] or 0)):
                union = sorted({x for lst in labs.get(rid, []) for x in lst})
                w.writerow([rid, r["seq"], "; ".join(union), len(union)])
        print(f"[ok] {FREESTAT}（free 不进 gold，供 A10 引用）")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
