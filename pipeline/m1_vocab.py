# -*- coding: utf-8 -*-
"""M1 · 词表匹配：在 title / description 里找 GCMD 的词（任务卡 T-B2）。

规则（卡第 5 节）
----------------
- 命中即受控词候选，得分 1.0（M1 的语义就是"命中即确定"）
- 长词优先：候选按长度降序，命中后在原文区间打标记，已覆盖的区间不再接受更短匹配
  （`--overlap maximal`；默认口径见下）
- 同名多义：`gcmd_path` 记命中路径，取 `level_num` 最小（最靠上）的那条，
  并在 evidence 里加 `"ambiguous": true`
- 同义词：接 `gcmd.json` 里现成的 36 条，不扩充（扩充属 A7）
- 不做 GCMD 二次映射；不截断 Top-N；不写数据库

验收口径（2026-12-03 与 A 确认后修正）
------------------------------------
卡原写「标题含 SEA ICE CONCENTRATION 时，结果必须有 SEA ICE 和 ICE CONCENTRATION，
且不能只有 ICE」。实测 `ICE CONCENTRATION` 与 `ICE` **都不在 GCMD 词表里**
（assets/gcmd.json 的 by_name 查无此项），纯词表匹配在数学上产不出不存在的词。
经确认改为：**`SEA ICE` 必须出现**，且不能只有短词。

对应地，`--overlap` 的默认值定为 `nested`（父子词都保留，`SEA ICE` 不会被长词吞掉）；
`maximal`（长词占位，即卡里"坑 1"的字面实现）保留给消融对照。

用法
----
    python pipeline/m1_vocab.py --limit 50 --out output/m1.jsonl
    python pipeline/m1_vocab.py --limit 200 --min-level 3 --out output/m1.jsonl
    python pipeline/m1_vocab.py --selftest      # 跑卡里的验收用例，两种语义各打一遍
"""
from __future__ import annotations

import argparse
import random
import re
import sys
import time

from common import (ROOT, finish_run, iter_records, load_gcmd, new_run_id,
                    normalize_scores, record_keywords, write_jsonl)

METHOD = "M1"
DEFAULT_OUT = ROOT / "output" / "m1.jsonl"
MIN_TERM_LEN = 3            # 卡第 7 节：长度 < 3 的词不做匹配
DEFAULT_MIN_LEVEL = 2       # 排除 Category(EARTH SCIENCE)，保留 Topic 及以下

# 只认 ASCII 字母数字：连字符/斜杠/下划线/括号都当分隔符，
# 于是 "SEA-ICE"、"sea ice"、"Sea Ice," 是同一个词序列。
TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[tuple[str, int, int]]:
    """返回 [(词, 原文起点, 原文终点)]，偏移用于 evidence.offset。"""
    if not text:
        return []
    low_parts, imap = [], []
    for i, ch in enumerate(text):
        low = ch.lower()
        low_parts.append(low)
        imap.extend([i] * len(low))
    low = "".join(low_parts)
    return [(m.group(0), imap[m.start()], imap[m.end() - 1] + 1)
            for m in TOKEN_RE.finditer(low)]


class VocabIndex:
    """GCMD 词表索引：首词 -> 词条列表（长词在前）。"""

    def __init__(self, gcmd: dict, min_level: int = DEFAULT_MIN_LEVEL,
                 min_term_len: int = MIN_TERM_LEN):
        self.by_name = gcmd.get("by_name", {})
        self.n_skipped_short = 0
        self.n_skipped_level = 0
        self.n_synonym_skipped = 0
        self.ambiguous_names = 0

        best: dict[tuple[str, ...], dict] = {}
        for t in gcmd.get("terms", []):
            name = (t.get("name") or "").strip()
            if len(name) < min_term_len:
                self.n_skipped_short += 1
                continue
            if t.get("level_num", 99) < min_level:
                self.n_skipped_level += 1
                continue
            key = tuple(x[0] for x in tokenize(t.get("name_lower") or name))
            if not key:
                continue
            cand = {
                "tokens": key,
                "name": name,
                "level": t.get("level"),
                "level_num": t.get("level_num", 99),
                "path_str": t.get("path_str", ""),
                "match_type": "exact",
            }
            prev = best.get(key)
            # 同名多义：取 level_num 最小（最靠上），同层按 path_str 定序，保证可复现
            if prev is None or (cand["level_num"], cand["path_str"]) < (prev["level_num"], prev["path_str"]):
                best[key] = cand

        for idx in self.by_name.values():
            if len(idx) > 1:
                self.ambiguous_names += 1

        # 同义词：free -> GCMD 正名；正名不在词表里就跳过（不猜）
        syn_entries: list[dict] = []
        for s in gcmd.get("synonyms", []):
            free = (s.get("free") or "").strip()
            target = (s.get("gcmd") or "").strip()
            if len(free) < min_term_len or not target:
                continue
            key = tuple(x[0] for x in tokenize(free))
            if not key or key in best:
                continue
            canon = best.get(tuple(x[0] for x in tokenize(target)))
            if canon is None:
                self.n_synonym_skipped += 1
                continue
            syn_entries.append({**canon, "tokens": key, "match_type": "synonym"})

        self.entries = list(best.values()) + syn_entries
        self.postings: dict[str, list[dict]] = {}
        for e in self.entries:
            self.postings.setdefault(e["tokens"][0], []).append(e)
        for lst in self.postings.values():
            lst.sort(key=lambda e: (-len(e["tokens"]), e["match_type"] != "exact",
                                    e["name"], e["path_str"]))

    def _matches_at(self, toks, i: int) -> list[dict]:
        cands = self.postings.get(toks[i][0])
        if not cands:
            return []
        out = []
        n = len(toks)
        for e in cands:
            L = len(e["tokens"])
            if i + L > n:
                continue
            if all(toks[i + k][0] == e["tokens"][k] for k in range(L)):
                out.append(e)
        return out

    def match(self, text: str, overlap: str = "maximal") -> list[dict]:
        """返回命中列表。maximal=占位压制父词；nested=父子词都保留。"""
        toks = tokenize(text)
        hits: list[dict] = []
        i, n = 0, len(toks)
        while i < n:
            ms = self._matches_at(toks, i)
            if not ms:
                i += 1
                continue
            if overlap == "maximal":
                e = ms[0]                       # 长词在前，取最长
                L = len(e["tokens"])
                hits.append(self._hit(e, text, toks, i, L))
                i += L
            else:
                for e in ms:
                    L = len(e["tokens"])
                    hits.append(self._hit(e, text, toks, i, L))
                i += 1
        return hits

    @staticmethod
    def _hit(e: dict, text: str, toks, i: int, L: int) -> dict:
        start, end = toks[i][1], toks[i + L - 1][2]
        return {
            "name": e["name"],
            "level": e["level"],
            "path_str": e["path_str"],
            "match_type": e["match_type"],
            "surface": text[start:end],
            "offset": start,
        }


def run(args: argparse.Namespace) -> int:
    t0 = time.perf_counter()
    gcmd = load_gcmd()
    idx = VocabIndex(gcmd, min_level=args.min_level)
    run_id = new_run_id("m1_vocab")

    rows: list[dict] = []
    stats = {
        "records_in": 0, "records_scanned": 0, "records_skipped_has_kw": 0,
        "records_with_candidates": 0, "records_empty": 0, "candidates": 0,
        "by_match_type": {"exact": 0, "synonym": 0},
        "by_field": {"title": 0, "description": 0},
        "ambiguous_hits": 0,
    }
    per_record: list[int] = []

    # 主口径 = is_deleted=0 且 n_keywords=0（metrics.md 2.1），
    # 所以默认只处理"缺关键词"的记录；--scope all 用于调试/消融。
    # 注意：过滤必须发生在 --limit 之前，否则 limit 会被已完成的记录占满。
    pool: list[dict] = []
    for rec in iter_records(limit=0, active_only=True):
        stats["records_scanned"] += 1
        if args.scope == "missing" and record_keywords(rec):
            stats["records_skipped_has_kw"] += 1
            continue
        pool.append(rec)

    # --limit 不是"取前 N 条"：按 record_id 排序取前 N 会偏向某一批源
    # （实测 50 条样本覆盖率 80%，全量只有 43%）。这里用固定 seed 随机抽样，
    # 保证同样的 seed + limit 每次取到同一批记录。
    if args.limit and args.limit < len(pool):
        rng = random.Random(args.seed)
        picked = sorted(rng.sample(range(len(pool)), args.limit))
        pool = [pool[i] for i in picked]

    for rec in pool:
        rid = rec["record_id"]
        stats["records_in"] += 1

        best: dict[str, dict] = {}
        for field in ("title", "description"):
            text = rec.get(field) or ""
            if not text.strip():
                continue
            for h in idx.match(text, overlap=args.overlap):
                kw = h["name"]
                rank = (h["match_type"] != "exact", field != "title", h["offset"])
                prev = best.get(kw)
                if prev is None or rank < prev["_rank"]:
                    best[kw] = {**h, "_rank": rank, "_field": field}

        if not best:
            stats["records_empty"] += 1
            continue
        stats["records_with_candidates"] += 1
        per_record.append(len(best))

        scores = normalize_scores([1.0] * len(best))
        for kw, score in zip(sorted(best), scores):
            h = best[kw]
            evidence = {
                "matched_term": h["surface"],
                "gcmd_level": h["level"],
                "gcmd_path": h["path_str"],
                "field": h["_field"],
                "match_type": h["match_type"],
                "offset": h["offset"],
            }
            paths = idx.by_name.get(kw.lower()) or []
            if len(paths) > 1:
                evidence["ambiguous"] = True
                stats["ambiguous_hits"] += 1
            rows.append({
                "record_id": rid, "method": METHOD, "keyword": kw,
                "score": round(float(score), 6), "evidence": evidence,
                "run_id": run_id,
            })
            stats["candidates"] += 1
            stats["by_match_type"][h["match_type"]] += 1
            stats["by_field"][h["_field"]] += 1

    n = write_jsonl(args.out, rows)
    finish_run(run_id)
    elapsed = time.perf_counter() - t0

    if not args.quiet:
        avg = round(stats["candidates"] / stats["records_with_candidates"], 3) \
            if stats["records_with_candidates"] else 0.0
        print(f"M1 完成：{stats['records_in']} 条记录 -> {n} 个候选，"
              f"有候选的记录平均 {avg} 个/条")
        print(f"  有候选 {stats['records_with_candidates']} 条 / 无候选 {stats['records_empty']} 条"
              f"（扫描 {stats['records_scanned']} 条，跳过有词的 {stats['records_skipped_has_kw']} 条）")
        print(f"  exact {stats['by_match_type']['exact']} / synonym {stats['by_match_type']['synonym']}；"
              f"title {stats['by_field']['title']} / description {stats['by_field']['description']}")
        print(f"  同名多义命中 {stats['ambiguous_hits']}（已写 ambiguous=true）")
        print(f"  词表：entries={len(idx.entries)}｜跳过短词 {idx.n_skipped_short}｜"
              f"跳过低层级 {idx.n_skipped_level}｜同义词跳过 {idx.n_synonym_skipped}")
        print(f"  用时 {elapsed * 1000:.0f} ms｜overlap={args.overlap}｜min_level={args.min_level}"
              f"｜scope={args.scope}｜seed={args.seed}｜样本={args.limit or '全量'}")
        print(f"  -> {args.out}")
        print(f"  run_id = {run_id}")
    return 0


def selftest() -> int:
    """卡第 6 节的验收用例：标题含 SEA ICE CONCENTRATION。"""
    gcmd = load_gcmd()
    idx = VocabIndex(gcmd)
    title = "Arctic SEA ICE CONCENTRATION 1979-2015"
    print(f"用例标题：{title!r}")
    print(f"词表核对：ICE CONCENTRATION 是否在词表 = "
          f"{'ICE CONCENTRATION' in {t['name'] for t in gcmd['terms']}}")
    print(f"          ICE 是否在词表 = {'ICE' in {t['name'] for t in gcmd['terms']}}")
    ok = True
    for mode in ("maximal", "nested"):
        kws = [h["name"] for h in idx.match(title, overlap=mode)]
        print(f"  --overlap {mode:<7} -> {kws}")
        if mode == "nested":
            ok = "SEA ICE" in kws
    print("默认语义（nested）下 SEA ICE 出现：", "✅" if ok else "❌")
    print("ICE CONCENTRATION / ICE 均不在 GCMD 词表，已与 A 确认把验收改为"
          "「SEA ICE 必须出现」")
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="M1 词表匹配（GCMD 正名 + 同义词）")
    p.add_argument("--limit", type=int, default=0, help="只跑前 N 条，0=全量")
    p.add_argument("--out", default=str(DEFAULT_OUT))
    p.add_argument("--min-level", type=int, default=DEFAULT_MIN_LEVEL,
                   help="词表最小层级（1=Category，2=Topic）")
    p.add_argument("--overlap", choices=["nested", "maximal"], default="nested",
                   help="nested=父子词都保留（默认）；maximal=长词占位（卡坑1字面，消融用）")
    p.add_argument("--seed", type=int, default=20261203, help="--limit 随机抽样的种子")
    p.add_argument("--scope", choices=["missing", "all"], default="missing",
                   help="missing=只处理缺关键词的记录（主口径）；all=全部未删除记录")
    p.add_argument("--selftest", action="store_true", help="跑卡里的验收用例")
    p.add_argument("--quiet", action="store_true")
    return p


if __name__ == "__main__":
    a = build_parser().parse_args()
    sys.exit(selftest() if a.selftest else run(a))
