# -*- coding: utf-8 -*-
"""审计统计（契约 T-C9）：把 docs/audit-rules.md 的 R1/R2/R3 变成可复算的表。

职责边界（卡第 3 节）：
    只实现规则，不判断规则对不对。规则里的每一条判定顺序、阈值、词表都照抄，
    不"补充理解"。词表全部从 assets/audit-lexicon.json 读，代码里不内联任何词。

产出：
    1. output/audit_stats.csv        四维统计（overall / source_adapter / data_type / junk_type）
    2. derived/kw.sqlite 的 audit_stats 表（供 Flask /audit/keywords 查询）
    3. output/audit/ 下的明细：类别分布、各子类 Top20、R3 同义组清单（≥2 与 ≥20 两档）

用法：
    python eval/audit.py --db derived/kw.sqlite --out output/audit_stats.csv
    python eval/audit.py --include-deleted --out output/_audit_all.csv   # 复现 A8 §7.1 的 114,160

口径：默认只审「活跃且有关键词」的 10,070 条（卡第 5 节的分母）。
      加 --include-deleted 才回到 11,991 条 / 114,160 实例（A8 §7.1 的规则自检口径）。
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sqlite3
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DB = os.path.join(ROOT, "derived", "kw.sqlite")
LEX_PATH = os.path.join(ROOT, "assets", "audit-lexicon.json")
GCMD_PATH = os.path.join(ROOT, "assets", "gcmd.json")
MAPPING_PATH = os.path.join(ROOT, "assets", "mapping.csv")
DEFAULT_OUT = os.path.join(ROOT, "output", "audit_stats.csv")
DEFAULT_DETAIL = os.path.join(ROOT, "output", "audit")

# --- 1.2 三个归一化，不得混用 -------------------------------------------------
_PUNCT = ".,;:!?\"'()[]{}"


def norm_metric(s: str) -> str:
    """指标层（metrics.md §4.2）。本脚本不用它算指标，只保留以声明边界。"""
    s = (s or "").strip().lower()
    s = re.sub(r"\s+", " ", s)
    return s.strip(_PUNCT)


def norm_key(s: str) -> str:
    """判定层：R2 的类目/格式/地理、R3 的 T1 分组。"""
    s = (s or "").lower().strip()
    s = re.sub(r"[^a-z0-9\s]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def stem_key(s: str) -> str:
    """R3 的 T2 分组：只处理英文规则复数，词长门槛照抄规则。"""
    if len(s) >= 5 and s.endswith("ies"):
        return s[:-3] + "y"
    if len(s) >= 5 and s.endswith("es"):
        return s[:-2]
    if len(s) >= 4 and s.endswith("s") and not s.endswith("ss"):
        return s[:-1]
    return s


# --- 词表装载（唯一真相：audit-lexicon.json） ---------------------------------
class Lexicon:
    def __init__(self, path: str):
        with open(path, encoding="utf-8") as f:
            lex = json.load(f)
        r2, r3 = lex["r2"], lex["r3"]
        self.raw = lex
        self.flag = {x.lower() for x in r2["flag"]}
        self.org_abbr = {x.lower() for x in r2["org_abbr"]}
        self.org_pat = re.compile(r2["org_pattern"], re.I)
        self.geo_pat = re.compile(r2["geo_pattern"], re.I)
        self.iso = {norm_key(x) for x in r2["category_iso19115"]}
        self.inspire = {norm_key(x) for x in r2["category_inspire"]}
        self.fmt = {norm_key(x) for x in r2["format"]}
        self.geo = {norm_key(x) for x in r2["geo"]}
        self.t3 = {k.lower(): v for k, v in r3["t3_abbr"].items()}
        self.t4 = {k.lower(): v for k, v in r3["t4_lang"].items()}

    def counts(self) -> dict:
        return self.raw.get("counts", {})


def load_gcmd(path: str) -> set[str]:
    with open(path, encoding="utf-8") as f:
        g = json.load(f)
    return set(g["by_name"])          # 键已小写


def load_synonyms(path: str) -> dict[str, str]:
    """mapping.csv 的 synonym 行。列名固定 free_keyword / gcmd_term（§2.4 的坑）。"""
    out: dict[str, str] = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if (row.get("relation") or "").strip() == "synonym":
                out[row["free_keyword"].strip().lower()] = row["gcmd_term"].strip()
    if not out:
        raise SystemExit("[fail] mapping.csv 里一条 synonym 都没读到，列名可能不对（§2.4）")
    return out


# --- R1 / R2 / R3 -------------------------------------------------------------
def r1_verdict(kw: str, gcmd: set[str], syn: dict[str, str]) -> str | None:
    """返回 exact / synonym / None（§2）。"""
    k = kw.strip().lower()
    if k in gcmd:
        return "exact"
    if k in syn:
        return "synonym"
    return None


def r2_class(kw: str, lex: Lexicon) -> str:
    """六个互斥子类，优先级 FLAG > IDENT > ORG > CATEGORY > FORMAT > GEO（§1.3）。"""
    k = kw.strip()
    low = k.lower()
    n = norm_key(k)

    if low in lex.flag:
        return "FLAG"
    # 必须逐字符 isalpha()，不能用 ASCII 正则：希腊/西里尔/中日文有 Unicode 字母（§3.3）
    if not any(ch.isalpha() for ch in k):
        return "IDENT"
    if len(k) > 200 or "\n" in k or "\r" in k:
        return "IDENT"
    if re.match(r"^(https?://|urn:|doi:)", low):
        return "IDENT"
    if re.fullmatch(r"(19|20)\d{2}", k):
        return "IDENT"
    if re.fullmatch(r"\d+([_\-\.]\d+)+[a-z]?", low):
        return "IDENT"
    if re.fullmatch(r"[a-z]{2,4}[_\-]\d{3,}", low):
        return "IDENT"

    if lex.org_pat.search(k) or (k.isupper() and 2 <= len(k) <= 8 and low in lex.org_abbr):
        return "ORG"
    if n in lex.iso or n in lex.inspire:
        return "CATEGORY"
    if n in lex.fmt:
        return "FORMAT"
    if n in lex.geo or lex.geo_pat.match(low):
        return "GEO"
    return "NONE"


class R3Resolver:
    """R3 需要全量分组后才能定 T1/T2，因此两遍：先收集，再判定（§4.2）。"""

    def __init__(self, lex: Lexicon):
        self.lex = lex
        self.words: list[str] = []
        self.by_key: dict[str, set[str]] = defaultdict(set)   # norm_key -> 原始写法
        self.by_stem: dict[str, set[str]] = defaultdict(set)  # stem -> norm_key

    def add(self, kw: str) -> None:
        k = norm_key(kw)
        self.words.append(kw)
        self.by_key[k].add(kw)
        self.by_stem[stem_key(k)].add(k)

    def resolve(self, kw: str) -> tuple[str, str]:
        low = kw.strip().lower()
        if low in self.lex.t3:
            return "abbr:" + self.lex.t3[low], "T3"
        if low in self.lex.t4:
            return "lang:" + self.lex.t4[low], "T4"
        k = norm_key(kw)
        s = stem_key(k)
        if len(self.by_stem[s]) >= 2:
            return "stem:" + s, "T2"
        if len(self.by_key[k]) >= 2:
            return "key:" + k, "T1"
        return "solo:" + kw, "T0"


def final_verdict(kw: str, gcmd: set[str], syn: dict[str, str], lex: Lexicon) -> tuple[str, str, str]:
    """返回 (verdict, r1, r2)。顺序照 §1.3：R1 命中即 CONTROLLED，否则看 R2。"""
    r1 = r1_verdict(kw, gcmd, syn)
    if r1:
        return "CONTROLLED", r1, "-"
    c = r2_class(kw, lex)
    if c == "GEO":
        return "FACET:GEO", "free", c
    if c == "NONE":
        return "TOPIC", "free", c
    return f"JUNK:{c}", "free", c


# --- 主流程 -------------------------------------------------------------------
def iter_keywords(con: sqlite3.Connection, include_deleted: bool):
    sql = ("SELECT record_id, source_adapter, data_type, keywords_raw "
           "FROM records WHERE n_keywords > 0")
    if not include_deleted:
        sql += " AND is_deleted = 0"
    sql += " ORDER BY record_id"
    for rid, adapter, dtype, raw in con.execute(sql):
        try:
            kws = json.loads(raw) if raw else []
        except (TypeError, ValueError):
            kws = []
        clean = [str(w).strip() for w in kws if str(w).strip()]
        # 空词记录（如 keywords_raw='[""]'）也要计入「有词记录数」，只是不贡献实例
        yield rid, adapter, dtype, clean


def audit(con: sqlite3.Connection, include_deleted: bool) -> dict:
    lex = Lexicon(LEX_PATH)
    gcmd = load_gcmd(GCMD_PATH)
    syn = load_synonyms(MAPPING_PATH)

    word_inst: Counter = Counter()
    word_records: Counter = Counter()
    word_meta: dict[str, tuple[str, str, str]] = {}   # word -> (verdict, r1, r2)
    resolver = R3Resolver(lex)
    records: list[dict] = []

    for rid, adapter, dtype, kws in iter_keywords(con, include_deleted):
        counts: Counter = Counter()
        classes: set[str] = set()
        for w in kws:
            v, r1, r2 = final_verdict(w, gcmd, syn, lex)
            word_meta[w] = (v, r1, r2)
            word_inst[w] += 1
            word_records[w] += 1
            resolver.add(w)
            if v == "CONTROLLED":
                counts["CONTROLLED"] += 1
            elif v == "FACET:GEO":
                counts["FACET:GEO"] += 1
            elif v == "TOPIC":
                counts["TOPIC"] += 1
            else:                      # JUNK:<子类>
                counts["JUNK"] += 1
                classes.add(v.split(":", 1)[1])
        n_controlled = counts["CONTROLLED"]
        n_junk = counts["JUNK"]
        n_geo = counts["FACET:GEO"]
        n_topic = counts["TOPIC"]
        n_kw = len(kws)
        if n_controlled + n_junk + n_geo + n_topic != n_kw:
            raise AssertionError(f"{rid} 五类之和 != n_kw（{n_kw}）")
        records.append({
            "record_id": rid, "source_adapter": adapter, "data_type": dtype,
            "n_kw": n_kw, "n_controlled": n_controlled, "n_junk": n_junk,
            "n_facet_geo": n_geo, "n_topic": n_topic,
            "junk_classes": sorted(classes), "words": kws,
        })

    # R3 第二遍：分组结果与组内变体
    r3_of: dict[str, tuple[str, str]] = {w: resolver.resolve(w) for w in word_inst}
    groups: dict[str, dict] = {}
    for w, (gkey, gtype) in r3_of.items():
        g = groups.setdefault(gkey, {"type": gtype, "members": [], "instances": 0})
        g["members"].append(w)
        g["instances"] += word_inst[w]
    syn_groups = {k: v for k, v in groups.items() if len(v["members"]) >= 2}
    syn_inst = {w for k in syn_groups for w in syn_groups[k]["members"]}

    return {
        "lex": lex, "records": records, "word_inst": word_inst,
        "word_records": word_records, "word_meta": word_meta,
        "r3_of": r3_of, "groups": groups, "syn_groups": syn_groups,
        "syn_inst_words": syn_inst,
        "include_deleted": include_deleted,
    }


def pct(x: float) -> float:
    return round(x, 4)


def build_stats(d: dict) -> list[dict]:
    """产出行数据：dimension, bucket, metric, value, n。"""
    rows: list[dict] = []
    recs = d["records"]
    wi: Counter = d["word_inst"]
    meta = d["word_meta"]
    total_inst = sum(wi.values())
    total_words = len(wi)
    ctl_words = sum(1 for w in wi if meta[w][0] == "CONTROLLED")
    ctl_inst = sum(wi[w] for w in wi if meta[w][0] == "CONTROLLED")
    exact_inst = sum(wi[w] for w in wi if meta[w][1] == "exact")
    syn_inst = sum(wi[w] for w in wi if meta[w][1] == "synonym")
    junk_inst = sum(wi[w] for w in wi if meta[w][0].startswith("JUNK"))
    junk_words = sum(1 for w in wi if meta[w][0].startswith("JUNK"))
    geo_inst = sum(wi[w] for w in wi if meta[w][0] == "FACET:GEO")
    affected = sum(1 for r in recs if any(w in d["syn_inst_words"] for w in r["words"]))

    # overall
    rows += [
        {"dimension": "overall", "bucket": "", "metric": "records", "value": len(recs), "n": ""},
        {"dimension": "overall", "bucket": "", "metric": "instances", "value": total_inst, "n": ""},
        {"dimension": "overall", "bucket": "", "metric": "unique_words", "value": total_words, "n": ""},
        {"dimension": "overall", "bucket": "", "metric": "controlled_rate",
         "value": pct(ctl_inst / total_inst), "n": total_inst},
        # 拆开 exact / synonym：8.7% 这个基线说的是 exact，不含 synonym（A8 §7.1）
        {"dimension": "overall", "bucket": "", "metric": "exact_rate",
         "value": pct(exact_inst / total_inst), "n": total_inst},
        {"dimension": "overall", "bucket": "", "metric": "synonym_rate",
         "value": pct(syn_inst / total_inst), "n": total_inst},
        {"dimension": "overall", "bucket": "", "metric": "non_controlled_rate",
         "value": pct(1 - ctl_inst / total_inst), "n": total_inst},
        {"dimension": "overall", "bucket": "", "metric": "junk_rate",
         "value": pct(junk_inst / total_inst), "n": total_inst},
        {"dimension": "overall", "bucket": "", "metric": "facet_geo_rate",
         "value": pct(geo_inst / total_inst), "n": total_inst},
        # 去重词口径（两种加权都要给，卡第 5 节）
        {"dimension": "overall", "bucket": "", "metric": "controlled_rate_unique",
         "value": pct(ctl_words / total_words), "n": total_words},
        {"dimension": "overall", "bucket": "", "metric": "non_controlled_rate_unique",
         "value": pct(1 - ctl_words / total_words), "n": total_words},
        {"dimension": "overall", "bucket": "", "metric": "junk_rate_unique",
         "value": pct(junk_words / total_words), "n": total_words},
        {"dimension": "overall", "bucket": "", "metric": "synonym_group_count",
         "value": len(d["syn_groups"]), "n": ""},
    ]
    for t in ("T1", "T2", "T3", "T4"):
        rows.append({"dimension": "overall", "bucket": t, "metric": "synonym_group_count",
                     "value": sum(1 for g in d["syn_groups"].values() if g["type"] == t), "n": ""})
    rows.append({"dimension": "overall", "bucket": "", "metric": "synonym_affected_records",
                 "value": affected, "n": len(recs)})

    # 分维度：source_adapter / data_type
    for dim in ("source_adapter", "data_type"):
        buckets: dict[str, list] = defaultdict(list)
        for r in recs:
            buckets[r[dim]].append(r)
        for bucket in sorted(buckets):
            rs = buckets[bucket]
            inst = sum(r["n_kw"] for r in rs)
            ctl = sum(r["n_controlled"] for r in rs)
            junk = sum(r["n_junk"] for r in rs)
            if not inst:
                continue
            rows += [
                {"dimension": dim, "bucket": bucket, "metric": "non_controlled_rate",
                 "value": pct(1 - ctl / inst), "n": inst},
                {"dimension": dim, "bucket": bucket, "metric": "junk_rate",
                 "value": pct(junk / inst), "n": inst},
                {"dimension": dim, "bucket": bucket, "metric": "records",
                 "value": len(rs), "n": ""},
            ]

    # junk_type：与 A8 六个子类一一对应
    for cls in ("FLAG", "IDENT", "ORG", "CATEGORY", "FORMAT", "GEO"):
        words = [w for w in wi if meta[w][2] == cls]
        rows.append({"dimension": "junk_type", "bucket": cls, "metric": "count",
                     "value": sum(wi[w] for w in words), "n": ""})
        rows.append({"dimension": "junk_type", "bucket": cls, "metric": "word_count",
                     "value": len(words), "n": ""})
    return rows


def write_csv(path: str, rows: list[dict]) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["dimension", "bucket", "metric", "value", "n"])
        for r in rows:
            w.writerow([r["dimension"], r["bucket"], r["metric"], r["value"], r["n"]])


def write_details(detail_dir: str, d: dict) -> None:
    """A8 §6.2 要求的三类明细：类别分布、各子类 Top20、R3 组清单（≥2 / ≥20）。"""
    os.makedirs(detail_dir, exist_ok=True)
    wi, meta = d["word_inst"], d["word_meta"]

    with open(os.path.join(detail_dir, "category_distribution.csv"), "w",
              encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["category", "unique_words", "instances", "share_instances"])
        total = sum(wi.values())
        classes = Counter()
        insts = Counter()
        for word in wi:
            v = meta[word][0]
            if v.startswith("JUNK:"):
                key = "JUNK_" + v.split(":", 1)[1]
            elif v == "FACET:GEO":
                key = "FACET_GEO"
            else:
                key = v
            classes[key] += 1
            insts[key] += wi[word]
        for key in sorted(insts, key=lambda k: -insts[k]):
            w.writerow([key, classes[key], insts[key], round(insts[key] / total, 4)])

    for cls in ("FLAG", "IDENT", "ORG", "CATEGORY", "FORMAT", "GEO", "NONE"):
        words = [x for x in wi if meta[x][2] == cls]
        words.sort(key=lambda x: (-wi[x], x))
        with open(os.path.join(detail_dir, f"top20_{cls.lower()}.csv"), "w",
                  encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["word", "instances", "records"])
            for x in words[:20]:
                w.writerow([x, wi[x], d["word_records"][x]])

    def dump_groups(path: str, min_inst: int) -> int:
        items = []
        for gkey, g in d["syn_groups"].items():
            if g["instances"] < min_inst:
                continue
            members = sorted(g["members"], key=lambda x: (-wi[x], x))
            items.append((gkey, g["type"], len(members), g["instances"],
                          " | ".join(f"{x}({wi[x]})" for x in members)))
        items.sort(key=lambda t: (-t[3], t[0]))
        with open(path, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["group_key", "type", "n_variants", "instances", "members"])
            w.writerows(items)
        return len(items)

    n2 = dump_groups(os.path.join(detail_dir, "r3_groups_ge2.csv"), 2)
    n20 = dump_groups(os.path.join(detail_dir, "r3_groups_ge20.csv"), 20)
    print(f"[ok] 明细：R3 组 ≥2 变体 {n2} 组，≥20 实例 {n20} 组 -> {detail_dir}", flush=True)


def write_db(con: sqlite3.Connection, rows: list[dict], run_id: str) -> None:
    """写 audit_stats。表是快照表（不是历史表）：先清空再写，避免旧行混进查询。

    整段放在一个事务里：中途失败就回滚，不留下「删了一半」的状态。
    """
    now = datetime.now().isoformat(timespec="seconds")
    with con:
        con.execute("DELETE FROM audit_stats")
        con.executemany(
            "INSERT INTO audit_stats (dimension, bucket, metric, value, n, generated_at, run_id) "
            "VALUES (?,?,?,?,?,?,?)",
            [(r["dimension"], r["bucket"], r["metric"], float(r["value"]),
              None if r["n"] == "" else int(r["n"]), now, run_id) for r in rows],
        )
    print(f"[ok] audit_stats 写入 {len(rows)} 行（run_id={run_id}）", flush=True)


def record_run(con: sqlite3.Connection, run_id: str, argv: str) -> None:
    now = datetime.now().isoformat(timespec="seconds")
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                                capture_output=True, text=True, encoding="utf-8",
                                errors="replace").stdout.strip()
    except Exception:
        commit = ""
    try:
        con.execute(
            "INSERT INTO runs (run_id, script, argv, git_commit, seed, started_at, finished_at, note) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (run_id, "eval/audit.py", argv, commit, None, now, now, "audit_stats"),
        )
        con.commit()
    except sqlite3.Error as e:
        print(f"[warn] 未能写 runs：{e}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description="审计统计（T-C9）")
    ap.add_argument("--rules", default=os.path.join(ROOT, "docs", "audit-rules.md"),
                    help="规则文档路径（卡第 5 节的调用方式；词表以 audit-lexicon.json 为准）")
    ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--detail-dir", default=DEFAULT_DETAIL)
    ap.add_argument("--include-deleted", action="store_true",
                    help="含软删除记录（复现 A8 §7.1 的 11,991 条 / 114,160 实例）")
    ap.add_argument("--no-db-write", action="store_true", help="只出 CSV，不写 audit_stats")
    ap.add_argument("--no-detail", action="store_true", help="不写 output/audit/ 明细")
    ap.add_argument("--run-id", default="")
    a = ap.parse_args()

    if not os.path.exists(a.db):
        sys.exit(f"[fail] 找不到派生库 {a.db}；先 python db/snapshot.py")
    if not os.path.exists(a.rules):
        sys.exit(f"[fail] 找不到规则文档 {a.rules}（--rules 指向 docs/audit-rules.md）")

    con = sqlite3.connect(a.db)
    con.row_factory = sqlite3.Row
    d = audit(con, a.include_deleted)
    rows = build_stats(d)
    write_csv(a.out, rows)
    if not a.no_detail:
        write_details(a.detail_dir, d)

    run_id = a.run_id or f"{datetime.now():%Y%m%dT%H%M%S}_audit"
    if not a.no_db_write:
        write_db(con, rows, run_id)
        record_run(con, run_id, " ".join(sys.argv[1:]))
    con.close()

    recs = d["records"]
    total_inst = sum(d["word_inst"].values())
    print("=" * 66)
    print(f"口径：{'含软删除' if a.include_deleted else '活跃且有关键词'}  "
          f"记录 {len(recs)} 条 / 去重词 {len(d['word_inst'])} / 实例 {total_inst}")
    for r in rows:
        if r["dimension"] == "overall" and r["metric"] in (
                "non_controlled_rate", "junk_rate", "facet_geo_rate",
                "non_controlled_rate_unique", "synonym_group_count"):
            print(f"  {r['metric']:<28} {r['value']}  (n={r['n']})")
    print(f"[ok] {a.out}")
    print("=" * 66)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
