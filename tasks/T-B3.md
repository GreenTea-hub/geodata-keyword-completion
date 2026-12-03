<!--
task: T-B3
owner: B
day: D2
title: M3 统计提取
need:
  - pipeline/common.py | T-B1 | 统一的读取/归一化/输出
  - data/fixture_50.json | T-C1 | 50 条开发样例
out:
  - pipeline/m3_stat.py
-->

# T-B3｜M3 统计提取

**角色**：B　**日期**：D2（与 B2 并行）　**前置**：`T-B1`

---

## 1. 你可以修改

```
pipeline/m3_stat.py        （新建）
```

## 2. 你只读、禁止修改

```
pipeline/common.py
docs/candidate-schema.md
```

## 3. 背景

M1 只能认出词表里的词。但地学里有大量词表覆盖不到的术语（`ice algae`、`sediment core`）。
M3 的作用是**补召回**：从文本里抽关键短语，作为自由词候选。

它的代价是精确率低，所以得分必须归一化，且在 merge 里排序靠后。
**M3 不是主力，是兜底。**

## 4. 输入

同 `T-B1` 的 `iter_records()`。重点是 `description` 含 HTML 残留和截断的情况——
M3 必须能处理脏文本，不能假设输入干净。

## 5. 产出规格

```bash
python pipeline/m3_stat.py --limit 50 --topn 8 --out output/m3.jsonl
```

每行：

```json
{"record_id":"...","method":"M3","keyword":"ice algae","score":0.42,
 "evidence":{"tf":3,"tfidf":0.2214,"field":"description","doc_freq":47}}
```

### 做法要求

1. **候选短语**：1–4 个词的 n-gram，用停用词切段（不要跨标点）
2. **打分**：TF-IDF，语料 = 全库 `title` + `description`（无全量库时用 fixture 50 条，
   但要在输出里标注 `"corpus":"fixture50"`，否则分数不可比）
3. **归一化**：单条记录内 min-max 到 [0,1]
4. **`doc_freq`**：该短语在全库多少条记录中出现。这个字段是给人判断
   "它是不是泛词"用的（`grid` 这种 doc_freq 极高的词一眼就该排除）

### 必须做的两件清理

- 去 HTML 标签后再抽词（`<[^>]+>` 直接删），但**不要改原文存库**，只在内存里清
- 停用词表至少包含：`data dataset figure table based study using results`
  这类在描述里高频、但不具备主题区分度的词

## 6. 验收标准

- [ ] `--limit 50` 跑通，产出候选数 > 0
- [ ] 每行含 `tf` / `tfidf` / `field` / `doc_freq` 四个字段
- [ ] 分数在 [0,1]，且是单条记录内归一化（不是全库归一化）
- [ ] 抽 10 个候选人工看，**至少 6 个是像样的主题短语**（不是 `the data` 这种）
- [ ] 输入是截断描述（长度 ≥1000）时不报错
- [ ] 输出里标明语料是 `full` 还是 `fixture50`

## 7. 禁止

- 不要用 `jieba` 处理英文文本（本项目文本以英文为主，jieba 是给中文的）
- 不要把停用词表做成"越长越好"。停用词过长会把 `ice` 这类真词删掉
- 不要在 M3 里做任何词表匹配（那是 M1）
- 不要输出超过 4 个词的短语（几乎不会是关键词）
- 不要只输出 Top-N 到文件（存完整候选，截断在 merge）

## 8. 审查

```
开工前：RG1
完成后：RG2（把 10 个候选样例贴出来，让人判断质量）
合并前：RG5
```

---

## 卡住时

`common.py` 未就绪 → 先做 B1。若全量库不存在，用 fixture 开发即可，
但要在产出里标注语料规模（见上）。
