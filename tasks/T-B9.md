<!--
task: T-B9
owner: B
day: D8-D9
title: 全量补全 7,163 条
need:
  - assets/mapping.csv | T-A7 | 映射表 v2
  - pipeline/merge.py | T-B4 | 合并逻辑
  - pipeline/title_only.py | T-B7 | 仅标题策略
out:
  - output/results_full.csv
-->

# T-B9｜全量补全 7,163 条

**角色**：B　**日期**：D8–D9　**前置**：等 `T-A7` 的映射表 v2

---

## 1. 你可以修改

```
pipeline/run_full.py
output/results_full.csv
```

## 2. 你只读、禁止修改

```
assets/mapping.csv     ← A 的，你只用
docs/metrics.md
db/schema.sql
```

## 3. 背景

前面所有工作都是在这一步兑现的：把三路候选 + 映射 + 仅标题策略，
跑完主口径 7,163 条，落进 `results` 表并导出交付 CSV。

**这是最终交付物的本体。**

## 4. 输入

```sql
-- 主口径
SELECT record_id, title, description, data_type, source_adapter,
       has_description, is_deleted
FROM records
WHERE n_keywords = 0 AND is_deleted = 0;    -- 7,163 条
```

映射表 v2（A7 交的 `assets/mapping.csv`），列：
`free_keyword,gcmd_term,relation,gcmd_level,gcmd_path,src_freq`

## 5. 产出规格

```bash
python pipeline/run_full.py --db derived/kw.sqlite \
                            --mapping assets/mapping.csv \
                            --out output/results_full.csv
```

### 写入 `results` 表

| 列 | 值 |
|---|---|
| `record_id` | 原值 |
| `keywords_final` | JSON 有序数组，**受控词在前、自由词在后** |
| `source_methods` | `{"SEA ICE":["M1"],"snow pit":["M3"]}` |
| `n_keywords` | 数组长度 |
| `reviewed` | 0（未经人工复核的统一填 0） |
| `run_id` | 本次运行 |

### 导出 CSV

```
record_id,n_keywords,keywords_final,source_methods,has_description,data_type,source_adapter
```

`keywords_final` 与 `source_methods` 在 CSV 里用 JSON 字符串，`csv` 模块负责转义。

### 关键规则

1. **优先用映射后的受控词**：候选若映射成功，`keywords_final` 存 `gcmd_term`，不存自由词
2. **去重后置**：映射后可能出现「两个自由词映射到同一个受控词」，只保留最高分的那个
3. **只输出 5 个**：`keywords_final` 最多 5 个
4. **每条都要能追溯**：`source_methods` 必须覆盖 `keywords_final` 里的每一个词

## 6. 验收标准

- [ ] `results` 表 7,163 行，与主口径一致（`SELECT COUNT(*)` 核对）
- [ ] `output/results_full.csv` 行数 = 7,163，每行 `n_keywords` ≤ 5
- [ ] **`source_methods` 的 key 集合 == `keywords_final` 的元素集合**（用代码验证，不是眼看）
- [ ] 映射成功率报出：`mapped / total`，与 A7 声称的候选映射率一致
- [ ] 空结果记录数（`n_keywords = 0`）单列报出。**这很正常**，但要有数字
- [ ] 有描述 / 仅标题两层的平均关键词数分别报出（预期前者明显高于后者）
- [ ] 连跑两次，CSV 逐字节一致

## 7. 禁止

- 不要把 8,009 条都跑（846 条是软删除，decision-log D1 已定主口径 7,163）
- 不要给软删除记录也写进 `results`（附录要单独出，不能混）
- 不要在这一步改映射规则（要改回去找 A，走 RG3）
- 不要手工修补个别记录（要修就改规则重跑）
- 不要把 `keywords_final` 写成无序集合（gold 是有序的，评测按位置无关但排序影响人工复核）

## 8. 审查

```
开工前：RG1
完成后：RG2（重点：source_methods 与 keywords_final 是否严格对齐）
数字部分：RG4（7,163 / 映射率 / 空结果数，三个数都要给分母）
合并前：RG5
```

---

## 卡住时

```bash
python scripts/task.py check T-B9
python scripts/task.py block T-B9 --why "等 A7 的映射表 v2"
```

在等 A7 时，可以先用 **mapping v1**（精确匹配种子）跑一遍全量，
把管线跑通、把耗时测出来，但**不要提交结果 CSV**——那是占位产物，容易被误当最终交付。
