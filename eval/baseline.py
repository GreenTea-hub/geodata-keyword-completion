# -*- coding: utf-8 -*-
"""基线 0 / 基线 1（契约 T-C5）。

基线 1 = 朴素词频 Top-N，做法固定、不许"优化"：

    1. 对每条记录的 title + description 做归一化（pipeline.common.norm_text）
    2. 按 M3 的切词规则切成 1–2 词的 n-gram，去掉停用词与纯数字
    3. 按语料 TF-IDF 排序，取前 N=5
    4. 输出与 results_full.csv 同列同格式，便于用同一套评测代码

基线 0 = 零填充（n_keywords=0），只在表里占一行，说明"什么都不做"的水位。

**为什么切词要用 M3 那一套**（卡第 5 节）：基线要当"下限水位"，它的分词、停用词、
归一化必须和 M3 同源，否则基线与本方案的差距里混进了分词差异，结论不成立。

  - 归一化：`pipeline.common.norm_text`（已合并，直接 import）
  - 切词/停用词：优先 `pipeline.m3_stat`（iter_runs + STOPWORDS）；
    M3 尚未合并时用本文件内的副本，**逐字复制** m3_stat.py 的常量与 iter_runs，
    并在输出里标注来源，提示"M3 合并后原样重跑"。
  - 与 M3 的唯一差别：M3 取 1–4 元组，基线按卡固定取 1–2 元组。

本脚本**不算 F1**：gold 由 S1 产出，评测统一在 eval/evaluate.py（C6）里做。
它只负责产出预测文件 + 描述性统计（平均词数、空产出条数）。

用法：
    python eval/baseline.py --mode b1 --limit 300 --n 5 --out output/baseline1.csv
    python eval/baseline.py --mode b0 --limit 300 --out output/baseline0.csv
    python eval/baseline.py --mode b1 --scope main --out output/baseline1_full.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import platform
import re
import sqlite3
import subprocess
import sys
import time
from datetime import datetime

DEFAULT_DB = "derived/kw.sqlite"
DEFAULT_SEED = 20261203
EXPECTED_SAMPLES = 300

# B 的模块有两种导入风格：`from pipeline import common`（仓库根在 path）
# 与 m3_stat.py 里的 `from common import ...`（pipeline/ 在 path）。
# 两个目录都挂上，谁先合并都能直接复用，不必改 B 的代码。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "pipeline")):
    if _p not in sys.path:
        sys.path.append(_p)

# --------------------------------------------------------------------------- #
# 归一化：口径唯一来源是 pipeline/common.norm_text（= metrics.md 4.2 + 尾空白压缩）
# --------------------------------------------------------------------------- #
_PUNCT = ".,;:!?\"'()[]{}"


def norm_contract(s: str) -> str:
    """兜底：metrics.md 4.2 逐字实现。common.py 存在时不会走到这里。"""
    s = (s or "").strip().lower()
    s = re.sub(r"\s+", " ", s)
    s = s.strip(_PUNCT)
    return s


def load_common():
    """尝试导入 B 的 pipeline/common.py。不存在时返回 None（不报错）。"""
    try:
        from pipeline import common  # type: ignore
    except Exception:
        return None
    return common


def pick_norm(common):
    fn = getattr(common, "norm_text", None) if common else None
    if callable(fn):
        return fn, "pipeline.common.norm_text"
    return norm_contract, "docs/metrics.md#4.2（内联兜底）"


# --------------------------------------------------------------------------- #
# 切词：与 M3 同源
# --------------------------------------------------------------------------- #
def load_m3():
    """尝试导入 B 的 pipeline/m3_stat.py（T-B3）。未合并时返回 None。"""
    try:
        from pipeline import m3_stat  # type: ignore
    except Exception:
        return None
    return m3_stat


# --- 以下是 pipeline/m3_stat.py 的逐字副本（T-B3，尚未合并进 main）---------- #
# 合并之后 load_m3() 会命中真身，本副本自动失效；两边只要有一边改了，
# 统计输出里的 tokenizer 字段会显示用的是哪一份。
_CARD_STOPWORDS = {"data", "dataset", "datasets", "figure", "figures", "table",
                   "tables", "based", "study", "studies", "using", "result", "results"}
_META_STOPWORDS = {"doi", "http", "https", "www", "url", "csv", "json", "xml", "zip",
                   "pdf", "fig", "figs", "supplementary", "version", "license", "copyright"}
_WORD_RE = re.compile(r"([^\W\d_][\w']*)|([^\w\s])", re.UNICODE)
_HTML_RE = re.compile(r"<[^>]+>")
_ID_RE = re.compile(r"^(?=.*\d.*\d.*\d)[a-z0-9]{12,}$")
_MIN_TOKEN_LEN = 3


def _local_stopwords():
    from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS
    return frozenset(ENGLISH_STOP_WORDS) | _CARD_STOPWORDS | _META_STOPWORDS


def _local_strip_html(text: str) -> str:
    return _HTML_RE.sub(" ", text or "")


def _local_iter_runs(text: str, stopwords):
    """与 m3_stat.iter_runs 逐字一致的切段逻辑：标点与停用词都是段边界。"""
    run: list[str] = []
    for m in _WORD_RE.finditer(text.lower()):
        if m.group(1):
            tok = m.group(1)
            if tok in stopwords or _ID_RE.match(tok) or len(tok) < _MIN_TOKEN_LEN:
                if run:
                    yield run
                    run = []
            else:
                run.append(tok)
        else:
            if run:
                yield run
                run = []
    if run:
        yield run


def make_tokenizer(m3):
    """返回 (iter_runs, strip_html, source)。

    iter_runs(text) -> 逐段产出词列表；停用词表在内部固定。
    """
    if m3 is not None and hasattr(m3, "iter_runs") and hasattr(m3, "strip_html"):
        return m3.iter_runs, m3.strip_html, "pipeline.m3_stat（M3 已合并）"
    stopwords = _local_stopwords()
    return (lambda text: _local_iter_runs(text, stopwords)), _local_strip_html, \
        "eval/baseline.py 内置副本（与 m3_stat.py 逐字一致；M3 合并后重跑）"


def make_analyzer(iter_runs, max_n: int):
    """sklearn 自定义 analyzer：段内取 1–max_n 元组（基线 max_n=2）。"""
    def analyzer(text: str):
        for run in iter_runs(text):
            n = len(run)
            for i in range(n):
                for k in range(1, max_n + 1):
                    if i + k <= n:
                        yield " ".join(run[i:i + k])
    return analyzer


# --------------------------------------------------------------------------- #
# 取记录
# --------------------------------------------------------------------------- #
def load_records(con: sqlite3.Connection, scope: str, limit: int):
    if scope == "sample":
        sql = (
            "SELECT r.record_id, r.title, r.description, r.has_description, "
            "       r.source_adapter, r.data_type "
            "FROM sample_list s JOIN records r ON r.record_id = s.record_id "
            "ORDER BY s.seq"
        )
    else:  # main：7,163 条主口径，定义见 docs/metrics.md 2.1
        sql = (
            "SELECT record_id, title, description, has_description, "
            "       source_adapter, data_type "
            "FROM records WHERE is_deleted = 0 AND n_keywords = 0 "
            "ORDER BY record_id"
        )
    rows = con.execute(sql).fetchall()
    if limit and limit > 0:
        rows = rows[:limit]
    return rows


# --------------------------------------------------------------------------- #
# 基线 1：朴素 TF-IDF Top-N
# --------------------------------------------------------------------------- #
def predict_b1(rows, n: int, norm, iter_runs, strip_html, tokenizer_src, max_n: int):
    """返回 [(record_id, [kw, ...]), ...] 与诊断信息。"""
    from sklearn.feature_extraction.text import TfidfVectorizer

    docs = [norm(f"{strip_html(r['title'])} \n {strip_html(r['description'])}") for r in rows]
    vec = TfidfVectorizer(analyzer=make_analyzer(iter_runs, max_n))
    X = vec.fit_transform(docs)
    names = vec.get_feature_names_out()

    out = []
    for i, r in enumerate(rows):
        row = X.getrow(i)
        pairs = list(zip(row.indices.tolist(), row.data.tolist()))
        # 同分时按词面升序：换机重跑顺序必须一致，否则 Top-N 不可复现
        pairs.sort(key=lambda p: (-p[1], names[p[0]]))
        out.append((r["record_id"], [names[j] for j, _ in pairs[:n]]))
    return out, {
        "vectorizer": "sklearn.TfidfVectorizer(analyzer=m3 同源切词)",
        "tokenizer": tokenizer_src,
        "ngram": f"1-{max_n}",
        "vocab_size": int(len(names)),
    }


# --------------------------------------------------------------------------- #
# 输出
# --------------------------------------------------------------------------- #
def write_csv(path: str, preds, mode: str) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    method = "B1" if mode == "b1" else "B0"
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        # 与任务卡规定的 results_full.csv 同列
        w.writerow(["record_id", "n_keywords", "keywords_final", "source_methods"])
        for rid, kws in preds:
            w.writerow([
                rid,
                len(kws),
                json.dumps(kws, ensure_ascii=False),
                json.dumps({k: [method] for k in kws}, ensure_ascii=False),
            ])


def git_commit() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        ).stdout.strip() or "unknown"
    except Exception:
        return "unknown"


def record_run(con: sqlite3.Connection, run_id: str, argv: str, seed: int,
               started: str, finished: str, note: str) -> None:
    try:
        con.execute(
            "INSERT INTO runs (run_id, script, argv, git_commit, seed, started_at, finished_at, note) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (run_id, "eval/baseline.py", argv, git_commit(), seed, started, finished, note),
        )
        con.commit()
    except sqlite3.Error as e:      # runs 表缺失或只读时不阻断出数
        print(f"[warn] 未能写入 runs 表（{e}），数字仍可用但少一条运行日志", flush=True)


def summarize(preds, info: dict) -> dict:
    counts = [len(k) for _, k in preds]
    all_terms = [k for _, kws in preds for k in kws]
    hist: dict[str, int] = {}
    for c in counts:
        hist[str(c)] = hist.get(str(c), 0) + 1
    return {
        "n_records": len(preds),
        "avg_keywords": round(sum(counts) / len(counts), 3) if counts else 0.0,
        "empty_records": sum(1 for c in counts if c == 0),
        "min_keywords": min(counts) if counts else 0,
        "max_keywords": max(counts) if counts else 0,
        "distinct_terms": len(set(all_terms)),
        "total_terms": len(all_terms),
        "n_keywords_hist": dict(sorted(hist.items(), key=lambda kv: int(kv[0]))),
        **info,
    }


def print_summary(stats: dict) -> None:
    print("")
    print("=" * 68)
    print(f"mode={stats['mode']}  scope={stats['scope']}  n={stats['n']}  "
          f"记录数={stats['n_records']}")
    print(f"平均每条产出 {stats['avg_keywords']} 个词；空产出 {stats['empty_records']} 条 "
          f"（{stats['empty_records'] / max(stats['n_records'], 1):.1%}）")
    print(f"关键词总数 {stats['total_terms']}，去重 {stats['distinct_terms']}；"
          f"单条区间 [{stats['min_keywords']}, {stats['max_keywords']}]")
    print(f"n_keywords 分布 {stats['n_keywords_hist']}")
    print(f"归一化来源 {stats['norm_source']}")
    print(f"切词来源 {stats.get('tokenizer', 'none')}；n-gram {stats.get('ngram', '-')}")
    print(f"输出 {stats['out']}（{stats['n_records']} 行 + 表头）")
    print("=" * 68)
    print("注：本脚本不产出 F1。gold 由 S1 标注产出，评测统一在 eval/evaluate.py（C6）做。")


def main() -> None:
    ap = argparse.ArgumentParser(description="基线 0 / 基线 1（T-C5）")
    ap.add_argument("--mode", choices=("b0", "b1"), required=True)
    ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--scope", choices=("sample", "main"), default="sample",
                    help="sample=300 条金标抽样（默认，与评测同集）；main=7,163 条主口径")
    ap.add_argument("--limit", type=int, default=0, help="只跑前 N 条（0=全部），开发用")
    ap.add_argument("--n", type=int, default=5, help="每条取前 N 个词，契约 N=5")
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED, help="算法确定性，仅记录用")
    ap.add_argument("--out", required=True, help="输出 CSV 路径")
    ap.add_argument("--stats-out", default=None, help="统计 JSON，默认 <out>.stats.json")
    a = ap.parse_args()

    if a.n <= 0:
        sys.exit("[fail] --n 必须为正整数")
    if not os.path.exists(a.db):
        sys.exit(f"[fail] 找不到派生库 {a.db}\n       python scripts/fetch_data.py && python db/snapshot.py")

    t0 = time.time()
    started = datetime.now().isoformat(timespec="seconds")
    con = sqlite3.connect(a.db)
    con.row_factory = sqlite3.Row

    rows = load_records(con, a.scope, a.limit)
    if not rows:
        sys.exit("[fail] 取不到记录：检查 --scope / derived 库")

    if a.mode == "b0":
        preds = [(r["record_id"], []) for r in rows]
        info = {"vectorizer": "none（零填充）", "tokenizer": "none（零填充）",
                "ngram": "-", "norm_source": "none（零填充）"}
    else:
        common = load_common()
        norm, norm_src = pick_norm(common)
        if norm_src.startswith("docs/"):
            print("[warn] 没有 pipeline/common.py 的 norm_text：退回 metrics.md 4.2 内联实现。"
                  "B1 合并后必须重跑。", flush=True)
        m3 = load_m3()
        iter_runs, strip_html, tok_src = make_tokenizer(m3)
        if m3 is None:
            print("[warn] pipeline/m3_stat.py 未合并：切词用本文件内的逐字副本"
                  "（停用词/段边界与 M3 相同）。M3 合并后请原样重跑。", flush=True)
        preds, info = predict_b1(rows, a.n, norm, iter_runs, strip_html, tok_src, max_n=2)
        info["norm_source"] = norm_src

    write_csv(a.out, preds, a.mode)
    finished = datetime.now().isoformat(timespec="seconds")
    elapsed = round(time.time() - t0, 2)

    stats = summarize(preds, {
        **info,
        "mode": a.mode,
        "scope": a.scope,
        "limit": a.limit,
        "n": a.n,
        "seed": a.seed,
        "db": a.db,
        "out": a.out,
        "started_at": started,
        "elapsed_sec": elapsed,
        "python": platform.python_version(),
        "argv": " ".join(sys.argv),
    })

    stats_path = a.stats_out or re.sub(r"\.csv$", "", a.out) + ".stats.json"
    os.makedirs(os.path.dirname(stats_path) or ".", exist_ok=True)
    with open(stats_path, "w", encoding="utf-8") as f:
        json.dump(stats, f, ensure_ascii=False, indent=2)

    run_id = f"{datetime.now():%Y%m%dT%H%M%S}_baseline_{a.mode}"
    record_run(con, run_id, " ".join(sys.argv[1:]), a.seed, started, finished,
               f"{a.mode} scope={a.scope} n={a.n} records={len(preds)}")
    con.close()

    print_summary(stats)
    print(f"[ok] {elapsed}s，统计写入 {stats_path}，运行日志 runs.run_id={run_id}")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
