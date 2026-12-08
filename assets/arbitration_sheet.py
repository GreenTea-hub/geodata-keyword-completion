# -*- coding: utf-8 -*-
"""S2 仲裁第二步：把「一条记录一行」展开成「一个待判词一行」（A 侧工具）。

为什么需要它
------------
`output/arbitration_300.csv` 是 C 的机械合并结果：220 条记录进了 `manual`，
`仍需人判` 列里塞着 475 个词，一行里可能 6 个。人对着这种格子判，必须先翻词表、
再回原文，一个词要花两三分钟。

本脚本把 475 个词摊平成 475 行，每行带上**判断要用到的四个信息**：

    词表路径 / 大类 / 层级      —— 判断是不是同一个概念（DENSITY 在海水密度下，不是生物密度）
    与已保留词的关系            —— 父子重复直接删（§5.1）
    原文依据                    —— 标题/描述里有没有出现，强/弱/无
    语料频次                    —— 这词在整个语料里常见不常见

人只需要在 `keep` 列填 1 或 0，`why` 列写一句依据。**不用打开词表，也不用回数据库。**

产出
----
`output/arbitration_words.csv`（475 行 + 少量已由规则判定的行）

用法
----
    python assets/arbitration_sheet.py              # 生成
    python assets/arbitration_sheet.py --stats      # 只看统计，不写文件
"""

from __future__ import annotations

import argparse
import collections
import csv
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = os.path.join(ROOT, "output", "arbitration_300.csv")
OUT = os.path.join(ROOT, "output", "arbitration_words.csv")
DB = os.path.join(ROOT, "derived", "kw.sqlite")


def norm(s: str) -> str:
    """与 eval/kappa.py 的 norm 一致。"""
    s = s.lower()
    s = re.sub(r"[^a-z0-9\s/]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def load_vocab():
    terms = json.loads((ROOT / "assets" / "gcmd.json").read_text(encoding="utf-8"))["terms"]
    paths: dict[str, list[str]] = collections.defaultdict(list)
    meta: dict[str, dict] = {}
    for t in terms:
        k = norm(t["name"])
        paths[k].append(t["path_str"])
        meta.setdefault(k, t)          # 同名多路径时取第一条做展示（585 个词名有多路径）
    return paths, meta


def is_ancestor(p: str, c: str, paths) -> bool:
    """任一路径成立即算父子（与 eval/kappa.py 的 _is_ancestor 同口径）。"""
    for pp in paths.get(p, []):
        for cc in paths.get(c, []):
            if cc.startswith(pp + " > "):
                return True
    return False


def branch(path: str) -> str:
    parts = path.split(" > ")
    return parts[1] if len(parts) > 1 else "?"


def support(word: str, text: str) -> str:
    """原文依据：强 = 整串出现；弱 = 每个实词都出现；无 = 都没出现。

    注意「无」不等于「该删」——`glacier thickness/ice sheet thickness` 在原文里
    写作 `Ice thickness measurements`，短语变形会导致漏判。它是**提示**不是判决。
    """
    w = norm(word)
    if w and w in text:
        return "强"
    toks = [t.rstrip("s") for t in w.split() if len(t) >= 4]
    if toks and all(t in text for t in toks):
        return "弱"
    return "无"


def load_freq() -> dict[str, int]:
    """语料频次（按归一化词）。没有候选表时返回空字典，不影响其余列。"""
    freq = collections.Counter()
    p = os.path.join(ROOT, "output", "candidate_vocab.csv")
    if os.path.exists(p):
        with open(p, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                k = norm(r.get("free_keyword") or "")
                if k:
                    try:
                        freq[k] += int(r.get("freq") or 0)
                    except ValueError:
                        pass
        return dict(freq)
    if os.path.exists(DB):
        con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
        for (raw,) in con.execute("select keywords_raw from records where n_keywords>0"):
            try:
                for w in json.loads(raw):
                    k = norm(str(w))
                    if k:
                        freq[k] += 1
            except Exception:
                pass
        con.close()
    return dict(freq)


def load_records() -> dict[str, tuple[str, str]]:
    if not os.path.exists(DB):
        return {}
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    out = {r["record_id"]: (r["title"] or "", r["description"] or "")
           for r in con.execute("select record_id,title,description from records")}
    con.close()
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=SRC)
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--stats", action="store_true")
    a = ap.parse_args()

    paths, meta = load_vocab()
    freq = load_freq()
    recs = load_records()

    with open(a.src, encoding="utf-8-sig") as f:
        src_rows = list(csv.DictReader(f))

    rows = []
    for r in src_rows:
        if r["status"] != "manual":
            continue
        kept = [w.strip() for w in r["机械合并后"].split(";") if w.strip()]
        title, desc = recs.get(r["record_id"], ("", ""))
        text = norm(title + " " + desc)
        for w in [x.strip() for x in r["仍需人判"].split(";") if x.strip()]:
            in_vocab = w in paths
            if not in_vocab:
                hint, why0 = "0", "不在 GCMD 词表内（gold 只收受控词）"
            elif any(is_ancestor(w, k, paths) or is_ancestor(k, w, paths) for k in kept):
                hint, why0 = "0", "与已保留词构成父子，按 §5.1 只留更具体的一层"
            elif meta[w]["level"] == "Topic":
                hint, why0 = "0", "Topic 级（§5.2），除非确无子节点可用"
            else:
                hint, why0 = "", ""
            rows.append({
                "seq": r["seq"], "record_id": r["record_id"], "组": r["谁"],
                "词": w,
                "在词表": "是" if in_vocab else "否",
                "level": meta[w]["level"] if in_vocab else "",
                "大类": branch(paths[w][0]) if in_vocab else "",
                "路径": paths[w][0] if in_vocab else "",
                "同名词条数": len(paths[w]) if in_vocab else 0,
                "已保留词": "; ".join(kept),
                "原文依据": support(w, text),
                "语料频次": freq.get(w, 0),
                "标题": (title or "")[:70],
                "keep": hint,
                "why": why0,
            })

    total = len(rows)
    auto = sum(1 for r in rows if r["keep"] == "0")
    need = total - auto
    by_support = collections.Counter(r["原文依据"] for r in rows if not r["keep"])
    print(f"待判词 {total} 个：规则可直接判 {auto} 个，需人工 {need} 个")
    print("  需人工的「原文依据」分布：" + " / ".join(f"{k} {v}" for k, v in by_support.most_common()))
    print(f"  涉及记录 {len({r['record_id'] for r in rows})} 条")
    if a.stats:
        return 0

    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    with open(a.out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print(f"[ok] {a.out}")
    print("在 keep 列填 1（收）/ 0（删），why 写一句依据，然后跑 assets/build_gold.py")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
