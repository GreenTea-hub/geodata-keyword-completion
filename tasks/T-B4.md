<!--
task: T-B4
owner: B
day: D3
title: 合并去重 + 入库
need:
  - pipeline/m1_vocab.py | T-B2 | M1 候选
  - pipeline/m3_stat.py | T-B3 | M3 候选
out:
  - pipeline/merge.py
-->

# T-B4｜合并去重 + 入库

**角色**：B　**日期**：D3　**前置**：`T-B2` + `T-B3` 都完成

---

## 1. 你可以修改

```
pipeline/merge.py        （新建）
```

## 2. 你只读、禁止修改

```
db/schema.sql          ← 表结构，你只 INSERT
docs/candidate-schema.md
pipeline/common.py
assets/mapping.csv
derived/kw.sqlite      ← 只读打开
```

## 3. 背景

三路（现在是两路）各自输出 JSONL，合并时要解决三个问题：

1. 同一个词被多路命中 → 只留一行，但要记住来自哪几路（消融靠它）
2. 三路分数不可比 → 取最高分，不是求和
3. 排序不稳定 → 同样的输入两次跑出不同的 Top-5，实验就不可复现

第 3 点是最容易被忽略、也最致命的。

## 4. 输入

```jsonl
// output/m1.jsonl
{"record_id":"r1","method":"M1","keyword":"SEA ICE","score":1.0,"evidence":{...}}
// output/m3.jsonl
{"record_id":"r1","method":"M3","keyword":"sea ice concentration","score":0.42,"evidence":{...}}
```

## 5. 产出规格

```bash
python pipeline/merge.py --inputs output/m1.jsonl output/m3.jsonl \
                         --db derived/kw.sqlite --topn 5 --run-id <run_id>
```

### 合并规则（逐条照做，不要"优化"）

```
1. 分组键 = (record_id, norm_text(keyword))
2. best_score = max(各路 score)          ← 不是求和
3. methods = 所有来源方法的固定顺序列表  ← ["M1","M2","M3","M4"] 的顺序，不是按分数
4. 查 mapping 表：命中则填 keyword_gcmd + mapped=1，否则 mapped=0
5. 按 (-best_score, keyword) 排序         ← 第二个键保证稳定
6. 截断到 N=5
```

### 写入 `candidates_mapped`

| 列 | 值 |
|---|---|
| `record_id` | 原值 |
| `keyword_raw` | 候选原文（**不归一化后存**） |
| `keyword_gcmd` | 映射命中则填受控词，否则 NULL |
| `mapped` | 1 / 0 |
| `best_score` | 合并后最高分 |
| `methods` | JSON 数组，如 `["M1","M3"]` |
| `run_id` | 传入的 run_id |

**未映射的词必须保留**（`mapped=0` 但行存在）。丢掉会让召回虚低，
也违反设计说明"不因强求受控而丢弃语义"。

## 6. 验收标准

- [ ] 两路输入跑通，`candidates_mapped` 有数据
- [ ] 同一 `(record_id, keyword_raw)` 只有一行（`SELECT` 验证）
- [ ] `methods` 是 JSON 数组，顺序固定，不是按分数排
- [ ] **可复现**：连跑两次，`SELECT ... ORDER BY record_id, best_score DESC`
      结果逐行一致（这是本卡最重要的验收项）
- [ ] 每条记录最多 5 行
- [ ] 未映射词占比与预期相符（映射率低是正常的，v1 只有精确匹配种子）

## 7. 禁止

- 不要用 `INSERT OR REPLACE` 覆盖历史结果。用 `run_id` 区分，**不要删旧数据**
- 不要对分数求和（会让"三路都弱命中"压过"一路强命中"）
- 不要在合并时改 `score` 的权重（要调权重就写进 `decision-log.md`）
- 不要丢未映射词
- 不要在这里做任何词表匹配或新候选生成

## 8. 审查

```
开工前：RG1
完成后：RG2（必须贴"连跑两次结果一致"的证据）
合并前：RG5
```

---

## 卡住时

任一路没交 → `python scripts/task.py block T-B4 --why "等 B2/B3"`。
只交了一路也能先跑（`--inputs` 只给一个文件），但要在 PR 里说明"当前仅 M1"。
