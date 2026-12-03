<!--
task: T-B8
owner: B
day: D6
title: 导出候选词频表（给 A7 映射用）
need:
  - pipeline/m1_vocab.py | T-B2 | M1 候选
  - pipeline/m3_stat.py | T-B3 | M3 候选
  - pipeline/m2_similar.py | T-B6 | M2 候选
out:
  - output/candidate_vocab.csv
-->

# T-B8｜导出候选词频表

**角色**：B　**日期**：D6　**前置**：`T-B2` + `T-B3` + `T-B6`

---

## 1. 你可以修改

```
output/candidate_vocab.csv
pipeline/export_vocab.py     （新建）
```

## 2. 你只读、禁止修改

```
assets/gcmd.json
assets/mapping.csv
```

## 3. 背景

A 要做映射表 v2，但他不知道该映射哪些词——他不能把 32,677 个自由词全映射一遍
（73% 的词只出现 1 次，映射它们毫无收益）。

所以要由你把**流水线实际产出的候选词**统计出来，按频次排序交给他。
**这份文件的质量直接决定 A7 的工作量。**

## 4. 输入

三路输出的 JSONL（`output/m1.jsonl` / `m3.jsonl` / `m2.jsonl`），
或直接从 `derived/kw.sqlite` 的 `candidates` 表读。

## 5. 产出规格

```bash
python pipeline/export_vocab.py --db derived/kw.sqlite --out output/candidate_vocab.csv
```

CSV 列**固定 5 列，顺序不能变**：

```
free_keyword,freq,n_records,sources,example_title
sea surface temperature,412,380,dataone|zenodo,"Global SST 1982-2016"
sea-ice concentration,233,201,stac|dataone,"Arctic sea ice concentration"
```

| 列 | 说明 |
|---|---|
| `free_keyword` | 候选原文（**保留原大小写**，A7 负责归一） |
| `freq` | 出现总次数 |
| `n_records` | 涉及多少条记录 |
| `sources` | 出现的 `source_adapter`，`\|` 分隔，按频次降序 |
| `example_title` | 一个能让人看懂的示例标题（≤80 字） |

### 排序与截断

- 按 `freq` 降序
- **只导出 `freq >= 3` 的词**（更低的映射收益不抵人工成本，在文档里说明这个阈值）

### 附带的统计（写进 PR 描述）

- 总候选词数（去重）／导出条数
- 已在 `mapping.csv` 里的词占比（A 只需要处理剩下的）
- freq 分布：≥100 / 10–99 / 3–9 各多少

## 6. 验收标准

- [ ] CSV 5 列，顺序固定，可被 `csv.DictReader` 正常读
- [ ] `freq >= 3` 过滤生效
- [ ] 排序按 `freq` 降序
- [ ] 在 PR 里给出"总词数 / 已映射占比 / 待人工处理条数"三个数
- [ ] 抽查 10 行，`example_title` 与该词确实相关（不是随机标题）
- [ ] 中文引号/逗号导致的 CSV 转义问题已处理（用 `csv` 模块写，不要手拼字符串）

## 7. 禁止

- 不要在这里做任何映射（不写 `gcmd_term`）
- 不要归一化 `free_keyword`（保留原文，A7 有自己的归一化规则）
- 不要把 `freq < 3` 的词也导出（会让 A7 的工作量翻倍且收益极低）
- 不要手工编辑这个 CSV（它是脚本产物，要能重跑）

## 8. 审查

```
开工前：RG1
完成后：RG2（A 必须看，因为这是他下一张卡的输入）
合并前：RG5
```

---

## 卡住时

```bash
python scripts/task.py check T-B8
python scripts/task.py block T-B8 --why "等 M2 首版"
```

少一路也能先交（M1+M3），但要在 PR 里写明"暂缺 M2，A7 可先开工"，
否则 A 会白等。**主动通知比自己硬撑更重要。**
