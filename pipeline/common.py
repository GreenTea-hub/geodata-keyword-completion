# -*- coding: utf-8 -*-
"""B 角色公共骨架（任务卡 T-B1）。

四个模块（M1/M3/M2/merge）都要做同样四件事：读记录、算分归一化、写 JSONL、
生成 run_id。抽到这里，避免每个模块各写一遍导致归一化口径分叉——
口径一分叉，消融实验的数字就不可比。

本文件只做 IO 与口径统一，**不含任何候选生成逻辑**（那是 T-B2/T-B3/T-B6 的事）。

对外 6 个函数（签名固定，见 tasks/T-B1.md 第 5 节）：
    iter_records(limit, active_only) -> Iterator[dict]
    norm_text(s) -> str                       # 与 docs/metrics.md 4.2 逐字一致
    normalize_scores(scores) -> list[float]   # 单条记录内 min-max
    new_run_id(script) -> str                 # 同时往 runs 表写一行
    write_jsonl(path, rows) -> int
    load_gcmd(path) -> dict

自检：
    python pipeline/common.py --selftest
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Iterable, Iterator

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "derived" / "kw.sqlite"
FIXTURE_PATH = ROOT / "data" / "fixture_50.json"
GCMD_PATH = ROOT / "assets" / "gcmd.json"


# --------------------------------------------------------------------------- #
# 1. 读记录
# --------------------------------------------------------------------------- #
def _db_available() -> bool:
    return DB_PATH.exists()


def _connect_readonly() -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _iter_from_db(limit: int | None, active_only: bool) -> Iterator[dict]:
    conn = _connect_readonly()
    try:
        sql = "SELECT * FROM records"
        if active_only:
            sql += " WHERE is_deleted = 0"
        sql += " ORDER BY record_id"
        if limit:
            sql += f" LIMIT {int(limit)}"
        for row in conn.execute(sql):
            yield dict(row)
    finally:
        conn.close()


def _iter_from_fixture(limit: int | None, active_only: bool) -> Iterator[dict]:
    with open(FIXTURE_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)
    records = data.get("records", []) if isinstance(data, dict) else data
    n = 0
    for rec in records:
        if active_only and int(rec.get("is_deleted") or 0) == 1:
            continue
        yield rec
        n += 1
        if limit and n >= limit:
            return


def iter_records(limit: int | None = None, active_only: bool = True) -> Iterator[dict]:
    """优先读 derived/kw.sqlite 的 records；库不存在时回落到 data/fixture_50.json。

    active_only=True 时过滤 is_deleted=1。排序固定为 record_id，
    保证同样的 --limit 每次取到同一批记录（可复现）。
    """
    if _db_available():
        yield from _iter_from_db(limit, active_only)
    else:
        yield from _iter_from_fixture(limit, active_only)


def record_keywords(rec: dict) -> list[str]:
    """解析 keywords_raw（JSON 字符串）为列表；坏数据返回空列表，不抛异常。"""
    raw = rec.get("keywords_raw")
    if not raw:
        return []
    if isinstance(raw, list):
        return [str(x) for x in raw]
    try:
        val = json.loads(raw)
    except (TypeError, ValueError):
        return []
    return [str(x) for x in val] if isinstance(val, list) else []


# --------------------------------------------------------------------------- #
# 2. 归一化（唯一口径）
# --------------------------------------------------------------------------- #
def norm_text(s: str) -> str:
    """与 docs/metrics.md 4.2 节一致：小写、压空白、去首尾标点。

    在 4.2 之后**补一次空白压缩**（2026-12-03 B 决定）：4.2 原文只 strip 一次标点，
    于是 "sea ice ." 会留下尾空格 "sea ice "。补这一次 strip 后两边都干净。
    ⚠️ 这一条与 4.2 的逐字实现有偏差，**eval 侧必须同步**，否则 F1 会对不上；
    已提请 A 确认（RG3），确认后回写 metrics.md。
    保留词内部的 `-` 与 `/`（SEA-ICE 与 SEA ICE 在评测层视为不同词）。
    """
    s = s.strip().lower()
    s = re.sub(r"\s+", " ", s)
    s = s.strip(".,;:!?\"'()[]{}")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def normalize_scores(scores: list[float]) -> list[float]:
    """单条记录内 min-max 归一到 [0,1]；全部同分时统一给 1.0。"""
    if not scores:
        return []
    lo, hi = min(scores), max(scores)
    if hi - lo < 1e-9:
        return [1.0 for _ in scores]
    return [(s - lo) / (hi - lo) for s in scores]


# --------------------------------------------------------------------------- #
# 3. run_id 与 runs 表
# --------------------------------------------------------------------------- #
def git_commit() -> str:
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                             capture_output=True, text=True, encoding="utf-8")
        return out.stdout.strip() or "unknown"
    except Exception:
        return "unknown"


def _insert_run(run_id: str, script: str) -> None:
    """往 runs 表写一行；库不存在时静默跳过（fixture 开发模式）。"""
    if not _db_available():
        return
    conn = sqlite3.connect(str(DB_PATH))
    try:
        conn.execute(
            "INSERT INTO runs (run_id, script, argv, git_commit, seed, started_at, finished_at, note)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (run_id, script, json.dumps(sys.argv[1:], ensure_ascii=False),
             git_commit(), None, datetime.now().isoformat(timespec="seconds"), None,
             "db"),
        )
        conn.commit()
    finally:
        conn.close()


def _new_run_id(script: str, register: bool) -> str:
    """形如 20261203T101500_m1_vocab；register=True 时往 runs 表写一行。

    同秒重复（或自检反复跑）时加 _2/_3 后缀，避免主键冲突。
    """
    base = f"{datetime.now():%Y%m%dT%H%M%S}_{script}"
    run_id, i = base, 1
    if _db_available():
        conn = sqlite3.connect(str(DB_PATH))
        try:
            while conn.execute("SELECT 1 FROM runs WHERE run_id = ?", (run_id,)).fetchone():
                i += 1
                run_id = f"{base}_{i}"
        finally:
            conn.close()
    if register:
        _insert_run(run_id, script)
    return run_id


def new_run_id(script: str) -> str:
    """对外签名固定为 new_run_id(script)；内部实现见 _new_run_id。"""
    return _new_run_id(script, register=True)


def finish_run(run_id: str, note: str | None = None) -> None:
    """收尾：填 finished_at（可选 note）。失败不抛，避免影响主流程。"""
    if not _db_available():
        return
    try:
        conn = sqlite3.connect(str(DB_PATH))
        try:
            conn.execute("UPDATE runs SET finished_at = ?, note = coalesce(?, note)"
                         " WHERE run_id = ?",
                         (datetime.now().isoformat(timespec="seconds"), note, run_id))
            conn.commit()
        finally:
            conn.close()
    except sqlite3.Error:
        pass


# --------------------------------------------------------------------------- #
# 4. 写 JSONL
# --------------------------------------------------------------------------- #
REQUIRED_FIELDS = ("record_id", "method", "keyword", "score", "evidence")


def write_jsonl(path: str | Path, rows: Iterable[dict]) -> int:
    """写 JSONL（UTF-8、LF），返回行数。缺必需字段直接报错，不静默跳过。"""
    path = Path(path)
    if not path.is_absolute():
        path = ROOT / path
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for row in rows:
            missing = [k for k in REQUIRED_FIELDS if k not in row]
            if missing:
                raise ValueError(f"第 {n + 1} 行缺少字段 {missing}")
            f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
            n += 1
    return n


# --------------------------------------------------------------------------- #
# 5. 读 GCMD 词表
# --------------------------------------------------------------------------- #
def load_gcmd(path: str | Path = GCMD_PATH) -> dict:
    """返回 {"terms": [...], "by_name": {...}, "synonyms": [...]}，by_name 的 key 是小写。"""
    path = Path(path)
    if not path.is_absolute():
        path = ROOT / path
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    data.setdefault("terms", [])
    data.setdefault("by_name", {})
    data.setdefault("synonyms", [])
    return data


# --------------------------------------------------------------------------- #
# 6. 自检
# --------------------------------------------------------------------------- #
def selftest() -> int:
    print(f"派生库：{'有 ' + str(DB_PATH) if _db_available() else '无（回落 fixture）'}")

    if _db_available():
        total = sum(1 for _ in iter_records(active_only=False))
        active = sum(1 for _ in iter_records(active_only=True))
        print(f"records 全量 {total} 条｜active_only=True {active} 条")
    else:
        all_recs = list(iter_records(active_only=False))
        act_recs = list(iter_records(active_only=True))
        print(f"fixture 全量 {len(all_recs)} 条｜active_only=True {len(act_recs)} 条")

    first = next(iter_records(limit=1))
    print(f"首条 record_id = {first['record_id']}")
    print(f"首条 title     = {(first.get('title') or '')[:70]}")

    t = norm_text("  Sea  ICE. ")
    print(f'norm_text("  Sea  ICE. ") = {t!r}', "✅" if t == "sea ice" else "❌ 与 metrics.md 4.2 不一致")
    t2 = norm_text("sea ice .")
    print(f'norm_text("sea ice .")  = {t2!r}', "✅" if t2 == "sea ice" else "❌ 尾空格没压掉")

    scores = normalize_scores([3.0, 1.0, 2.0])
    ok = all(0.0 <= s <= 1.0 for s in scores)
    print(f"normalize_scores([3,1,2]) = {scores} 范围合法={'✅' if ok else '❌'}")
    print(f"normalize_scores([5,5])   = {normalize_scores([5.0, 5.0])}（全同分应为 1.0）")

    rid = _new_run_id("selftest", register=False)   # 自检不写 runs 表
    print(f"run_id 样例 = {rid}（自检不写库）")

    g = load_gcmd()
    print(f"gcmd：terms={len(g['terms'])}｜by_name={len(g['by_name'])}｜synonyms={len(g['synonyms'])}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="B 角色公共骨架自检（T-B1）")
    p.add_argument("--selftest", action="store_true", help="跑自检并打印")
    args = p.parse_args(argv)
    if not args.selftest:
        p.print_help()
        return 0
    return selftest()


if __name__ == "__main__":
    sys.exit(main())
