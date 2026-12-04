# -*- coding: utf-8 -*-
"""导出候选词频表，给 A7 的映射表 v2 用（任务卡 T-B8）。

为什么要有这一步
----------------
A 要做映射表 v2，但三路一共产出 48,560 个不同的自由词，其中 73% 只出现 1 次。
把这些全映射一遍没有收益，所以要由流水线侧统计**实际产出的候选词**，
按频次排序、只留 freq≥3，交给他按优先级映射。

产出（列顺序固定，A7 的脚本按列名读）
------------------------------------
    free_keyword,freq,n_records,sources,example_title

    free_keyword  候选原文，**保留原大小写**（归一化是 A7 的职责，本脚本不做）
    freq          出现总次数（按 (record, keyword) 计，同一记录同一词只算 1 次）
    n_records     涉及多少条记录
    sources       出现的 source_adapter，`|` 分隔，按频次降序
    example_title 一个与该词相关、人能看懂的示例标题（≤80 字）

阈值为什么是 3
--------------
freq=1 的词占 73%，freq=2 的再占一批，映射它们的收益远低于人工成本；
且这些词大多是一次性的缩写或拼写变体（实测：stac 源的模型代号）。
freq≥3 保留 15,671 个词，覆盖 84% 的候选行——A 的工作量降一个数量级。

交付版只含"真正进了最终 Top-5"的词（`--only-in-results`）
--------------------------------------------------------
15,671 个词里有 9,909 个虽然被产出、但每次都排在 Top-5 之外，映射它们不会改变任何结果。
加上 `--only-in-results` 后剩 5,762 行（4,786 个归一词），A 只需处理这些。
**本卡交付的 `output/candidate_vocab.csv` 就是这一版**，复现命令见下方「用法」。

代价要知道：Top-5 里另有 3,655 个词因 freq<3 没被导出，它们只占 12.1% 的槽位
（其中 3,528 个只出现 1 次）。这是卡里"freq≥3"阈值与"只映射有用的词"之间
必然的取舍，已写进 PR。

用法
----
    # 交付版（卡里给 A 的那一份，可复现）
    python pipeline/export_vocab.py --db derived/kw.sqlite \
        --out output/candidate_vocab.csv --only-in-results
    # 全量候选词（不做 Top-5 过滤，供对照）
    python pipeline/export_vocab.py --db derived/kw.sqlite --out output/all_vocab.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

from common import ROOT, norm_text
from merge import load_jsonl, merge_rows

DEFAULT_INPUTS = ("output/m1_full.jsonl", "output/m3_full.jsonl", "output/m2_full.jsonl")
COLUMNS = ("free_keyword", "freq", "n_records", "sources", "example_title")
TITLE_MAX = 80


def load_candidates(paths: list[Path]) -> list[tuple[str, str, str]]:
    """返回 [(record_id, keyword, title_hint)]，保留原始大小写。

    title_hint 只在 M2 上有值：M2 的词是从**邻居**搬过来的，
    目标记录自己的标题里通常没有这个词，拿目标标题当示例等于随机标题。
    邻居标题至少是"被标过这个词的数据集"，对 A7 判断词义更有用。
    """
    out: list[tuple[str, str, str]] = []
    for p in paths:
        if not p.exists():
            print(f"输入不存在：{p}", file=sys.stderr)
            continue
        with open(p, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                r = json.loads(line)
                kw = str(r.get("keyword") or "")
                if not kw:
                    continue
                ev = r.get("evidence") or {}
                hint = str(ev.get("neighbor_title") or "") if r.get("method") == "M2" else ""
                out.append((r["record_id"], kw, hint))
    return out


def load_records(db: Path) -> dict[str, dict]:
    conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        return {r["record_id"]: dict(r)
                for r in conn.execute("SELECT record_id, title, description, source_adapter"
                                      " FROM records")}
    finally:
        conn.close()


def _title_score(title: str, low_kw: str) -> tuple:
    """示例标题的偏好：含该词 > 长度像正常标题（20–80）> 略长一些。

    不做这个排序的话，最短标题会被选中，而最短的往往是 "Gaeta"、"Climate Change"
    这种退化标题——对 A7 判断词义毫无帮助。
    """
    contains = low_kw in title.lower()
    good_len = 20 <= len(title) <= TITLE_MAX
    return (contains, good_len, min(len(title), TITLE_MAX))


def pick_example(keyword: str, rids: set[str], hint: str,
                 recs: dict[str, dict]) -> tuple[str, str]:
    """挑一个示例标题，返回 (标题, 来源)。来源用于统计"有多少行是凑数的"。

    优先级：目标记录标题里含该词 > M2 的邻居标题 > 目标记录描述里含该词 > 任意标题。
    前三种都算"与该词相关"；只有最后一种是凑数（kind="none"）。
    """
    low = keyword.lower()
    best_title, best_desc, any_title = None, None, None
    best_key = None
    # 必须排序后再遍历：set 的迭代顺序受 PYTHONHASHSEED 影响，
    # 同分标题会因此换人，导致两次导出不一致。
    for rid in sorted(rids):
        rec = recs.get(rid) or {}
        title = (rec.get("title") or "").strip()
        if not title:
            continue
        if low in title.lower():
            k = _title_score(title, low)
            if best_key is None or k > best_key:
                best_key, best_title = k, title
        elif best_desc is None and low in (rec.get("description") or "").lower():
            best_desc = title
        if any_title is None or _title_score(title, low) > _title_score(any_title, low):
            any_title = title
    if best_title is not None:
        return best_title[:TITLE_MAX], "title"
    if hint:
        return hint[:TITLE_MAX], "neighbor"
    if best_desc is not None:
        return best_desc[:TITLE_MAX], "description"
    return (any_title or "")[:TITLE_MAX], "none"


def build_vocab(pairs: list[tuple[str, str]], recs: dict[str, dict],
                min_freq: int) -> tuple[list[dict], dict]:
    freq: Counter = Counter()
    rids: dict[str, set[str]] = defaultdict(set)
    src_cnt: dict[str, Counter] = defaultdict(Counter)
    hint: dict[str, str] = {}
    hint_key: dict[str, tuple] = {}
    for rid, kw, h in pairs:
        freq[kw] += 1
        rids[kw].add(rid)
        src = (recs.get(rid) or {}).get("source_adapter") or "unknown"
        src_cnt[kw][src] += 1
        if h:
            hk = _title_score(h, kw.lower())
            if kw not in hint_key or hk > hint_key[kw]:
                hint_key[kw], hint[kw] = hk, h   # 邻居标题同样按"含该词 + 像正常标题"挑

    total_distinct = len(freq)
    kept = [k for k, v in freq.items() if v >= min_freq]
    kept.sort(key=lambda k: (-freq[k], k))

    rows, kinds = [], Counter()
    for kw in kept:
        title, kind = pick_example(kw, rids[kw], hint.get(kw, ""), recs)
        kinds[kind] += 1
        rows.append({
            "free_keyword": kw,                       # 不做任何归一化
            "freq": freq[kw],
            "n_records": len(rids[kw]),
            "sources": "|".join(s for s, _ in src_cnt[kw].most_common()),
            "example_title": title,
        })
    stats = {
        "pairs": len(pairs),
        "distinct": total_distinct,
        "exported": len(rows),
        "example_kinds": dict(kinds),
        "n_fallback_example": kinds["none"],
        "coverage_of_rows": round(sum(r["freq"] for r in rows) / max(len(pairs), 1), 4),
    }
    return rows, stats


def freq_buckets(rows: list[dict]) -> dict:
    return {
        ">=100": sum(1 for r in rows if r["freq"] >= 100),
        "10-99": sum(1 for r in rows if 10 <= r["freq"] < 100),
        "3-9": sum(1 for r in rows if 3 <= r["freq"] < 10),
    }


def mapping_overlap(rows: list[dict], mapping_csv: Path) -> tuple[int, set[str]]:
    """已在 mapping.csv 里的词有多少（A 只需要处理剩下的）。大小写不敏感比较。"""
    if not mapping_csv.exists():
        return 0, set()
    have = set()
    with open(mapping_csv, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            k = (r.get("free_keyword") or "").strip().lower()
            if k:
                have.add(k)
    hit = sum(1 for r in rows if r["free_keyword"].strip().lower() in have)
    return hit, have


def results_keyword_set(db: Path, paths: list[Path]) -> set[str]:
    """跑一遍 merge（与主流程同口径）拿到最终 Top-5 的归一化词集合。

    为什么要跑 merge 而不是近似：能进 Top-5 才需要映射，
    而 Top-5 由 `--sort priority` + 仅标题层 `m1_if_hit` 共同决定，
    任何近似都会和真实结果对不上。代价是一次全量合并（约 1 分钟）。
    """
    rows = []
    for p in paths:
        if p.exists():
            rows.extend(load_jsonl(p))
    conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        title_only = {r[0] for r in conn.execute(
            "SELECT record_id FROM records"
            " WHERE is_deleted = 0 AND n_keywords = 0 AND has_description = 0")}
    finally:
        conn.close()
    m1_hit = {r["record_id"] for r in rows if r["method"] == "M1"}
    kept = [r for r in rows
            if r["record_id"] not in title_only or r["method"] == "M1"
            or r["record_id"] not in m1_hit]
    merged = merge_rows(kept, 5, sort_mode="priority")
    return {norm_text(r["keyword_raw"]) for r in merged}


def run(args: argparse.Namespace) -> int:
    paths = [Path(p) for p in args.inputs] if args.inputs else \
            [ROOT / p for p in DEFAULT_INPUTS]
    pairs = load_candidates(paths)
    if not pairs:
        print("没有读到任何候选，检查 --inputs", file=sys.stderr)
        return 2

    recs = load_records(Path(args.db))
    rows, stats = build_vocab(pairs, recs, args.min_freq)

    if args.only_in_results:
        # 按归一化词比对：同一归一词在不同记录里可能写作 Oceans / oceans，
        # 只要有一个写法进了 Top-5，这个词就需要 A 映射。
        keep = results_keyword_set(Path(args.db), paths)
        before = len(rows)
        rows = [r for r in rows if norm_text(r["free_keyword"]) in keep]
        stats["filtered_by_results"] = before - len(rows)
        stats["results_keywords"] = len(keep)
        stats["exported"] = len(rows)          # 后面所有比例都以过滤后的行数为分母

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(COLUMNS), quoting=csv.QUOTE_MINIMAL)
        w.writeheader()
        w.writerows(rows)

    hit, _ = mapping_overlap(rows, Path(args.mapping_csv))
    if not args.quiet:
        b = freq_buckets(rows)
        print(f"候选词表已导出 -> {out}")
        print(f"  输入 {stats['pairs']} 个 (记录,词) 对；去重后 {stats['distinct']} 个词")
        print(f"  freq>={args.min_freq} 导出 {stats['exported']} 行，"
              f"覆盖 {stats['coverage_of_rows']:.1%} 的候选行")
        print(f"  freq 分布：>=100 有 {b['>=100']}｜10-99 有 {b['10-99']}｜3-9 有 {b['3-9']}")
        print(f"  已在 mapping.csv 里 {hit} 行（{hit / max(stats['exported'], 1):.1%}），"
              f"待人工处理 {stats['exported'] - hit} 行")
        k = stats["example_kinds"]
        if args.only_in_results:
            print(f"  只保留进入最终 Top-5 的词：{stats['exported']} 行"
                  f"（剔除 {stats['filtered_by_results']} 行；Top-5 共 {stats['results_keywords']} 个归一词）")
        else:
            print("  ⚠️  未加 --only-in-results：包含不会进入最终 Top-5 的词，A 的工作量会多出约 2/3")
        print(f"  example_title 来源：标题含该词 {k.get('title', 0)}｜M2 邻居标题 "
              f"{k.get('neighbor', 0)}｜描述含该词 {k.get('description', 0)}｜"
              f"凑数 {k.get('none', 0)}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="导出候选词频表（T-B8，给 A7 映射用）")
    p.add_argument("--db", default=str(ROOT / "derived" / "kw.sqlite"),
                   help="取标题与 source_adapter 用（只读）")
    p.add_argument("--inputs", nargs="*", default=None,
                   help="三路 JSONL；默认 output/m1_full.jsonl m3_full m2_full")
    p.add_argument("--out", default=str(ROOT / "output" / "candidate_vocab.csv"))
    p.add_argument("--mapping-csv", default=str(ROOT / "assets" / "mapping.csv"))
    p.add_argument("--min-freq", type=int, default=3, help="只导出 freq>=N 的词（卡规定 3）")
    p.add_argument("--only-in-results", action="store_true",
                   help="只导出真正进入最终 Top-5 的词（会跑一遍全量 merge，约 1 分钟）。"
                        "T-B8 交付的 CSV 用这个模式生成：让 A 只映射会被用到的词")
    p.add_argument("--quiet", action="store_true")
    return p


if __name__ == "__main__":
    sys.exit(run(build_parser().parse_args()))
