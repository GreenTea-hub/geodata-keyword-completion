# -*- coding: utf-8 -*-
"""生成 D1 契约所需的四个数据资产（可复现，固定种子）。

运行：
    python scripts/build_assets.py --src <数据包目录> --gcmd <GCMD CSV 路径>

产出：
    assets/gcmd.json      GCMD 词表，含 6 层路径与 uuid
    assets/mapping.csv    自由词 -> 受控词映射表（初始种子：精确匹配 + 人工同义词）
    data/fixture_50.json  50 条分层样例记录，供 B/C 在无全量快照时开发
    data/sample_300.csv   300 条标注抽样清单（轮转双标的输入）

设计原则：
  1. 只读原始库（mode=ro），不产生任何写入。
  2. 所有抽样固定 seed=20261203，重跑结果必须逐字节一致。
  3. 脚本自身记录在 docs/metrics.md 的「资产来源」一节，任何人可重跑校验。
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import sqlite3
import sys
from collections import Counter, defaultdict

SEED = 20261203
GCMD_VERSION = "25.3"

# 人工维护的同义词种子。GCMD 官方 CSV 不含同义词列（实测 8 列：Category/Topic/
# Term/Variable_Level_1..3/Detailed_Variable/UUID），故同义词靠人工补，规则见
# docs/metrics.md「同义词的处理边界」。
SEED_SYNONYMS = [
    ("sea ice", "SEA ICE"), ("sea-ice", "SEA ICE"), ("seaice", "SEA ICE"),
    ("snow cover", "SNOW COVER"), ("snowcover", "SNOW COVER"),
    ("sst", "SEA SURFACE TEMPERATURE"),
    ("sea surface temperature", "SEA SURFACE TEMPERATURE"),
    ("glacier", "GLACIERS"), ("glaciers", "GLACIERS"),
    ("permafrost", "PERMAFROST"),
    ("soil moisture", "SOIL MOISTURE/WATER CONTENT"),
    ("ndvi", "NORMALIZED DIFFERENCE VEGETATION INDEX"),
    ("vegetation index", "VEGETATION INDEX"),
    ("precipitation", "PRECIPITATION"),
    ("air temperature", "AIR TEMPERATURE"),
    ("surface temperature", "SURFACE TEMPERATURE"),
    ("bathymetry", "BATHYMETRY"),
    ("ocean color", "OCEAN COLOR"),
    ("chlorophyll", "CHLOROPHYLL"),
    ("salinity", "SALINITY/DENSITY"),
    ("elevation", "ELEVATION"),
    ("digital elevation model", "DIGITAL ELEVATION MODEL"),
    ("dem", "DIGITAL ELEVATION MODEL"),
    ("land cover", "LAND COVER"),
    ("land use", "LAND USE/LAND COVER"),
    ("biomass", "BIOMASS"),
    ("biodiversity", "BIODIVERSITY"),
    ("earthquake", "EARTHQUAKES"),
    ("earthquakes", "EARTHQUAKES"),
    ("volcano", "VOLCANOES"), ("volcanoes", "VOLCANOES"),
    ("hydrology", "HYDROLOGY"),
    ("river discharge", "RIVER DISCHARGE"),
    ("groundwater", "GROUND WATER"),
    ("aerosol", "AEROSOLS"), ("aerosols", "AEROSOLS"),
]


def log(msg: str) -> None:
    print(msg, flush=True)


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# --------------------------------------------------------------------------- #
# 1. GCMD
# --------------------------------------------------------------------------- #
GCMD_LEVELS = ["Category", "Topic", "Term", "Variable_Level_1",
               "Variable_Level_2", "Variable_Level_3"]


def build_gcmd(csv_path: str, out_path: str) -> dict:
    raw = open(csv_path, "rb").read().decode("utf-8-sig")
    lines = raw.splitlines()
    head_idx = next(i for i, l in enumerate(lines) if l.lstrip('"').startswith("Category"))
    reader = csv.DictReader(io.StringIO("\n".join(lines[head_idx:])))

    terms, seen = [], set()
    for row in reader:
        chain = [(lv, (row.get(lv) or "").strip()) for lv in GCMD_LEVELS]
        chain = [(lv, v) for lv, v in chain if v]
        if not chain:
            continue
        leaf_level, leaf_name = chain[-1]
        path = [v for _, v in chain]
        key = (tuple(path), row.get("UUID", "").strip())
        if key in seen:
            continue
        seen.add(key)
        terms.append({
            "name": leaf_name,
            "name_lower": leaf_name.lower(),
            "level": leaf_level,
            "level_num": len(chain),
            "path": path,
            "path_str": " > ".join(path),
            "uuid": (row.get("UUID") or "").strip(),
            "detailed_variable": (row.get("Detailed_Variable") or "").strip(),
        })

    # 同名多义：GCMD 里同名词可能出现在不同父节点下（如 SNOW 既是 Topic 又是 Term）
    by_name = defaultdict(list)
    for i, t in enumerate(terms):
        by_name[t["name_lower"]].append(i)
    ambiguous = {k: v for k, v in by_name.items() if len(v) > 1}

    doc = {
        "version": GCMD_VERSION,
        "source": "https://gcmd.earthdata.nasa.gov/kms/concepts/concept_scheme/sciencekeywords",
        "generated_by": "scripts/build_assets.py",
        "levels": GCMD_LEVELS,
        "count": len(terms),
        "distinct_names": len(by_name),
        "ambiguous_names": {k: len(v) for k, v in sorted(ambiguous.items())},
        "terms": terms,
        "by_name": {k: v for k, v in by_name.items()},
        "synonyms": [{"free": f, "gcmd": g} for f, g in SEED_SYNONYMS],
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    log(f"[gcmd] {len(terms)} 行 / {len(by_name)} 个去重词 -> {out_path}")
    log(f"[gcmd] 同名多义词 {len(ambiguous)} 个（映射时需按父路径消歧）")
    return doc


# --------------------------------------------------------------------------- #
# 2. mapping.csv 初始种子
# --------------------------------------------------------------------------- #
def build_mapping(con: sqlite3.Connection, gcmd: dict, out_path: str) -> None:
    name_index = {}
    for t in gcmd["terms"]:
        name_index.setdefault(t["name_lower"], t)

    freq = Counter()
    for (kw,) in con.execute(
        "SELECT keywords FROM datasets WHERE keywords IS NOT NULL AND keywords NOT IN ('','[]')"
    ):
        try:
            for w in json.loads(kw):
                w = str(w).strip()
                if w:
                    freq[w] += 1
        except Exception:
            continue

    rows, used = [], set()
    for w, n in freq.most_common():
        t = name_index.get(w.lower())
        if not t:
            continue
        rows.append([w, t["name"], "exact", t["level"], t["path_str"], n])
        used.add(w.lower())
    for free, target in SEED_SYNONYMS:
        if free in used:
            continue
        t = name_index.get(target.lower())
        if not t:
            continue
        rows.append([free, t["name"], "synonym", t["level"], t["path_str"], freq.get(free, 0)])
        used.add(free)

    with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["free_keyword", "gcmd_term", "relation", "gcmd_level", "gcmd_path", "src_freq"])
        w.writerows(rows)

    total_tokens = sum(freq.values())
    hit_tokens = sum(n for w, n in freq.items() if w.lower() in name_index)
    log(f"[mapping] {len(rows)} 条映射（exact {sum(1 for r in rows if r[2]=='exact')} / "
        f"synonym {sum(1 for r in rows if r[2]=='synonym')}）-> {out_path}")
    log(f"[mapping] 现有词表精确命中率（按出现次数加权）= {100*hit_tokens/total_tokens:.1f}% "
        f"({hit_tokens}/{total_tokens}) —— 这就是基线，见 docs/metrics.md")


# --------------------------------------------------------------------------- #
# 3. fixture_50.json
# --------------------------------------------------------------------------- #
FIXTURE_QUOTA = [
    # (标签, 条件 SQL, 条数)
    ("missing_kw_with_desc", "kw_missing AND has_desc AND NOT is_deleted", 14),
    ("missing_kw_title_only", "kw_missing AND NOT has_desc AND NOT is_deleted", 10),
    ("has_kw", "NOT kw_missing AND has_desc", 10),
    ("has_html", "has_html AND NOT is_deleted", 5),
    ("truncated", "is_truncated", 3),
    ("deleted", "is_deleted AND kw_missing", 3),
    ("bbox_bad", "bbox_bad", 2),
    ("temporal_inverted", "temporal_inverted", 3),
]

SQL_ALL = """
SELECT id, title, description, keywords, doi, data_type, source_adapter,
       spatial_bbox, temporal_start, temporal_end, license, accessibility,
       distributions, is_deleted
FROM datasets
ORDER BY id
"""


def _flags(r) -> dict:
    """把一条记录算成若干布尔标记。用 Python 判定而不用 SQL，避免括号地狱。"""
    (rid, title, desc, kw, doi, dtype, src, bbox,
     ts, te, lic, acc, dist, deleted) = r
    desc = desc or ""
    kw_missing = not kw or kw.strip() in ("", "[]")
    has_desc = bool(desc.strip())
    has_html = "<" in desc and ">" in desc
    is_trunc = len(desc) >= 1000
    bbox_bad = False
    if bbox and bbox.strip():
        try:
            v = [float(x) for x in json.loads(bbox)]
            if len(v) == 4 and (v[0] > v[2] or v[1] > v[3]
                                or abs(v[0]) > 180 or abs(v[2]) > 180
                                or abs(v[1]) > 90 or abs(v[3]) > 90):
                bbox_bad = True
        except Exception:
            bbox_bad = True
    temporal_inv = bool(ts and te and ts.strip() and te.strip() and ts > te)
    return {
        "id": rid, "kw_missing": kw_missing, "has_desc": has_desc,
        "has_html": has_html, "is_truncated": is_trunc, "is_deleted": bool(deleted),
        "bbox_bad": bbox_bad, "temporal_inverted": temporal_inv,
    }


def _match(tag: str, f: dict) -> bool:
    return {
        "missing_kw_with_desc": f["kw_missing"] and f["has_desc"] and not f["is_deleted"],
        "missing_kw_title_only": f["kw_missing"] and not f["has_desc"] and not f["is_deleted"],
        "has_kw": (not f["kw_missing"]) and f["has_desc"],
        "has_html": f["has_html"] and not f["is_deleted"],
        "truncated": f["is_truncated"] and not f["is_deleted"],
        "deleted": f["is_deleted"] and f["kw_missing"],
        "bbox_bad": f["bbox_bad"],
        "temporal_inverted": f["temporal_inverted"],
    }[tag]


def build_fixture(con: sqlite3.Connection, out_path: str) -> None:
    import random
    rng = random.Random(SEED)
    all_rows = con.execute(SQL_ALL).fetchall()
    flags = [_flags(r) for r in all_rows]

    picked_idx, seen = [], set()
    for tag, _k, quota in FIXTURE_QUOTA:
        pool = [i for i, f in enumerate(flags) if _match(tag, f) and i not in seen]
        rng.shuffle(pool)
        for i in pool[:quota]:
            seen.add(i)
            picked_idx.append((i, tag))

    picked = []
    for i, tag in picked_idx:
        r = all_rows[i]
        picked.append({
            "record_id": r[0], "title": r[1], "description": r[2],
            "keywords_raw": r[3], "doi": r[4], "data_type": r[5],
            "source_adapter": r[6], "spatial_bbox": r[7],
            "temporal_start": r[8], "temporal_end": r[9],
            "license": r[10], "accessibility": r[11],
            "distributions": r[12], "is_deleted": r[13],
            "_fixture_tag": tag,
        })

    # 保证 11 个数据源都有席位：fixture 的价值就在这里，让 B/C 看到全部句式。
    # 总条数固定 50：源覆盖不足时，替换一条「同源多份」的记录，而不是追加。
    TARGET = 50
    def src_count(s):
        return sum(1 for p in picked if p["source_adapter"] == s)

    for i, r in enumerate(all_rows):
        if len({p["source_adapter"] for p in picked}) >= 11:
            break
        if r[6] in {p["source_adapter"] for p in picked} or i in seen:
            continue
        seen.add(i)
        rec = {
            "record_id": r[0], "title": r[1], "description": r[2],
            "keywords_raw": r[3], "doi": r[4], "data_type": r[5],
            "source_adapter": r[6], "spatial_bbox": r[7],
            "temporal_start": r[8], "temporal_end": r[9],
            "license": r[10], "accessibility": r[11],
            "distributions": r[12], "is_deleted": r[13],
            "_fixture_tag": "source_coverage",
        }
        if len(picked) < TARGET:
            picked.append(rec)
            continue
        # 找一个可牺牲的位置：该源的记录数 > 1，且不是 source_coverage
        for j in range(len(picked) - 1, -1, -1):
            if picked[j]["_fixture_tag"] != "source_coverage" and src_count(picked[j]["source_adapter"]) > 1:
                picked[j] = rec
                break

    picked = picked[:TARGET]

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({
            "generated_by": "scripts/build_assets.py",
            "seed": SEED,
            "n": len(picked),
            "note": "开发用样例。全量数据不在仓库内，由 db/snapshot.py 从数据包生成。",
            "records": picked,
        }, f, ensure_ascii=False, indent=1)

    tagc = Counter(p["_fixture_tag"] for p in picked)
    srcc = Counter(p["source_adapter"] for p in picked)
    log(f"[fixture] {len(picked)} 条 -> {out_path}")
    log(f"[fixture] 类型分布: {dict(tagc)}")
    log(f"[fixture] 数据源覆盖: {len(srcc)}/11")


# --------------------------------------------------------------------------- #
# 4. sample_300.csv
# --------------------------------------------------------------------------- #
def build_sample(con: sqlite3.Connection, out_path: str, n: int = 300) -> None:
    import random
    rng = random.Random(SEED)
    kw_missing = "(keywords IS NULL OR keywords='' OR keywords='[]')"
    has_desc = "(description IS NOT NULL AND description<>'')"

    rows = con.execute(f"""
        SELECT id, source_adapter, data_type, is_deleted,
               CASE WHEN {kw_missing} THEN 1 ELSE 0 END AS kw_missing,
               CASE WHEN {has_desc} THEN 1 ELSE 0 END AS has_desc
        FROM datasets WHERE is_deleted=0
        ORDER BY id
    """).fetchall()

    strata = defaultdict(list)
    for r in rows:
        strata[(r[1], r[2], r[5])].append(r)
    keys = sorted(strata.keys())

    # 先保底：每个非空分层至少 2 条，剩余按比例分配
    alloc, remain = {}, n
    for k in keys:
        take = min(2, len(strata[k]))
        alloc[k] = take
        remain -= take
    total = sum(len(strata[k]) for k in keys)
    if remain > 0:
        extra = {k: remain * len(strata[k]) / total for k in keys}
        for k in sorted(keys, key=lambda x: -extra[x]):
            room = len(strata[k]) - alloc[k]
            add = min(room, int(round(extra[k])))
            alloc[k] += add
            remain -= add
            if remain <= 0:
                break
        i = 0
        while remain > 0 and i < len(keys) * 4:
            k = keys[i % len(keys)]
            if alloc[k] < len(strata[k]):
                alloc[k] += 1
                remain -= 1
            i += 1

    picked = []
    for k in keys:
        pool = strata[k][:]
        rng.shuffle(pool)
        picked.extend(pool[:alloc[k]])
    picked = picked[:n]

    # 轮转双标分配：1-100 A+B / 101-200 B+C / 201-300 A+C
    def assign(i: int) -> str:
        if i < 100:
            return "XJH+WWT"
        if i < 200:
            return "WWT+QRF"
        return "XJH+QRF"

    with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["seq", "record_id", "source_adapter", "data_type",
                    "has_desc", "kw_missing", "annotators", "stratum"])
        for i, r in enumerate(picked, 1):
            w.writerow([i, r[0], r[1], r[2], r[5], r[4], assign(i - 1),
                        f"{r[1]}|{r[2]}|desc{r[5]}"])

    by_assign = Counter(assign(i) for i in range(len(picked)))
    log(f"[sample] {len(picked)} 条 / {len(keys)} 个分层 -> {out_path}")
    log(f"[sample] 标注分配: {dict(by_assign)}")
    per = Counter()
    for i in range(len(picked)):
        for p in assign(i).split("+"):
            per[p] += 1
    log(f"[sample] 每人标注条数: {dict(per)}")


# --------------------------------------------------------------------------- #
def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, help="数据包目录（含 geodata-teaching.db）")
    ap.add_argument("--gcmd", required=True, help="GCMD sciencekeywords CSV 路径")
    ap.add_argument("--root", default=".", help="仓库根目录")
    a = ap.parse_args()

    db = os.path.join(a.src, "geodata-teaching.db")
    log(f"[check] 原始库 SHA256 = {sha256_file(db)}")
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)

    gcmd = build_gcmd(a.gcmd, os.path.join(a.root, "assets", "gcmd.json"))
    # mapping.csv 已归 A7 维护（v2，987 行 + 表头）。这里再写一次会把它静默退回 v1 的 1,362 行，
    # 而且不报错（D10/D13）。已有文件就跳过；要重建请用 assets/build_mapping_v2.py。
    mapping_path = os.path.join(a.root, "assets", "mapping.csv")
    if os.path.exists(mapping_path):
        log("[skip] assets/mapping.csv 已存在（A7 维护），build_assets 不覆盖")
    else:
        build_mapping(con, gcmd, mapping_path)
    build_fixture(con, os.path.join(a.root, "data", "fixture_50.json"))
    build_sample(con, os.path.join(a.root, "data", "sample_300.csv"))
    con.close()
    log("[done] 全部资产已生成，重跑应逐字节一致（seed=%d）" % SEED)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
