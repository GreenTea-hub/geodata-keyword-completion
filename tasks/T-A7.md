<!--
task: T-A7
owner: A
day: D4-D6
title: 映射表 v2（覆盖流水线候选）
need:
  - output/candidate_vocab.csv | T-B8 | 流水线实际产出的候选词频表
  - assets/gcmd.json | T-A2 | GCMD 词表（含 6 层路径）
out:
  - docs/mapping-rules.md
-->

# T-A7｜映射表 v2（覆盖流水线候选）

**角色**：A　**日期**：D4–D6　**前置**：等 B8 的 `output/candidate_vocab.csv`

> **状态（12-04）**：✅ 已完成。主表已由 v2 替换（987 行 / 987 键），走 RG3，
> 见 `docs/decision-log.md` D13。自检用 `python assets/verify_mapping.py`（15 条断言）。

---

## 1. 你可以修改

```
assets/mapping.csv
docs/mapping-rules.md        （新建）
```

## 2. 你只读、禁止修改

```
assets/gcmd.json
docs/metrics.md
docs/decision-log.md
pipeline/  eval/  db/  service/
```

## 3. 背景

`assets/mapping.csv` 的 v1 是**自动生成的精确匹配种子**：现有 11,991 条关键词里，
能一字不差命中 GCMD 的只有 1,353 个去重词，加权命中率 **8.7%**（9,960 / 114,160）。

但流水线（M3）会吐出一批**词表里没有的自由词**。这些词如果不映射，
补全结果里受控词占比就上不去，口径 A 命中率会一直卡在 20% 左右。

所以这一步是纯人工的语义工作：把候选词按规则映射到 GCMD 最近的条目。
**这是本项目唯一必须人做、AI 替代不了的部分。**

## 4. 输入

**B8 的产出**（约 3,000–8,000 行，按频次降序）：

```
free_keyword,freq,n_records,sources,example_title
sea surface temperature,412,380,dataone|zenodo,"Global SST 1982-2016"
sea-ice concentration,233,201,stac|dataone,"Arctic sea ice concentration"
snow pit,7,6,pangaea,"Snow pit measurements at ...
```

**GCMD 结构**（`assets/gcmd.json`）：

```json
{"terms": [{"name": "SEA ICE", "level": "Term", "level_num": 3,
            "path": ["EARTH SCIENCE","CRYOSPHERE","SEA ICE"],
            "path_str": "EARTH SCIENCE > CRYOSPHERE > SEA ICE",
            "uuid": "..."}], "count": 3783,
 "ambiguous_names": {"SNOW": 4, ...}}      ← 585 个同名多义词
```

## 5. 产出规格

### 5.1 `assets/mapping.csv` 增补

**列名与列序绝对不能改**，只能是这 6 列：

```
free_keyword,gcmd_term,relation,gcmd_level,gcmd_path,src_freq
```

| 列 | 规则 |
|---|---|
| `free_keyword` | **小写归一**（`strip().lower()`，连续空白压成一个空格） |
| `gcmd_term` | GCMD 里的**规范写法**（全大写） |
| `relation` | `exact` / `synonym` / `manual` 三选一 |
| `gcmd_level` | 命中项的层级名（Category/Topic/Term/Variable_Level_1…） |
| `gcmd_path` | 完整路径 `A > B > C`，用于消歧 |
| `src_freq` | 源词频，可留空 |

`relation` 的判定标准：

- `exact` —— 归一后完全相等（只差大小写/空格）
- `synonym` —— 同义、缩写、单复数、连字符差异（`sst` → `SEA SURFACE TEMPERATURE`）
- `manual` —— 上下位、部分匹配等需要人判断的（`arctic ocean` → `OCEANS`）

### 5.2 `docs/mapping-rules.md`

每条规则一行，带编号，**必须能被另一个人照着判定**：

```markdown
| 编号 | 从 | 到 | relation | 依据 |
|---|---|---|---|---|
| M-001 | sst, sea surface temp | SEA SURFACE TEMPERATURE | synonym | 领域通用缩写 |
| M-002 | sea-ice, seaice | SEA ICE | synonym | 连字符/连写差异 |
| M-003 | 复数为唯一差异时 | 单数形式 | synonym | 结尾 s/es 归一 |
| M-004 | 区域名（arctic ocean 等） | 最近的 GCMD 区域项 | manual | 地理限定不当主题词 |
```

**规则优先于逐条映射**：先用规则批量处理，剩下无法套规则的再逐条人工判断，
逐条的也要有依据列。

## 6. 验收标准

- [ ] **映射率如实报告，不设百分比下限**。两个口径必须同时给出并注明分母：

      ```python
      # 口径 1（按词数）：覆盖的候选词数 / 候选词总数
      # 口径 2（按实例）：覆盖候选词的频次之和 / 全部候选词频次之和
      # 分母 = B8 交付的 output/candidate_vocab.csv 中经 A8 规则判定为真主题词的词
      ```
      实测结果：**10.3%（词）/ 20.1%（实例）**（12-04 换主表后；换表前为 10.0%/20.0%）。
      卡片的原目标 43.5% 经实测**不可达**，理由与证据见
      `docs/mapping-rules.md` §3.5 / §4.4 与 `docs/decision-log.md` D12。
      **不许为了凑 43.5% 而放宽映射标准或更换分母。**
- [ ] `assets/mapping.csv` 列名、列序、值域未变；**每个小写 `free_keyword` 键唯一**
      （原「`wc -l` 比 v1 增加」的要求已作废，理由见 `decision-log.md` D11：
      v1 的 1,362 行里只有 836 个唯一小写键，归一后行数必然下降）
- [ ] 每条新增映射在 `mapping-rules.md` 能追到一条规则编号
- [ ] 同名多义词有明确消歧（举 `SEA ICE` 与 `SNOW` 两例说明怎么按父路径选）
- [ ] 用脚本验证 CSV 可被 `csv.DictReader` 正常读取，无列数错行
- [ ] 所有人工否决的映射在 `mapping_candidates.csv` 有 `review=N` + `note` 说明原因

## 7. 禁止

- 不要改 CSV 的列名或顺序（下游 `merge.py` 按位置读）
- 不要把 `gcmd_term` 写成自由词（必须是 GCMD 里真实存在的 `name`）
- 不要让 agent 批量"生成"同义词而不人工核对 —— 这一步的价值就在于人工判断，
  机器生成的关系在答辩时你解释不清依据
- 不要顺手改 `docs/metrics.md` 的命中率定义

## 8. 审查

```
开工前：RG1（说明你打算映射多少条、用什么规则）
完成后：RG2（open → 输出审查框 → 停下等判断）
合并前：RG5（由 B 或 C 审，你自己不能合）
```

---

## 卡住时

```bash
python scripts/task.py check T-A7      # 看 B8 交了没
python scripts/task.py block T-A7 --why "等 B8 的候选词频表"
```

在等 B8 的两天里不要空转 —— 先做 `T-A8`（审计判定规则），它只依赖已就绪的 `gcmd.json`。
