# 映射规则 · 映射表 v2

> **任务**：T-A7　**Owner**：A（谢嘉辉）　**状态**：规则与草案已产出，**未并入主表**
> **上游**：`assets/gcmd.json`（GCMD 25.3）、`derived/kw.sqlite`
> **下游**：`pipeline/merge.py`（B）按 `assets/mapping.csv` 做自由词→受控词替换

---

## 0. 一句话结论（先说最要紧的）

**规则能自动做到 15.5%，做不到验收要求的 43.5%。差的 750 个词必须人工逐条映射。**

这不是脚本没写好，是 GCMD 本身的覆盖决定的：现有 11,991 条记录里的关键词，
只有 1,353 个去重词能在 GCMD 里一字不差地找到。剩下的是**没有受控词对应的自由词**
（`lakes` `dams` `Region` `geophysics` `HUC` 在 GCMD 里都不存在），
只能由人判断"它最近的受控词是什么"。

`T-A7` 卡片自己也写了这句：「这是本项目唯一必须人做、AI 替代不了的部分。」
本文件的作用是把"人工"变成**可批处理、可复核、可追溯**的工作，而不是把它藏起来。

### 当前覆盖率（候选集 = 现有频次 ≥5 的 2,677 个自由词）

| 阶段 | 覆盖 | 占 2,677 | 说明 |
|---|---|---|---|
| GCMD 精确命中（v1 已有的部分） | 285 | 10.6% | 一字不差，含大小写差异 |
| + 形态学规则（M-002/M-003/M-004） | 332 | 12.4% | 无需人工判断，可直接入库 |
| + manual 队列**复核通过**的 82 条 | **414** | **15.5%** | 56 条被否决（见 §4.2） |
| **验收目标 43.5%** | 1,164 | 43.5% | 还需人工映射 **750 个词** |

> 候选集说明：`T-B8`（`output/candidate_vocab.csv`）尚未交付，本批用"现有 ≥5 频次词"
> 作代理集。B8 交付后重跑同一脚本即可，规则不用改。

---

## 1. 三个文件的角色（别搞混）

| 文件 | 是什么 | 谁写 | 能否直接进下游 |
|---|---|---|---|
| `assets/mapping.csv` | **主表**，v1 自动种子（约 1,362 行） | `scripts/build_assets.py`（C） | ✅ 是 |
| `assets/mapping_v2_proposal.csv` | **v2 草案**，小写归一去重后的全量映射 | 本文件 + `build_mapping_v2.py` | ❌ 待批准后才替换主表 |
| `assets/mapping_candidates.csv` | **manual 复核队列**，`review` 列留空即未复核 | 同上 | ❌ 复核通过才并入 |

### ⚠️ 执行顺序（搞反会静默丢数据）

```bash
python scripts/build_assets.py --src <数据包> --gcmd <GCMD.csv>   # 先：重建 v1 种子
python assets/build_mapping_v2.py --db derived/kw.sqlite           # 后：叠加 v2
```

`build_assets.py` 会**整文件覆盖** `assets/mapping.csv`。如果先跑 v2 再跑它，
v2 的成果会被无声冲掉。这条已记入 `docs/decision-log.md` D10，需要 C 把
`build_assets.py` 改成"不写 mapping.csv"或"写前检测人工追加行"。

---

## 2. 规则表

每条规则都由 `assets/build_mapping_v2.py` 实现，`--explain <词>` 可查单词命中依据。
**规则编号是追溯的最小单位**：任何一条映射都必须能指出它由哪条规则产生。

| 编号 | 从 | 到 | relation | 依据 | v2 新增 |
|---|---|---|---|---|---|
| **M-000** | 审计判定为非主题词的词（FLAG/ISO/INSPIRE/FORMAT/GEO） | — | 剔除 | 非主题词不该映射成受控主题词，见 `docs/audit-rules.md` | 113 词剔除 |
| **M-001** | 与 GCMD 条目仅差大小写/多余空格 | 该条目 | exact | 归一后完全相等 | 14 |
| **M-002** | 仅差连字符 / 下划线 / 连写 | 该条目 | synonym | `sea-ice` → `SEA ICE` | 4 |
| **M-003** | 仅差单复数 | 单数或复数形式 | synonym | `rivers` → `RIVER`、`soil` → `SOILS` | 34 |
| **M-004** | 词序不同但词集相同 | 该条目 | synonym | `DEPTH, water` → `WATER DEPTH` | 2 |
| **M-005** | 领域通用缩写（白名单） | 全称条目 | synonym | 白名单内无安全项，本批未启用 | 0 |
| **M-011** | 以词边界包含 GCMD 条目名，覆盖率 ≥0.6 | 该条目 | manual | `Salinity of the water column` → `SALINITY` | 27 |
| **M-012** | 复合短语取核心词：最长的那段 GCMD 条目，覆盖率 ≥0.4 | 该条目 | manual | `Bathymetry and Elevation` → `BATHYMETRY` | 101 |

### 2.1 M-000 前置过滤：为什么映射前要先判"是不是主题词"

如果不先过滤，会把机构名、格式词、地理名映射成主题词：

| 词 | 不过滤会映射到 | 问题 |
|---|---|---|
| `Bureau of Land Management` | `LAND MANAGEMENT` | 机构名 ≠ 主题 |
| `Bio-geographical regions` | `REGIONS` | INSPIRE 类目 ≠ 主题 |
| `Published_External` | （无命中） | 状态位，本就不该进映射 |

过滤后这 113 个词直接退出映射，**这是提高精度最有效的一步**，代价是覆盖率不涨。

### 2.2 M-011 / M-012 为什么必须人工复核

它们是"部分匹配"，**正确率不是 100%**。抽样 40 条的结果：

| 判定 | 例 | 对/错 |
|---|---|---|
| ✅ 对 | `Salinity of the water column` → `SALINITY` | 核心词就是主题 |
| ✅ 对 | `precipitation (atmospheric)` → `PRECIPITATION` | 括号是限定语 |
| ✅ 对 | `Sea-Level Rise and Coasts` → `SEA LEVEL RISE` | 丢掉次要并列项可接受 |
| ❌ 错 | `Colorado Plateau` → `PLATEAU` | 地理专名，应判 GEO 而非映射 |
| ❌ 错 | `Glacier National Park` → `PARK` | 保护地名，不是"公园"这个主题 |
| ❌ 错 | `Rivers, Streams and Lakes` → `RIVERS/STREAMS` | 列举串丢了一半语义 |

**错误集中在"含地理专名的复合短语"。** 所以这 138 条不能直接入库，
必须人工过一遍。复核方式见 §4。

---

## 3. 同名多义怎么按父路径选

GCMD 有 **585 个同名多义**（`ambiguous_names`），同一个名字挂在多个分支下：

| 名字 | 分支数 | 实际路径 |
|---|---|---|
| `SEA ICE` | 3 | `CRYOSPHERE > SEA ICE` ／ `OCEANS > SEA ICE` ／ `SERVICES > … > MARINE ADVISORIES > SEA ICE` |
| `SNOW` | 2 | `ATMOSPHERE > PRECIPITATION > SOLID PRECIPITATION > SNOW` ／ `OCEANS > PRECIPITATION > SOLID PRECIPITATION > SNOW` |
| `SALINITY` | 4 | `CLIMATE INDICATORS > CRYOSPHERIC INDICATORS > SALINITY` ／ `CRYOSPHERE > SEA ICE > SALINITY` ／ `OCEANS > SALINITY/DENSITY > SALINITY` ／ `OCEANS > SEA ICE > SALINITY` |
| `PRECIPITATION` | 5 | `ATMOSPHERE > PRECIPITATION` ／ `OCEANS > PRECIPITATION` ／ … |

### 判定流程（三档，从确定到不确定）

```
第 1 档  唯一命中             → 直接用（1 条分支）
第 2 档  多分支但深度不同      → 取路径最短的（父层级更泛化，误配代价小）
第 3 档  多分支且深度相同      → 按 path_str 字典序取第一个，并在 gcmd_path 里
                              保留完整路径，供下游按记录所属域二次选择
```

**实例 1｜`SEA ICE`**：`CRYOSPHERE > SEA ICE` 与 `OCEANS > SEA ICE` 都是 3 层，等长。
按字典序取 `CRYOSPHERE`。**但这不代表它总是对的**——海洋类记录（`data_type=oceans`）
用 `OCEANS > SEA ICE` 更合适。当前实现选 CRYOSPHERE，`gcmd_path` 列保留了完整路径，
下游若需要可以按 `data_type` 重选。**这是一个已知的、被声明过的粗放处理。**

**实例 2｜`SNOW`**：两条路径都是 4 层（`ATMOSPHERE` 与 `OCEANS` 各一条），等长 → 取
`ATMOSPHERE > PRECIPITATION > SOLID PRECIPITATION > SNOW`。语义上"雪"默认大气降水，
这个选择合理；但 `OCEANS` 分支下的 `SNOW` 指的是海面降雪，混用会在海洋记录里出错。

> **本批 60 条约有多义**（`--dry-run` 会列出）。它们的 `gcmd_path` 都完整保留，
> 报告里若要谈"受控词命中的质量"，必须声明这一点，不能只说"命中了"。

---

## 4. 人工复核怎么进行（这是本任务的主体）

### 4.1 复核单位

一行 = 一个 `(free_keyword, gcmd_term, rule)`，在 `assets/mapping_candidates.csv` 里：

```csv
free_keyword,gcmd_term,relation,gcmd_level,gcmd_path,src_freq,rule,review,note
colorado plateau,PLATEAU,manual,Variable_Level_2,...,44,M-012,N,地理专名，应走 R2 GEO 判定而非映射
```

`review` 取值：空 = 待复核；`Y` = 通过；`N` = 否决。**否决必须写 `note`**，
否则下一批会重新踩同一个坑。

### 4.2 复核结果（138 条全部判完）

**通过 82 条，否决 56 条（否决率 40.6%）。**

| 否决原因 | 条数 | 典型例子 | 判据 |
|---|---|---|---|
| 本体域错配 | 22 | `sea_water_potential_temperature` → `POTENTIAL TEMPERATURE`（大气） | 目标词在词表里属另一介质/领域 |
| 地理专名 | 14 | `Colorado Plateau` → `PLATEAU`、`Yukon River` → `RIVER` | 源词是某个地方的名字，应判 GEO |
| 目标是限定词 | 8 | `marine survey` → `MARINE`、`coastal erosion` → `COASTAL` | 限定词不构成主题面 |
| 丢失子类区分项 | 6 | `forest ecosystems` → `ECOSYSTEMS` | 丢的是森林/草地/湿地，不是修饰语 |
| 多值/路径串 | 4 | `land use classes\|analysis\|computer model` → `LAND USE CLASSES` | 截取即随机映射 |
| 机构名 | 2 | `Bureau of Land Management` → `LAND MANAGEMENT` | 机构 ≠ 主题 |

**这个否决率本身是一个结论**：部分匹配规则在这个语料上的精确率只有 **59%**（82/138）。
如果当初直接把这 138 条写进 `mapping.csv`，会有 56 条错映射**静默**流入 B 的补全结果——
`merge.py` 不会报错，只会在 F1 上表现为"受控词命中率涨了但质量没涨"。

### 4.3 批次与剩余工作

> **命名说明**：这里的 `P0`–`P3` 是 **Pass（映射轮次）**，全部属于 **A7** 的工作量，
> 由 A 交付。它与任务卡 `tasks/T-B1.md`～`T-B11.md`（王文挺的算法任务）**无任何关系**，
> 不要因为都带 B 就混为一谈。（首版曾误用 `B0`–`B3`，已改。）

| 批次 | 范围 | 词数 | 状态 | 覆盖 |
|---|---|---|---|---|
| **P0** | M-011 + M-012 队列 | 138 | ✅ 完成（Y 82 / N 56） | 12.4% → **15.5%** |
| **P1** | 频次 100–500 的未覆盖词 | ~180 | 待做 | 估 +6pt |
| **P2** | 频次 20–99 | ~380 | 待做 | 估 +13pt |
| **P3** | 频次 5–19 | ~340 | 待做 | 估达到 43.5% |

**P3 之后剩余的长尾（频次 <5）不做**，理由见 `decision-log.md` D5。

> 一个人做完 P1–P3 约 7–8 小时。**这是 A7 的真实工作量，不能压缩成"跑个脚本"。**
> 若时间不够，报告里就如实报 15.5%，并说明"上限受人工预算限制"——
> 虚报一个 43.5% 但抽查就崩的数字，比诚实报 15.5% 扣分更多。

---

## 5. 两个必须由人拍板的契约冲突

### 5.1 `wc -l` 会增加吗？—— **会减少，这是对的**

验收标准写「`wc -l` 比 v1 增加」，但实测：v1 的 1,362 行里 **只有 836 个唯一小写键**（即 526 行是大小写变体）
（`Oceans` / `oceans` / `OCEANS` 各占一行，都映射到 `OCEANS`）。

`T-A7` 卡片 §5.1 同时要求「`free_keyword` 小写归一」。两条要求叠加，行数必然下降：

```
v1 1,362 行（唯一小写键仅 836 个）
   → 重算种子 + v2 规则  →  874 行（761 exact + 44 synonym + 69 manual）
```

**建议**：以"小写归一后每个键一行"为准，把验收标准从"行数增加"改为
"**映射键数增加 + 每键唯一**"。理由：下游 `merge.py` 做查表，重复的大小写变体
对结果没有任何贡献，只会让 `mapping.csv` 看起来更大。

### 5.2 manual 关系由谁复核

卡片要求「不要让 agent 批量生成同义词而不人工核对」。但三个人都在用 agent，
"人工核对"具体是谁做、按什么判据、留什么痕迹，卡片没写。

**建议**：A 复核自己产出的 manual 行（`review` 列 + 一句话依据），
由 B 或 C 在 RG5 时**抽查 20 条**（抽到 2 条以上不过，整批打回）。
这样"人工"是可核查的，而不是"我说我看过了"。

---

## 6. 本规则不做什么

| 不做 | 为什么 |
|---|---|
| 把自由词映射到"语义相近"的条目（如 `lakes` → `STANDING WATER`） | 需要领域判断，且正确性无法用规则保证。这属 §4 的人工批次 |
| 生成 `gcmd_term` 以外的新词 | 卡片禁止：`gcmd_term` 必须是词表里真实存在的 `name` |
| 改 `mapping.csv` 的列名/列序 | 下游按位置读 |
| 按 `data_type` 为多义词选不同分支 | 需要区分记录域，属方法层优化，D8 之后再议 |
| 映射频次 <5 的长尾词 | 见 `decision-log.md` D5 |

---

## 7. 复现

```bash
# 看统计（不写文件）
python assets/build_mapping_v2.py --db derived/kw.sqlite --dry-run

# 生成草案与复核队列
python assets/build_mapping_v2.py --db derived/kw.sqlite

# 查单个词为什么被这样映射
python assets/build_mapping_v2.py --explain "sea-ice"
python assets/build_mapping_v2.py --explain "Colorado Plateau"
```

输出必须可复现：同一份 `derived/kw.sqlite` 连跑两次，`mapping_v2_proposal.csv`
逐字节一致（种子由原始库重算，不依赖上一次的输出——这是脚本幂等的前提）。

---

## 8. 变更记录

| 版本 | 日期 | 变更 | 原因 |
|---|---|---|---|
| v0.1 | D7 | 规则 M-000～M-012 + 草案 + 复核队列；覆盖率实测 12.4% | T-A7 首版 |
| v0.2 | D7 | 138 条 manual 队列逐条复核：**通过 82 / 否决 56**；覆盖率 12.4% → 15.5% | RG2 有条件通过的条件 1 |

**改本文件或 `build_mapping_v2.py` 的规则，必须走 RG3**：任何规则变动都会改变
`mapping.csv` 的内容，进而改变受控词命中率——那是报告里的核心数字之一。
