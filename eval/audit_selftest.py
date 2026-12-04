# -*- coding: utf-8 -*-
"""审计规则自检（T-C9）。

docs/audit-rules.md §10 要求 C9 把三条一致性校验落地，§7.1 要求规则不退化。
本脚本把这两件事做成可执行断言，任何一条失败就非零退出——宁可启动时崩，
不要某个子类静默失效、垃圾率被低估而没人发现。

用法：
    python eval/audit_selftest.py            # 默认用 derived/kw.sqlite
    python eval/audit_selftest.py --db derived/kw.sqlite

C12 的 run_all.py 落地后，应在开头调用一次本脚本。
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sqlite3
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AUDIT_PATH = os.path.join(ROOT, "eval", "audit.py")
RULES_PATH = os.path.join(ROOT, "docs", "audit-rules.md")

# §7.1 的期望值（A8 用独立实现算出来的，用于判断本实现有没有退化）
EXPECT_TOTAL_INSTANCES = 114160
EXPECT_UNIQUE_WORDS = 32676
EXPECT_RECORDS_WITH_KW = 11991
EXPECT_EXACT = 9960
EXPECT_SYNONYM = 401
EXPECT_CLASS = {"FLAG": 1931, "IDENT": 1215, "ORG": 4340, "CATEGORY": 5859,
                "FORMAT": 2755, "GEO": 3069}
EXPECT_TOPIC = 84630
EXPECT_T1_GROUPS = 2492      # 含大小写/标点变体的词形组（可与 T2 重叠）
EXPECT_T2_GROUPS = 422       # 单复数词形组

# §5 十词判定表：唯一结论
TEN_WORDS = {
    "Published_External": "JUNK:FLAG",
    "geoscientificInformation": "JUNK:CATEGORY",
    "Oceanographic geographical features": "JUNK:CATEGORY",
    "USGS Science Data Catalog (SDC)": "JUNK:ORG",
    "grid": "JUNK:FORMAT",
    "Australia": "FACET:GEO",
    "2011": "JUNK:IDENT",
    "EARTH SCIENCES": "TOPIC",
    "Hydrography": "CONTROLLED",
    "Από μετάπτωση": "TOPIC",
}

_fail: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    if cond:
        print(f"  PASS  {name}")
    else:
        print(f"  FAIL  {name}  {detail}")
        _fail.append(name)


def load_audit():
    spec = importlib.util.spec_from_file_location("audit_impl", AUDIT_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def check_lexicon(au, lex) -> None:
    """§10 ①②：词数与 JSON/md 一致、无重复、无大小写冲突。"""
    print("[1] 词表一致性（§10 ①②）")
    want = {"flag": 14, "org_abbr": 30, "category_iso19115": 19,
            "category_inspire": 34, "format": 43, "geo": 46}
    for key, n in want.items():
        got = len(lex.raw["r2"][key])
        check(f"r2.{key} = {n} 条", got == n, f"实际 {got}")
    check("r3.t3_abbr = 5 组", len(lex.raw["r3"]["t3_abbr"]) == 5,
          str(len(lex.raw["r3"]["t3_abbr"])))
    check("r3.t4_lang = 8 键", len(lex.raw["r3"]["t4_lang"]) == 8,
          str(len(lex.raw["r3"]["t4_lang"])))
    for key in ("flag", "org_abbr", "format", "geo"):
        items = [str(x).lower() for x in lex.raw["r2"][key]]
        check(f"r2.{key} 无重复项", len(set(items)) == len(items))


def check_doc_json(lex) -> None:
    """§10 ③：JSON 里的每个词都能在 md 里找到（反之靠字数校验兜住）。"""
    print("[2] 文档 ↔ JSON 逐词比对（§10 ③）")
    text = re.sub(r"\s+", " ", open(RULES_PATH, encoding="utf-8").read().lower())
    missing: list[str] = []
    groups = {
        "flag": lex.raw["r2"]["flag"],
        "org_abbr": lex.raw["r2"]["org_abbr"],
        "category_iso19115": lex.raw["r2"]["category_iso19115"],
        "category_inspire": lex.raw["r2"]["category_inspire"],
        "format": lex.raw["r2"]["format"],
        "geo": lex.raw["r2"]["geo"],
        "t3_abbr": list(lex.raw["r3"]["t3_abbr"]) + list(lex.raw["r3"]["t3_abbr"].values()),
        "t4_lang": list(lex.raw["r3"]["t4_lang"]) + list(lex.raw["r3"]["t4_lang"].values()),
    }
    for group, items in groups.items():
        for item in items:
            needle = re.sub(r"\s+", " ", str(item).lower()).strip()
            if needle and needle not in text:
                missing.append(f"{group}:{item}")
    check("JSON 每个词都在 audit-rules.md 里出现", not missing,
          f"{len(missing)} 个缺失：{missing[:5]}")


def check_rules(au, lex, con) -> None:
    """§7.1：跑全量（含软删）并与 A8 的触发分布逐项对齐。"""
    print("[3] 规则不退化（§7.1，含软删除口径 11,991 条）")
    d = au.audit(con, include_deleted=True)
    wi, meta = d["word_inst"], d["word_meta"]
    total = sum(wi.values())
    check(f"实例总数 = {EXPECT_TOTAL_INSTANCES}", total == EXPECT_TOTAL_INSTANCES, str(total))
    check(f"去重词 = {EXPECT_UNIQUE_WORDS}", len(wi) == EXPECT_UNIQUE_WORDS, str(len(wi)))
    check(f"有词记录 = {EXPECT_RECORDS_WITH_KW}", len(d["records"]) == EXPECT_RECORDS_WITH_KW,
          str(len(d["records"])))

    # 注意：R1 的正例数要按「实例」加权，遍历去重词只会得到 1,353 / 12
    r1 = Counter()
    for w in wi:
        r1[meta[w][1]] += wi[w]
    check(f"R1 exact = {EXPECT_EXACT}", r1["exact"] == EXPECT_EXACT, str(r1["exact"]))
    check(f"R1 synonym = {EXPECT_SYNONYM}", r1["synonym"] == EXPECT_SYNONYM, str(r1["synonym"]))
    ctl = sum(wi[w] for w in wi if meta[w][0] == "CONTROLLED")
    # 8.72% 是「exact 命中率」（metrics.md §5.2 的 9,960/114,160），不含 synonym
    check("exact 命中率 8.72%（±0.1%）", abs(r1["exact"] / total - 0.0872) < 0.001,
          f"{r1['exact'] / total:.4f}")
    check("受控合计 9.08%（exact + synonym）", abs(ctl / total - 0.0908) < 0.001,
          f"{ctl / total:.4f}")

    cls_inst = Counter()
    for w in wi:
        cls_inst[meta[w][2]] += wi[w]
    for cls, expect in EXPECT_CLASS.items():
        check(f"R2 {cls} 实例 = {expect}", cls_inst[cls] == expect, str(cls_inst[cls]))
    check(f"TOPIC 实例 = {EXPECT_TOPIC}", cls_inst["NONE"] == EXPECT_TOPIC, str(cls_inst["NONE"]))

    # 四类和 = 总数（无分支漏返回）
    junk = sum(cls_inst[k] for k in ("FLAG", "IDENT", "ORG", "CATEGORY", "FORMAT"))
    check("受控 + 垃圾 + GEO + TOPIC = 实例总数",
          ctl + junk + cls_inst["GEO"] + cls_inst["NONE"] == total,
          f"{ctl}+{junk}+{cls_inst['GEO']}+{cls_inst['NONE']} != {total}")

    # R3：独立口径下 T1 / T2 的组数（与 §7.1 对齐；两者可重叠，不可相加）
    by_key, by_stem = {}, {}
    for w in wi:
        k = au.norm_key(w)
        s = au.stem_key(k)
        by_key.setdefault(k, set()).add(w)
        by_stem.setdefault(s, set()).add(k)
    t1 = sum(1 for v in by_key.values() if len(v) >= 2)
    t2 = sum(1 for v in by_stem.values() if len(v) >= 2)
    check(f"R3 T1 组 = {EXPECT_T1_GROUPS}", t1 == EXPECT_T1_GROUPS, str(t1))
    check(f"R3 T2 组 = {EXPECT_T2_GROUPS}", t2 == EXPECT_T2_GROUPS, str(t2))

    print("[4] 十词判定表（§5）")
    for word, want in TEN_WORDS.items():
        got = au.final_verdict(word, au.load_gcmd(au.GCMD_PATH),
                               au.load_synonyms(au.MAPPING_PATH), lex)[0]
        check(f"{word!r} -> {want}", got == want, f"实际 {got}")


def main() -> None:
    ap = argparse.ArgumentParser(description="审计规则自检（T-C9）")
    ap.add_argument("--db", default=os.path.join(ROOT, "derived", "kw.sqlite"))
    a = ap.parse_args()
    if not os.path.exists(a.db):
        sys.exit(f"[fail] 找不到派生库 {a.db}；先 python db/snapshot.py")

    au = load_audit()
    lex = au.Lexicon(au.LEX_PATH)
    print("=" * 60)
    check_lexicon(au, lex)
    check_doc_json(lex)
    con = sqlite3.connect(a.db)
    con.row_factory = sqlite3.Row
    check_rules(au, lex, con)
    con.close()
    print("=" * 60)
    if _fail:
        print(f"[fail] {len(_fail)} 项未通过：{_fail}")
        sys.exit(1)
    print("[ok] 全部自检通过")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
