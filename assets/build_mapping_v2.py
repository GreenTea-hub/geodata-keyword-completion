#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""生成 assets/mapping.csv 的 v2（规则派生映射）。

为什么这个脚本放在 assets/ 而不是 scripts/：
    scripts/ 归 C（见 .github/CODEOWNERS），本脚本是 A 的产出生成器，
    只读写 assets/，不碰 pipeline/eval/db。

与 scripts/build_assets.py 的关系（**重要**）：
    build_assets.py 会**整文件覆盖** assets/mapping.csv（它只产出 exact 种子）。
    12-04 换表后主表由本脚本生成，因此 build_assets.py 只能用来重建 gcmd.json /
    fixture / data，**不能用来重建 mapping.csv**（一跑就把主表打回 1,362 行）。
    确实需要从零重建时的顺序：
        python scripts/build_assets.py ...                    # 只取它产出的其他资产
        python assets/build_mapping_v2.py --db derived/kw.sqlite \
            --merge-reviewed --out assets/mapping.csv         # 真正的映射主表
    这条已记入 docs/mapping-rules.md §1 与 decision-log D10/D13；
    `assets/verify_mapping.py` 会在被覆盖后立刻报错。

用法：
    python assets/build_mapping_v2.py --db derived/kw.sqlite            # 生成草案
    python assets/build_mapping_v2.py --db derived/kw.sqlite --dry-run  # 只看统计
    python assets/build_mapping_v2.py --explain "sea-ice"               # 看单个词被哪条规则命中

替换主表（12-04 已执行，走 RG3，见 decision-log D13）：
    python assets/build_mapping_v2.py --db derived/kw.sqlite \\
        --merge-reviewed --out assets/mapping.csv
    --merge-reviewed 把 mapping_candidates.csv 里 review=Y 的行并入；
    --out 指向主表。两步必须一起给，**只给 --merge-reviewed 会重写草案**。

12-04 修复（RG3 的一部分）：
    build_seed 原来用 `re.sub(r"\\s+", " ")` 当查找键，而 by_key 的键是 norm_key
    （连字符/斜杠压成空格）。两边不一致，导致 `CFC-11` / `snow-depth` /
    `soil_moisture` 这类词在种子里查不中，v1 直接丢了 61 条可以精确映射的行。
    现改为统一用 norm_key 查、用原始串是否与 GCMD 名逐字相等判 exact/synonym。
"""
import argparse
import csv
import json
import os
import re
import sqlite3
import sys
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GCMD_PATH = os.path.join(ROOT, "assets", "gcmd.json")
MAPPING_PATH = os.path.join(ROOT, "assets", "mapping_v2_proposal.csv")   # 草案，不直接改 mapping.csv
REVIEW_PATH = os.path.join(ROOT, "assets", "mapping_candidates.csv")   # manual 待复核队列

MIN_FREQ = 5          # 低于此频次的自由词不做映射（见 decision-log D5）

# ---------------------------------------------------------------- 归一化

def norm_key(s: str) -> str:
    """映射键归一化：小写、非字母数字压成空格、多空格合一。"""
    s = (s or "").strip().lower()
    s = re.sub(r"[^a-z0-9\s]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def stem_key(s: str) -> str:
    """规则 M-003：英文规则复数归并。与 docs/audit-rules.md §1.2 的 stem_key 一致。"""
    if len(s) >= 5 and s.endswith("ies"):
        return s[:-3] + "y"
    if len(s) >= 5 and s.endswith("es"):
        return s[:-2]
    if len(s) >= 4 and s.endswith("s") and not s.endswith("ss"):
        return s[:-1]
    return s


def tokens(s: str) -> tuple:
    return tuple(sorted(norm_key(s).split()))


# ---------------------------------------------------------------- GCMD 索引

def load_gcmd():
    g = json.load(open(GCMD_PATH, encoding="utf-8"))
    terms = g["terms"]
    by_key = defaultdict(list)      # norm_key -> [idx]
    by_stem = defaultdict(list)     # stem_key -> [idx]
    by_tok = defaultdict(list)      # 词序无关 -> [idx]
    for i, t in enumerate(terms):
        name = t["name"]
        k = norm_key(name)
        by_key[k].append(i)
        by_stem[stem_key(k)].append(i)
        by_tok[tokens(name)].append(i)
    return g, terms, by_key, by_stem, by_tok


def pick(terms, by_key, idxs):
    """同一 key 有多条（585 个同名多义）时，选路径最短的，并返回是否需要人工消歧。"""
    cand = [terms[i] for i in idxs]
    cand.sort(key=lambda t: (len(t["path"]), t["path_str"]))
    return cand[0], len(cand) > 1


# ---------------------------------------------------------------- 规则

RULES = {
    "M-001": "同一 GCMD 条目（归一后完全相等）——由 build_assets.py 产出，本脚本只补差集",
    "M-002": "连字符/下划线/连写/多余空格差异 → synonym",
    "M-003": "仅单复数差异 → synonym",
    "M-004": "词序不同但词集相同 → synonym",
    "M-005": "缩写/简称 → synonym（仅收录无歧义且经人工核对者）",
    "M-010": "候选是 GCMD 条目的父/子层级或上下位 → manual",
    "M-011": "候选以词边界包含 GCMD 条目名（限定语在前/在后）→ manual",
    "M-012": "复合短语取核心词：最长的、以词边界出现的 GCMD 条目，覆盖率 ≥0.4 → manual",
}

ACRONYM_WHITELIST = {
    # 缩写: GCMD 条目名（人工核对过，无歧义）
    "sst": "SEA SURFACE TEMPERATURE",
    "sss": "SEA SURFACE SALINITY",
    "sla": "SEA SURFACE HEIGHT",
    "chl": "CHLOROPHYLL",
    "doc": "DISSOLVED ORGANIC CARBON",
    "dic": "DISSOLVED INORGANIC CARBON",
    "ph": "PH",
    "ctd": None,
    "dem": "DIGITAL ELEVATION MODEL",
    "ndvi": "NORMALIZED DIFFERENCE VEGETATION INDEX",
    "sst anomaly": None,
}


# ---------------------------------------------------------------- 前置过滤

LEX_PATH = os.path.join(ROOT, "assets", "audit-lexicon.json")
_LEX = json.load(open(LEX_PATH, encoding="utf-8")) if os.path.exists(LEX_PATH) else None
_NORMSET = {}
if _LEX:
    for _k in ("flag", "category_iso19115", "category_inspire", "format", "geo"):
        _NORMSET[_k] = {re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]+", " ", x.lower())).strip()
                        for x in _LEX["r2"][_k]}


def is_junk(word):
    """M-000 前置过滤：审计规则判为 JUNK/FACET 的词不进入映射候选。

    依据 docs/audit-rules.md 的 R2。这里只做词表类判定（FLAG/CATEGORY/FORMAT/GEO），
    不做 IDENT/ORG 的正则部分——那些在映射场景下命中率极低，且会误伤真实主题词。
    审计脚本仍是唯一真相，本函数只用于"别把非主题词映射成受控词"。
    """
    if not _LEX:
        return False
    k = norm_key(word)
    # 两侧必须都过 norm_key：词表里存的是 published_external（带下划线），
    # norm_key 会把它变成 published external。只归一一边会永远不相等。
    for key in ("flag", "category_iso19115", "category_inspire", "format", "geo"):
        if k in _NORMSET[key]:
            return True
    return False


def classify(word, g, terms, by_key, by_stem, by_tok):
    """返回 list of (rule_id, gcmd_term, relation, level, path, disambiguated)。"""
    k = norm_key(word)
    out = []

    # M-001 / M-002：归一后命中 GCMD。二者靠"是否只有大小写/空格差异"区分：
    #   exact   —— 小写后与 GCMD 条目名逐字符相同（含空格归一）
    #   synonym —— 还差连字符/下划线/连写（sea-ice、seaice → SEA ICE）
    rawk = re.sub(r"\s+", " ", word.strip().lower())
    if k in by_key:
        t, amb = pick(terms, by_key, by_key[k])
        rel = "exact" if any(tt["name"].lower() == rawk for tt in terms) else "synonym"
        rid = "M-001" if rel == "exact" else "M-002"
        out.append((rid, t, rel, amb))
        return out

    # M-002 连字符/连写：norm_key 已经把 - _ 都压成空格，所以到这里已经是"归一后相等"
    # 因此 M-002 与 M-001 在本实现里合并为同一判定，差别只在 relation 值。
    # 用原始串是否含 -/_ 来区分，保证 relation 语义可解释。
    # （by_key 命中但原始串不等 → 说明只差大小写/连字符）

    # M-003 单复数
    st = stem_key(k)
    if st in by_stem:
        idxs = [i for i in by_stem[st] if norm_key(terms[i]["name"]) != k]
        if idxs:
            t, amb = pick(terms, by_stem, idxs)
            out.append(("M-003", t, "synonym", amb))

    # M-004 词序
    tk = tokens(word)
    if tk in by_tok:
        idxs = [i for i in by_tok[tk] if norm_key(terms[i]["name"]) != k]
        if idxs:
            t, amb = pick(terms, by_tok, idxs)
            out.append(("M-004", t, "synonym", amb))

    # M-005 缩写（白名单）
    wl = word.strip().lower()
    if wl in ACRONYM_WHITELIST and ACRONYM_WHITELIST[wl]:
        target = norm_key(ACRONYM_WHITELIST[wl])
        if target in by_key:
            t, amb = pick(terms, by_key, by_key[target])
            out.append(("M-005", t, "synonym", amb))

    # M-011 候选以词边界包含 GCMD 条目名（限定语在前/在后）。取覆盖字符最多的命中项。
    # 必须按词边界，不能用子串：environment 里含 iron、regions 里含 ions，
    # 子串匹配会产出 environment->IRON 这类荒谬映射。
    kt = k.split()
    best = None
    for i, t in enumerate(terms):
        nk = norm_key(t["name"])
        if len(nk) < 4 or nk == k:
            continue
        nt = nk.split()
        L = len(nt)
        for start in range(len(kt) - L + 1):
            if kt[start:start + L] == nt:
                cover = len(nk) / len(k)
                if cover >= 0.6 and (best is None or cover > best[1]):
                    best = (i, cover)
                break
    if best is not None:
        t, amb = pick(terms, by_key, [best[0]])
        out.append(("M-011", t, "manual", amb))

    # M-012 核心词：复合短语里最长的那段 GCMD 条目，覆盖率 ≥0.4
    # 护栏：路径串（含 /）、列举串（≥2 个逗号）不判 —— 那些是"整列塞进一个 keyword"的
    # 脏数据，取其中一段等于随机映射。
    if "/" not in word and word.count(",") < 2:
        kt = k.split()
        ibest = None
        for n in range(len(kt), 0, -1):
            for st in range(len(kt) - n + 1):
                sub = " ".join(kt[st:st + n])
                if len(sub) >= 4 and sub in by_key and sub != k:
                    cover = len(sub) / len(k)
                    if cover >= 0.4 and (ibest is None or cover > ibest[1]):
                        ibest = (sub, cover)
            if ibest:
                break
        if ibest:
            t, amb = pick(terms, by_key, by_key[ibest[0]])
            out.append(("M-012", t, "manual", amb))

    return out


# ---------------------------------------------------------------- 主流程

def load_candidates(db, min_freq):
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    cnt = Counter()
    for (kw,) in con.execute("select keywords_raw from records where n_keywords>0"):
        try:
            arr = json.loads(kw)
        except Exception:
            continue
        for w in arr:
            w = str(w).strip()
            if w:
                cnt[w] += 1
    con.close()
    return Counter({w: n for w, n in cnt.items() if n >= min_freq})


def build_seed(db):
    """重算种子（GCMD 精确命中 + gcmd.json 自带的 9 条 synonym），不读现有 mapping.csv。

    为什么不直接读 mapping.csv：那样脚本不幂等 —— 第二次运行时上一次的产出
    会被当成"已有种子"，新增恒为 0。重算种子后，输出只取决于原始库与词表。
    12-04 修复后为 1,423 行：v1 的 1,362 行**全部**在其中（0 丢失），
    另含 61 行 v1 因归一化不一致漏掉的（CFC-11 / snow-depth / soil_moisture 等）。
    与 build_assets.py 的 1,362 行不再相等 —— 差集就是 bug 的证据。
    """
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    cnt = Counter()
    for (kw,) in con.execute("select keywords_raw from records where n_keywords>0"):
        try:
            arr = json.loads(kw)
        except Exception:
            continue
        for w in arr:
            w = str(w).strip()
            if w:
                cnt[w] += 1
    con.close()

    g, terms, by_key, by_stem, by_tok = load_gcmd()
    rows, seen = [], set()
    for word, freq in cnt.items():
        # 查找键必须与 by_key 的键同一套归一化（norm_key 会把 - / _ 压成空格）。
        # 12-04 修复：原来这里用 `re.sub(r"\s+", " ")`，与 by_key 不匹配，
        # 于是 CFC-11 / snow-depth / soil_moisture 这类词永远查不中，v1 静默丢了 61 行。
        k = norm_key(word)
        if k in by_key:
            t, _amb = pick(terms, by_key, by_key[k])
            # exact 的判据：仅大小写/多余空格不同。连字符差异（sea-ice、snow-depth）
            # 记为 synonym —— 与 v2 的 M-002 同口径，否则同一对词在种子和规则里
            # 会得到两种 relation。
            rawk = re.sub(r"\s+", " ", word.strip().lower())
            rel = "exact" if t["name"].lower() == rawk else "synonym"
            # 保留原始写法：v1 的 free_keyword 是原始大小写（如 Oceans），
            # 改成全小写会让下游按原串查找的实现失效。新增行才做小写归一。
            key = (word.strip(), t["name"])
            if key in seen:
                continue
            seen.add(key)
            rows.append({"free_keyword": word.strip(), "gcmd_term": t["name"],
                         "relation": rel, "gcmd_level": t["level"],
                         "gcmd_path": t["path_str"], "src_freq": str(freq)})
    for syn in g.get("synonyms", []):
        free, target = syn["free"].strip().lower(), syn["gcmd"].strip()
        if any(i["name"] == target for i in terms) and (free, target) not in seen:
            t, _amb = pick(terms, by_key, by_key[norm_key(target)])
            seen.add((free, target))
            rows.append({"free_keyword": free, "gcmd_term": t["name"],
                         "relation": "synonym", "gcmd_level": t["level"],
                         "gcmd_path": t["path_str"], "src_freq": ""})
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="derived/kw.sqlite")
    ap.add_argument("--min-freq", type=int, default=MIN_FREQ)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--explain", help="打印单个词的命中详情")
    ap.add_argument("--merge-reviewed", action="store_true",
                    help="把 mapping_candidates.csv 中 review=Y 的行并入 mapping.csv")
    ap.add_argument("--out", default=MAPPING_PATH,
                    help="输出路径；换成 assets/mapping.csv 即替换主表（须同时给 --merge-reviewed，走 RG3）")
    a = ap.parse_args()

    if os.path.abspath(a.out) == os.path.abspath(os.path.join(ROOT, "assets", "mapping.csv")) \
            and not a.merge_reviewed:
        sys.exit("[拒绝] 替换主表必须带 --merge-reviewed，否则 82 条已复核的 manual 行会丢")

    g, terms, by_key, by_stem, by_tok = load_gcmd()

    if a.explain:
        w = a.explain
        print(f"词: {w!r}  norm_key={norm_key(w)!r}  stem={stem_key(norm_key(w))!r}")
        hits = classify(w, g, terms, by_key, by_stem, by_tok)
        if not hits:
            print("  无命中")
        for rid, t, rel, amb in hits:
            flag = "  ⚠️同名多义" if amb else ""
            print(f"  {rid}  {rel:<8} {t['name']:<40} [{t['level']}] {t['path_str']}{flag}")
        return

    cands = load_candidates(a.db, a.min_freq)
    v1 = build_seed(a.db)
    have = {(r["free_keyword"].strip().lower(), r["gcmd_term"].strip()) for r in v1}

    # 已存在的 exact 键，不再重复
    have_key = {r["free_keyword"].strip().lower() for r in v1}

    stats = Counter()
    new_rows = []        # 进 mapping.csv（synonym，规则可解释、低风险）
    review_rows = []     # 进 mapping_candidates.csv（manual，必须人工复核后才入库）
    ambiguous = []
    for word, freq in cands.most_common():
        if word.strip().lower() in have_key:
            stats["v1已有"] += 1
            continue
        if is_junk(word):
            stats["M-000/非主题词，已剔除"] += 1
            continue
        hits = classify(word, g, terms, by_key, by_stem, by_tok)
        if not hits:
            stats["无命中"] += 1
            continue
        # 规则优先级：M-003/M-004/M-005（synonym）优先于 M-011（manual）
        syn = [h for h in hits if h[2] == "synonym"]
        chosen = syn[0] if syn else hits[0]
        rid, t, rel, amb = chosen
        if amb:
            ambiguous.append((word, freq, t["name"], t["path_str"]))
        row = {
            "free_keyword": word.strip().lower(),
            "gcmd_term": t["name"],
            "relation": rel,
            "gcmd_level": t["level"],
            "gcmd_path": t["path_str"],
            "src_freq": str(freq),
        }
        if rel == "synonym":
            new_rows.append(row)
        else:
            review_rows.append({**row, "rule": rid, "review": ""})
        stats[f"{rid}/{rel}"] += 1

    cov = sum(1 for w in cands if w.strip().lower() in have_key or any(
        r["free_keyword"] == w.strip().lower() for r in new_rows))
    total = len(cands)

    print(f"候选（频次>={a.min_freq}）: {total} 个词")
    print(f"v1 已覆盖: {stats['v1已有']}  |  新增: {len(new_rows)}  |  无命中: {stats['无命中']}")
    print(f"覆盖率: {100*cov/total:.1f}%  ({cov}/{total})")
    print("按规则分布:")
    for k in sorted(stats):
        if "/" in k or k not in ("v1已有", "无命中"):
            print(f"  {k:<14} {stats[k]}")
    if ambiguous:
        print(f"同名多义（已按最短路径取一，建议人工复核）: {len(ambiguous)} 条")
        for w, f, n, p in ambiguous[:10]:
            print(f"  {w} ×{f} -> {n}  ({p})")

    if a.dry_run:
        print("\n[dry-run] 未写文件")
        return

    # 去重：以 (free_keyword, gcmd_term) 为键，v1 优先
    seen = {(r["free_keyword"].strip().lower(), r["gcmd_term"].strip()) for r in v1}
    seed_keys = set(seen)
    dedup, dropped = [], 0
    for r in new_rows:
        key = (r["free_keyword"], r["gcmd_term"])
        if key in seed_keys:
            dropped += 1
            continue
        seen.add(key)
        dedup.append(r)
    new_rows = dedup

    cols = ["free_keyword", "gcmd_term", "relation", "gcmd_level", "gcmd_path", "src_freq"]
    new_rows.sort(key=lambda r: (-int(r["src_freq"]), r["free_keyword"]))
    # 中间态（v1+synonym，不含 manual 复核行）只写草案路径。
    # 若 --out 指向主表，绝不能先写这个中间态 —— 中途失败会留下缺 82 行的主表。
    if os.path.abspath(a.out) == os.path.abspath(MAPPING_PATH):
        with open(MAPPING_PATH, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
            w.writeheader()
            for r in v1:
                w.writerow({c: r.get(c, "") for c in cols})
            for r in new_rows:
                w.writerow(r)

    # 复核队列：保留已有的 review 标记，避免重跑冲掉人工进度
    old_review = {}
    if os.path.exists(REVIEW_PATH):
        with open(REVIEW_PATH, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                old_review[(r["free_keyword"], r["gcmd_term"])] = (r.get("review", ""), r.get("note", ""))
    rcols = cols + ["rule", "review", "note"]
    review_rows.sort(key=lambda r: (-int(r["src_freq"]), r["free_keyword"]))
    for r in review_rows:
        rv, nt = old_review.get((r["free_keyword"], r["gcmd_term"]), ("", ""))
        r["review"], r["note"] = rv, nt
    if not a.merge_reviewed:
        with open(REVIEW_PATH, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=rcols, lineterminator="\n")
            w.writeheader()
            for r in review_rows:
                w.writerow(r)

    print(f"\n[去重] 丢弃与 v1 重复的 {dropped} 条")
    reviewed = []
    if a.merge_reviewed and os.path.exists(REVIEW_PATH):
        with open(REVIEW_PATH, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                if (r.get("review") or "").strip().upper() == "Y":
                    reviewed.append(r)
        print(f"[合并] 复核通过 {len(reviewed)} 条 manual 行")

    uniq = {}
    for r in v1 + new_rows + reviewed:
        uniq.setdefault(r["free_keyword"].strip().lower(), r)   # 一个小写键一行
    out_path = os.path.abspath(a.out)
    with open(out_path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        for k in sorted(uniq):
            r = uniq[k]
            w.writerow({**{c: r.get(c, "") for c in cols}, "free_keyword": k})
    print(f"已写入 {out_path}：{len(uniq)} 行（小写归一去重；v1 {len(v1)} 行中 {len(v1)-len(uniq)+len(new_rows)} 条是大小写变体）")
    print(f"复核队列 {REVIEW_PATH}：{len(review_rows)} 条 manual 待人工判定（review 列留空）")


if __name__ == "__main__":
    main()
