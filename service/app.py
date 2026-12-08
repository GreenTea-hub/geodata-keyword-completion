# -*- coding: utf-8 -*-
"""Flask 标注与查询服务（契约 T-C4）。

五个端点与《工程实训设计说明》第五节一一对应：

    GET  /next?annotator=XJH[&suggest=1]   取一条该标注人未标的记录
    POST /annotate                          提交标注，幂等写 annotations
    GET  /progress                          各标注人进度 + 平均耗时
    GET  /audit/keywords?dimension=...      关键词质量审计（本卡只返回占位）
    GET  /record/<record_id>                单条全链路追溯（v_trace）

另加 GET / ——服务端渲染的轻量标注页（设计说明第五节：不使用重型前端框架）。

约束（AGENTS.md 铁律 1/3 + T-C4 第 7 节）：
  - 只读写 derived/kw.sqlite；原始库 data/geodata-teaching/ 一律不碰
  - 启动时校验 records 快照完整（20,000 行），否则拒绝启动
  - /annotate 幂等：同一 (record_id, annotator) 只保留最后一次，并刷新 ts
  - 第一轮默认不给候选建议（decision-log D6），?suggest=1 才给
  - description 按纯文本展示（前端 textContent + pre-wrap），原文有 HTML 残留
  - 本文件不含任何算法；/audit/keywords 也不自己算指标（属 A8 规则 + C9 统计）

运行：
    python service/app.py                       # 默认 127.0.0.1:5000
    python service/app.py --port 5001 --db derived/kw.sqlite
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from datetime import datetime

from flask import Flask, g, jsonify, render_template, request

# --------------------------------------------------------------------------- #
# 常量（与 db/schema.sql、docs/annotation-guide.md 对齐）
# --------------------------------------------------------------------------- #
EXPECTED_RECORDS = 20000          # 快照完整性硬门槛
EXPECTED_SAMPLES = 300            # 抽样清单条数（只做提示，不阻断）
ANNOTATORS = ("XJH", "WWT", "QRF")
AUDIT_DIMENSIONS = ("overall", "source_adapter", "data_type")

MAX_KEYWORDS = 8                  # annotation-guide 第 2 节：上限 8 个
MIN_KEYWORDS = 1                  # 2026-12-07 项目决定：最少 1 个（guide 仍写 3，待 A 走 RG3 同步）
MAX_FREE = 3                      # free_keywords ≤ 3
MAX_TOTAL = 10                    # keywords + free_keywords ≤ 10
LABEL_VERSION = 1

DEFAULT_DB = os.environ.get("KW_DB", "derived/kw.sqlite")

app = Flask(__name__)
app.json.ensure_ascii = False      # 中文错误原因不转义，便于直接贴群里


# --------------------------------------------------------------------------- #
# 数据库连接（每请求一条，读写都在派生库上）
# --------------------------------------------------------------------------- #
def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = sqlite3.connect(app.config["DB_PATH"], timeout=5)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_exc: BaseException | None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def fail(message: str, status: int = 400, **extra):
    """统一的错误响应：给人看的原因 + 结构化细节。"""
    payload = {"ok": False, "reason": message}
    payload.update(extra)
    return jsonify(payload), status


# --------------------------------------------------------------------------- #
# label_json 结构校验（annotation-guide 第 2 节）
# --------------------------------------------------------------------------- #
def validate_label(label) -> tuple[list[str], dict | None]:
    """返回 (错误列表, 规范化后的 label)。错误列表非空即 400。"""
    if not isinstance(label, dict):
        return ["label 必须是 JSON 对象（含 v / keywords / free_keywords）"], None

    errors: list[str] = []
    v = label.get("v")
    if v != LABEL_VERSION:
        errors.append(f"label.v 必须为 {LABEL_VERSION}，当前 {v!r}")

    keywords = label.get("keywords", [])
    free = label.get("free_keywords", [])
    note = label.get("note", "")

    if not isinstance(keywords, list) or not all(isinstance(k, str) for k in keywords):
        errors.append("keywords 必须是字符串数组")
        keywords = []
    if not isinstance(free, list) or not all(isinstance(k, str) for k in free):
        errors.append("free_keywords 必须是字符串数组")
        free = []
    if not isinstance(note, str):
        errors.append("note 必须是字符串")
        note = ""

    clean_kw = [k.strip() for k in keywords]
    clean_free = [k.strip() for k in free]
    clean_note = note.strip()

    for i, k in enumerate(clean_kw, 1):
        if not k:
            errors.append(f"keywords 第 {i} 个为空")
        elif k != k.upper():
            errors.append(f"keywords 必须全大写：{k!r} → {k.upper()!r}")
    for i, k in enumerate(clean_free, 1):
        if not k:
            errors.append(f"free_keywords 第 {i} 个为空")

    if len(clean_kw) > MAX_KEYWORDS:
        errors.append(f"keywords 最多 {MAX_KEYWORDS} 个，当前 {len(clean_kw)} 个")
    if len(clean_kw) < MIN_KEYWORDS and not clean_note:
        if MIN_KEYWORDS <= 1:
            errors.append("keywords 为空时，note 必须写明原因（例如「仅标题」「描述不可读」）")
        else:
            errors.append(
                f"keywords 少于 {MIN_KEYWORDS} 个（当前 {len(clean_kw)} 个）时，"
                f"note 必须写明原因（例如「仅标题」「描述不可读」）"
            )
    if len(clean_free) > MAX_FREE:
        errors.append(f"free_keywords 最多 {MAX_FREE} 个，当前 {len(clean_free)} 个")
    if len(clean_kw) + len(clean_free) > MAX_TOTAL:
        errors.append(
            f"keywords + free_keywords 总数不得超过 {MAX_TOTAL}，"
            f"当前 {len(clean_kw) + len(clean_free)} 个"
        )

    if errors:
        return errors, None
    return [], {
        "v": LABEL_VERSION,
        "keywords": clean_kw,
        "free_keywords": clean_free,
        "note": clean_note,
    }


# --------------------------------------------------------------------------- #
# 队列辅助
# --------------------------------------------------------------------------- #
def annotator_filter_sql() -> str:
    """`XJH+WWT` 这类拼接串里精确匹配一个标注人（避免前缀误命中）。"""
    return "instr('+' || p.annotators || '+', ?) > 0"


def annotator_queue_stats(db: sqlite3.Connection, annotator: str) -> tuple[int, int]:
    total = db.execute(
        f"SELECT COUNT(*) FROM v_pending p WHERE {annotator_filter_sql()}", (annotator,)
    ).fetchone()[0]
    done = db.execute(
        "SELECT COUNT(*) FROM annotations a "
        "JOIN sample_list s ON s.record_id = a.record_id "
        "WHERE a.annotator = ? AND instr('+' || s.annotators || '+', ?) > 0",
        (annotator, annotator),
    ).fetchone()[0]
    return done, total


def suggestions_for(db: sqlite3.Connection, record_id: str, n: int = 5) -> list[str]:
    """已有候选建议：优先给映射后的受控词，其次保留自由词。"""
    rows = db.execute(
        "SELECT keyword_raw, keyword_gcmd FROM candidates_mapped "
        "WHERE record_id = ? ORDER BY mapped DESC, best_score DESC, keyword_raw LIMIT ?",
        (record_id, n),
    ).fetchall()
    out, seen = [], set()
    for r in rows:
        kw = r["keyword_gcmd"] or r["keyword_raw"]
        if kw and kw not in seen:
            seen.add(kw)
            out.append(kw)
    return out


# --------------------------------------------------------------------------- #
# 页面
# --------------------------------------------------------------------------- #
@app.get("/")
def index():
    return render_template(
        "annotate.html",
        annotators=ANNOTATORS,
        max_keywords=MAX_KEYWORDS,
        min_keywords=MIN_KEYWORDS,
        max_free=MAX_FREE,
        max_total=MAX_TOTAL,
    )


# --------------------------------------------------------------------------- #
# 1) GET /next
# --------------------------------------------------------------------------- #
@app.get("/next")
def next_record():
    annotator = (request.args.get("annotator") or "").strip().upper()
    if annotator not in ANNOTATORS:
        return fail(f"annotator 必须是 {'/'.join(ANNOTATORS)} 之一，当前 {annotator!r}")

    suggest = request.args.get("suggest", "0") in ("1", "true", "yes", "on")
    db = get_db()
    done, total = annotator_queue_stats(db, annotator)

    # 跳到指定记录（回改已标的条目）：?q=12 按 seq，?q=csw_xxx 按 record_id。
    # 只允许跳自己队列里的记录 —— 否则会把标注写到别人负责的区间，导出时又被过滤掉，
    # 标了等于白标。跳转不排除已标注记录（/annotate 本来就是 upsert）。
    want = (request.args.get("q") or "").strip()
    if want:
        sql = ("SELECT p.seq, p.record_id, p.annotators, p.title, p.description, "
               "       p.source_adapter, p.data_type, p.has_description "
               f"FROM v_pending p WHERE {annotator_filter_sql()}")
        if want.isdigit():
            row = db.execute(sql + " AND p.seq = ?", (annotator, int(want))).fetchone()
        else:
            row = db.execute(sql + " AND p.record_id = ?", (annotator, want)).fetchone()
        if row is None:
            return fail(f"你的队列里没有这条：{want}", status=404)
        return jsonify({
            "ok": True,
            "finished": False,
            "seq": row["seq"],
            "record_id": row["record_id"],
            "title": row["title"] or "",
            "description": row["description"] or "",
            "source_adapter": row["source_adapter"],
            "data_type": row["data_type"],
            "has_description": row["has_description"],
            "annotators": row["annotators"],
            "suggest_enabled": suggest,
            "suggestions": suggestions_for(db, row["record_id"]) if suggest else [],
            "done": done,
            "total": total,
            "jumped": True,
        })

    row = db.execute(
        "SELECT p.seq, p.record_id, p.annotators, p.title, p.description, "
        "       p.source_adapter, p.data_type, p.has_description "
        "FROM v_pending p "
        f"WHERE {annotator_filter_sql()} "
        "  AND p.record_id NOT IN (SELECT record_id FROM annotations WHERE annotator = ?) "
        "ORDER BY p.seq LIMIT 1",
        (annotator, annotator),
    ).fetchone()

    if row is None:
        return jsonify({
            "ok": True, "finished": True, "done": done, "total": total,
            "seq": None, "record_id": None, "suggestions": [],
        })

    # 第一轮关闭候选（decision-log D6）：默认 []，只有 ?suggest=1 才查库
    suggestions = suggestions_for(db, row["record_id"]) if suggest else []

    return jsonify({
        "ok": True,
        "finished": False,
        "seq": row["seq"],
        "record_id": row["record_id"],
        "title": row["title"] or "",
        "description": row["description"] or "",
        "source_adapter": row["source_adapter"],
        "data_type": row["data_type"],
        "has_description": row["has_description"],
        "annotators": row["annotators"],
        "suggest_enabled": suggest,
        "suggestions": suggestions,
        "done": done,
        "total": total,
    })


# --------------------------------------------------------------------------- #
# 2) POST /annotate（幂等）
# --------------------------------------------------------------------------- #
@app.post("/annotate")
def annotate():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return fail("请求体必须是 JSON 对象")

    record_id = payload.get("record_id")
    annotator = (payload.get("annotator") or "").strip().upper()
    if not isinstance(record_id, str) or not record_id.strip():
        return fail("缺 record_id")
    if annotator not in ANNOTATORS:
        return fail(f"annotator 必须是 {'/'.join(ANNOTATORS)} 之一，当前 {annotator!r}")

    label = payload.get("label", payload.get("label_json"))
    if isinstance(label, str):
        try:
            label = json.loads(label)
        except json.JSONDecodeError as e:
            return fail(f"label_json 不是合法 JSON：{e}")
    errors, clean = validate_label(label)
    if errors:
        return fail("label 结构不合法：" + "；".join(errors), errors=errors)

    seconds = payload.get("seconds")
    if seconds is not None:
        if not isinstance(seconds, int) or isinstance(seconds, bool) or not (0 <= seconds <= 86400):
            return fail("seconds 必须是 0–86400 的整数（秒）")

    db = get_db()
    if db.execute("SELECT 1 FROM records WHERE record_id = ?", (record_id,)).fetchone() is None:
        return fail(f"record_id 不存在于 records 快照：{record_id}", status=404)

    existed = db.execute(
        "SELECT 1 FROM annotations WHERE record_id = ? AND annotator = ?",
        (record_id, annotator),
    ).fetchone() is not None

    ts = now_iso()
    # 幂等：同 (record_id, annotator) 覆盖最后一次，不产生第二行
    db.execute(
        "INSERT INTO annotations (record_id, annotator, label_json, seconds, ts) "
        "VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT(record_id, annotator) DO UPDATE SET "
        "  label_json = excluded.label_json, "
        "  seconds    = excluded.seconds, "
        "  ts         = excluded.ts",
        (record_id, annotator, json.dumps(clean, ensure_ascii=False), seconds, ts),
    )
    db.commit()

    done, total = annotator_queue_stats(db, annotator)
    return jsonify({
        "ok": True,
        "record_id": record_id,
        "annotator": annotator,
        "created": not existed,          # False = 覆盖了已有标注
        "ts": ts,
        "label": clean,
        "done": done,
        "total": total,
    })


# --------------------------------------------------------------------------- #
# 3) GET /progress
# --------------------------------------------------------------------------- #
@app.get("/progress")
def progress():
    db = get_db()
    rows = db.execute(
        "SELECT a.annotator, COUNT(*) AS done, AVG(a.seconds) AS avg_seconds, "
        "       MAX(a.ts) AS last_ts "
        "FROM annotations a GROUP BY a.annotator"
    ).fetchall()
    stats = {r["annotator"]: r for r in rows}

    people = []
    for name in ANNOTATORS:
        total = db.execute(
            f"SELECT COUNT(*) FROM v_pending p WHERE {annotator_filter_sql()}", (name,)
        ).fetchone()[0]
        r = stats.get(name)
        done = r["done"] if r else 0
        people.append({
            "annotator": name,
            "total": total,
            "done": done,
            "remaining": max(total - done, 0),
            "avg_seconds": round(r["avg_seconds"], 1) if r and r["avg_seconds"] is not None else None,
            "last_ts": r["last_ts"] if r else None,
        })

    return jsonify({
        "ok": True,
        "annotators": people,
        "overall": {
            "annotations": sum(p["done"] for p in people),   # 人×条 的已标槽位
            "expected_slots": sum(p["total"] for p in people),
            "distinct_records_done": db.execute(
                "SELECT COUNT(DISTINCT record_id) FROM annotations"
            ).fetchone()[0],
            "sample_size": db.execute("SELECT COUNT(*) FROM sample_list").fetchone()[0],
        },
        # Kappa 属 C7，等 S1 标注过半；此处只占位，不在服务里算
        "kappa": {
            "status": "pending",
            "note": "C7 在 S1 标注过半后计算：3 组 Cohen（XJH-WWT / WWT-QRF / XJH-QRF）+ 1 组 Fleiss",
        },
    })


# --------------------------------------------------------------------------- #
# 4) GET /audit/keywords（占位，C9 再填）
# --------------------------------------------------------------------------- #
@app.get("/audit/keywords")
def audit_keywords():
    dimension = request.args.get("dimension", "source_adapter")
    if dimension not in AUDIT_DIMENSIONS:
        return fail(f"dimension 必须是 {'/'.join(AUDIT_DIMENSIONS)} 之一，当前 {dimension!r}")

    # 统计由 eval/audit.py（T-C9）写入 audit_stats；服务进程只读，不现算。
    db = get_db()
    rows = db.execute(
        "SELECT bucket, metric, value, n, generated_at, run_id FROM audit_stats "
        "WHERE dimension = ? ORDER BY bucket, metric",
        (dimension,),
    ).fetchall()

    if not rows:
        return jsonify({
            "ok": True,
            "dimension": dimension,
            "status": "empty",
            "available": False,
            "rows": [],
            "supported_dimensions": list(AUDIT_DIMENSIONS),
            "note": "audit_stats 还没有数据。先跑：python eval/audit.py --db derived/kw.sqlite",
        })

    return jsonify({
        "ok": True,
        "dimension": dimension,
        "status": "ready",
        "available": True,
        "n_rows": len(rows),
        "generated_at": rows[0]["generated_at"],
        "run_id": rows[0]["run_id"],
        "rows": [
            {"bucket": r["bucket"], "metric": r["metric"],
             # value 列是 REAL；计数类整数在 JSON 里显示成 93383.0 很别扭，转回 int
             "value": int(r["value"]) if float(r["value"]).is_integer() else r["value"],
             "n": r["n"]}
            for r in rows
        ],
        "supported_dimensions": list(AUDIT_DIMENSIONS),
    })


# --------------------------------------------------------------------------- #
# 5) GET /record/<record_id>
# --------------------------------------------------------------------------- #
@app.get("/record/<record_id>")
def record_trace(record_id: str):
    db = get_db()
    raw = db.execute(
        "SELECT record_id, title, description, keywords_raw, data_type, source_adapter, "
        "       has_description, has_html, is_truncated, desc_len, title_len, n_keywords, "
        "       is_deleted, doi, spatial_bbox, temporal_start, temporal_end "
        "FROM records WHERE record_id = ?",
        (record_id,),
    ).fetchone()
    if raw is None:
        return fail(f"记录不存在：{record_id}", status=404)

    trace = db.execute("SELECT * FROM v_trace WHERE record_id = ?", (record_id,)).fetchone()

    def loads(text):
        try:
            return json.loads(text)
        except (TypeError, json.JSONDecodeError):
            return text

    cands = [
        {"method": r["method"], "keyword": r["keyword"], "score": r["score"],
         "evidence": loads(r["evidence"])}
        for r in db.execute(
            "SELECT method, keyword, score, evidence FROM candidates "
            "WHERE record_id = ? ORDER BY method, score DESC, keyword",
            (record_id,),
        ).fetchall()
    ]
    mapped = [
        {"keyword_raw": r["keyword_raw"], "keyword_gcmd": r["keyword_gcmd"],
         "mapped": r["mapped"], "best_score": r["best_score"], "methods": loads(r["methods"])}
        for r in db.execute(
            "SELECT keyword_raw, keyword_gcmd, mapped, best_score, methods "
            "FROM candidates_mapped WHERE record_id = ? ORDER BY mapped DESC, best_score DESC, keyword_raw",
            (record_id,),
        ).fetchall()
    ]
    annotations = [
        {"annotator": r["annotator"], "label": loads(r["label_json"]),
         "seconds": r["seconds"], "ts": r["ts"]}
        for r in db.execute(
            "SELECT annotator, label_json, seconds, ts FROM annotations "
            "WHERE record_id = ? ORDER BY annotator",
            (record_id,),
        ).fetchall()
    ]

    return jsonify({
        "ok": True,
        "record_id": record_id,
        # ① 原始值（keywords_raw 是原始 JSON 字符串，不改写）
        "raw": {k: raw[k] for k in raw.keys()},
        # ② 候选 ③ 映射 ④ 标注 ⑤ 结果：结构化 + v_trace 的拼接视图
        "candidates": cands,
        "mapping": mapped,
        "annotations": annotations,
        "gold": {"label": loads(trace["gold_json"]), "exists": trace["gold_json"] is not None},
        "result": {
            "keywords_final": loads(trace["keywords_final"]),
            "source_methods": loads(trace["source_methods"]),
            "exists": trace["keywords_final"] is not None,
        },
        "trace": {k: trace[k] for k in trace.keys() if k not in
                  ("gold_json", "keywords_final", "source_methods")},
    })


# --------------------------------------------------------------------------- #
# 启动校验：派生库不存在或快照不完整 -> 拒绝启动
# --------------------------------------------------------------------------- #
def verify_db(path: str) -> tuple[int, int]:
    if not os.path.exists(path):
        sys.exit(
            f"[fail] 找不到派生库：{path}\n"
            f"       这是本地环境问题，不是等队友：\n"
            f"       python scripts/fetch_data.py && python db/snapshot.py"
        )
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        n_records = con.execute("SELECT COUNT(*) FROM records").fetchone()[0]
        n_samples = con.execute("SELECT COUNT(*) FROM sample_list").fetchone()[0]
        con.close()
    except sqlite3.Error as e:
        sys.exit(f"[fail] {path} 不是可用的派生库：{e}\n       重建：python db/snapshot.py")

    if n_records != EXPECTED_RECORDS:
        sys.exit(
            f"[fail] records 快照不完整：{n_records} 行，应为 {EXPECTED_RECORDS} 行。\n"
            f"       服务拒绝启动（标注数据会污染金标）。重建：python db/snapshot.py"
        )
    if n_samples != EXPECTED_SAMPLES:
        print(f"[warn] sample_list={n_samples} 行，契约是 {EXPECTED_SAMPLES} 行；"
              f"队列可能不完整，但不阻断启动", flush=True)
    return n_records, n_samples


def main() -> None:
    ap = argparse.ArgumentParser(description="Flask 标注与查询服务（T-C4）")
    ap.add_argument("--db", default=DEFAULT_DB, help="派生库路径，默认 derived/kw.sqlite")
    ap.add_argument("--host", default="127.0.0.1", help="默认只监听本机（内部工具，无登录）")
    ap.add_argument("--port", type=int, default=5000)
    ap.add_argument("--debug", action="store_true")
    a = ap.parse_args()

    n_records, n_samples = verify_db(a.db)
    print(f"[ok] 派生库 {a.db}：records={n_records}  sample_list={n_samples}", flush=True)
    print(f"[ok] 标注人 {', '.join(ANNOTATORS)}；"
          f"第一轮候选建议默认关闭（?suggest=1 才给）", flush=True)
    print(f"[ok] 监听 http://{a.host}:{a.port}/", flush=True)

    app.config["DB_PATH"] = a.db
    app.run(host=a.host, port=a.port, debug=a.debug)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
