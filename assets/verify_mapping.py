#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""映射主表自检（A 的资产守卫，不改任何文件）。

为什么需要它：
    `scripts/build_assets.py`（C）会**整文件覆盖** `assets/mapping.csv`，只写 v1 的
    exact 种子。换表后（D13），主表由 `assets/build_mapping_v2.py` 生成 987 行；
    谁跑一次 build_assets.py，主表就被打回 1,362 行，而且**不报错**——
    少了 91 条 synonym、69 条 manual、61 条连字符词，受控词命中率直接掉回去。
    A 不能改 `scripts/`（CODEOWNERS 归 C），所以留这个脚本让人**能提前发现**。

用法：
    python assets/verify_mapping.py            # 全部检查
    python assets/verify_mapping.py --quiet    # 只打结论

退出码：0 = 全过；1 = 有断言失败（输出里会写清是哪一条、期望多少、实际多少）。
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAP_PATH = os.path.join(ROOT, "assets", "mapping.csv")
PROP_PATH = os.path.join(ROOT, "assets", "mapping_v2_proposal.csv")
GCMD_PATH = os.path.join(ROOT, "assets", "gcmd.json")
VOCAB_PATH = os.path.join(ROOT, "output", "candidate_vocab.csv")
DB_PATH = os.path.join(ROOT, "derived", "kw.sqlite")
GEN_PATH = os.path.join(ROOT, "assets", "build_mapping_v2.py")

# 12-04 换表后的冻结期望值。改这些数字 = 改契约，走 RG3。
EXPECT_ROWS = 987
EXPECT_KEYS = 987
EXPECT_RELATION = {"exact": 827, "synonym": 91, "manual": 69}
EXPECT_STAGE3_WORDS = 475
EXPECT_STAGE3_INSTANCES = 23113
EXPECT_TOPIC_TOTAL = 4629
EXPECT_TOPIC_INSTANCES = 115240

FAILS: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else ""))
    if not ok:
        FAILS.append(name)


def norm_key(s: str) -> str:
    s = (s or "").strip().lower()
    s = re.sub(r"[^a-z0-9\s]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def load_csv(path: str) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def sha256(path: str) -> str:
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_shape(rows: list[dict]) -> None:
    keys = [r["free_keyword"] for r in rows]
    rel = Counter(r["relation"] for r in rows)
    check("行数", len(rows) == EXPECT_ROWS, f"期望 {EXPECT_ROWS}，实际 {len(rows)}")
    check("唯一小写键", len(set(keys)) == EXPECT_KEYS, f"期望 {EXPECT_KEYS}，实际 {len(set(keys))}")
    check("relation 分布", dict(rel) == EXPECT_RELATION,
          f"期望 {EXPECT_RELATION}，实际 {dict(rel)}")
    bad_rel = {r["relation"] for r in rows} - {"exact", "synonym", "manual"}
    check("relation 取值合法", not bad_rel, f"非法值 {bad_rel}" if bad_rel else "exact/synonym/manual")
    check("列名齐备", set(rows[0]) == {"free_keyword", "gcmd_term", "relation",
                                      "gcmd_level", "gcmd_path", "src_freq"}, str(list(rows[0])))
    # 主表必须能过 merge 的 norm_text 键：两个只差首尾标点的行会塌成同一个键
    from_norm = {r["free_keyword"].strip().lower() for r in rows}
    check("小写串与键数一致", len(from_norm) == len(rows), f"{len(rows)} 行 → {len(from_norm)} 个串")


def check_gcmd(rows: list[dict]) -> None:
    g = json.load(open(GCMD_PATH, encoding="utf-8"))
    names = {t["name"] for t in g["terms"]}
    missing = [r["gcmd_term"] for r in rows if r["gcmd_term"] not in names]
    check("gcmd_term 全在词表内", not missing, f"{len(missing)} 条越界：{missing[:3]}" if missing else "0 越界")
    # 同名多义有 585 个，路径不必等于 by_name 的那条；但路径末段必须就是该术语
    tail_bad = [r["free_keyword"] for r in rows
                if r["gcmd_path"].split(" > ")[-1].strip() != r["gcmd_term"].strip()]
    check("path 末段 == gcmd_term", not tail_bad,
          f"{len(tail_bad)} 条不符：{tail_bad[:3]}" if tail_bad else "0 不符")
    deep = [r["free_keyword"] for r in rows if not r["gcmd_path"].startswith("EARTH SCIENCE")]
    check("路径根节点是 EARTH SCIENCE", not deep, f"{len(deep)} 条" if deep else "全部在根下")


def check_coverage(rows: list[dict]) -> None:
    if not os.path.exists(VOCAB_PATH):
        print("  SKIP  覆盖率  [output/candidate_vocab.csv 不存在，B8 产物未拉取]")
        return
    # 分母：与 docs/mapping-rules.md §7.1 完全同一段逻辑
    cands: dict[str, int] = {}
    for r in load_csv(VOCAB_PATH):
        k = r["free_keyword"].strip().lower()
        cands[k] = cands.get(k, 0) + int(r["freq"])
    lex = json.load(open(os.path.join(ROOT, "assets", "audit-lexicon.json"), encoding="utf-8"))
    norm = lambda s: re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]+", " ", s.lower())).strip()
    N = {k: {norm(x) for x in lex["r2"][k]} for k in
         ("flag", "category_iso19115", "category_inspire", "format", "geo")}
    org = re.compile(lex["r2"]["org_pattern"], re.I)
    abbr = {x.lower() for x in lex["r2"]["org_abbr"]}

    def is_topic(w: str) -> bool:
        k = norm(w)
        if any(k in N[x] for x in ("flag", "category_iso19115", "category_inspire", "format", "geo")):
            return False
        return not (org.search(w) or (w.isupper() and 2 <= len(w) <= 8 and w.lower() in abbr))

    topic = {w: f for w, f in cands.items() if is_topic(w)}
    tn, tw = len(topic), sum(topic.values())
    check("候选集词数 TN", tn == EXPECT_TOPIC_TOTAL, f"期望 {EXPECT_TOPIC_TOTAL}，实际 {tn}")
    check("候选集实例 TW", tw == EXPECT_TOPIC_INSTANCES, f"期望 {EXPECT_TOPIC_INSTANCES}，实际 {tw}")
    prop = {r["free_keyword"].strip().lower(): r["relation"] for r in rows}
    hit = {w for w in topic if prop.get(w) in ("exact", "synonym", "manual")}
    inst = sum(topic[w] for w in hit)
    check("③ 阶段词数", len(hit) == EXPECT_STAGE3_WORDS,
          f"期望 {EXPECT_STAGE3_WORDS}，实际 {len(hit)}（掉到 434 = 被 build_assets.py 覆写回 v1）")
    check("③ 阶段实例", inst == EXPECT_STAGE3_INSTANCES,
          f"期望 {EXPECT_STAGE3_INSTANCES}，实际 {inst}")


def check_reproducible() -> None:
    if not (os.path.exists(DB_PATH) and os.path.exists(GEN_PATH)):
        print("  SKIP  可复现  [derived/kw.sqlite 不存在，先跑 db/snapshot.py]")
        return
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "m.csv")
        r = subprocess.run([sys.executable, GEN_PATH, "--db", DB_PATH,
                            "--merge-reviewed", "--out", out],
                           cwd=ROOT, capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        if r.returncode != 0:
            check("重生成成功", False, (r.stderr or r.stdout).strip().splitlines()[-1:])
            return
        check("重生成字节一致", sha256(out) == sha256(MAP_PATH),
              f"主表 {sha256(MAP_PATH)[:16]} / 重生成 {sha256(out)[:16]}")
    if os.path.exists(PROP_PATH):
        check("主表与草案同内容", sha256(PROP_PATH) == sha256(MAP_PATH),
              "草案是主表的镜像；不一致说明只更新了其中一个")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    if not os.path.exists(MAP_PATH):
        print(f"FAIL  主表不存在：{MAP_PATH}")
        return 1
    rows = load_csv(MAP_PATH)
    old = sys.stdout
    if a.quiet:
        sys.stdout = open(os.devnull, "w")
    print(f"自检 {os.path.relpath(MAP_PATH, ROOT)}（{len(rows)} 行）")
    check_shape(rows)
    check_gcmd(rows)
    check_coverage(rows)
    check_reproducible()
    sys.stdout = old
    if FAILS:
        print(f"✗ {len(FAILS)} 项失败：{'、'.join(FAILS)}")
        return 1
    print(f"✓ 全过（{len(rows)} 行 / sha256 {sha256(MAP_PATH)[:16]}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
