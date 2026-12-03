<!--
task: T-B1
owner: B
day: D1
title: 骨架 + 读 fixture 跑通
need:
  - db/schema.sql | T-C1 | 表结构（只读）
  - data/fixture_50.json | T-C1 | 50 条开发样例
out:
  - pipeline/common.py
-->

# T-B1｜骨架 + 读 fixture 跑通

**角色**：B　**日期**：D1　**前置**：无（契约已就绪，可立即开工）

---

## 1. 你可以修改

```
pipeline/common.py        （新建）
```

## 2. 你只读、禁止修改

```
db/schema.sql
docs/candidate-schema.md
docs/metrics.md
data/fixture_50.json
assets/gcmd.json
```

## 3. 背景

后面四个模块（M1/M3/M2/merge）都要做同样四件事：读记录、算分归一化、写 JSONL、
生成 run_id。先抽出来，否则每路各写一遍，归一化口径就会不一致——
那样消融实验的数字不可比。

这一步的目标不是"写得多"，是**把三个容易分叉的地方统一掉**。

## 4. 输入

```json
// data/fixture_50.json
{"n": 50, "records": [{
   "record_id": "pangaea_9d2ec73881c8",
   "title": "Arctic sea ice thickness 2010-2015",
   "description": "...", "keywords_raw": "[]",
   "source_adapter": "pangaea", "data_type": "cryosphere",
   "is_deleted": 0, "_fixture_tag": "missing_kw_with_desc"}]}
```

全量（本地已建库时）从 `derived/kw.sqlite` 的 `records` 表读，字段同名。

## 5. 产出规格

`pipeline/common.py` 必须提供这 6 个函数，签名固定：

```python
def iter_records(limit: int | None = None, active_only: bool = True) -> Iterator[dict]
    """优先读 derived/kw.sqlite 的 records；库不存在时回落到 data/fixture_50.json。
       active_only=True 时过滤 is_deleted=1。"""

def norm_text(s: str) -> str
    """小写、连续空白压成一个、去首尾标点。保留词内 - 和 /。
       必须与 docs/metrics.md 4.2 节逐字一致。"""

def normalize_scores(scores: list[float]) -> list[float]
    """按单条记录内 min-max 归一到 [0,1]；全同分时统一返回 1.0。"""

def new_run_id(script: str) -> str
    """形如 20261203T101500_m1_vocab。同时往 runs 表写一行。"""

def write_jsonl(path: str, rows: Iterable[dict]) -> int
    """写 JSONL，返回行数。每行必须含 record_id/method/keyword/score/evidence。"""

def load_gcmd(path: str = "assets/gcmd.json") -> dict
    """返回 {"terms": [...], "by_name": {...}, "synonyms": {...}}。
       by_name 的 key 是小写。"""
```

## 6. 验收标准

- [ ] `python pipeline/common.py --selftest` 打印：fixture 条数、首条标题、
      `norm_text("  Sea  ICE. ")` 的结果（应为 `sea ice`）、
      归一化后分数在 [0,1]、run_id 样例
- [ ] 有 `derived/kw.sqlite` 时读到 20,000 条（`active_only=True` 时 17,233 条）
- [ ] 没有库时不报错，回落读 fixture 50 条
- [ ] `norm_text` 与 `docs/metrics.md` 4.2 节逐字一致（不同就说明口径分叉了）

## 7. 禁止

- 不要在这个文件里写任何**候选生成逻辑**（那是 B2/B3/B6 的事）
- 不要改 `db/schema.sql`；`runs` 表已存在，直接 `INSERT`
- 不要自己发明归一化规则。它和评测端必须一致，否则 F1 不可比
- 不要用 `jieba` 之外的 NLP 库

## 8. 审查

```
开工前：RG1
完成后：RG2（重点看 norm_text 与 metrics.md 是否一致）
合并前：RG5
```

---

## 卡住时

本卡无外部依赖。若 `data/fixture_50.json` 缺失，说明 clone 不完整或 D1 契约没进来：

```bash
git pull origin main
python scripts/task.py check T-B1
```
