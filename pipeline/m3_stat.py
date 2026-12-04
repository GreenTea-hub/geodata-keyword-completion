# -*- coding: utf-8 -*-
"""M3 · 统计提取：TF-IDF 抽关键短语，输出**自由词**（任务卡 T-B3）。

定位（卡第 3 节）：M1 只能认出词表里的词，M3 补召回；代价是精确率低，
所以分数归一化后在 merge 里靠后。**M3 是兜底，不是主力。**

做法
----
1. 候选短语：1–4 个词的 n 元组；**用停用词和标点切段**，短语不跨段
   （"ice in the sea" 只会产出 ice / sea，不会产出 "ice sea" 这种假短语）
2. 打分：TF-IDF，语料 = 全库 title + description（无库时回落 fixture 50 条，
   此时每行标 `"corpus":"fixture50"`，分数不可与全量口径混用）
3. 归一化：单条记录内 min-max 到 [0,1]（common.normalize_scores）
4. `doc_freq`：该短语在全库多少条记录中出现，用来人工判断是不是泛词
5. 去 HTML 标签只在内存里做，不改原文、不写库

词表与停用词
------------
停用词 = sklearn 的 ENGLISH_STOP_WORDS + 卡第 5 节点名的 8 个
（data / dataset / figure / table / based / study / using / results 及其复数）。
不追长：停用词过长会把 ice 这类真词删掉。

分数与 doc_freq 的来源
----------------------
TfidfVectorizer 取 norm=None、sublinear_tf=False，矩阵里存的就是 tf*idf。
于是：`tf = X / idf`（取整）、`doc_freq` 由 sklearn 的平滑 idf 反解
`idf = ln((1+N)/(1+df)) + 1`。省掉第二遍计数矩阵，全量 1.7 万条也只要几秒。
反解公式在 50 条语料上与真实计数逐项核对过（见 RG2 的"跑了什么"）。

用法
----
    python pipeline/m3_stat.py --limit 50 --topn 8 --out output/m3.jsonl
    python pipeline/m3_stat.py --out output/m3_full.jsonl           # 全量
"""
from __future__ import annotations

import argparse
import math
import random
import re
import sys
import time

import numpy as np
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer

from common import (ROOT, finish_run, iter_records, load_gcmd, new_run_id,
                    normalize_scores, record_keywords, write_jsonl)

METHOD = "M3"
DEFAULT_OUT = ROOT / "output" / "m3.jsonl"

CARD_STOPWORDS = {"data", "dataset", "datasets", "figure", "figures", "table",
                  "tables", "based", "study", "studies", "using", "result", "results"}
# 元数据噪声词：出现频率极高但不带主题信息（doi/http 这类在描述里满屏都是）
META_STOPWORDS = {"doi", "http", "https", "www", "url", "csv", "json", "xml", "zip",
                  "pdf", "fig", "figs", "supplementary", "version", "license", "copyright"}
STOPWORDS = frozenset(ENGLISH_STOP_WORDS) | CARD_STOPWORDS | META_STOPWORDS

WORD_RE = re.compile(r"([^\W\d_][\w']*)|([^\w\s])", re.UNICODE)
HTML_RE = re.compile(r"<[^>]+>")
# 哈希/编号类 token（aca14209f60865d67727fc22f147f 这种）不可能是主题词，
# 当作段边界处理，避免它自己成为候选、也避免它和相邻词拼成假短语。
ID_RE = re.compile(r"^(?=.*\d.*\d.*\d)[a-z0-9]{12,}$")   # 长且数字多才是编号，别误伤 landsat8
MAX_NGRAM = 4
MIN_TOKEN_LEN = 3      # 2 字符的 token 基本都是国别码/缩写（ro、no），当段边界


def strip_html(text: str) -> str:
    """只在内存里清 HTML 标签，不回写原文。"""
    return HTML_RE.sub(" ", text or "")


def iter_runs(text: str):
    """把文本切成"短语可活动的段"：标点与停用词都是段边界。

    返回每段的词列表；n 元组只在段内生成，所以不会跨标点、也不会
    因为删掉停用词而把两个不相邻的词拼在一起。
    """
    run: list[str] = []
    for m in WORD_RE.finditer(text.lower()):
        if m.group(1):
            tok = m.group(1)
            if tok in STOPWORDS or ID_RE.match(tok) or len(tok) < MIN_TOKEN_LEN:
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


def analyzer(text: str):
    """sklearn 的自定义 analyzer：产出段内 1–4 元组。"""
    for run in iter_runs(text):
        n = len(run)
        for i in range(n):
            for k in range(1, MAX_NGRAM + 1):
                if i + k <= n:
                    yield " ".join(run[i:i + k])


def _contains(longer: list[str], shorter: list[str]) -> bool:
    n, m = len(longer), len(shorter)
    if m >= n:
        return False
    return any(longer[i:i + m] == shorter for i in range(n - m + 1))


def dedupe_variants(cands: list[tuple]) -> list[tuple]:
    """同一族 n 元组只留一条：**分数相同**且互为连续子序列时，留最短的那条。

    只处理"证据完全相同"的变体（tf 与 doc_freq 都一样，分数自然相同），
    例如 frame grab / frame grab images / video frame grab images 都是 1.0。
    分数不同的短语一律保留——那说明证据不同（如 mackerel 1.0 与 horse mackerel 0.23
    是两个概念，不能因为后者包含前者就删掉）。
    """
    ordered = sorted(cands, key=lambda c: (-c[1], len(c[0].split()), c[0]))
    kept: list[tuple] = []
    kept_toks: list[list[str]] = []
    for c in ordered:
        toks = c[0].split()
        dup = False
        for k, kt in enumerate(kept_toks):
            if abs(kept[k][1] - c[1]) < 1e-12 and (_contains(kt, toks) or _contains(toks, kt)):
                dup = True
                break
        if not dup:
            kept.append(c)
            kept_toks.append(toks)
    return kept


def build_doc(rec: dict) -> str:
    return f"{strip_html(rec.get('title') or '')} \n {strip_html(rec.get('description') or '')}"


def run(args: argparse.Namespace) -> int:
    t0 = time.perf_counter()
    gcmd = load_gcmd()
    run_id = new_run_id("m3_stat")

    # 语料 = 全库（含已有关键词的记录）：idf 必须反映整个语料，
    # 只拿缺失记录算 idf 会让常见词被高估。--limit 只影响"抽哪些记录出候选"。
    corpus = list(iter_records(limit=0, active_only=True))
    docs = [build_doc(r) for r in corpus]
    corpus_kind = "fixture50" if not (ROOT / "derived" / "kw.sqlite").exists() else "full"

    targets = [i for i, r in enumerate(corpus)
               if args.scope == "all" or not record_keywords(r)]
    if args.limit and args.limit < len(targets):
        rng = random.Random(args.seed)
        picked = sorted(rng.sample(range(len(targets)), args.limit))
        targets = [targets[i] for i in picked]
    tfidf = TfidfVectorizer(analyzer=analyzer, min_df=args.min_df,
                            max_features=args.max_features, norm=None,
                            sublinear_tf=False, lowercase=True)
    X = tfidf.fit_transform(docs)
    vocab = tfidf.get_feature_names_out()
    idf = tfidf.idf_
    n_docs = len(docs)

    # 由平滑 idf 反解文档频率：idf = ln((1+N)/(1+df)) + 1
    doc_freq = np.maximum(np.rint((1.0 + n_docs) / np.exp(idf - 1.0) - 1.0), 1).astype(np.int64)

    rows: list[dict] = []
    stats = {
        "records_corpus": n_docs, "records_in": 0, "records_with_candidates": 0,
        "records_empty": 0, "records_skipped_has_kw": 0, "candidates": 0,
        "vocab_size": int(len(vocab)), "by_field": {"title": 0, "description": 0},
        "truncated_at_topn": 0, "suppressed_variants": 0,
    }
    per_record: list[int] = []
    samples: list[dict] = []

    stats["records_skipped_has_kw"] = len(corpus) - sum(
        1 for r in corpus if args.scope == "all" or not record_keywords(r))
    for i in targets:
        rec = corpus[i]
        stats["records_in"] += 1
        rid = rec["record_id"]

        row = X.getrow(i)
        cols, vals = row.indices, row.data
        if len(cols) == 0:
            stats["records_empty"] += 1
            continue

        title_tokens = {t for run_ in iter_runs(strip_html(rec.get("title") or "")) for t in run_}
        cands: list[tuple[str, float, int, int, str]] = []
        for c, w in zip(cols, vals):
            phrase = str(vocab[c])
            tf = int(round(float(w) / float(idf[c])))
            field = "title" if all(t in title_tokens for t in phrase.split()) else "description"
            cands.append((phrase, float(w), tf, int(doc_freq[c]), field))

        n_before = len(cands)
        cands = dedupe_variants(cands)
        stats["suppressed_variants"] += n_before - len(cands)
        cands.sort(key=lambda x: (-x[1], x[0]))          # 权重降序，同分按词定序
        if len(cands) > args.topn:
            stats["truncated_at_topn"] += 1
        cands = cands[:args.topn]
        stats["records_with_candidates"] += 1
        per_record.append(len(cands))

        scores = normalize_scores([c[1] for c in cands])
        for (phrase, w, tf, df, field), score in zip(cands, scores):
            row_out = {
                "record_id": rid, "method": METHOD, "keyword": phrase,
                "score": round(float(score), 6),
                "evidence": {"tf": tf, "tfidf": round(w, 6), "field": field, "doc_freq": df},
                "run_id": run_id, "corpus": corpus_kind,
            }
            rows.append(row_out)
            stats["candidates"] += 1
            stats["by_field"][field] += 1
            if row_out["record_id"] not in {x["record_id"] for x in samples} \
                    and len(samples) < args.samples and score >= 0.999:
                samples.append(row_out)   # 每条记录只取一条，保证样例多样

    n = write_jsonl(args.out, rows)
    finish_run(run_id)
    elapsed = time.perf_counter() - t0

    if not args.quiet:
        avg = round(stats["candidates"] / stats["records_with_candidates"], 3) \
            if stats["records_with_candidates"] else 0.0
        print(f"M3 完成：语料 {n_docs} 条（{corpus_kind}）→ 处理 {stats['records_in']} 条，"
              f"产出 {n} 个候选（{avg} 个/条）")
        print(f"  有候选 {stats['records_with_candidates']} 条 / 无候选 {stats['records_empty']} 条"
              f"（跳过有词的 {stats['records_skipped_has_kw']} 条）")
        print(f"  词表 {stats['vocab_size']}（1–{MAX_NGRAM} 元组）｜"
              f"title {stats['by_field']['title']} / description {stats['by_field']['description']}")
        print(f"  topn={args.topn}，被 topn 截断 {stats['truncated_at_topn']} 条；"
              f"同分变体去重 {stats['suppressed_variants']} 条")
        print(f"  用时 {elapsed:.1f} s｜seed={args.seed}｜scope={args.scope}｜gcmd v{gcmd.get('version')}")
        print(f"  -> {args.out}")
        print(f"  run_id = {run_id}")
        if samples:
            print("  样例（供人工判断质量）：")
            for s in samples:
                e = s["evidence"]
                print(f"    {s['record_id']:<26} {s['keyword']:<32} "
                      f"score={s['score']:.2f} tf={e['tf']} df={e['doc_freq']} {e['field']}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="M3 统计提取（TF-IDF 关键短语）")
    p.add_argument("--limit", type=int, default=0, help="0=全量；>0 按 seed 随机抽样")
    p.add_argument("--seed", type=int, default=20261203)
    p.add_argument("--topn", type=int, default=8, help="每条记录的候选池上限（非评测 N=5）")
    p.add_argument("--out", default=str(DEFAULT_OUT))
    p.add_argument("--scope", choices=["missing", "all"], default="missing")
    p.add_argument("--min-df", type=int, default=1)
    p.add_argument("--max-features", type=int, default=800000)
    p.add_argument("--samples", type=int, default=10, help="打印多少条样例供人工看")
    p.add_argument("--quiet", action="store_true")
    return p


if __name__ == "__main__":
    sys.exit(run(build_parser().parse_args()))
