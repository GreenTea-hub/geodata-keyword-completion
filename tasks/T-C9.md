<!--
task: T-C9
owner: C
day: D7
title: audit_stats 审计统计
need:
  - docs/audit-rules.md | T-A8 | 三类审计判定规则
  - assets/mapping.csv | T-A7 | 映射表 v2（判断是否受控）
out:
  - output/audit_stats.csv
-->

# T-C9｜audit_stats 审计统计

**角色**：C　**日期**：D7　**前置**：等 `T-A8` 的判定规则

---

## 1. 你可以修改

```
eval/audit.py
output/audit_stats.csv
```

## 2. 你只读、禁止修改

```
docs/audit-rules.md    ← A 定的规则，你实现它，不要改
assets/mapping.csv
derived/kw.sqlite      ← 只读
```

## 3. 背景

A9 要写审计报告，但他不能自己去查数据库算数（那样数字不可复现）。
所以你把规则变成代码，跑出统计表，他拿表写报告。

**你的职责边界**：只实现规则，不判断规则对不对。规则写得不清楚就回去问 A，
不要自己"补充理解"——那样 A9 的数字和 A8 的规则就对不上了。

## 4. 输入

`docs/audit-rules.md` 里的三类判定（R1/R2/R3），以及它们依赖的词表/模式。

```sql
-- 现有关键词的原始形态
SELECT record_id, keywords_raw, source_adapter, data_type
FROM records
WHERE n_keywords > 0 AND is_deleted = 0;    -- 10,070 条
```

## 5. 产出规格

```bash
python eval/audit.py --rules docs/audit-rules.md \
                     --db derived/kw.sqlite \
                     --out output/audit_stats.csv
```

### CSV 格式

```
dimension,bucket,metric,value,n
overall,,non_controlled_rate,0.87,10070
overall,,junk_rate,0.21,10070
overall,,synonym_group_count,412,
overall,,synonym_affected_records,3105,10070
source_adapter,stac,non_controlled_rate,0.19,1415
source_adapter,gbif,non_controlled_rate,0.94,1853
data_type,paleoclimate,non_controlled_rate,0.71,77
junk_type,published_flag,count,1126,
junk_type,institution,count,390,
junk_type,format_word,count,400,
junk_type,category,count,1176,
```

### 三个维度必须都有

1. `dimension=overall` —— 整体三个指标
2. `dimension=source_adapter` —— 11 个源各一行
3. `dimension=data_type` —— 10 个学科各一行

### 关键口径（写进 PR）

- **分母**：用 10,070 条（活跃且有关键词的记录），不是 20,000、也不是 11,991
- **加权方式**：按关键词**出现次数**加权，还是按**去重词**计？两者差别很大
  （8.7% 是按出现次数加权算的）。**两种都输出**，标注清楚
- **同义组数**：归一分组后 size>1 的组数，以及涉及的记录数

## 6. 验收标准

- [ ] 三个维度齐全（overall / 11 源 / 10 学科）
- [ ] 三个指标齐全（非受控词率 / 垃圾词率 / 同义组数）
- [ ] 加权口径写明，且两种加权都给
- [ ] `junk_type` 子类count 与 A8 定义的子类一一对应
- [ ] 抽 5 条记录人工验证：按 A8 规则判定的结果与脚本一致
- [ ] 数字自洽：`non_controlled_rate` 与基线 8.7% 的关系能解释（一个是去重词口径，
      一个是出现次数口径，互补数不等于 1，要说清为什么）
- [ ] 同时写入 `audit_stats` 表（供 Flask `/audit/keywords` 查询）

## 7. 禁止

- 不要自己解释 A8 的规则（不清楚就 block，问 A）
- 不要把 `n` 空着（每个率都要有分母）
- 不要用 `citation_count` / `cnci_score` 做任何交叉分析（整列为 0）
- 不要在审计里下"数据质量差"的结论（那是 A9 的报告）

## 8. 审查

```
开工前：RG1
完成后：RG2（A 必须看：他的规则有没有被正确实现）
数字部分：RG4
合并前：RG5
```

---

## 卡住时

```bash
python scripts/task.py check T-C9
python scripts/task.py block T-C9 --why "等 A8 的审计判定规则"
```

A8 未就绪时，可以先实现 `overall` 维度的非受控词率（只需要 `mapping.csv`），
这部分不依赖 A8 的垃圾词定义。
