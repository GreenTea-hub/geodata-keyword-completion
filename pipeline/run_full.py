# -*- coding: utf-8 -*-
"""全量补全 7,163 条（任务卡 T-B9）。

做什么
------
把三路全量候选（M1/M2/M3）按 merge 的口径合并 → 按 mapping v2 映射成 GCMD 正名
→ 写 `results` 表 → 导出 `output/results_full.csv`（C6 的主方案预测）。

与 merge.py 的关系
------------------
本脚本**不重新实现合并逻辑**，直接 import merge 的三个函数：
    load_jsonl / merge_rows / load_mapping / load_title_only_ids / write_db
这样排序、去重、仅标题策略的口径只有一份，改 N 或改排序不会出现两套行为。

三条 B9 卡的硬规则（A 特别点名）
------------------------------
1. 映射成功的词写 `gcmd_term`（全大写、带斜杠），不写映射前的自由词；
2. **映射后去重**：两个自由词映射到同一受控词时只留最高分那个，methods 合并；
3. `set(source_methods) == set(keywords_final)`，代码断言，不看眼。

排序约定
--------
`keywords_final` 先按 merge 的优先级取前 N（分数 → 方法优先级 → support → 词），
映射后去重，**再稳定排序为「受控词在前、自由词在后」**（T-B9 §5 产出规格）。
source_methods 的 JSON 用 sort_keys=True，保证两次运行逐字节一致。

用法
----
    python pipeline/run_full.py --db derived/kw.sqlite \
        --mapping assets/mapping.csv --out output/results_full.csv
    python pipeline/run_full.py --limit 50 --seed 20261203      # 冒烟
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sqlite3
import sys
import time
from collections import defaultdict
from pathlib import Path

from common import ROOT, load_gcmd, new_run_id, norm_text
from merge import (DEFAULT_MAPPING, load_jsonl, load_mapping,
                   load_title_only_ids, merge_rows, write_db)

DEFAULT_INPUTS = [ROOT / "output" / f"{m}_full.jsonl" for m in ("m1", "m2", "m3")]
CSV_COLUMNS = ["record_id", "n_keywords", "keywords_final", "source_methods",
               "has_description", "data_type", "source_adapter"]
METHOD_ORDER = ("M1", "M2", "M3", "M4")


# --------------------------------------------------------------------------- #
# 主口径记录
# --------------------------------------------------------------------------- #
def load_scope(conn: sqlite3.Connection, limit: int = 0, seed: int = 20261203) -> dict[str, dict]:
    """主口径 = is_deleted=0 且 n_keywords=0（7,163 条），按 record_id 排序。"""
    rows = conn.execute(
        "SELECT record_id, has_description, data_type, source_adapter"
        " FROM records WHERE is_deleted = 0 AND n_keywords = 0 ORDER BY record_id"
    ).fetchall()
    scope = {r[0]: {"has_description": int(r[1] or 0),
                    "data_type": r[2] or "",
                    "source_adapter": r[3] or ""} for r in rows}
    if limit and limit < len(scope):
        import random
        picked = sorted(random.Random(seed).sample(sorted(scope), limit))
        scope = {rid: scope[rid] for rid in picked}
    return scope


# --------------------------------------------------------------------------- #
# 仅标题层过滤（与 merge.run 的 --title-only-policy 同逻辑）
# --------------------------------------------------------------------------- #
def filter_title_only(rows: list[dict], title_only_ids: set[str], policy: str) -> tuple[list[dict], int]:
    if policy == "keep" or not title_only_ids:
        return rows, 0
    m1_hit = {r["record_id"] for r in rows if r["method"] == "M1"}
    kept, dropped = [], 0
    for r in rows:
        if r["record_id"] in title_only_ids and r["method"] != "M1":
            if policy == "m1_only" or r["record_id"] in m1_hit:
                dropped += 1
                continue
        kept.append(r)
    return kept, dropped


# --------------------------------------------------------------------------- #
# 生成 keywords_final / source_methods
# --------------------------------------------------------------------------- #
def build_record_labels(merged: list[dict], mapping: dict, topn: int) -> dict[str, tuple[list[str], dict]]:
    """把 merge 的有序候选转成 (keywords_final, source_methods)。

    - 映射成功的词取 gcmd_term；失败保留自由词原文（**不丢**，mapped=0 也在结果里）
    - 按 norm_text 去重（映射后同名只留第一次出现，即分数最高的那条）
    - 取前 topn 个，再稳定排序为「受控词在前、自由词在后」
    """
    per: dict[str, list[dict]] = defaultdict(list)
    for m in merged:
        per[m["record_id"]].append(m)

    out: dict[str, tuple[list[str], dict]] = {}
    for rid, items in per.items():
        picked: list[tuple[str, bool, list[str]]] = []
        seen: set[str] = set()
        for m in items:                                  # items 已按 merge 优先级排序
            hit = mapping.get(norm_text(m["keyword_raw"]))
            word = hit[0] if hit else m["keyword_raw"]
            key = norm_text(word)
            if not key or key in seen:
                # 映射后撞名：methods 合并到已有词上（B9 规则 2）
                for i, (w, _mapped, methods) in enumerate(picked):
                    if norm_text(w) == key:
                        for meth in m["methods"]:
                            if meth not in methods:
                                methods.append(meth)
                        break
                continue
            seen.add(key)
            picked.append((word, bool(hit), list(m["methods"])))
            if len(picked) >= topn:
                break

        # 受控词在前、自由词在后（稳定排序，组内保持 merge 优先级）
        picked.sort(key=lambda x: 0 if x[1] else 1)

        keywords = [w for w, _m, _ms in picked]
        methods: dict[str, list[str]] = {}
        for w, _m, ms in picked:
            methods[w] = [x for x in METHOD_ORDER if x in ms]
        assert set(methods) == set(keywords), f"{rid}: source_methods 与 keywords 不一致"
        out[rid] = (keywords, methods)
    return out


# --------------------------------------------------------------------------- #
# 写库 / 导出
# --------------------------------------------------------------------------- #
def write_results(db: Path, labels: dict[str, tuple[list[str], dict]], run_id: str) -> None:
    conn = sqlite3.connect(str(db))
    try:
        with conn:
            rids = sorted(labels)
            for i in range(0, len(rids), 400):
                chunk = rids[i:i + 400]
                q = ",".join("?" * len(chunk))
                conn.execute(f"DELETE FROM results WHERE record_id IN ({q})", chunk)
            payload = [(rid,
                        json.dumps(kw, ensure_ascii=False),
                        json.dumps(so, ensure_ascii=False, sort_keys=True),
                        len(kw), 0, run_id)
                       for rid, (kw, so) in ((r, labels[r]) for r in rids)]
            conn.executemany(
                "INSERT INTO results (record_id, keywords_final, source_methods,"
                " n_keywords, reviewed, run_id) VALUES (?,?,?,?,?,?)", payload)
    finally:
        conn.close()


def export_csv(path: Path, labels: dict[str, tuple[list[str], dict]], scope: dict[str, dict]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(CSV_COLUMNS)
        for rid in sorted(labels):
            kw, so = labels[rid]
            meta = scope[rid]
            w.writerow([rid, len(kw),
                        json.dumps(kw, ensure_ascii=False),
                        json.dumps(so, ensure_ascii=False, sort_keys=True),
                        meta["has_description"], meta["data_type"], meta["source_adapter"]])
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def run(args: argparse.Namespace) -> int:
    t0 = time.time()
    db = Path(args.db)
    mapping_csv = Path(args.mapping)
    inputs = [Path(p) for p in args.inputs]
    for p in inputs:
        if not p.exists():
            print(f"输入不存在：{p}", file=sys.stderr)
            return 2

    conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        scope = load_scope(conn, args.limit, args.seed)
        title_only_ids = load_title_only_ids(conn)
        mapping, mapping_src = load_mapping(conn, mapping_csv)
    finally:
        conn.close()

    rows: list[dict] = []
    per_file: dict[str, int] = {}
    for p in inputs:
        part = load_jsonl(p)
        per_file[p.name] = len(part)
        rows.extend(part)
    n_raw = len(rows)

    rows, n_dropped = filter_title_only(rows, title_only_ids, args.title_only_policy)
    merged = merge_rows(rows, args.topn, sort_mode=args.sort)
    merged = [m for m in merged if m["record_id"] in scope]

    run_id = args.run_id or new_run_id("run_full")
    # 追溯：候选全量落 candidates_mapped（与 results 同一 run_id）
    stats_db = write_db(db, merged, mapping, run_id, run_note=(
        f"run_full mapping={mapping_csv.name} keys={len(mapping)}"
        f"; sort={args.sort}; title_only={args.title_only_policy}"
        f"; topn={args.topn}; scope={len(scope)}"))

    labels = build_record_labels(merged, mapping, args.topn)
    # 覆盖检查：主口径每一条都要有结果（没有候选的记录补空数组，不静默丢行）
    missing = [rid for rid in scope if rid not in labels]
    for rid in missing:
        labels[rid] = ([], {})

    write_results(db, labels, run_id)
    sha = export_csv(Path(args.out), labels, scope)

    # ---------------- 统计（RG4 要的三个数，全部带分母） ----------------
    # 受控词有**两种判据**，必须分开报，不能混：
    #   A-1 mapping 命中：mapping.csv 里有这个自由词 → gcmd_term（merge 的 mapped 字段）
    #   A-2 GCMD 词表内：词本身就是词表正名（M1 直接输出的就是这种，mapping 常没收）
    # 二者相差约 1.1k 词（全是 M1 直出的正名）。与 gold/C6 比对时用的是 A-2，
    # 因为 gold 里的词也是 GCMD 正名，不看 mapping 表。
    gcmd_names = {t["name"] for t in load_gcmd()["terms"]}
    n_rec = len(labels)
    total_words = sum(len(kw) for kw, _ in labels.values())
    ctrl_words = mp_words = 0
    ctrl_recs = mp_recs = rec_with_result = 0
    zero_recs: list[str] = []
    by_layer: dict[int, list[int]] = {0: [], 1: []}
    layer_ctrl: dict[int, list[int]] = {0: [0, 0], 1: [0, 0]}   # [受控词数, 总词数]
    topic_hits = 0
    for rid, (kw, _so) in labels.items():
        layer = scope[rid]["has_description"]
        by_layer[layer].append(len(kw))
        if kw:
            rec_with_result += 1
        else:
            zero_recs.append(rid)
        rec_ctrl = rec_mp = False
        for w in kw:
            hit = mapping.get(norm_text(w))
            is_ctrl = w in gcmd_names
            is_mp = bool(hit) and hit[0] == w
            ctrl_words += is_ctrl
            mp_words += is_mp
            rec_ctrl = rec_ctrl or is_ctrl
            rec_mp = rec_mp or is_mp
            layer_ctrl[layer][1] += 1
            layer_ctrl[layer][0] += is_ctrl
            if hit and hit[1] == "Topic":
                topic_hits += 1
        ctrl_recs += rec_ctrl
        mp_recs += rec_mp

    # 断言（B9 卡第 6 节）
    for rid, (kw, so) in labels.items():
        assert set(so) == set(kw), f"{rid}: source_methods 与 keywords_final 不一致"
        assert len(kw) <= args.topn, f"{rid}: n_keywords={len(kw)} > {args.topn}"
        assert len(set(map(norm_text, kw))) == len(kw), f"{rid}: 去重后仍有重复词"

    if not args.quiet:
        print(f"全量补全完成（{time.time() - t0:.1f}s）")
        print(f"  输入 {n_raw:,} 行；仅标题策略={args.title_only_policy} 丢 {n_dropped:,} 行")
        print(f"  merge 后 {len(merged):,} 行；candidates_mapped 入库 {stats_db['inserted']:,} 行")
        print(f"  results 行数            {n_rec:,} / {len(scope):,}")
        print(f"  受控词率（口径A-2 GCMD 词表） {ctrl_words:,} / {total_words:,} = "
              f"{ctrl_words / max(total_words, 1):.2%}")
        print(f"  映射命中率（口径A-1 mapping）{mp_words:,} / {total_words:,} = "
              f"{mp_words / max(total_words, 1):.2%}"
              f"（差额 {ctrl_words - mp_words:,} 词为 M1 直出正名，mapping 未收录）")
        print(f"  受控词率（口径B-2 记录级）   {ctrl_recs:,} / {rec_with_result:,} = "
              f"{ctrl_recs / max(rec_with_result, 1):.2%}")
        print(f"  映射命中率（口径B-1 记录级） {mp_recs:,} / {rec_with_result:,} = "
              f"{mp_recs / max(rec_with_result, 1):.2%}")
        print(f"  空结果记录              {len(zero_recs):,} / {n_rec:,}")
        for layer, name in ((1, "有描述  "), (0, "仅标题  ")):
            v = by_layer[layer]
            c, t = layer_ctrl[layer]
            print(f"  平均关键词数 {name} {sum(v) / max(len(v), 1):.2f} 词/条（n={len(v):,}）"
                  f"｜受控率 {c / max(t, 1):.2%}（{c:,}/{t:,}）")
        print(f"  落在 Topic 级的词       {topic_hits:,} 个")
        print(f"  映射表 {mapping_src}｜键 {len(mapping)}")
        print(f"  run_id = {run_id}")
        print(f"  -> {args.out}")
        print(f"  sha256 = {sha}")
    return 0 if not missing else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="全量补全 7,163 条（T-B9）")
    p.add_argument("--db", default=str(ROOT / "derived" / "kw.sqlite"))
    p.add_argument("--mapping", default=str(DEFAULT_MAPPING))
    p.add_argument("--inputs", nargs="+", default=[str(p) for p in DEFAULT_INPUTS])
    p.add_argument("--out", default=str(ROOT / "output" / "results_full.csv"))
    p.add_argument("--topn", type=int, default=5, help="N=5（metrics.md 第 3 节，已冻结）")
    p.add_argument("--title-only-policy", choices=["m1_if_hit", "m1_only", "keep"],
                   default="m1_if_hit", help="T-B7 经 RG3 定的默认策略")
    p.add_argument("--sort", choices=["priority", "support", "score"], default="priority")
    p.add_argument("--limit", type=int, default=0, help="0=全量；>0 按 seed 抽 N 条冒烟")
    p.add_argument("--seed", type=int, default=20261203)
    p.add_argument("--run-id", default=None)
    p.add_argument("--quiet", action="store_true")
    return p


if __name__ == "__main__":
    sys.exit(run(build_parser().parse_args()))
