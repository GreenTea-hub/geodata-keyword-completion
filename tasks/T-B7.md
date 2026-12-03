<!--
task: T-B7
owner: B
day: D5
title: 仅标题记录策略（3,666 条）
need:
  - pipeline/merge.py | T-B4 | 合并逻辑
  - derived/kw.sqlite | T-C3 | 全量快照
out:
  - pipeline/title_only.py
-->

# T-B7｜仅标题记录策略

**角色**：B　**日期**：D5　**前置**：`T-B4`

---

## 1. 你可以修改

```
pipeline/title_only.py        （新建）
```

## 2. 你只读、禁止修改

```
pipeline/ 下其他脚本
docs/metrics.md
```

## 3. 背景

这是全项目最重要的一个事实：**主口径 7,163 条缺失记录里，有 3,666 条（51.2%）连描述都没有。**

这批记录 M3（统计提取）和 M2（相似度）都几乎失效——没有描述就没有上下文。
如果不管它们，整体 F1 会被这一层拖低，而且错误分析里说不清原因。

**你的任务不是把它们的 F1 救到和有描述一样高**（那不现实），而是：
让它们有一个**明确、可解释、可评估**的处理方式，并在报告里分层呈现。

## 4. 输入

```sql
SELECT record_id, title, data_type, source_adapter, title_len
FROM records
WHERE n_keywords = 0 AND is_deleted = 0 AND has_description = 0;
-- 3,666 条
```

## 5. 产出规格

```bash
python pipeline/title_only.py --mode m1_only --out output/title_only.jsonl
python pipeline/title_only.py --report --out output/title_only_report.json
```

### 三种候选策略，实现后**对比选优**（至少实现前两种）

| 模式 | 做法 | 预期 |
|---|---|---|
| `m1_only` | 只用 M1 在标题上匹配 | 精确率高、召回低 |
| `class_prior` | 退回到该 `data_type` 下最高频的受控词（如 cryosphere → `SNOW/ICE`） | 召回虚高、精确率低，**仅作为下限对照**，不能进主结果 |
| `combined` | M1 命中数 ≥2 时用 M1；否则只给 1 个类别词 | 折中 |

`--report` 输出：

```json
{"n_records": 3666,
 "m1_only":       {"coverage": 0.38, "avg_candidates": 1.4},
 "class_prior":   {"coverage": 1.0,  "avg_candidates": 1.0},
 "combined":      {"coverage": 0.62, "avg_candidates": 1.6},
 "chosen": "m1_only",
 "reason": "class_prior 覆盖率虽高但精确率不可评估，属自欺"}
```

## 6. 验收标准

- [ ] 三种模式都能跑（`m1_only` / `class_prior` / `combined`）
- [ ] `--report` 给出覆盖率与平均候选数对照表
- [ ] 明确选出一种进主结果，并在 JSON 的 `reason` 里写理由
- [ ] 在 50 条仅标题样例上人工看 10 条，判断候选是否"至少不荒谬"
- [ ] `title_len` 分布一并报出（≤40 / 41–80 / >80 三档的覆盖率）
- [ ] **不能**把 `class_prior` 的结果直接当主结果（它是下限对照）

## 7. 禁止

- 不要为了让这一层 F1 好看而放宽匹配规则（分母是同一套金标）
- 不要把仅标题记录从评测里剔除（decision-log D4 已明确纳入主口径）
- 不要用 `data_type` 直接当关键词（`cryosphere` 不是 GCMD 词，需改成对应的受控词）
- 不要在这一层做任何"猜测式"补全（例如从 `source_adapter` 推主题）

## 8. 审查

```
开工前：RG1
完成后：RG2（重点：策略选择的理由是否站得住，而不是覆盖率高低）
合并前：RG5
```

---

## 卡住时

本卡依赖 `T-B4`。若 merge 未就绪，可以先用 M1 的输出直接做 `m1_only` 模式，
但要 `python scripts/task.py block T-B7` 记录，避免 main 上出现不一致的实现。
