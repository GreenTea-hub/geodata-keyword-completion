# -*- coding: utf-8 -*-
"""M2 · 相似度迁移：找到相似且有词的数据集，把它的关键词搬过来（任务卡 T-B6）。

思路与另两路不同
----------------
M1 认词表、M3 抽原文；M2 用的是**已有的 11,991 条人工关键词**——
不训练，只检索。它是三路里最贵的一路，所以放最后做。

做法
----
1. 语料 = 全部 20,000 条的 title + description，TF-IDF（1–2 元组）拟合一次
2. 邻居池 = `n_keywords > 0` 的 11,991 条（含软删除：它们的标注仍然有效）
3. 对每条待补记录，用 `linear_kernel` 只与邻居池算相似度，取 Top-K
   （**不建 20,000×20,000 矩阵**，那要 400MB 且绝大部分用不上）
4. 同一记录里多个邻居给出同一个词时，取**相似度最大**的那次来源；
   分组键是 `norm_text(keyword)`，避免 `Sea Ice` 与 `SEA ICE` 重复
5. 用 `common.normalize_scores()` 在单条记录内归一到 [0,1]
6. 同一邻居给出的词会共享同一相似度，归一后形成"高分平台"（实测 Top-1 平台
   平均 8.3 个词）。截断到 `--topn` 时按 **(-score, -support, keyword)** 排序，
   support = 有几个邻居给出了这个词——同分时优先多邻居共识的词，
   而不是按字母序随便取。support 同时写进 evidence（第 6 个字段），
   让 merge 也能用它 tie-break，而不只是在这里当内部排序键。
7. **源词黑名单**（`--no-blacklist` 可关，供消融）：邻居的关键词是人工标的，
   但实测混着大量"误标注"形态，搬过来等于把噪声放大。黑名单**只收
   `docs/annotation-guide.md` 第 4、5 节明确排除的类别**，不收"我觉得没信息量"的词：

       §4 内部标志位（"绝对不标"）  published_external / inapplicable /
                                    text or plaintext / ngda
       §4 机构名、目录名、交付系统   usgs science data catalog (sdc) / gadds2.0
       §4 数据格式（"格式不是主题"） grid / csv / netcdf / geotiff …
       §5 根节点（"明确禁止"）       earth science / earth science services
       §5 ISO 19115 类目             geoscientificinformation / biota …

   其中 `boundaries` / `oceans` / `transportation` 三个虽然也是 ISO 类目，
   但**在 GCMD 词表里是真术语**，不拉黑（宁可少挡，不可错挡）。

K 的取值
--------
K=20（卡默认）。理由：标注规范要求每记录 3–8 个词，20 个邻居足以覆盖
同主题的不同措辞；再大边际收益低而耗时线性上升。`--k` 可调，便于 C10 消融。

仅标题记录
----------
description 为空时 doc 退化为 title，向量非空即可参与检索；
title 与 description 都为空时向量为零，相似度全 0，不产候选（不报错）。

用法
----
    python pipeline/m2_similar.py --limit 50 --k 20 --out output/m2.jsonl
    python pipeline/m2_similar.py --only-missing --out output/m2.jsonl
"""
from __future__ import annotations

import argparse
import random
import sys
import time
from collections import defaultdict

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import linear_kernel

from common import (ROOT, finish_run, iter_records, new_run_id, norm_text,
                    normalize_scores, record_keywords, write_jsonl)

METHOD = "M2"
DEFAULT_OUT = ROOT / "output" / "m2.jsonl"

# —— 源词黑名单：只收 docs/annotation-guide.md 第 4、5 节明确排除的类别 ——
# 每一条都标注了依据，不做"我觉得这个词太泛"式的主观剔除。
NON_TOPIC_KEYWORDS = {
    # §4 内部标志位 —— "绝对不标"
    "published_external", "inapplicable", "text or plaintext", "ngda",
    # §4 机构名 / 目录名 / 交付系统 —— "用来源检索，不是主题检索"
    "usgs science data catalog (sdc", "gadds2.0",
    # §4 数据格式 —— "格式不是主题"
    "grid", "csv", "netcdf", "shapefile", "geotiff", "tiff", "hdf",
    "ascii", "pdf", "zip", "kml", "geojson", "html", "xlsx", "tab",
    # §5 根节点 —— "明确禁止：等于没标"
    "earth science", "earth science services",
    # §5 ISO 19115 的 19 个主题类目，去掉 boundaries / oceans / transportation：
    # 这三个在 GCMD 词表里是真术语（Term / Topic / Variable_Level_1），
    # 拉黑会误伤合法标注，所以只挡 GCMD 里没有的那 16 个。
    "farming", "biota", "climatologymeteorologyatmosphere", "economy",
    "elevation", "environment", "geoscientificinformation", "health",
    "imagerybasemapsearthcover", "intelligencemilitary", "inlandwaters",
    "location", "planningcadastre", "society", "structure",
    "utilitiescommunication",
}


def build_doc(rec: dict) -> str:
    title = (rec.get("title") or "").strip()
    desc = (rec.get("description") or "").strip()
    return f"{title} {desc}".strip()


def run(args: argparse.Namespace) -> int:
    t0 = time.perf_counter()
    # 语料 = 全部 20,000 条（含软删除）：idf 要反映整个语料，不能只为缺失记录建
    corpus = list(iter_records(limit=0, active_only=False))
    docs = [build_doc(r) for r in corpus]

    vectorizer = TfidfVectorizer(ngram_range=(1, 2), min_df=args.min_df,
                                 max_features=args.max_features, sublinear_tf=True,
                                 norm="l2", stop_words=None)
    X = vectorizer.fit_transform(docs)          # 20,000 × V，L2 归一化
    fit_sec = time.perf_counter() - t0

    src_idx = [i for i, r in enumerate(corpus) if int(r.get("n_keywords") or 0) > 0]
    src_mat = X[src_idx]
    src_ids = [corpus[i]["record_id"] for i in src_idx]

    # 待补记录：--only-missing 时只跑主口径（未删除且无关键词）
    targets = [i for i, r in enumerate(corpus)
               if not int(r.get("is_deleted") or 0) > 0
               and (not args.only_missing or int(r.get("n_keywords") or 0) == 0)]
    if args.limit and args.limit < len(targets):
        rng = random.Random(args.seed)
        picked = sorted(rng.sample(range(len(targets)), args.limit))
        targets = [targets[i] for i in picked]

    run_id = new_run_id("m2_similar")
    rows: list[dict] = []
    stats = {"targets": 0, "with_candidates": 0, "empty": 0, "candidates": 0,
             "no_neighbor": 0, "blacklisted": 0, "sims": [], "ms": []}
    per_record: list[int] = []

    for i in targets:
        t1 = time.perf_counter()
        rec = corpus[i]
        sims = linear_kernel(X[i], src_mat).ravel()
        # 只要相似度 > 0 的邻居；同一条记录若本身有词，排除自己
        order = np.argsort(-sims, kind="stable")
        picked = []
        for j in order[: args.k * 3]:
            if sims[j] <= 0:
                break
            if src_ids[j] == rec["record_id"]:
                continue
            picked.append((j, float(sims[j])))
            if len(picked) >= args.k:
                break

        stats["targets"] += 1
        if not picked:
            stats["no_neighbor"] += 1
            stats["empty"] += 1
            stats["ms"].append((time.perf_counter() - t1) * 1000)
            continue

        # 同一归一词只留相似度最大的那次来源；原文写法取该次邻居的写法
        best: dict[str, dict] = {}
        dropped: set[str] = set()      # 本目标被黑名单挡掉的归一词（去重后再计数）
        for rank, (j, sim) in enumerate(picked, 1):
            nrec = corpus[src_idx[j]]
            seen_here: set[str] = set()
            for kw in record_keywords(nrec):
                key = norm_text(kw)
                if not key or key in seen_here:
                    continue
                seen_here.add(key)
                if args.blacklist and key in NON_TOPIC_KEYWORDS:
                    dropped.add(key)
                    continue
                cur = best.get(key)
                if cur is None:
                    best[key] = {"similarity": sim, "raw": kw.strip(), "rank": rank,
                                 "support": 1,
                                 "neighbor_id": nrec["record_id"],
                                 "neighbor_title": (nrec.get("title") or "")[:200]}
                else:
                    cur["support"] += 1
                    if sim > cur["similarity"] + 1e-12:
                        cur.update({"similarity": sim, "raw": kw.strip(), "rank": rank,
                                    "neighbor_id": nrec["record_id"],
                                    "neighbor_title": (nrec.get("title") or "")[:200]})
        stats["blacklisted"] += len(dropped)
        if not best:
            stats["empty"] += 1
            stats["ms"].append((time.perf_counter() - t1) * 1000)
            continue

        stats["with_candidates"] += 1
        stats["sims"].extend(b["similarity"] for b in best.values())
        per_record.append(len(best))
        keys = sorted(best, key=lambda k: (-best[k]["similarity"], -best[k]["support"], k))
        if args.topn and len(keys) > args.topn:
            keys = keys[:args.topn]
        scores = normalize_scores([best[k]["similarity"] for k in keys])
        for key, score in zip(keys, scores):
            b = best[key]
            rows.append({
                "record_id": rec["record_id"], "method": METHOD, "keyword": b["raw"],
                "score": round(float(score), 6),
                "evidence": {
                    "neighbor_id": b["neighbor_id"],
                    "similarity": round(b["similarity"], 4),
                    "from_keyword": b["raw"],
                    "rank": b["rank"],
                    "support": b["support"],          # 有几个邻居给出了这个词
                    "neighbor_title": b["neighbor_title"],
                },
                "run_id": run_id,
            })
            stats["candidates"] += 1
        stats["ms"].append((time.perf_counter() - t1) * 1000)

    n = write_jsonl(args.out, rows)
    finish_run(run_id)
    total_sec = time.perf_counter() - t0
    ms = stats["ms"]

    if not args.quiet:
        print(f"M2 完成：{stats['targets']} 条目标 → {n} 个候选")
        print(f"  有候选 {stats['with_candidates']} 条 / 无候选 {stats['empty']} 条"
              f"（其中无正相似邻居 {stats['no_neighbor']} 条）")
        print(f"  有候选记录平均 {round(n / max(stats['with_candidates'], 1), 2)} 个词；"
              f"平均邻居相似度 {round(float(np.mean(stats['sims'])), 4) if stats['sims'] else 0}")
        print(f"  邻居池 {len(src_idx)} 条｜语料 {len(corpus)} 条｜K={args.k}｜"
              f"topn={args.topn or '不截断'}｜词表 {X.shape[1]}")
        if args.blacklist:
            print(f"  源词黑名单：{len(NON_TOPIC_KEYWORDS)} 条规则，"
                  f"挡掉 {stats['blacklisted']} 个（记录,词）候选")
        else:
            print("  源词黑名单：已关闭（--no-blacklist，消融用）")
        print(f"  建成向量化 {fit_sec:.1f} s；检索单条 平均 {np.mean(ms):.1f} ms、"
              f"P95 {np.percentile(ms, 95):.1f} ms｜总耗时 {total_sec:.1f} s")
        print(f"  -> {args.out}")
        print(f"  run_id = {run_id}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="M2 相似度迁移（TF-IDF + 余弦）")
    p.add_argument("--limit", type=int, default=0, help="0=全量；>0 按 seed 随机抽样")
    p.add_argument("--seed", type=int, default=20261203)
    p.add_argument("--k", type=int, default=20, help="Top-K 邻居数（默认 20，见模块说明）")
    p.add_argument("--topn", type=int, default=30,
                   help="每条记录的候选池上限（M2 自己的池，不是评测 N=5；0=不截断）")
    p.add_argument("--out", default=str(DEFAULT_OUT))
    p.add_argument("--only-missing", action="store_true",
                   help="只跑主口径（未删除且无关键词，7,163 条）")
    p.add_argument("--min-df", type=int, default=2)
    p.add_argument("--max-features", type=int, default=200000)
    p.add_argument("--no-blacklist", dest="blacklist", action="store_false",
                   help="关闭源词黑名单（默认开启，见模块说明第 7 条；消融用）")
    p.add_argument("--quiet", action="store_true")
    return p


if __name__ == "__main__":
    sys.exit(run(build_parser().parse_args()))
