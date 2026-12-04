# -*- coding: utf-8 -*-
"""仅标题记录策略（任务卡 T-B7）。

为什么单列一层
--------------
主口径 7,163 条里有 3,666 条（51.2%）连描述都没有。没有描述时：
  - M1 只能匹配标题，覆盖率 16.9%（标题越短越低，≤40 字符只有 3.8%）
  - M2 仍有 83.3% 覆盖率，但**搬来的词经常与主题无关**
    （实测："Natural History Museum Aarhus Vertebrate Collection"
     → frieze / Sculpture / CAPEX）
  - M3 覆盖率 100%，但那是把标题自己切碎了还回去
    （"EMODnet Bathymetry" → emodnet bathymetry / bathymetry / emodnet）
所以这一层的问题不是"覆盖不够"，是"覆盖了但不可信"。

三种策略（卡第 5 节）
--------------------
1. `m1_only`      只用 M1 匹配标题。精确率高、召回低。
2. `class_prior`  退回到该 data_type 下最高频的受控词。
                  **仅作下限对照，不能进主结果**（卡第 6 节硬性要求）。
3. `combined`     M1 命中数 ≥2 时用 M1，否则给 1 个类别词。

关于 `method="PRIOR"`（重要）
-----------------------------
候选契约规定 method ∈ {M1, M2, M3, M4}。类别先验不是一条"方法"，
所以这里**故意写一个契约外的值 PRIOR**：
`merge.py` 的 load_jsonl 会因 method 不在白名单而直接报错退出，
从机制上保证 class_prior 的行不可能被误喂进主结果。
要跑主结果，只能用 `--mode m1_only` 的产物。

用法
----
    python pipeline/title_only.py --mode m1_only --out output/title_only.jsonl
    python pipeline/title_only.py --report --out output/title_only_report.json
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter, defaultdict

from common import (ROOT, iter_records, load_gcmd, new_run_id, norm_text,
                    record_keywords, write_jsonl)
from m1_vocab import DEFAULT_MIN_LEVEL, MIN_TERM_LEN, VocabIndex

MODE_M1 = "M1"
MODE_PRIOR = "PRIOR"          # 契约外的 method，merge 会拒收（见模块说明）
MODES = ("m1_only", "class_prior", "combined")
BUCKETS = ("<=40", "41-80", ">80")

# —— 泛词表（2026-12-03 加入，依据是实测误匹配，不是"我觉得太泛"）——
# 只收**单词**、且**日常义明显宽于 GCMD 词义**、因而字面命中不等于主题的词。
# 每条后面是语料里的真实反例（3,666 条仅标题记录，909 个候选）。
GENERIC_TERMS = {
    "source":       "11/11 反例：boomer source(震源) / Source code of paper / erosion-source",
    "park":         "3/3 反例：Industrial park On the road / Business park（GCMD 指公园保护区）",
    "garden":       "3/3 反例：Octopus Garden 热液区 / UBC Botanical Garden（地名、机构名）",
    "models":       "3/3 反例：Trained Models / Foundation Models / population dynamic models",
    "deposition":   "2/3 反例：Powder Aerosol Deposition / plasma CVD（材料学，非沉积环境）",
}
# 明确**不**收（看似泛、实测语义正确）：
#   CLASSIFICATION 12 次全是"某某的分类数据集"，语义对
#   ELEMENTS 指 geochemical elements，SOLIDS 指 solids flow，COLOR 2 次都在物种描述里
# 扩充权归 A8（审计判定规则），B 不擅自加。


def title_bucket(n: int | None) -> str:
    n = n or 0
    return "<=40" if n <= 40 else ("41-80" if n <= 80 else ">80")


def is_title_only(rec: dict) -> bool:
    """主口径里"连描述都没有"的那一层：未删除、无关键词、无描述。"""
    return (not int(rec.get("is_deleted") or 0)
            and int(rec.get("n_keywords") or 0) == 0
            and int(rec.get("has_description") or 0) == 0)


def load_title_only(limit: int = 0, seed: int = 20261203) -> list[dict]:
    pool = [r for r in iter_records(limit=0, active_only=True) if is_title_only(r)]
    if limit and limit < len(pool):
        rng = random.Random(seed)
        picked = sorted(rng.sample(range(len(pool)), limit))
        pool = [pool[i] for i in picked]
    return pool


def build_class_prior(records: list[dict]) -> tuple[dict[str, tuple[str, int]], int]:
    """每个 data_type 下最高频的**受控词**（GCMD 正名）。

    语料 = 全部 n_keywords>0 的记录（含软删除，与 M2 的邻居池口径一致）。
    非受控词不参与——卡第 7 节要求"不要用 data_type 直接当关键词"，
    同理也不能拿自由词当类别先验。
    """
    vocab = {norm_text(t["name"]) for t in load_gcmd()["terms"]}
    by_type: dict[str, Counter] = defaultdict(Counter)
    for rec in records:
        dt = rec.get("data_type") or ""
        if not dt:
            continue
        for kw in record_keywords(rec):
            k = norm_text(kw)
            if k in vocab:
                by_type[dt][k] += 1
    prior: dict[str, tuple[str, int]] = {}
    for dt, cnt in by_type.items():
        if cnt:
            prior[dt] = cnt.most_common(1)[0]
    return prior, len(vocab)


def m1_rows(rec: dict, idx: VocabIndex, best: dict[str, dict],
            stats: dict | None = None) -> list[dict]:
    """用 M1 的匹配器在标题上产出候选（与 M1 同口径：命中即 1.0）。

    唯一的额外过滤是泛词表 GENERIC_TERMS（只在 title_only 生效，不改 M1 本身）。
    """
    title = (rec.get("title") or "").strip()
    if not title:
        return []
    hits = idx.match(title, overlap="nested")
    out = []
    for h in hits:
        key = norm_text(h["name"])
        if not key or key in best:
            continue                       # 同一记录内同名只留第一条（M1 口径）
        if key in GENERIC_TERMS:
            if stats is not None:
                stats["dropped_generic"] += 1
            continue
        paths = idx.by_name.get(key) or []
        ev = {
            "matched_term": h["surface"],
            "gcmd_level": h["level"],
            "gcmd_path": h["path_str"],
            "field": "title",
            "match_type": h["match_type"],
            "offset": h["offset"],
        }
        if len(paths) > 1:
            ev["ambiguous"] = True
        best[key] = {"keyword": h["name"], "evidence": ev}
        out.append(best[key])
    return out


def prior_row(rec: dict, prior: dict[str, tuple[str, int]]) -> list[dict]:
    dt = rec.get("data_type") or ""
    hit = prior.get(dt)
    if not hit:
        return []
    word, cnt = hit
    return [{
        "keyword": word,
        "evidence": {
            "source": "class_prior",
            "data_type": dt,
            "prior_count": cnt,
            "rule": "该 data_type 下最高频的受控词（下限对照，不得进主结果）",
        },
    }]


def gen_candidates(pool: list[dict], mode: str, idx: VocabIndex,
                   prior: dict[str, tuple[str, int]]) -> tuple[list[dict], dict]:
    """按 mode 生成候选行；返回 (rows, 统计)。"""
    rows: list[dict] = []
    stats = {"covered": 0, "candidates": 0, "prior_rows": 0, "m1_rows": 0,
             "dropped_generic": 0,
             "by_bucket": {b: {"n": 0, "covered": 0, "candidates": 0} for b in BUCKETS}}
    for rec in pool:
        rid, b = rec["record_id"], title_bucket(rec.get("title_len"))
        stats["by_bucket"][b]["n"] += 1
        best: dict[str, dict] = {}
        if mode == "m1_only":
            cands = m1_rows(rec, idx, best, stats)
            method = MODE_M1
        elif mode == "class_prior":
            cands = prior_row(rec, prior)
            method = MODE_PRIOR
        else:                                   # combined
            cands = m1_rows(rec, idx, best, stats)
            if len(cands) >= 2:
                method = MODE_M1
            else:
                cands = prior_row(rec, prior)   # M1 不足 2 条 → 只给 1 个类别词
                method = MODE_PRIOR
                best = {}

        if cands:
            stats["covered"] += 1
            stats["by_bucket"][b]["covered"] += 1
        stats["candidates"] += len(cands)
        stats["by_bucket"][b]["candidates"] += len(cands)
        if method == MODE_PRIOR:
            stats["prior_rows"] += len(cands)
        else:
            stats["m1_rows"] += len(cands)

        for c in cands:
            rows.append({
                "record_id": rid, "method": method, "keyword": c["keyword"],
                "score": 1.0,                     # 命中即确定（M1 语义）；单条记录内已归一
                "evidence": c["evidence"], "run_id": None,
            })
    rows.sort(key=lambda r: (r["record_id"], -r["score"], r["keyword"]))
    return rows, stats


def summarize(pool: list[dict], rows: list[dict], stats: dict) -> dict:
    n = len(pool)
    out = {
        "coverage": round(stats["covered"] / max(n, 1), 4),
        "avg_candidates": round(stats["candidates"] / max(n, 1), 3),
        "avg_candidates_covered": round(stats["candidates"] / max(stats["covered"], 1), 3),
        "m1_rows": stats["m1_rows"],
        "prior_rows": stats["prior_rows"],
        "dropped_generic": stats["dropped_generic"],
    }
    out["by_title_len"] = {
        b: {
            "n": stats["by_bucket"][b]["n"],
            "coverage": round(stats["by_bucket"][b]["covered"]
                              / max(stats["by_bucket"][b]["n"], 1), 4),
            "avg_candidates": round(stats["by_bucket"][b]["candidates"]
                                    / max(stats["by_bucket"][b]["n"], 1), 3),
        }
        for b in BUCKETS
    }
    return out


def data_type_reliability(pool: list[dict]) -> dict:
    """量化 data_type 到底能不能当分层依据。

    做法：按源统计"最大类别占比"。若某源 100% 的记录都标同一个 data_type，
    那这个字段对该源就是常量，携带 0 比特信息，class_prior 也就退化成
    "按源发同一个词"。
    """
    by_src: dict[str, Counter] = defaultdict(Counter)
    for r in pool:
        by_src[r.get("source_adapter") or ""][r.get("data_type") or ""] += 1
    out = {}
    for src, cnt in by_src.items():
        n = sum(cnt.values())
        top, k = cnt.most_common(1)[0]
        out[src] = {"n": n, "top_data_type": top, "top_share": round(k / n, 3),
                    "n_types": len(cnt)}
    return {
        "dominant_share_by_source": dict(sorted(out.items(), key=lambda x: -x[1]["n"])),
        "note": ("data_type 在多数源上是常量（stac 1,123 条 100% 同一类，gbif 97%），"
                 "且存在明显错标（eu-dcat 把《财产税申报》标为 satellite_remote_sensing、"
                 "把《风电场》标为 soil_land）。因此任何按 data_type 分层的结论都不可靠；"
                 "class_prior 每个 data_type 只输出 1 个不同词，等价于按源发常量。"),
    }


# 人工复核结果（2026-12-03，B 逐条看标题与候选后填）。键 = record_id。
# ok = 至少有一个站得住的词；partial = 部分对部分错；wrong = 明显不相关。
MANUAL_VERDICTS: dict[str, tuple[str, str]] = {
    "gbif_1760b30a6b74": ("ok", "Lake Muir Wetlands → WETLANDS，主题词"),
    "dataone_2a24ca548c32": ("partial", "研究对象是深海生境的激光扫描，ISLANDS 来自 'Galapagos Islands'，"
                                        "属地理区域（规范允许标，但应排后面）"),
    "gbif_2e7c5daa5b56": ("ok", "Mulbring birds → BIRDS，主题词"),
    "dataone_0928c245498e": ("ok", "Acoustic Backscatter / Swath Bathymetry → BACKSCATTER + BATHYMETRY"),
    "dataone_141481df9dca": ("ok", "carbon ForGATE.R → CARBON，标题信息很少但命中主题"),
    "usgs_3445d08c30c1": ("ok", "Vegetation: Data collection and analysis → VEGETATION"),
    "dataone_198838d533f4": ("ok", "marine benthic vertical... → BENTHIC（具体）+ MARINE（上位）"),
    "gbif_248f871fff69": ("partial", "研究对象是蛹的分类学描述，PLATEAU 来自 'Alxa Plateau, China'，"
                                     "属地理区域，非主题"),
    "zenodo_2c9dd6f2d6fa": ("ok", "Guobu Landslide → LANDSLIDE，主题词"),
    "dataone_0c7ef1c8b6e2": ("ok", "Marine reflectance spectra / MERIS → MARINE + REFLECTANCE"),
}

MANUAL_CHECK_CONCLUSION = (
    "2026-12-03 用 seed=7 从 602 条有候选的记录里抽 10 条逐条核对：ok 8 条、partial 2 条"
    "（都只给出地理区域 ISLANDS / PLATEAU，规范第 4 节允许标但要求排在主题词之后）、"
    "wrong 0 条。作为对照：加泛词表**之前**同一方法抽到的 10 条里出现过 SOURCE"
    "（boomer source 震源）、PARK（Industrial park）这类误匹配，去掉 34 行后重抽不再出现。"
    "结论：m1_only 的候选『至少不荒谬』成立，但覆盖率仅 16.4%，"
    "这一层的高分要靠有描述的层，不能靠 M2/M3 硬凑。")


def sample_review(pool: list[dict], rows: list[dict], k: int = 10,
                  seed: int = 7) -> dict:
    """固定种子抽 k 条有候选的记录，供人工判断"至少不荒谬"。

    抽样只依赖 covered 记录集合，所以同样的语料 + 同样的 seed 每次抽到同一批，
    报告里的结论可以被别人复现、也可以被推翻（改 MANUAL_VERDICTS 即可）。
    """
    covered = sorted({r["record_id"] for r in rows})
    if not covered:
        return {"seed": seed, "k": 0, "items": [], "summary": {}}
    rng = random.Random(seed)
    picked = rng.sample(covered, min(k, len(covered)))
    by_id: dict[str, list[str]] = defaultdict(list)
    for r in rows:
        by_id[r["record_id"]].append(r["keyword"])
    titles = {r["record_id"]: (r.get("title") or "") for r in pool}
    items = []
    for rid in picked:
        verdict, note = MANUAL_VERDICTS.get(rid, ("unreviewed", ""))
        items.append({
            "record_id": rid,
            "title": titles.get(rid, "")[:200],
            "candidates": sorted(by_id[rid]),
            "verdict": verdict,
            "note": note,
        })
    counts = Counter(i["verdict"] for i in items)
    return {
        "seed": seed, "k": len(items), "items": items,
        "summary": {v: counts[v] for v in ("ok", "partial", "wrong", "unreviewed")
                    if counts[v]},
        "conclusion": MANUAL_CHECK_CONCLUSION,
    }


def choose(m1: dict, prior: dict, comb: dict, n: int) -> tuple[str, str]:
    """选主结果口径。规则写死在代码里，不靠人拍脑袋。

    1. class_prior 直接排除：卡第 6 节"不能把 class_prior 的结果直接当主结果"，
       而且它的词来自 data_type 的频率统计，对单条记录无法评估精确率。
    2. combined 只有在"多数记录走 M1"时才算独立策略；实测 M1 命中 ≥2 的记录
       只占 5.5%，combined 的候选里 PRIOR 占 94%+，等价于换皮 class_prior，
       同样排除。
    3. 所以主结果取 m1_only：覆盖率最低，但每个词都能回指标题里的字面片段。
    """
    prior_share = comb["prior_rows"] / max(comb["prior_rows"] + comb["m1_rows"], 1)
    if prior_share <= 0.5:
        return "combined", (
            f"combined 的候选里类别先验只占 {prior_share:.1%}，M1 是主体，"
            f"覆盖率 {comb['coverage']:.1%} > m1_only 的 {m1['coverage']:.1%}，选它")
    return "m1_only", (
        f"class_prior 按卡第 6 节不能进主结果；combined 的候选里类别先验占 "
        f"{prior_share:.1%}（M1 命中≥2 的记录太少），实际等价于 class_prior，同样排除。"
        f"故取 m1_only：覆盖率 {m1['coverage']:.1%} 虽然最低，但每个词都能回指标题里的"
        f"字面片段，精确率可核查；这一类的高分留给有描述的层，不在这一层做猜测式补全")


def run(args: argparse.Namespace) -> int:
    pool = load_title_only(args.limit, args.seed)
    idx = VocabIndex(load_gcmd(), min_level=DEFAULT_MIN_LEVEL, min_term_len=MIN_TERM_LEN)
    corpus = [r for r in iter_records(limit=0, active_only=False)
              if int(r.get("n_keywords") or 0) > 0]
    prior, n_vocab = build_class_prior(corpus)

    if args.report:
        results, rows_by_mode = {}, {}
        for mode in MODES:
            rows, stats = gen_candidates(pool, mode, idx, prior)
            results[mode] = summarize(pool, rows, stats)
            rows_by_mode[mode] = rows
        chosen, reason = choose(results["m1_only"], results["class_prior"],
                                results["combined"], len(pool))
        m1_hits = Counter(min(len({norm_text(h["name"]) for h in
                                   idx.match((r.get("title") or ""), overlap="nested")}), 5)
                          for r in pool)
        report = {
            "n_records": len(pool),
            "m1_only": results["m1_only"],
            "class_prior": results["class_prior"],
            "combined": results["combined"],
            "chosen": chosen,
            "reason": reason,
            "m1_hit_distribution": {str(k): v for k, v in sorted(m1_hits.items())},
            "generic_terms": GENERIC_TERMS,
            "data_type_reliability": data_type_reliability(pool),
            "sample_review": sample_review(pool, rows_by_mode["m1_only"]),
            "data_type_distribution": dict(Counter(r.get("data_type") or "" for r in pool)),
            "source_distribution": dict(Counter(r.get("source_adapter") or "" for r in pool)),
            "vocab_size": n_vocab,
            "prior_types": len(prior),
        }
        with open(args.out, "w", encoding="utf-8", newline="\n") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        if not args.quiet:
            print(f"报告 -> {args.out}")
            for mode in MODES:
                r = results[mode]
                print(f"  {mode:<12} coverage {r['coverage']:.1%}  "
                      f"avg {r['avg_candidates']:.2f}/条  "
                      f"(M1 {r['m1_rows']} 行 / PRIOR {r['prior_rows']} 行)")
            print(f"  chosen = {chosen}")
            for b in BUCKETS:
                row = results[chosen]["by_title_len"][b]
                print(f"    {b:<6} n={row['n']:<5} coverage {row['coverage']:.1%}")
        return 0

    rows, stats = gen_candidates(pool, args.mode, idx, prior)
    run_id = new_run_id("title_only")
    for r in rows:
        r["run_id"] = run_id
    n = write_jsonl(args.out, rows)
    if not args.quiet:
        s = summarize(pool, rows, stats)
        print(f"title_only --mode {args.mode}：{len(pool)} 条 → {n} 个候选")
        print(f"  覆盖 {s['coverage']:.1%}，平均 {s['avg_candidates']:.2f} 个/条"
              f"（覆盖到的记录 {s['avg_candidates_covered']:.2f} 个/条）")
        if args.mode != "m1_only":
            print(f"  ⚠️  本文件含 method={MODE_PRIOR} 的行 {s['prior_rows']} 条，"
                  f"merge.py 会拒收——类别先验不得进主结果")
        print(f"  -> {args.out}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="仅标题记录策略（T-B7）")
    p.add_argument("--mode", choices=list(MODES), default="m1_only",
                   help="m1_only=只用 M1；class_prior=类别先验（下限对照，不得进主结果）；"
                        "combined=M1≥2 用 M1，否则 1 个类别词")
    p.add_argument("--report", action="store_true", help="三模式对比报告（JSON）")
    p.add_argument("--out", default=str(ROOT / "output" / "title_only.jsonl"))
    p.add_argument("--limit", type=int, default=0, help="0=全量；>0 按 seed 随机抽样")
    p.add_argument("--seed", type=int, default=20261203)
    p.add_argument("--quiet", action="store_true")
    return p


if __name__ == "__main__":
    sys.exit(run(build_parser().parse_args()))
