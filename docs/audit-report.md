# 现有关键词字段的质量审计报告

> **任务**：T-A9　**Owner**：A（谢嘉辉）　**日期**：12-07（重做，首次于 12-04 被 RG4 打回）
> **数字来源**：`output/audit_stats.csv`（T-C9 交付，93 行）——**本报告所有统计值都追到该文件的某一行**，
> A8 的 `docs/audit-rules.md` 只用于解释判定口径，不用于产生数字。
> **判定规则**：`docs/audit-rules.md`（R1 受控词 / R2 非主题词 / R3 同义归一）
> **样本**：`derived/kw.sqlite`，20,000 条教学语料

---

## 0. 一句话结论

**在 10,070 条有关键词的记录、93,383 个关键词实例里，只有 8.47% 能映射到 GCMD 受控词
（91.53% 不可映射），15.18% 是非主题词的噪声（机构名、格式词、内部标志位、类目名、标识符），
80.5% 的记录至少含一组同义词写法——也就是说现有标注「既不受控、又不干净、还不统一」。**

---

## 1. 口径先说清楚（分母、纳入口径、与基线的关系）

审计跑在**活跃且有关键词**的记录上：

| 口径项 | 值 | 说明 |
|---|---|---|
| 全部记录 | 20,000 | 快照规模 |
| 有关键词（`n_keywords > 0`） | 11,991 | 与 `docs/metrics.md` §5.2 的基线同一集合 |
| 其中被软删除（`is_deleted = 1`） | 1,921 | 采集端已下架/合并的记录 |
| **本报告分母（活跃且有关键词）** | **10,070** | `audit_stats.csv` 的 `overall/records` |
| 关键词实例 | **93,383** | `overall/instances` |
| 去重词 | 32,544 | `overall/unique_words` |

**为什么剔除软删除的 1,921 条**：它们是采集端已下标的记录，不是我们要补全的对象；
留着会把"已不存在的记录"的垃圾词算进质量分。**代价**是分母比 `metrics.md` 的 11,991 小 16%，
所以本报告不直接与 8.7% 比绝对值，而是**同口径重述基线**（见 §3）。

> 所以呢：任何"X%"都要带分母。本报告只说 10,070 / 93,383 这一套；引用 11,991 / 114,160
> 的地方会明确标注"含软删除"，两套不混用。

---

## 2. 三个核心指标

### 2.1 非受控词占比：91.53%（实例）、95.81%（去重词）

| 指标 | 值 | 追到 |
|---|---|---|
| 受控词命中率（实例） | **8.47%** | `overall/controlled_rate` = 0.0847 (n=93,383) |
| ├ 精确命中 | 8.21% | `overall/exact_rate` |
| └ 同义映射命中 | 0.25% | `overall/synonym_rate` |
| 非受控词占比（实例） | **91.53%** | `overall/non_controlled_rate` |
| 非受控占比（去重词） | **95.81%** | `overall/non_controlled_rate_unique` (n=32,544) |

**按数据源**（`dimension=source_adapter`，取实例加权）：

| 源 | 记录 | 实例 | 非受控占比 | 垃圾占比 |
|---|---|---|---|---|
| pangaea | 17 | 48 | **100.0%** | 31.3% |
| eu-dcat | 3 | 31 | **100.0%** | 0.0% |
| dcat | 2,218 | 19,416 | 97.53% | 9.35% |
| zenodo | 1,498 | 9,593 | 96.50% | 1.48% |
| dryad | 1,215 | 6,845 | 92.27% | 0.73% |
| csw | 1,966 | 22,843 | 91.92% | **30.88%** |
| gbif | 37 | 260 | 89.62% | **53.08%** |
| usgs | 1,805 | 25,728 | 88.06% | 16.51% |
| dataone | 1,298 | 8,286 | 83.47% | 8.56% |
| emodnet-csw | 6 | 54 | 79.63% | 1.85% |
| **stac** | 7 | 279 | **15.05%** | **0.00%** |

> 所以呢：**源的差别比学科大得多。** STAC 的 279 个词只有 15% 不可映射、0 垃圾——
> 因为它本来就按 GCMD 类目组织；而 dcat / zenodo / dryad 这类"通用数据仓"接近 100% 不可映射。
> 补全的收益高度集中在通用数据仓，不在专业源。

**按学科**（`dimension=data_type`）：

| 学科 | 记录 | 实例 | 非受控占比 | 垃圾占比 |
|---|---|---|---|---|
| human_dimensions | 389 | 3,850 | **97.95%** | 9.69% |
| soil_land | 259 | 3,639 | 94.86% | **28.99%** |
| satellite_remote_sensing | 2,662 | 22,879 | 93.76% | 12.69% |
| solid_earth_geology | 1,652 | 16,421 | 93.06% | 19.06% |
| climate_weather | 1,446 | 13,219 | 91.52% | 13.31% |
| biosphere_ecology | 469 | 4,277 | 91.37% | 13.19% |
| water_hydrology | 133 | 1,355 | 90.85% | 12.55% |
| paleoclimate | 19 | 124 | 89.52% | 8.87% |
| ocean_marine | 1,474 | 15,016 | 88.73% | 17.49% |
| cryosphere | 1,567 | 12,603 | **86.10%** | 12.54% |

> 所以呢：**没有哪个学科是"已经标得好"的**，最好的 cryosphere 也有 86% 不可映射。
> 人类维度（政策、边界、基础设施）最差，97.95%——那类数据的关键词多是法律/行政术语，
> GCMD 本来就不覆盖，属于 §5 要讲的"不可达"部分。

### 2.2 垃圾词混入：15.18%（14,173 个实例）

| 子类 | 实例 | 占全部实例 | 涉及去重词 | 追到 |
|---|---|---|---|---|
| CATEGORY（GCMD 类目名） | 4,976 | 5.33% | 93 | `junk_type/CATEGORY/count` |
| ORG（机构名） | 3,870 | 4.14% | 549 | `junk_type/ORG/count` |
| FORMAT（格式/服务词） | 2,456 | 2.63% | 48 | `junk_type/FORMAT/count` |
| FLAG（内部标志位） | 1,768 | 1.89% | 19 | `junk_type/FLAG/count` |
| IDENT（编号/路径串） | 1,103 | 1.18% | 711 | `junk_type/IDENT/count` |
| **合计** | **14,173** | **15.18%** | 1,420 | `overall/junk_rate` = 0.1518 |

另有 **2,207 个实例（2.36%）是地理限定词**（`overall/facet_geo_rate`），
**不计入垃圾**——地理名可以帮检索，只是不该占主题词名额。

> 所以呢：垃圾的构成很集中——**93 个类目名贡献了 5.33%**（`EARTH SCIENCE`、`imageryBaseMapsEarthCover` 这类），
> 而 711 个标识符只贡献 1.18%。**要去噪，先处理类目名和机构名，收益最高。**
> 按去重词看垃圾只占 4.36%（`junk_rate_unique`），说明垃圾是"少数词高频出现"，不是"遍地都是"。

### 2.3 同义不统一：2,647 组，涉及 8,103 条记录（80.5%）

| 指标 | 值 | 追到 |
|---|---|---|
| 同义组数（变体 ≥2） | **2,647** | `overall/synonym_group_count` |
| ├ T1 大小写/标点差异 | 2,225 | `overall/T1/synonym_group_count` |
| ├ T2 词形变化（复数/词干） | 419 | `overall/T2/synonym_group_count` |
| ├ T3 顺序/连字符 | 1 | `overall/T3/synonym_group_count` |
| └ T4 跨语言 | 2 | `overall/T4/synonym_group_count` |
| 受影响记录 | **8,103 / 10,070 = 80.5%** | `overall/synonym_affected_records` |

**Top 10（按实例数，明细见 `output/audit/r3_groups_ge20.csv`）**：

| # | 归一后 | 类型 | 变体数 | 实例 | 成员（实例数） |
|---|---|---|---|---|---|
| 1 | geoscientificinformation | T1 | 4 | 1,199 | geoscientificInformation(1134) / geoscientificinformation(60) / GeoScientificInformation(3) / GeoScientificInformation(2) |
| 2 | Bebauungsplan | T4 | 7 | 1,146 | Bebauungsplan(258) / Bauleitplan(228) / Bebauungspläne(223) / Bauleitpläne(219) / B-Plan(208) / b-plan(8) / bebauungsplan(2) |
| 3 | published external | T1 | 2 | 1,115 | Published_External(1112) / Published External(3) |
| 4 | earth sciences | T1 | 4 | 1,036 | EARTH SCIENCES(459) / Earth sciences(307) / Earth Sciences(266) / earth sciences(4) |
| 5 | ocean | T2 | 5 | 876 | Oceans(555) / oceans(295) / OCEANS(16) / ocean(9) / Ocean(1) |
| 6 | environment | T2 | 3 | 632 | environment(607) / Environment(24) / environments(1) |
| 7 | oceanographic geographical features | T1 | 2 | 608 | Oceanographic geographical features(605) / oceanographic geographical features(3) |
| 8 | biota | T1 | 2 | 561 | biota(540) / Biota(21) |
| 9 | remote sensing | T1 | 5 | 502 | remote sensing(226) / Remote Sensing(187) / Remote sensing(85) / remote-sensing(3) / Remote sensing,(1) |
| 10 | open data | T4 | 7 | 463 | opendata(223) / données ouvertes(94) / open data(81) / Open Data(38) / Open data(22) / Données ouvertes(4) / Opendata(1) |

> 所以呢：**84%（2,225/2,647）的同义组只是大小写和标点差异**，这是最容易一次性消掉的噪声；
> 而 Top3 里有两组（`geoscientificinformation`、`published external`）**本身就是垃圾词**，
> 说明"同义归一"和"去噪"必须一起做，先归一再算词频会把垃圾词合并得更高频。

---

## 3. 与"改造前 8.7%"的关系

`docs/metrics.md` §5.2 的基线是 **8.7%（9,960 / 114,160 实例，11,991 条记录，含软删除）**。
本报告同口径（活跃记录）下是 **8.47%（按 93,383 实例计）**。两者**不是矛盾，是三件事**：

| 差异来源 | 影响 | 证据 |
|---|---|---|
| 分母剔除 1,921 条软删除记录 | 实例 114,160 → 93,383（−18.2%） | `records` 行与库内 `is_deleted` 计数 |
| 软删除记录的命中率略高于平均 | 8.7% → 8.47%（−0.23pp） | 同一脚本 `--include-deleted` 复跑可验 |
| 报告取"实例加权"而非"去重词" | 去重词口径下受控率只有 4.19% | `controlled_rate_unique` |

**结论：`metrics.md` 的 8.7% 不需要改，本报告的 8.47% 也不需要改——两者是同一事实的两个分母。**
报告里引用时一律带括号说明分母，禁止把两个数放在同一句里比较。

> 所以呢：基线是"现有标注约 8–9% 受控"，本方案的目标（口径 A ≥70%，见 `metrics.md` §5.3）
> 与它相差 8 倍以上——这正是"为什么值得做"的数字来源，而不是"我们做得好不好"的自评。

---

## 4. 三个真实例子（都可 `SELECT` 复现）

### 例 1：内部标志位混入 —— `Published_External`（1,112 个实例）

```
record_id : csw_00073e8506dc
源 / 学科 : csw / satellite_remote_sensing
标题      : Elsey 1:100 000 topographic map
keywords  : ["Topographic Map", "100K scale", "topography", "AU-NT",
             "Topology", "Published_External", "imageryBaseMapsEarthCover"]
```

- **是什么**：`Published_External` 是发布系统的状态位；`AU-NT` 是州代码；`100K scale` 是比例尺；
  `imageryBaseMapsEarthCover` 是 GCMD 的**一级类目名**；`Topology` 是 `topography` 的拼写错误。
- **为什么不该出现**：用户按主题检索时，这五个词一个都不能帮他定位"澳大利亚北领地 1:10 万地形图"，
  反而会让"任何被发布过的记录"都命中 `Published_External`——**1,112 条记录因此共享一个无意义标签**。
- **正确做法**：删 `Published_External` / `AU-NT` / `100K scale` / `imageryBaseMapsEarthCover`；
  `Topology` 归一到 `topography`；保留并映射 `TOPOGRAPHY`（GCMD: `LAND SURFACE > TOPOGRAPHY`）。

### 例 2：机构名混入 —— `USGS Science Data Catalog (SDC)`（382 个实例）

```
record_id : usgs_001e6c199457
源 / 学科 : usgs / satellite_remote_sensing
标题      : Hyperspectral image data from the Niobrara River, Nebraska, November 2012 and August 2016
keywords  : ["remote sensing", "rivers", "hyperspectral", "depth", "bedforms",
             "Niobrara River", "Nebraska", "Norden Bridge", "USGS Science Data Catalog (SDC)", "bathymetry"]
```

- **是什么**：数据目录名（机构 + 系统名），属于来源信息。
- **为什么不该出现**：来源检索本来就有 `providers` 字段；把它写进关键词等于"用机构名冒充主题"，
  而且 382 条记录里它出现 382 次，**每条都占一个名额**。
- **正确做法**：删；本条真正该保留的是 `REMOTE SENSING`、`RIVERS/STREAMS`、`BATHYMETRY`，
  地理限定 `Niobrara River` / `Nebraska` 可留作 facet。

### 例 3：格式词 + 路径串混入 —— `grid` 与 `/Physical Environment/Bathymetry/...`（`grid` 345 个实例）

```
record_id : csw_00466a73aee7
源 / 学科 : csw / solid_earth_geology
标题      : EMODnet Digital Bathymetry (DTM 2018) - Tile H2
keywords  : ["/Physical Environment/Bathymetry/Digital Terrain Model", "Elevation",
             "Administration and dimensions", "Terrestrial", "Gravity, magnetics and bathymetry",
             "Metadata parameters", "Reference numbers", "Bathymetry and Elevation",
             "EMODnet", "seafloor depth", "ocean depth", "Digital Terrain Model", "DTM", "grid"]
```

- **是什么**：一半是**目录层级路径**（以 `/` 开头的串）、一半是格式/服务词（`grid`、`DTM`），
  还有 `Metadata parameters`、`Reference numbers` 这种元数据栏目名。
- **为什么不该出现**：路径串是采集时把网页面包屑当关键词；`grid` 表示栅格格式，345 条记录都有它，
  对"按主题找数据"零贡献。
- **正确做法**：删路径串、栏目名、`grid`、`DTM`（词表无 `DIGITAL TERRAIN MODEL`，且它是格式缩写）；
  保留并映射 `BATHYMETRY`（`OCEANS > BATHYMETRY/SEAFLOOR TOPOGRAPHY > BATHYMETRY`）、
  `TERRAIN ELEVATION`（`LAND SURFACE > TOPOGRAPHY > TERRAIN ELEVATION`）。

---

## 5. 对补全任务的含义

1. **91.53% 不可映射，不等于 91.53% 无法映射。** 前者是"现有标注没映射"（`mapped=0`），
   后者是"GCMD 里压根没有对应概念"。两者混为一谈会把任务说成不可能完成——
   `docs/mapping-rules.md` §4.4 已证明：4,629 个真主题词里 GCMD 有对应的约 489 个，
   其余是粒度错配或词表外，**可达上限 10.3%（词）/ 20.1%（实例）**。
2. **垃圾词必须先于映射处理。** 14,173 个垃圾实例里，类目名与机构名合计 8,846 个（62%），
   它们永远映射不到 GCMD，却会稀释"受控词命中率"的分母。补全流程里应当**先判垃圾、再映射**，
   否则指标会被噪声拉低而看不出方法效果。
3. **同义归一要先于词频统计。** 2,647 组变体里 2,225 组只是大小写差异；
   如果不归一就算词频，`Oceans` / `oceans` / `OCEANS` 会被当成三个词，Top-N 候选直接失真。
4. **收益集中在通用数据仓。** dcat / zenodo / dryad 的非受控率 ≥96%，而 STAC 只有 15%。
   补全模块的验收应当按源分层报，而不是只报一个总体数字——否则 STAC 的低分会被平均掉。

> 所以呢：这份审计支持的是"**先清洗再补全**"的路线，而不是"直接上模型"。
> 三个噪声类别（类目名、机构名、格式词）占了垃圾的 62%，且都是确定性规则可判的。

---

## 6. 边界声明

- 本报告**仅针对本 20,000 条教学样本**，不外推到全球地学元数据；不同源的采集策略会显著改变比例。
- 分母是**活跃且有关键词**的 10,070 条；软删除的 1,921 条不在内，含软删除的同口径数字见 §3。
- R2 的"垃圾"判定基于 `assets/audit-lexicon.json` 的 **199 条封闭词表 + 6 条正则**，
  词表外的噪声不会被识别——**15.18% 是下界，不是上界**。
- "同义"判定只覆盖 R3 定义的四种类型（大小写、词形、顺序、跨语言），语义同义（`sea ice` vs `ice in the sea`）不在内。
- 本报告不复述"全球地学元数据都这样"的结论，也不把"没声明许可"与"无限制"混为一谈。

---

## 附录 A：复现与核对

```bash
# 1) 与 C9 交付逐项核对（同一脚本、同一库）
python eval/audit.py --no-db-write --out /tmp/audit_recheck.csv
diff /tmp/audit_recheck.csv output/audit_stats.csv

# 2) 生成明细（Top20 垃圾词、R3 组清单、类别分布）
python eval/audit.py --no-db-write --detail-dir output/audit
```

**核对结果（12-07）**：

| 项 | C9 交付（`audit_stats.csv`） | 本机复跑 | 一致？ |
|---|---|---|---|
| 记录 / 实例 / 去重词 | 10,070 / 93,383 / 32,544 | 同 | ✅ |
| 垃圾率 / 地理限定率 | 0.1518 / 0.0236 | 同 | ✅ |
| 同义组数（T1/T2/T3/T4） | 2,647（2,225/419/1/2） | 同 | ✅ |
| 受控率 / 同义命中率 | 0.0847 / 0.0025 | **0.0918 / 0.0097** | ⚠️ 见下 |

> **差异说明（必须写进 A10）**：受控率与同义命中率两项在复跑时变高，原因是 C9 交付后
> `assets/mapping.csv` 由 v1（1,362 行）换成 v2（987 行，exact 827 + synonym 91 + manual 69，见 D13），
> 同义映射条目变多。**记录数、实例数、垃圾率、同义组数完全不变**。
> 本报告一律采用 C9 交付值（0.0847），因为它是与 `audit_stats.csv` 对齐的正式口径；
> 若 A10 引用"当前映射表下的受控率"，应改用 0.0918 并注明是换表后口径。

## 附录 B：与上一版（被打回稿）的差别

| 项 | 12-04 打回稿 | 本版 |
|---|---|---|
| 数字来源 | A 自己按 A8 规则跑出 | **C9 的 `audit_stats.csv`**，并做了逐项复跑核对（附录 A） |
| 分母 | 11,991（未区分软删除） | **10,070（活跃）**，并解释 1,921 条差额 |
| 同义组 | 只报总数 | 报总数 + T1–T4 拆分 + Top10 明细 |
| 例子 | 部分由 agent 生成 | 三个都 `SELECT` 出来的原始 `keywords_raw`，附 `record_id` |
| 边界 | 一句话 | 五条，含"15.18% 是下界"与词表封闭性的限制 |
