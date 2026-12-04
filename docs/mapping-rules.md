# 映射规则 · 映射表 v2

> **任务**：T-A7　**Owner**：A（谢嘉辉）　**状态**：规则与草案已产出，**未并入主表**
> **上游**：`assets/gcmd.json`（GCMD 25.3）、`derived/kw.sqlite`
> **下游**：`pipeline/merge.py`（B）按 `assets/mapping.csv` 做自由词→受控词替换

---

## 0. 一句话结论（先说最要紧的）

**规则能自动做到 10.0%（按词数）/ 20.0%（按实例），做不到验收要求的 43.5%——
而且不是工作量问题：4,165 个未映射词里，GCMD 真的有对应的只有约 489 个，
全部人工做完，上限也只有 20.6%（详见 §4.4）。**

真正的瓶颈不是脚本，是**本体粒度不匹配**：GCMD 是"细粒度变量"导向的词表，
而本语料的高频词恰恰是"学科大类"。数据里出现最多的词——`climate change`×1,343、
`biodiversity`×1,047、`taxonomy`×909、`climate`×828、`remote sensing`×776——
**在 GCMD 里全部没有对应条目**（详见 §3.5）。这不是拼写问题，任何规则都补不上。

`T-A7` 卡片自己也写了这句：「这是本项目唯一必须人做、AI 替代不了的部分。」
本文件的作用是把"人工"变成**可批处理、可复核、可追溯**的工作，而不是把它藏起来。

### 当前覆盖率（候选集 = `T-B8` 交付的 `output/candidate_vocab.csv`）

B8 于 12-03 交付：5,762 行 CSV → 去重 **4,792 词 / 129,430 实例**。
其中按 A8 审计规则判定为**真主题词**的 **4,629 词 / 115,240 实例**（占 89.0%），
其余 163 词（3.4%）/ 14,190 实例（11.0%）是机构名、ISO/INSPIRE 类目、状态标志、
格式词、地理名。映射只应对真主题词发生，故分母取 4,629。

| 阶段 | 词数 | 占 4,629 | 实例 | 占 115,240 | 说明 |
|---|---|---|---|---|---|
| ① GCMD 精确命中（v1 已有的种子） | 423 | 9.1% | 20,157 | 17.5% | 一字不差，含大小写差异 |
| ② + 形态学规则（M-002/M-003/M-004） | 440 | 9.5% | 21,470 | 18.6% | 无需人工判断，可直接入库 |
| ③ + manual 队列**复核通过**的 82 条 | **464** | **10.0%** | **23,063** | **20.0%** | 56 条被否决（见 §4.2） |
| **验收目标 43.5%** | 2,014 | 43.5% | — | — | 还需人工映射 **1,550 个词** |

> **两个口径都要报，且必须写明是哪个。**
> 按词数 10.0% 难看但诚实；按实例加权 20.0% 才是 `metrics.md` 口径 A 要的数，
> 因为补全结果里受控词占比是按实例算的。
> 报告里只写一个数字会被追问，两个都写并说明差异来源，反而显得清楚——
> 差异说明**高频词已被覆盖，剩下的是长尾**。

> **分母变更记录**：首版（12-03）用的是代理集「现有频次 ≥5 的 2,677 个自由词」，
> 当时算出 15.5%。B8 交付后用真实候选集重算为 10.0%。
> **15.5% 这个数字作废，不要再引用。** 代理集偏小且偏向高频词，高估了覆盖率。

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

### 3.5 本体粒度错配：覆盖率天花板的真正原因

这一节是整个 A7 最值得写进报告的部分。**它解释的失败原因，是外部的、结构性的，
因此可以解释、可以辩护；只说"没做完"则不能。**

数据里频次最高的自由词，拿去 GCMD 查，结果如下（`assets/gcmd.json` 实测）：

| 自由词 | 候选频次 | GCMD 里有吗 | 最接近的条目 |
|---|---|---|---|
| `climate change` | 1,343 | ❌ | 只有 `CLIMATE CHANGE RESPONSES`（研究响应，不是现象本身） |
| `biodiversity` | 1,047 | ❌ | 只有 `BIODIVERSITY FUNCTIONS`（功能，不是多样性） |
| `taxonomy` | 909 | ❌ | 无 |
| `climate` | 828 | ❌ | 只有 `CLIMATE INDICATORS` / `CLIMATE FEEDBACKS` 等下位词 |
| `remote sensing` | 776 | ❌ | 无（GCMD 把它当观测手段，不是主题） |
| `modeling` | 719 | ❌ | 无 |
| `climatology` | 520 | ❌ | 只有 `TORNADO CLIMATOLOGY` |
| `earth sciences` | 514 | ❌ | 无 |
| `hydrology` | 432 | ❌ | 只有 `KARST HYDROLOGY` |
| `animalia` / `arthropoda` / `insecta` | 726 / 542 / 514 | ❌ | 无（GCMD 不收生物分类阶元名） |
| `geospatial` / `landscapes` | 418 / 409 | ❌ | 无 |

**这不是词表"漏收"，是两种词表设计哲学不同：**

```
GCMD 的假设：用户知道自己在找"海表面温度"还是"土壤湿度"，词典按变量切
本语料的假设：目录编者按学科归档，"这是气候变化的数据""这是生物多样性的数据"
```

所以 `BIODIVERSITY` 这种级别的基础概念，GCMD 里根本没有"它的位置"——
它下面直接就是几十个具体变量（物种丰度、遗传多样性……），**中间那一层不存在**。

**这带来三个可写进报告的结论：**

1. **覆盖率天花板是被外部的词表结构决定的，不是实现质量问题。**
   把上面 11 个词全部人工映射，按实例能涨约 8.6 个百分点（9,929/115,240）——
   但唯一的映射方式是强行指到一个语义更窄或更宽的下位/上位词，
   那会让"受控词命中率"这个指标失去意义。**宁可留空，不可错指。**

2. **它同时解释了 A8 的发现**（`EARTH SCIENCES`×1,062 全部落空）。
   当时以为是"复数写错"，真因是 GCMD 只有 `EARTH SCIENCE`（单数）作为根节点名，
   而根节点名通常不作为可标注术语。**两个任务从不同方向撞到同一堵墙。**

3. **答辩时的正确表述**是：「我们测出映射率上限约 10%（词）/ 20%（实例），
   瓶颈在于 GCMD 的粒度与这批目录的粒度不匹配，而不是我们的方法不够。
   若换用 AGROVOC 或 Wikidata 这类学科本位的词表，预计可显著提高，
   但那会使结果无法与既有基线比较。」——有归因、有替代方案、有放弃替代方案的理由。

**边界声明**：本节表格是"未覆盖的高频词"，不是"GCMD 的全部缺口"。
低频词里必然还有大量同类情况，本节只保留了频次 ≥400 的部分作为证据。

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
| **P0** | M-011 + M-012 队列 | 138 | ✅ 完成（Y 82 / N 56） | 12.4% → **15.5%**（旧代理集口径，已作废） |
| **P1** | 频次 ≥100 的未覆盖词 | 141 | 待做 | 可映射仅 10 词 → 实例 +1.9pt / 词数 +0.2pt |
| **P2** | 频次 20–99 | 866 | 待做 | 可映射 82 词（+3,261 实例） |
| **P3** | 频次 5–19 | 2,102 | 待做 | 可映射 267 词（+2,454 实例） |
| 长尾 | 频次 <5 | 1,056 | 不做（见 D5 决策） | 可映射 130 词（+434 实例） |

**上表的「可映射」是用 `assets/gcmd.json` 做词边界匹配粗略估的**（判据：该词或其子串是否等于某个 GCMD
条目名）。它偏保守——人工可能找到语义等价的上下位词——但足以说明量级。

### 4.4 关键结论：43.5% 在 GCMD 下不可达

把 4,165 个未映射词**全部**人工做完，能被映射的只有约 **489 词 / 8,297 实例**：

| 指标 | 当前 | 全部人工做完 | 目标 43.5% | 差距 |
|---|---|---|---|---|
| 按词数 | 464（10.0%） | **953（20.6%）** | 2,013 词 | **差 1,060 词，无论怎么做都补不上** |
| 按实例 | 23,063（20.0%） | **31,360（27.2%）** | — | — |

**原因不是人工不够，是剩下的 3,676 个词在 GCMD 里真的没有对应条目。**
§3.5 列出的 `biodiversity` / `climate change` / `taxonomy` 等只是最高频的一批，
往下每一层都有同样的情况。

所以「做完 P1–P3 就能到 43.5%」这个估计（首版 12-03 的写法）**是错的**，作废。
正确的表述是：**P1–P3 全做完，上限约 20.6%（词）/ 27.2%（实例）。**

> **这带来一个必须由 A 拍板的口径问题**（已记 `decision-log.md` D12）：
> 验收标准写的是「映射表覆盖 43.5% 候选词」，但该目标在 GCMD 下不可达。
> 三个可选方案见 D12，**在拍板前不要对外报任何"完成度"。**
>
> 若选「如实报上限」：报告里写 **10.0%（词）/ 20.0%（实例）**，
> 并说明 43.5% 不可达的原因是本体粒度错配（§3.5），附替代词表方案。
> 虚报一个抽查就崩的数字，比诚实报 10% 扣分更多。

> **P1 的教训值得单独记**：P1 是频次最高的 141 个词，直觉上"做高频词性价比最高"。
> 但实测这 141 个词里 **131 个 GCMD 无对应**，做完全部只涨 1.9 个百分点（实例口径）。
> **高频 ≠ 可映射**。如果按直觉先做 P1，会花 2 小时换来几乎为零的收益。
> 这正是"先测后做"的价值——这个结论只能通过实测得到。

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

### 7.1 覆盖率怎么算出来的（C 用来对数）

§0 和 §4.4 的数字不是手抄的。任何人都可用下面这段复现，**若跑出来不同，说明分子分母理解有偏差**：

```python
import csv, json, re, collections

# ① 分母：B8 候选词表，小写去重后累加频次
cands = collections.defaultdict(int)
for r in csv.DictReader(open('output/candidate_vocab.csv', encoding='utf-8-sig')):
    cands[r['free_keyword'].strip().lower()] += int(r['freq'])

# ② 剔除非主题词（A8 规则，词表读 assets/audit-lexicon.json，禁止内联）
LEX = json.load(open('assets/audit-lexicon.json', encoding='utf-8'))
norm = lambda s: re.sub(r'\s+', ' ', re.sub(r'[^a-z0-9\s]+', ' ', s.lower())).strip()
N = {k: {norm(x) for x in LEX['r2'][k]} for k in
     ('flag', 'category_iso19115', 'category_inspire', 'format', 'geo')}
ORG  = re.compile(LEX['r2']['org_pattern'], re.I)
ABBR = {x.lower() for x in LEX['r2']['org_abbr']}

def is_topic(w):
    k = norm(w)
    if k in N['flag'] or k in N['category_iso19115'] or k in N['category_inspire']:
        return False
    if k in N['format'] or k in N['geo']:
        return False
    if ORG.search(w) or (w.isupper() and 2 <= len(w) <= 8 and w.lower() in ABBR):
        return False
    return True

topic = {w: f for w, f in cands.items() if is_topic(w)}

# ③ 分子：v2 草案覆盖到哪些词，按阶段累加
prop = {r['free_keyword'].strip().lower(): r['relation']
        for r in csv.DictReader(open('assets/mapping_v2_proposal.csv', encoding='utf-8-sig'))}

TN, TW = len(topic), sum(topic.values())
for label, rels in [('① exact', {'exact'}),
                    ('② +synonym', {'exact', 'synonym'}),
                    ('③ +manual', {'exact', 'synonym', 'manual'})]:
    hit = {w for w in topic if prop.get(w) in rels}
    hw  = sum(topic[w] for w in hit)
    print(f'{label:<14}{len(hit):5d}/{TN} 词 {100*len(hit)/TN:5.1f}%   '
          f'{hw:6d}/{TW} 实例 {100*hw/TW:5.1f}%')

# 期望输出（12-04 实测）：
#   ① exact       423/4629 词  9.1%   20157/115240 实例 17.5%
#   ② +synonym    440/4629 词  9.5%   21470/115240 实例 18.6%
#   ③ +manual     464/4629 词 10.0%   23063/115240 实例 20.0%
```

**三条自检断言**（与 A8 的 `eval/audit_selftest.py` 同风格，**建议 C 并入 C9**）：

| 断言 | 拦住什么 |
|---|---|
| `TN == 4629 and TW == 115240` | 读错候选表（列名 `free_keyword`/`freq`），或忘了小写去重（会得 5,762） |
| ③ 阶段 = 464 词 / 23,063 实例 | `mapping.csv` 被 `build_assets.py` 覆写回 v1（缺失 manual 行，会掉到 423） |
| ① 阶段实例占比 > 词数占比（17.5% > 9.1%） | 说明高频词确实集中在已映射部分；若不成立，说明频次列读错了 |

---

## 8. 变更记录

| 版本 | 日期 | 变更 | 原因 |
|---|---|---|---|
| v0.1 | 12-03 | 规则 M-000～M-012 + 草案 + 复核队列；覆盖率实测 12.4%（代理集） | T-A7 首版 |
| v0.2 | 12-03 | 138 条 manual 队列逐条复核：**通过 82 / 否决 56**；覆盖率 12.4% → 15.5%（代理集） | RG2 有条件通过的条件 1 |
| **v0.3** | **12-04** | **分母换成 B8 真实候选集：覆盖率为 10.0%（词）/ 20.0%（实例）；新增 §3.5 本体粒度错配、§4.4 43.5% 不可达证明；15.5% 作废** | **B8 于 12-03 交付候选词表，代理集口径失效** |

**改本文件或 `build_mapping_v2.py` 的规则，必须走 RG3**：任何规则变动都会改变
`mapping.csv` 的内容，进而改变受控词命中率——那是报告里的核心数字之一。

> **v0.3 是一次口径修正，不是规则变更**：M-000～M-012 的判定逻辑一行未动，
> `mapping_v2_proposal.csv` 内容也未变（874 行）。变的只是**分母**——
> 从"现有频次≥5 的词（2,677）"换成"B8 交付的真实候选词（4,629 真主题词）"。
> 同一份映射，换个分母，覆盖率从 15.5% 变成 10.0%、按实例算是 20.0%。
>
> **这个案例本身就值得写进报告**：覆盖率对分母极其敏感，
> 报数字时必须同时报"分子、分母、口径"。只说一个百分比等于没说。
