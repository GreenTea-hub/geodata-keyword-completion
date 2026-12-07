# -*- coding: utf-8 -*-
"""合并去重 + 入库（任务卡 T-B4）。

做什么
------
把 M1 / M2 / M3 / M4 各自输出的 JSONL 合成一张 `candidates_mapped`：

1. 分组键 = (record_id, norm_text(keyword))——同一个词的两种写法合成一行
2. best_score = max(各路 score)，**不求和**（求和会让"多路弱命中"压过"一路强命中"）
3. methods = 来源方法的固定顺序 ["M1","M2","M3","M4"]，**不按分数排**
   （消融要按 method 过滤后重跑，顺序不固定会让两次 Top-5 不同）
4. 查 mapping：命中填 keyword_gcmd + mapped=1，否则 mapped=0 但**行必须保留**
5. 按 (-best_score, method_rank, -support, keyword) 排序，截断到 N=5
   - `support` 只由 M2 提供（=Top-K 邻居里给出该词的不同邻居数），其他路记 0，
     合并时取各路最大值。它**只在同一方法内部**起作用（打破 M2 的高分平台）。
   - `method_rank` = M1 < M2 < M3 < M4。依据 annotation-guide 第 6 节
     "先想受控词，实在没有才用自由词"：M1 命中即受控词、M3 是自由词，
     同分时受控词在前是有依据的，不是为了指标好看。
   - **不能只用 support 跨方法排序**：support 只有 M2 有，跨方法比等于
     "M2 必胜"。实测纯 support 排序会把映射率从 17.8% 压到 12.7%
     （M1 行数腰斩），所以必须带 method_rank 作为前一维。
   - RG3 已批准（2026-12-03）；`--sort score` / `--sort support` 保留旧口径供消融。
6. 写库，用 run_id 区分运行

仅标题层策略（T-B7 的决定，RG3 授权跨卡修改本文件）
-----------------------------------------------------
主口径 7,163 条里有 3,666 条连描述都没有。这一层没有上下文，
M2 搬来的词常与主题无关（实测抽样：脊椎动物标本馆 → frieze / Sculpture / CAPEX），
M3 则是把标题自己切碎还回去。默认策略 `m1_if_hit`：

  - 该层**有 M1 候选**的记录 → 只放行 M1，丢掉 M2/M3（去掉被淹没的噪声）
  - 该层**没有 M1 候选**的记录 → 三路都留（不制造零候选，保住覆盖）

另两个值供对照：`m1_only`（一律只放 M1，会让 3,045 条记录零候选）、
`keep`（三路全参与，B7 之前的行为）。三档实测见 review-log 的 RG3 记录。

两条与 schema 有关的现实约束（已写进 RG2 请求）
------------------------------------------------
a) `candidates_mapped` 的唯一键是 (record_id, keyword_raw)，**不含 run_id**。
   所以它只能存"每个词的最新状态"，不是按 run 追加的历史表。
   本脚本的语义：本次涉及的记录，先清掉这些记录在表里的旧行，再写新结果
   （否则同一记录会超过 5 行，违反本卡"每条记录最多 5 行"的验收）。
   要保留每次 run 的完整快照，需要 C 把 run_id 加进唯一键（RG3）。
b) `mapping` 表当前是空的（snapshot.py 不载入 mapping.csv）。
   此时回落到 `assets/mapping.csv` 只读查找，并打印警告；
   表里有数据时优先用表，行为不变。

用法
----
    python pipeline/merge.py --inputs output/m1.jsonl output/m3.jsonl \
                             --db derived/kw.sqlite --topn 5 --run-id <run_id>
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sqlite3
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from common import ROOT, new_run_id, norm_text

METHOD_ORDER = ("M1", "M2", "M3", "M4")
DEFAULT_MAPPING = ROOT / "assets" / "mapping.csv"


# --------------------------------------------------------------------------- #
# 读入与合并
# --------------------------------------------------------------------------- #
def load_jsonl(path: Path) -> list[dict]:
    rows = []
    with open(path, "r", encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as e:
                raise ValueError(f"{path}:{line_no} 不是合法 JSON：{e}") from e
            method = row.get("method")
            if method not in METHOD_ORDER:
                raise ValueError(f"{path}:{line_no} method={method!r} 不在 {METHOD_ORDER}")
            for key in ("record_id", "keyword", "score"):
                if key not in row:
                    raise ValueError(f"{path}:{line_no} 缺字段 {key}")
            rows.append(row)
    return rows


def merge_rows(rows: list[dict], topn: int, sort_mode: str = "priority") -> list[dict]:
    """按 (record_id, norm_text(keyword)) 合并，返回每记录不超过 topn 行。

    sort_mode="priority"：(-best_score, method_rank, -support, keyword)，RG3 口径（默认）
    sort_mode="support" ：(-best_score, -support, keyword)，无方法优先级，消融对照
    sort_mode="score"   ：(-best_score, keyword)，RG3 之前的旧口径，消融对照
    """
    groups: dict[tuple[str, str], dict] = {}
    for r in rows:
        rid = r["record_id"]
        raw = str(r["keyword"]).strip()
        if not raw:
            continue
        # support 只有 M2 会给（evidence.support），其余方法按 0 计
        sup = int((r.get("evidence") or {}).get("support") or 0)
        key = (rid, norm_text(raw))
        g = groups.get(key)
        if g is None:
            groups[key] = {
                "record_id": rid, "norm": norm_text(raw), "keyword_raw": raw,
                "best_score": float(r["score"]),
                "support": sup,
                "methods": {r["method"]},
                "_best_method": r["method"],
            }
            continue
        g["methods"].add(r["method"])
        g["support"] = max(g["support"], sup)     # 各路取最大，不累加
        score = float(r["score"])
        if score > g["best_score"] + 1e-12:
            g["best_score"] = score
            g["keyword_raw"] = raw          # 原文取最高分那一路的写法
            g["_best_method"] = r["method"]
        elif abs(score - g["best_score"]) <= 1e-12:
            # 同分：按固定方法顺序取写法，保证两次运行结果一致
            if METHOD_ORDER.index(r["method"]) < METHOD_ORDER.index(g["_best_method"]):
                g["keyword_raw"] = raw
                g["_best_method"] = r["method"]

    by_record: dict[str, list[dict]] = defaultdict(list)
    for g in groups.values():
        by_record[g["record_id"]].append(g)

    out: list[dict] = []
    method_rank = {m: i for i, m in enumerate(METHOD_ORDER)}
    for rid, items in by_record.items():
        if sort_mode == "score":
            # 旧口径：分数降序 + 词原文升序（第二键保证稳定）
            items.sort(key=lambda x: (-round(x["best_score"], 6), x["keyword_raw"]))
        elif sort_mode == "support":
            # 消融口径：support 跨方法比较（support 只有 M2 有，等于 M2 必胜）
            items.sort(key=lambda x: (-round(x["best_score"], 6), -x["support"],
                                      x["keyword_raw"]))
        else:
            # RG3 口径：分数 → 方法优先级（受控词优先）→ 同方法内多邻居共识 → 词原文
            items.sort(key=lambda x: (-round(x["best_score"], 6),
                                      method_rank[x["_best_method"]],
                                      -x["support"], x["keyword_raw"]))
        for g in items[:topn]:
            out.append({
                "record_id": rid,
                "keyword_raw": g["keyword_raw"],
                "best_score": round(g["best_score"], 6),
                "support": g["support"],
                "methods": [m for m in METHOD_ORDER if m in g["methods"]],
            })
    out.sort(key=lambda x: (x["record_id"], -x["best_score"], x["keyword_raw"]))
    return out


# --------------------------------------------------------------------------- #
# 映射
# --------------------------------------------------------------------------- #
def load_mapping(conn: sqlite3.Connection, csv_path: Path) -> tuple[dict[str, tuple[str, str, str]], str]:
    """返回 ({norm_free: (gcmd, level, path)}, 来源说明)。表优先，空则读 CSV。"""
    rows = conn.execute("SELECT free_keyword, gcmd_term, gcmd_level, gcmd_path FROM mapping").fetchall()
    if rows:
        return {norm_text(k): (g, lv, p) for k, g, lv, p in rows}, f"mapping 表（{len(rows)} 条）"

    table: dict[str, tuple[str, str, str]] = {}
    with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            key = norm_text(row["free_keyword"])
            if key:
                table[key] = (row["gcmd_term"], row["gcmd_level"], row["gcmd_path"])
    return table, f"{csv_path.name}（{len(table)} 条，mapping 表为空时的回落）"


# --------------------------------------------------------------------------- #
# 入库
# --------------------------------------------------------------------------- #
def write_db(db: Path, merged: list[dict], mapping: dict, run_id: str,
             run_note: str | None = None) -> dict:
    conn = sqlite3.connect(str(db))
    conn.execute("PRAGMA foreign_keys = ON")
    stats = {"deleted": 0, "inserted": 0, "mapped": 0}
    try:
        with conn:                                  # 单事务：失败不留半截数据
            rids = sorted({m["record_id"] for m in merged})
            for i in range(0, len(rids), 400):      # 分批删，避开 SQL 变量上限
                chunk = rids[i:i + 400]
                q = ",".join("?" * len(chunk))
                stats["deleted"] += conn.execute(
                    f"DELETE FROM candidates_mapped WHERE record_id IN ({q})", chunk
                ).rowcount
            conn.execute("DELETE FROM candidates_mapped WHERE run_id = ?", (run_id,))

            payload = []
            for m in merged:
                hit = mapping.get(norm_text(m["keyword_raw"]))
                gcmd = hit[0] if hit else None
                payload.append((
                    m["record_id"], m["keyword_raw"], gcmd, 1 if hit else 0,
                    m["best_score"], json.dumps(m["methods"]), run_id,
                ))
                stats["mapped"] += 1 if hit else 0
            conn.executemany(
                "INSERT INTO candidates_mapped"
                " (record_id, keyword_raw, keyword_gcmd, mapped, best_score, methods, run_id)"
                " VALUES (?,?,?,?,?,?,?)", payload)
            stats["inserted"] = len(payload)

        # 把本次 run 的"口径指纹"落到 runs.note：
        # 映射表换了 / 排序换了 / 分层策略换了，都能在这里看出来，
        # 不用去翻 PR 描述才知道 mapped_rate 为什么变。
        if run_note:
            try:
                conn.execute(
                    "INSERT OR IGNORE INTO runs (run_id, script, started_at, note)"
                    " VALUES (?,?,?,?)",
                    (run_id, "merge", datetime.now().isoformat(timespec="seconds"), run_note))
                conn.execute("UPDATE runs SET note = ?,"
                             " finished_at = coalesce(finished_at, ?) WHERE run_id = ?",
                             (run_note, datetime.now().isoformat(timespec="seconds"), run_id))
                conn.commit()
            except sqlite3.Error as e:
                # 记不到 note 不该让主流程失败（老快照可能没有 runs 表）
                print(f"  [warn] runs.note 写入失败：{e}", file=sys.stderr)
    finally:
        conn.close()
    return stats


def mapping_fingerprint(mapping: dict[str, tuple[str, str, str]]) -> str:
    """映射表的指纹：对 (归一词, 受控词) 排序后取 sha256 前 12 位。

    为什么要有它：映射表更新会让 mapped / mapped_rate 凭空上涨，
    而产出表里没有任何字段能说明"这次用的是哪版映射表"。
    把指纹写进 runs.note，任何人回看一次 run 都能判断数字能不能直接对比。
    """
    h = hashlib.sha256()
    for k in sorted(mapping):
        h.update(k.encode("utf-8"))
        h.update(b"\x00")
        h.update(str(mapping[k][0]).encode("utf-8"))
        h.update(b"\x01")
    return h.hexdigest()[:12]


def load_title_only_ids(conn: sqlite3.Connection) -> set[str]:
    """主口径里"连描述都没有"的那一层（与 title_only.py 的 is_title_only 同定义）。

    语料来自 records 表：未删除、无关键词、无描述。共 3,666 条。
    """
    return {r[0] for r in conn.execute(
        "SELECT record_id FROM records"
        " WHERE is_deleted = 0 AND n_keywords = 0 AND has_description = 0")}


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def run(args: argparse.Namespace) -> int:
    inputs = [Path(p) for p in args.inputs]
    for p in inputs:
        if not p.exists():
            print(f"输入不存在：{p}", file=sys.stderr)
            return 2

    rows: list[dict] = []
    per_file = {}
    for p in inputs:
        part = load_jsonl(p)
        per_file[p.name] = len(part)
        rows.extend(part)
    if not rows:
        print("输入为空", file=sys.stderr)
        return 2

    run_id = args.run_id or new_run_id("merge")

    db = Path(args.db)
    conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        mapping, mapping_src = load_mapping(conn, Path(args.mapping_csv))
        title_only_ids = load_title_only_ids(conn) if db.exists() else set()
    finally:
        conn.close()

    # 仅标题层策略（T-B7 的决定，RG3 授权跨卡修改 merge）：
    # 这一层没有描述，M2/M3 的候选基本不可信（实测 1,481 条记录的 Top-5 全是 M2，
    # 而抽样里 M2 搬来的词常与主题无关），因此该层只放行 M1。
    dropped_stratum = {"rows": 0, "records": set()}
    if args.title_only_policy != "keep" and title_only_ids:
        # m1_only   ：该层一律只放行 M1（没有 M1 的记录将零候选）
        # m1_if_hit ：该层若有 M1 候选才只放行 M1；没有 M1 的记录保留三路（保覆盖）
        m1_hit = {r["record_id"] for r in rows if r["method"] == "M1"}
        kept = []
        for r in rows:
            if r["record_id"] in title_only_ids and r["method"] != "M1":
                if args.title_only_policy == "m1_only" or r["record_id"] in m1_hit:
                    dropped_stratum["rows"] += 1
                    dropped_stratum["records"].add(r["record_id"])
                    continue
            kept.append(r)
        rows = kept
        if not rows:
            print("过滤后输入为空", file=sys.stderr)
            return 2

    merged = merge_rows(rows, args.topn, sort_mode=args.sort)

    # 口径指纹：mapping 换了会直接改变 mapped_rate，必须能被回看
    mp_fp = mapping_fingerprint(mapping)
    # "mapping 表（N 条）"= 来自库表；"mapping.csv（…回落）"= 来自 CSV
    mp_name = "mapping_table" if mapping_src.startswith("mapping 表") \
        else Path(args.mapping_csv).name
    note = (f"mapping={mp_name} keys={len(mapping)} fp={mp_fp}"
            f"; sort={args.sort}; title_only={args.title_only_policy}"
            f"; inputs=" + ",".join(f"{k}:{v}" for k, v in sorted(per_file.items())))
    stats = write_db(db, merged, mapping, run_id, run_note=note)

    records = {m["record_id"] for m in merged}
    per_rec = defaultdict(int)
    for m in merged:
        per_rec[m["record_id"]] += 1
    n_multi = sum(1 for m in merged if len(m["methods"]) > 1)

    if not args.quiet:
        print(f"合并完成：{len(rows)} 行输入 -> {stats['inserted']} 行入库")
        print(f"  输入：{', '.join(f'{k}={v}' for k, v in per_file.items())}")
        print(f"  记录 {len(records)} 条；每记录最多 {max(per_rec.values())} 行"
              f"（topn={args.topn}，排序={args.sort}）")
        print(f"  进入 Top-{args.topn} 的行里 support>0 有 "
              f"{sum(1 for m in merged if m['support'] > 0)} 行（M2 多邻居共识）")
        print(f"  多路共同命中的词 {n_multi} 行；覆盖 {len(mapping)} 条映射（{mapping_src}）")
        print(f"  mapped=1 {stats['mapped']} 行（{stats['mapped'] / max(stats['inserted'], 1):.1%}），"
              f"mapped=0 {stats['inserted'] - stats['mapped']} 行")
        if args.title_only_policy == "keep":
            print("  仅标题层策略=keep：M1/M2/M3 全部参与该层")
        else:
            print(f"  仅标题层策略={args.title_only_policy}：丢弃该层非 M1 候选 "
                  f"{dropped_stratum['rows']} 行（涉及 {len(dropped_stratum['records'])} 条记录）")
        print(f"  入库前清掉同记录旧行 {stats['deleted']} 行（schema 唯一键不含 run_id，见表说明）")
        print(f"  映射表 {mapping_src}｜按键 {len(mapping)} 个｜指纹 {mp_fp}")
        print(f"  run_id = {run_id}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="合并去重 + 入库（T-B4）")
    p.add_argument("--inputs", nargs="+", required=True, help="M1/M3 的 JSONL，可只给一路")
    p.add_argument("--db", default=str(ROOT / "derived" / "kw.sqlite"))
    p.add_argument("--topn", type=int, default=5, help="每记录保留的候选数（N=5，metrics.md 第 3 节）")
    p.add_argument("--title-only-policy", choices=["m1_if_hit", "m1_only", "keep"],
                   default="m1_if_hit",
                   help="仅标题层（3,666 条，无描述）的候选来源："
                        "m1_only=只放行 M1；m1_if_hit=有 M1 才只放行 M1，否则三路都留；"
                        "keep=三路全参与（旧行为）")
    p.add_argument("--sort", choices=["priority", "support", "score"], default="priority",
                   help="priority=(-score,方法优先级,-support,kw)，RG3 口径（默认）；"
                        "support=(-score,-support,kw)，无方法优先级；"
                        "score=(-score,kw)，RG3 之前的口径。后两个只供消融")
    p.add_argument("--run-id", default=None, help="不传则自动生成并写 runs 表")
    p.add_argument("--mapping-csv", default=str(DEFAULT_MAPPING))
    p.add_argument("--quiet", action="store_true")
    return p


if __name__ == "__main__":
    sys.exit(run(build_parser().parse_args()))
