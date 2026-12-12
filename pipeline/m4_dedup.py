# -*- coding: utf-8 -*-
"""M4 去重传播（任务卡 T-B10）—— **仅附录，不进主结果**。

做什么
------
数据里有一批「同一个数据集被两个源各登记一次」的记录：标题归一后完全相同。
若 A 侧有关键词、B 侧没有，M4 就让 B 继承 A 的**受控词**。

为什么只能进附录
----------------
这不是"用重复标题做信号"那么无辜：等价于**偷看标签**——A 的关键词是人工/源侧标注，
把它复制给 B，F1 的分子是被标签喂出来的。所以：
    results 表与 results_full.csv 一律不改；本脚本只产出 m4_ablation.csv。

三条硬规则（RG1 已定）
----------------------
1. 只在**标题归一后完全一致**时传播，`title_sim` 恒为 1.0，不做相似度阈值；
2. 只传播**受控词**，且按 D20 过滤掉 Topic 级（gold 里不可能出现 Topic 级词）；
3. `keywords_after` 的排序与去重**复用 merge.merge_rows**（method="M4"，
   support=给出该词的 donor 数），不另写一套，否则和主表口径不一致。

与主结果的关系（口径 b：替换）
------------------------------
B9 之后 M3 覆盖 100%，主口径没有空结果可填，所以本脚本按 RG1 的裁决采用
**替换**语义：目标记录的 `keywords_after` 用继承词覆盖主方案输出，
README/PR 里必须写明「这是若启用 M4 的反事实，不是主结果」。

用法
----
    python pipeline/m4_dedup.py --db derived/kw.sqlite \
        --results output/results_full.csv --out output/m4_ablation.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

from common import ROOT, load_gcmd, norm_text
from merge import merge_rows

CSV_COLUMNS = ["record_id", "inherited_from", "title_sim",
               "keywords_before", "keywords_after"]


# --------------------------------------------------------------------------- #
# 读输入
# --------------------------------------------------------------------------- #
def load_records(db: Path) -> list[dict]:
    conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute(
            "SELECT record_id, title, n_keywords, is_deleted, keywords_raw FROM records")]
    finally:
        conn.close()


def load_results(path: Path) -> dict[str, list[str]]:
    with open(path, "r", encoding="utf-8", newline="") as f:
        return {r["record_id"]: json.loads(r["keywords_final"])
                for r in csv.DictReader(f)}


def load_gold_ids(path: Path) -> list[str]:
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        return [r["record_id"] for r in csv.DictReader(f)]


def raw_keywords(rec: dict) -> list[str]:
    raw = rec.get("keywords_raw")
    if not raw:
        return []
    try:
        val = json.loads(raw)
    except (TypeError, ValueError):
        return []
    return [str(x) for x in val] if isinstance(val, list) else []


# --------------------------------------------------------------------------- #
# 选 donor / 生成继承词
# --------------------------------------------------------------------------- #
def collect_donors(group: list[dict], include_deleted: bool) -> list[dict]:
    return [r for r in group
            if int(r.get("n_keywords") or 0) > 0
            and (include_deleted or int(r.get("is_deleted") or 0) == 0)]


def donor_terms(donors: list[dict], vocab: dict[str, str], keep_topic: bool) -> dict[str, int]:
    """返回 {受控词: 给出该词的 donor 数}；去掉 Topic 级（除非 --keep-topic）。"""
    cnt: Counter = Counter()
    for r in donors:
        for kw in raw_keywords(r):
            if kw not in vocab:
                continue                      # 只传播受控词，自由词不传
            if not keep_topic and vocab[kw] == "Topic":
                continue                      # D20：gold 不含 Topic 级
            cnt[kw] += 1
    return dict(cnt)


def build_after(rid: str, terms: dict[str, int], topn: int) -> list[str]:
    """用 merge.merge_rows 排序去重（与主表同口径）。

    score 恒 1.0（标题完全一致，不存在强弱），support = donor 数，
    所以排序等价于「多 donor 共识优先 → 词原文」。
    """
    rows = [{"record_id": rid, "method": "M4", "keyword": kw, "score": 1.0,
             "evidence": {"support": n, "match_type": "exact_title"}}
            for kw, n in terms.items()]
    merged = merge_rows(rows, topn, sort_mode="priority")
    return [m["keyword_raw"] for m in merged]


def pick_donor(donors: list[dict], vocab: dict[str, str], keep_topic: bool,
               after: list[str]) -> str:
    """挑与 keywords_after 重合最多的 donor；并列取 record_id 最小，保证可复现。"""
    best, best_key = "", (-1, "")
    after_norm = {norm_text(x) for x in after}
    for d in donors:
        kws = [k for k in raw_keywords(d) if k in vocab
               and (keep_topic or vocab[k] != "Topic")]
        overlap = len({norm_text(k) for k in kws} & after_norm)
        key = (overlap, -len(d["record_id"]))
        if key > best_key:
            best, best_key = d["record_id"], key
    return best


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def run(args: argparse.Namespace) -> int:
    db = Path(args.db)
    results = load_results(Path(args.results))
    gold = load_gold_ids(Path(args.gold))
    vocab = {t["name"]: t["level"] for t in load_gcmd()["terms"]}
    records = load_records(db)

    groups: dict[str, list[dict]] = defaultdict(list)
    for r in records:
        groups[norm_text(r["title"] or "")].append(r)
    dup_groups = [g for g in groups.values() if len(g) > 1]

    main_ids = {r["record_id"] for r in records
                if int(r["is_deleted"] or 0) == 0 and int(r["n_keywords"] or 0) == 0}
    # D22 的评测子集：gold 里「主方案有输出」的记录
    eval_ids = {rid for rid in gold if results.get(rid)}

    out_rows: list[dict] = []
    changed_ids: list[str] = []
    # 口径漏斗（用于解释「为什么不是卡里预期的 143 条」）
    groups_with_donor = 0
    groups_with_terms = 0
    main_targets_in_donor_groups = 0
    dropped_no_controlled = 0
    for g in dup_groups:
        donors = collect_donors(g, args.include_deleted_donors)
        if not donors:
            continue
        targets = [r["record_id"] for r in g if r["record_id"] in main_ids]
        if targets:
            groups_with_donor += 1
            main_targets_in_donor_groups += len(targets)
        terms = donor_terms(donors, vocab, args.keep_topic)
        if not terms:
            dropped_no_controlled += len(targets)
            continue
        if targets:
            groups_with_terms += 1
        for r in g:
            rid = r["record_id"]
            if rid not in main_ids:
                continue
            before = results.get(rid, [])
            after = build_after(rid, terms, args.topn)
            if not after:
                continue
            if after != before:
                changed_ids.append(rid)
            out_rows.append({
                "record_id": rid,
                "inherited_from": pick_donor(donors, vocab, args.keep_topic, after),
                "title_sim": 1.0,
                "keywords_before": "|".join(before),
                "keywords_after": "|".join(after),
            })

    out_rows.sort(key=lambda x: x["record_id"])

    cov_before = len(eval_ids)
    # 覆盖率的反事实：替换只会改变已有输出的记录，不会给「无输出」记录凭空产生输出。
    # 所以要把「gold 里原本无输出、但 M4 给了继承词」的记录单独并进来算，不能直接假设为 0。
    after_by_rid = {r["record_id"]: r["keywords_after"] for r in out_rows}
    cov_after_ids = {rid for rid in gold
                     if results.get(rid) or after_by_rid.get(rid)}
    cov_after = len(cov_after_ids)
    delta_cov = (cov_after - cov_before) / max(len(gold), 1)

    ctrl_terms = sum(len(r["keywords_after"].split("|")) for r in out_rows if r["keywords_after"])
    topic_left = sum(1 for r in out_rows for w in r["keywords_after"].split("|")
                     if w and vocab.get(w) == "Topic")

    stats = {
        "dup_groups": len(dup_groups),
        "dup_groups_exact_title": sum(1 for n in Counter(r["title"] for r in records).values()
                                      if n > 1),
        "records_filled": len(out_rows),
        "records_changed": len(changed_ids),
        "affected_in_main": len([r for r in changed_ids if r in eval_ids]),
        "eval_subset": {"n": cov_before, "n_after": cov_after, "gold_total": len(gold),
                        "coverage": round(cov_before / max(len(gold), 1), 4),
                        "coverage_after": round(cov_after / max(len(gold), 1), 4)},
        "delta_coverage": round(delta_cov, 6),
        "inherited_terms": ctrl_terms,
        "topic_terms_left": topic_left,
        "funnel": {
            "dup_groups_norm": len(dup_groups),
            "dup_groups_exact_title": sum(1 for n in Counter(r["title"] for r in records).values()
                                          if n > 1),
            "dup_groups_active_only_exact_title": sum(
                1 for n in Counter(r["title"] for r in records
                                   if int(r["is_deleted"] or 0) == 0).values() if n > 1),
            "groups_with_any_keyword_donor": groups_with_donor,
            "groups_with_controlled_donor": groups_with_terms,
            "main_targets_in_donor_groups": main_targets_in_donor_groups,
            "dropped_donor_has_no_controlled_term": dropped_no_controlled,
            "propagated": len(out_rows),
        },
        "note": ("替换语义：keywords_after 覆盖主方案输出；不新增覆盖是因为 M3 已 100% 覆盖，"
                 "主口径 7,163 条没有空结果可填。"
                 "卡 §5 示例里的 records_filled=143 是占位预期（≈577 组的四分之一），不是硬指标；"
                 "实跑 65 的原因见 funnel：577 是含 2,767 条软删除的全量精确 title 口径"
                 "（仅活跃记录只有 47 组），归一后 581 组；这 581 组里只有 6 组同时满足"
                 "「有带受控词的 donor」且「组内存在主口径目标」，其中 5 组的 donor 贡献了"
                 "非 Topic 受控词；这 6 组共含 66 条主口径目标，1 条的 donor 只有自由词故不传播，"
                 "最终 65 条被替换"),
    }

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(out_rows)

    if args.stats_out:
        Path(args.stats_out).parent.mkdir(parents=True, exist_ok=True)
        with open(args.stats_out, "w", encoding="utf-8", newline="\n") as f:
            json.dump(stats, f, ensure_ascii=False, indent=2, sort_keys=True)
            f.write("\n")

    if not args.quiet:
        print(f"M4 去重传播（仅附录）→ {args.out}")
        print(f"  重复标题组（归一后） {stats['dup_groups']}")
        print(f"  有继承词的记录       {stats['records_filled']}")
        print(f"  输出实际被改变       {stats['records_changed']}")
        print(f"  affected_in_main     {stats['affected_in_main']} / {cov_before}"
              f"（D22 子集 {cov_before}/{len(gold)}）")
        print(f"  delta_coverage       {stats['delta_coverage']:.4f}")
        print(f"  继承词实例           {stats['inherited_terms']}｜Topic 残留 {stats['topic_terms_left']}")
        print("  " + json.dumps(stats, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="M4 去重传播，仅附录（T-B10）")
    p.add_argument("--db", default=str(ROOT / "derived" / "kw.sqlite"))
    p.add_argument("--results", default=str(ROOT / "output" / "results_full.csv"))
    p.add_argument("--gold", default=str(ROOT / "output" / "gold_300.csv"))
    p.add_argument("--out", default=str(ROOT / "output" / "m4_ablation.csv"))
    p.add_argument("--stats-out", default=str(ROOT / "output" / "m4_stats.json"),
                   help="四个数的落盘位置（默认 output/m4_stats.json）")
    p.add_argument("--topn", type=int, default=5, help="继承词上限，与 N=5 一致")
    p.add_argument("--include-deleted-donors", action="store_true",
                   help="允许软删除记录当 donor（实测与默认结果相同）")
    p.add_argument("--keep-topic", action="store_true", help="保留 Topic 级继承词（默认过滤）")
    p.add_argument("--quiet", action="store_true")
    return p


if __name__ == "__main__":
    sys.exit(run(build_parser().parse_args()))
