<!--
task: T-B6
owner: B
day: D4
title: M2 相似度迁移
need:
  - derived/kw.sqlite | T-C3 | 全量快照（建 TF-IDF 要全量语料）
  - pipeline/common.py | T-B1 | 统一 IO
out:
  - pipeline/m2_similar.py
-->

# T-B6｜M2 相似度迁移

**角色**：B　**日期**：D4　**前置**：本地已有 `derived/kw.sqlite`（`python db/snapshot.py` 生成）

---

## 1. 你可以修改

```
pipeline/m2_similar.py        （新建）
```

## 2. 你只读、禁止修改

```
derived/kw.sqlite     ← 只读
pipeline/common.py
docs/candidate-schema.md
```

## 3. 背景

M1 只能认词表里的词，M3 抽的是原文短语。M2 是第三条路，思路不同：
**"找到相似的数据集，把它已有的关键词搬过来。"**

数据基础：11,991 条记录**已经有关键词**（占 60%）。这 1.2 万条标注就是我们的"训练集"——
不需要训练，只需要检索。

它是三路里最贵的一路（全量 TF-IDF + 相似检索），所以放最后做。

## 4. 输入

```sql
-- 全量语料：title + description
SELECT record_id, title, description, keywords_raw,
       n_keywords, is_deleted
FROM records;
```

- 建索引的语料：**全部 20,000 条**的 `title + description`（不为缺失记录单独建）
- 迁移的来源：`n_keywords > 0` 的记录，其 `keywords_raw` 解析出的词

## 5. 产出规格

```bash
python pipeline/m2_similar.py --limit 50 --k 20 --out output/m2.jsonl
python pipeline/m2_similar.py --only-missing --out output/m2.jsonl   # 只跑缺关键词的
```

每行：

```json
{"record_id":"...","method":"M2","keyword":"SEA ICE","score":0.73,
 "evidence":{"neighbor_id":"dataone_a1b2c3","similarity":0.7341,
             "from_keyword":"SEA ICE","rank":1,
             "neighbor_title":"Arctic sea ice concentration 1978-2015"}}
```

### 打分要求

同一记录的多个邻居可能提供同一个词，取**相似度加权**后的最高分：

```
score(keyword) = max over neighbors( similarity(n, r) )   对来自 n 的该词
```

然后用 `normalize_scores()` 在单条记录内归一到 [0,1]。

### 性能要求

- 单条记录检索 < 50ms（`--limit 50` 应在 3 秒内跑完）
- 做法建议：`TfidfVectorizer` 拟一次全量，然后 `linear_kernel` 与「有关键词的子集」算相似度
- **不要把 20,000 × 20,000 的相似度矩阵一次性算出来**（400MB 内存，且大部分用不上）

## 6. 验收标准

- [ ] `--limit 50` 3 秒内跑完
- [ ] 每行 `evidence` 含 `neighbor_id` / `similarity` / `from_keyword` / `rank`
- [ ] `neighbor_id` 是**真实存在且有关键词**的记录（`SELECT` 抽查 5 条验证）
- [ ] **仅标题的 3,666 条不崩**（`description` 为空的记录要能进向量化流程）
- [ ] 报告：单条平均耗时、平均邻居相似度、产出候选数
- [ ] 明确写出 K 的取值和理由（默认 20）

## 7. 禁止

- 不要用深度学习向量模型（decision-log P2 已声明放弃，理由是"小样本、需可解释"）
- 不要把邻居的**原始关键词字符串**直接搬过来而不归一化（`Sea Ice` 和 `SEA ICE` 会重复）
- 不要让 M2 检索到**缺失关键词的记录**当邻居（它自己没有词可迁）
- 不要在 M2 里读 `mapping.csv`（映射是 merge 之后的事）

## 8. 审查

```
开工前：RG1
完成后：RG2（重点：K 的依据、性能数据、仅标题记录的处理）
合并前：RG5
```

---

## 卡住时

`derived/kw.sqlite` 不存在 → 这不是等队友，是你本地没建库：

```bash
python scripts/fetch_data.py && python db/snapshot.py
```

若内存吃紧，先 `--limit 500` 验证逻辑，再跑全量；并在 PR 里说明实测内存占用。
