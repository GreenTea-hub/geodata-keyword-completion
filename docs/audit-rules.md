# 审计判定规则 · 可执行版

> **任务**：T-A8　**Owner**：A（谢嘉辉）　**完成日**：D7
> **下游**：`T-C9`（audit_stats）直接照本文件实现，不得自行增删类别
> **上游**：`docs/metrics.md`（口径）、`assets/gcmd.json`（受控词表）、`assets/mapping.csv`（同义映射）
>
> ⚠️ **本文件只给规则，不给结论。**
> "非受控词占 X%"、"垃圾词占 Y%" 属 `T-A9` 的产出。在这里写结论会让 C9 失去独立验证的可能。
> 若你认为某条规则需要改，开 issue 走 RG3，不要就地改。

---

## 0. 这个文件要解决什么

现状：现有关键词字段质量很差。但"差"必须能被**计算**，不能靠举例。

三句话说明边界：

| 本文件负责 | 本文件不负责 |
|---|---|
| 一个词**能否映射**到 GCMD（R1） | 映射得对不对（那是 `mapping.csv` 的事） |
| 一个词**是不是主题词**（R2） | 这个词与记录内容**相不相关**（需人工判断） |
| 同一概念有**几种写法**（R3） | 应该统一成哪种写法（那是词表治理） |

**C9 拿到本文件后应当能直接写代码，不需要再问 A 任何问题。**
如果做不到，说明本文件失败，打回重写。

---

## 1. 判定对象与执行顺序

### 1.1 判定粒度

```
记录级 → 关键词级
对每个 record 的 keywords_raw（JSON 数组）逐词判定，一 record 产出 n_keywords 条词级判定
```

**不跨记录合并**。同一个词在不同记录里判定结果相同，但计数按实例累加。

### 1.2 归一化函数（三个，不得混用）

```python
def norm_metric(s: str) -> str:
    """指标层归一化。与 docs/metrics.md §4.2 完全一致，用于 P/R/F1 比对。
    保留 - 和 /，不做词干化。"""
    s = s.strip().lower()
    s = re.sub(r"\s+", " ", s)
    s = s.strip(".,;:!?\"'()[]{}")
    return s

def norm_key(s: str) -> str:
    """判定层归一化。仅用于 R3 的分组，不用于指标计算。
    去掉一切非字母数字，连字符/下划线/标点统一为空格。"""
    s = s.lower().strip()
    s = re.sub(r"[^a-z0-9\s]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()

def stem_key(s: str) -> str:
    """在 norm_key 基础上做最简单复数归并。只处理英文规则复数。"""
    if len(s) >= 5 and s.endswith("ies"):                return s[:-3] + "y"
    if len(s) >= 5 and s.endswith("es"):                 return s[:-2]
    if len(s) >= 4 and s.endswith("s") and not s.endswith("ss"): return s[:-1]
    return s
```

> **为什么必须分开**：`metrics.md` 的 `norm_metric` 明确说"不做词干化、不做同义词合并"，
> 那是为了让 F1 反映真实差异。而 R3 的目的恰恰是**找出**这些差异。
> 两者混用会导致"用同义合并后的结果去算 F1"，指标虚高。**这是本项目最容易犯的一类错。**

### 1.3 执行顺序与冲突裁决

```
                     ┌─────────────┐
每个关键词 ──────────►│  R1 受控词  │──命中──► verdict = CONTROLLED（结束）
                     └─────────────┘
                            │ 未命中
                            ▼
                     ┌─────────────┐
                     │  R2 非主题词 │──命中──► verdict = JUNK:<子类> / FACET:GEO
                     └─────────────┘
                            │ 未命中
                            ▼
                        verdict = TOPIC
```

**R3 与 R1/R2 正交**：任何词（含受控词）都要额外算一次同义组归属。一个词可以同时是
`R1=controlled` 且 `R3=T2`（如 `SEA ICE` 与 `sea ice`）。

**R2 内部子类互斥，优先级从高到低**：

```
FLAG > IDENT > ORG > CATEGORY > FORMAT > GEO
```

理由：从"最不可能有歧义"到"最容易误判"。例如 `USGS Science Data Catalog (SDC)`
同时含 `Catalog`（ORG 模式）与 `(SDC)`（缩写），判 ORG 一次即可，不重复计数。

### 1.4 三条硬裁决（必须写进代码注释）

| 冲突 | 裁决 | 依据 |
|---|---|---|
| 一个词既是 GCMD 受控词，又是 INSPIRE/ISO 类目名（如 `Hydrography`、`Oceans`） | **判 CONTROLLED**，不计入 CATEGORY | 能用受控词表解释的，优先按受控词算 |
| 一个词是类目名，但同时也是有效主题词（如 `Elevation`，GCMD 无此精确词） | **仍判 CATEGORY** | 见 §7.2 已知局限 |
| 一个词既是机构名，又是真实主题（如 `geophysical survey`） | **判 ORG** | 观测手段不构成主题面；若要区分须人工 |

### 1.5 输入清单（五个文件，缺一不可）

| 文件 | 用途 | Owner | 读了会怎样 |
|---|---|---|---|
| `derived/kw.sqlite` | 记录与 `keywords_raw` | C | 唯一数据源，**只读打开** |
| `assets/gcmd.json` | R1 受控词集（`by_name` 键） | A | 2,775 个去重词 |
| `assets/mapping.csv` | R1 同义映射（`relation==synonym` 行） | A | 9 条 |
| **`assets/audit-lexicon.json`** | **R2/R3 全部封闭词表（199 条）** | A | 见 §10 |
| `docs/metrics.md` | `norm_metric` 的定义 | A | 只引用，不修改 |

> **`audit-lexicon.json` 是词表的唯一真相。** 本文件里那些词表是给人读的镜像，
> 代码**必须**读 JSON，**不得内联**。理由：199 条词表手抄一遍必然出错，
> 而错一条就是某个子类静默失效、垃圾率被低估，且不会报错。

---

## 2. R1｜受控词判定

### 2.1 签名

```python
def r1_is_controlled(kw: str) -> tuple[bool, str | None]:
    """返回 (是否受控, 命中方式)。
    命中方式 ∈ {"exact", "synonym"}；未命中为 (False, None)。"""
```

### 2.2 逻辑

```
k = kw.strip().lower()
1. k ∈ gcmd.json 的 by_name 键集            → (True, "exact")
2. k ∈ mapping.csv 中 relation=="synonym" 的 free_keyword 列 → (True, "synonym")
3. 否则                                      → (False, None)
```

### 2.3 阈值

**无阈值。** 精确匹配就是精确匹配，不存在"相似度 ≥0.9 也算"。
模糊匹配属方法层（M1/M2），**不得混入审计规则**——否则"非受控"这个结论就不可复现了。

### 2.4 实现陷阱（我踩过）

`mapping.csv` 的实际列名是：

```
free_keyword, gcmd_term, relation, gcmd_level, gcmd_path, src_freq
```

不是 `free` / `gcmd`。按后两个名字取会静默得到空字典，R1 的 synonym 分支永远不触发，
而结果看起来"正常"（只是 synonym 计数为 0）。**必须断言 synonym 分支至少命中 1 条。**

### 2.5 正例 / 反例

| 关键词 | 结果 | 说明 |
|---|---|---|
| ✅ `SEA ICE` | `(True, "exact")` | GCMD Term 层精确命中 |
| ✅ `Oceans` | `(True, "exact")` | 大小写不敏感后命中 GCMD Topic |
| ✅ `sea ice` / `sea-ice` | `(True, "synonym")` | 走 mapping.csv 的 synonym 关系（若未收录则 exact 不中） |
| ❌ `EARTH SCIENCES` | `(False, None)` | GCMD 是 `EARTH SCIENCE`（单数）。差一个 s 就不算命中 |
| ❌ `sea ice concentration` | `(False, None)` | GCMD 是 `SEA ICE CONCENTRATION`，大小写归一后应命中；若未命中说明词表缺该词，属 R1 未覆盖而非规则错 |

> **`EARTH SCIENCES` 这一条是本规则最重要的反例**：它是全库第 7 高频词（472 次），
> 加上大小写变体共 1,062 次，因为多个 `s` 而全部落在"非受控"。这说明
> **8.7% 的命中率低不是因为不用受控词，而是因为用得像但不对**。
> 这一点归 A9 论证，此处只保证规则能把它准确识别为 `free`。

---

## 3. R2｜非主题词判定

### 3.1 签名

```python
def r2_junk_class(kw: str) -> str:
    """返回子类代码。子类互斥，按 §1.3 优先级从高到低判定。
    ∈ {"FLAG", "IDENT", "ORG", "CATEGORY", "FORMAT", "GEO", "NONE"}"""
```

`NONE` 表示"不属任何非主题类"，即**可能的主题词**（是否真是主题词本规则不负责，见 §8）。

### 3.2 FLAG｜内部标志位与状态占位值

**判定逻辑**

```
k = kw.strip().lower()
k ∈ FLAG_SET → "FLAG"
```

**FLAG_SET（封闭白名单，共 14 条，不得增补）**

> 机器可读来源：`assets/audit-lexicon.json` → `r2.flag`
> 下表是人读版，两者必须一致（校验见 §10）。

| 词（小写） | 性质 | 实测频次 |
|---|---|---|
| `published_external` | 发布状态标志 | 1,126 |
| `published_internal` | 发布状态标志 | 3 |
| `inapplicable` | "不适用"占位值 | 165 |
| `unknown` | 空值占位 | 27 |
| `none` | 空值占位 | 14 |
| `null` | 空值占位 | — |
| `n_a` / `na` / `n/a` | 空值占位 | 2 |
| `not applicable` | 空值占位 | — |
| `__` | 残留分隔符 | 3 |
| `opendata` | 开放许可标志 | 268 |
| `open data` | 同上（英文） | 115 |
| `données ouvertes` | 同上（法文） | 101 |

**阈值**：无。**必须白名单，不得用模式推断**——`Published_*` 看似可模式化，但
`Published_External` 与真实出版主题（如 `Publication`）无法用正则区分，白名单是最小风险方案。

**正例 / 反例**

| 关键词 | 结果 | 说明 |
|---|---|---|
| ✅ `Published_External` | FLAG | 1,126 次，全库第 2 高频，却是状态位 |
| ✅ `inapplicable` | FLAG | 明确表示"无值"，不是词 |
| ❌ `Publication` | NONE | 真实主题词，不因含 `Publish` 被误判 |
| ❌ `open source` | NONE | 含 `open` 但不在白名单，不判 FLAG |

### 3.3 IDENT｜标识符与结构性异常

**判定逻辑（按顺序，命中任一即返回）**

```
k = kw.strip(); low = k.lower()
1. 不含任何 Unicode 字母（char.isalpha() 全 False）            → IDENT
2. len(k) > 200 或 含 \n / \r                                  → IDENT
3. low 以 http:// / https:// / urn: / doi: 开头                → IDENT
4. 纯年份：^\d{4}$ 且 1900 ≤ int ≤ 2099                        → IDENT
5. 编号型：^\d+([_\-\.]\d+)+[a-z]?$                            → IDENT
6. 前缀编号型：^[a-z]{2,4}[_\-]\d{3,}$                         → IDENT
```

**阈值说明**

| 阈值 | 取值 | 依据 |
|---|---|---|
| 超长长度 | > 200 字符 | 正常关键词 ≤ 8 词约 80 字符；实测 >200 字符的 111 个词里，最长的达 8,008 字符，整列航次编号被塞进一个 keyword |
| 年份范围 | 1900–2099 | 避免把 `9999` 之类的哨兵值算成时间 |
| 编号前缀长度 | 2–4 字母 + 数字 | 覆盖 `HVC_144641`、`AU_WA`、`MP90_320` |

**正例 / 反例**

| 关键词 | 结果 | 说明 |
|---|---|---|
| ✅ `1:250 000` | IDENT | 比例尺，无字母。全库最高频的无字母词（29 次） |
| ✅ `2011` | IDENT | 纯年份 23 次；全库纯年份词 29 个 / 221 次 |
| ✅ `HVC_144641` | IDENT | 数据集编号，18 次 |
| ❌ `CFSR` | NONE | 全大写但是真实再分析产品名，不因"像编号"被误判 |
| ❌ `2020 Census` | NONE | 含年份但整体是主题短语 |

> **注意 `Από μετάπτωση`（希腊文，21 次）**：它不含 ASCII 字母，但**含 Unicode 字母**，
> 因此**不判 IDENT**。若用 `re.search(r'[A-Za-z]', kw)` 判"是否有字母"，
> 会把 97 个非拉丁文词（希腊/西里尔/日文/中文）全误判为 IDENT。
> **必须用 `str.isalpha()` 逐字符判断，不能用 ASCII 正则。**

### 3.4 ORG｜机构 / 平台 / 项目名

**判定逻辑**

```
k = kw.strip(); low = k.lower()
1. ORG_PATTERN 在 k 中命中（不区分大小写）                      → ORG
2. k.isupper() 且 2 ≤ len(k) ≤ 8 且 low ∈ ORG_ABBR_SET          → ORG
```

```python
ORG_PATTERN = re.compile(
    r"(data cent|science cent|research cent|catalog|centre|institute|agency|"
    r"programme|program\b|observatory|bureau|survey\b|universit|museum|"
    r"noaa|usgs|nasa|nesc|awi\b)", re.I)
```

**ORG_ABBR_SET（封闭，30 条）**

> 机器可读来源：`assets/audit-lexicon.json` → `r2.org_abbr`
> 下表是人读版，两者必须一致（校验见 §10）。**不得在代码里内联词表。**

```
adcp  blm   casc  ctd   dcd   doi   edo   gdi-bw  gdo   gis
ict   lcc   lulc  mgdl  nasvd  nasa  nci   noaa  nsd   nssda  ntnu
piv   rea   sdc   smap  tic   uas   usap-dc  usgs  woce
```

**入表标准（三条同时满足）**

1. 全大写形态在数据中出现 ≥3 次
2. 缩写含义唯一，无跨领域歧义（`GA` 因可能是 Georgia 被排除）
3. 能在数据里找到至少一处对应的全称或可确证含义（`CTD`/`ADCP`/`casc` 由观测手段/中心名确证）

**阈值**：缩写长度限定 2–8 且**必须全大写**才进入白名单判定。
裸小写 `ga`（可能是 `Georgia`）、`sa`、`nt`、`wa` 等 2–3 字母缩写**不判 ORG 也不判 GEO**——
歧义太大，宁可漏判不可误判。

> **为什么 `CTD`×127、`ADCP`×3 纳入**：它们是观测手段/仪器，与 `research vessel`×214、
> `buoy`×147 同属"平台/手段"，按卡片"平台名"归 ORG。若只算船不算仪器，
> 同一概念一半算一半不算，垃圾率会被系统性低估约 0.11 个百分点。

**正例 / 反例**

| 关键词 | 结果 | 说明 |
|---|---|---|
| ✅ `USGS Science Data Catalog (SDC)` | ORG | 390 次，纯机构名，且带括号缩写 |
| ✅ `Bureau of Land Management` | ORG | 286 次；其缩写 `BLM` 286 次同样判 ORG |
| ✅ `DOC/NOAA/NESDIS/NODC > National Oceanographic Data Center…` | ORG | GCMD provider 路径，含 `>` 层级 |
| ❌ `geological survey of canada` | ORG | 命中 `survey\b`，正确 |
| ❌ `Biodiversity` | NONE | 主题词 |
| ❌ `WA` / `SA` / `NT` | NONE | 可能是州名也可能是国名/词首字母，歧义不判 |

### 3.5 CATEGORY｜ISO / INSPIRE 类目词

**判定逻辑**

```
n = norm_key(kw)
n ∈ ISO19115_SET（norm 后）   → CATEGORY
n ∈ INSPIRE_SET（norm 后）    → CATEGORY
```

**ISO 19115 Topic Category（19 条，官方值，比较前一律 `norm_key`）**

```
farming  biota  boundaries  climatologyMeteorologyAtmosphere  economy  elevation
environment  geoscientificInformation  health  imageryBaseMapsEarthCover
intelligenceMilitary  inlandWaters  location  oceans  planningCadastre
society  structure  transportation  utilitiesCommunication
```

**INSPIRE Spatial Data Theme（34 条，比较前一律 `norm_key`）**

> 机器可读来源：`assets/audit-lexicon.json` → `r2.category_inspire`
> Annex I 9 条 / Annex II 4 条 / Annex III 21 条，共 34 条。**

```
# Annex I
coordinate reference systems / geographical grid systems / geographical names /
administrative units / addresses / cadastral parcels / transport networks /
hydrography / protected sites
# Annex II
elevation / land cover / orthoimagery / geology
# Annex III
statistical units / buildings / soil / land use / human health and safety /
utility and governmental services / environmental monitoring facilities /
population distribution and demography /
area management/restriction/regulation zones and reporting units /
natural risk zones / atmospheric conditions / meteorological geographical features /
oceanographic geographical features / sea regions / bio-geographical regions /
habitats and biotopes / species distribution / energy resources / mineral resources /
production and industrial facilities / agricultural and aquaculture facilities
```

**阈值**：无。**必须精确集合匹配，不得用关键词包含**——
`Oceanographic geographical features` 含 `ocean`，若用包含匹配会把所有含 ocean 的词判成类目。

**为什么 INSPIRE 与 ISO 都要**：实测 ISO 类目 5,455 次、INSPIRE 主题 2,397 次，
两者来源不同（ISO 是元数据必填项，INSPIRE 是欧盟空间数据基础设施要求），
**不能只算一个**，否则审计报告会低估类目污染。

**正例 / 反例**

| 关键词 | 结果 | 说明 |
|---|---|---|
| ✅ `geoscientificInformation` | CATEGORY | 1,176 次，全库第 1 高频。camelCase 是 ISO 19115 原始写法 |
| ✅ `GeoScientificInformation` | CATEGORY | 同一词的第 4 种拼法，`norm_key` 后与小写版相同 |
| ✅ `Oceanographic geographical features` | CATEGORY | 708 次，INSPIRE 主题 |
| ❌ `geology` | CATEGORY | INSPIRE 有此主题，且 GCMD 无精确词 → 判 CATEGORY |
| ❌ `geological mapping` | NONE | 不是类目名，是方法 |
| ❌ `Hydrography` | **CONTROLLED** | GCMD 有精确词，按 §1.4 优先判受控 |

### 3.6 FORMAT｜数据格式 / 服务类型 / 计量单位

**判定逻辑**

```
n = norm_key(kw); n ∈ FORMAT_SET → FORMAT
```

**FORMAT_SET（43 条，封闭）**

> 机器可读来源：`assets/audit-lexicon.json` → `r2.format`
> 下表是人读版，两者必须一致（校验见 §10）。

```
# 格式与载体
grid  raster  vector  table  delimited  text or plaintext  network common data form
shapefile  geotiff  tiff  netcdf  csv  ascii  kml  geojson  xml  json  hdf  hdf5  grib  las
# 图形/几何基本型
map  maps  imagery  image  images  photo print  photograph  photographs
airborne digital data  ground digital data  line  point  polygon
# 服务类型（INSPIRE 视角服务）
infomapaccessservice  infofeatureaccessservice  infolocal
# 计量单位
metres  meters  feet  rad  degree  degrees
```

**阈值**：无，封闭集合。**单复数不在此处处理**（`maps` 与 `map` 都列了，因为 FORMAT
判定不经过 `stem_key`，避免把 `glaciers` 之类误并入 `glacier` 后丢失原词）。

**正例 / 反例**

| 关键词 | 结果 | 说明 |
|---|---|---|
| ✅ `grid` | FORMAT | 400 次，全库第 9 高频，纯格式词 |
| ✅ `Delimited` | FORMAT | 203 次，CSV 的另一种叫法 |
| ✅ `infoMapAccessService` | FORMAT | 269 次，WMS 类服务名 |
| ✅ `Metres` | FORMAT | 146 次，单位 |
| ❌ `Geospatial` | NONE | 领域形容词，不属格式。**我曾误列进 FORMAT，已剔除** |
| ❌ `dataset` | NONE | 泛指，不构成格式信息 |

### 3.7 GEO｜地理名（**单列，不计入垃圾**）

**判定逻辑**

```
n = norm_key(kw)
n ∈ GEO_SET                    → "GEO"
low 匹配 ^au-(wa|nt|qld|nsw|sa|tas|vic|act)$ → "GEO"
```

**GEO_SET（46 条，封闭）**

> 机器可读来源：`assets/audit-lexicon.json` → `r2.geo`（`geo_pattern` 同文件）
> 下表是人读版，两者必须一致（校验见 §10）。

```
australia  arctic  antarctica  alaska  arctic ocean  atlantic ocean  pacific ocean
indian ocean  southern ocean  north atlantic ocean  south atlantic ocean
north pacific ocean  south pacific ocean  northeast atlantic ocean (40w)
northwest atlantic ocean  north sea  baltic sea  mediterranean sea  tasman sea
bering sea  english channel  wadden sea  great barrier reef  europe  asia  africa
north america  south america  united states  china  germany  norway  canada
greenland  svalbard  siberia  amazon  himalaya  alps  new zealand  japan  india
brazil  russia  tibet  antarctic
```

**阈值与限制**：**封闭词表，未收录者一律不判 GEO。** 裸州缩写（`WA`/`SA`/`NT`/`TAS`/`VIC`）
不判，只认 `AU-XX` 形式。

**为什么 GEO 单列而不并入垃圾**：

地理名是**有效的空间面**（spatial facet），不是错误标注。把 `Australia ×365`
算进"垃圾词"会虚增垃圾率，也会在答辩时被直接质疑"为什么地理名算垃圾"。
因此本规则把它记为 `FACET:GEO`，**统计时单列**，是否纳入"非主题词总量"由 A9 报告时
明确声明口径（两种口径都可以报，但必须写清）。

**正例 / 反例**

| 关键词 | 结果 | 说明 |
|---|---|---|
| ✅ `Australia` | GEO | 365 次；ISO 类目里没有地理面，这是独立的污染类型 |
| ✅ `AU-WA` | GEO | 109 次，州级代码，格式统一可判定 |
| ✅ `North Atlantic Ocean` | GEO | 178 次 |
| ❌ `WA` | NONE | 歧义（Western Australia / Washington / 词首），不判 |
| ❌ `marine` | NONE | 环境限定词，不是地名 |

---

## 4. R3｜同义不统一判定

### 4.1 签名

```python
def r3_synonym_group(kw: str) -> tuple[str, str]:
    """返回 (组键, 变体类型)。
    组键相同的词视为同一概念的不同写法。
    变体类型 ∈ {"T1", "T2", "T3", "T4", "T0"}，T0 表示独立成组（无异义）。"""
```

### 4.2 四个子型与判定顺序

```
输入 kw（查表前一律先 .lower()）
 1. 查 T3_ABBR_MAP（json: r3.t3_abbr）→ 命中则 (组键="abbr:"+规范形式, "T3")
 2. 查 T4_LANG_MAP（json: r3.t4_lang）→ 命中则 (组键="lang:"+规范形式, "T4")
 3. g = stem_key(norm_key(kw))         → (组键="stem:"+g, "T2")
 4. g2 = norm_key(kw)；若 g2 ≠ 其他词共享 → (组键="key:"+g2, "T1")
 5. 否则                                → (组键="solo:"+kw, "T0")
```

**组内变体数 ≥2 才算"同义不统一"**；单成员组（T0）不计入。

### 4.3 T1｜大小写 / 标点 / 连字符差异

判定依据：`norm_key` 后完全相同，但原串不同。

**阈值**：无（只要不同就计）。报告时分档：组内实例数 ≥2 / ≥20。

**正例 / 反例**

| 组 | 写法与频次 | 实例合计 |
|---|---|---|
| ✅ `geoscientificInformation` | `geoscientificInformation`×1176 / `geoscientificinformation`×66 / `GeoscientificInformation`×3 / `GeoScientificInformation`×3 | 1,248 |
| ✅ `Published_External` | `Published_External`×1126 / `Published External`×3 | 1,129 |
| ✅ `climate change` | `Climate change`×244 / `climate change`×192 / `Climate Change`×92 / `climate-change`×5 / `*Climate Change`×2 / `CLIMATE CHANGE`×1 / `Climate Change,`×1 | 537 |
| ⚠️ `SEA-ICE` vs `SEA ICE` | `norm_key` 后相同 → **判 T1 同组** | 注意：`metrics.md §4.2` 规定二者在**指标层**是不同词。两层不冲突——R3 统计"写法有几种"，F1 统计"命中几个"，各算各的 |

> 注意最后一行：`*Climate Change`、`Climate Change,` 这类**标点残留**属 T1，
> 说明部分源在拼接关键词时没做清洗。这是可直接写进报告的原始证据。

### 4.4 T2｜单复数差异

判定依据：`stem_key` 后相同而 `norm_key` 不同。

**阈值**：`stem_key` 只处理英文规则复数，且要求词长 ≥4（`es`/`ies` 变体要求 ≥5）。
不规则复数（`fish`/`fishes`、`datum`/`data`）**不处理**——宁可漏判，避免 `data` 被并进 `datum`
导致大批主题词互相污染。

**正例 / 反例**

| 组 | 写法与频次 | 实例合计 |
|---|---|---|
| ✅ `glacier` | `glacier`×162 / `Glaciers`×98 / `Glacier`×12 / `glaciers`×7 | 279 |
| ✅ `river` | `rivers`×315 / `river`×16 | 331 |
| ✅ `dam` | `dams`×306 / `dam`×6 | 312 |
| ❌ `ocean` vs `oceans` | 判 T2 组，但 `oceans` 是 GCMD 受控词而 `ocean` 不是 → **组内混合受控/非受控，必须在报告里单独指出** | 664 |

### 4.5 T3｜缩写与全称

判定依据：**封闭对照表**，不做自动推断。

**T3_ABBR_MAP（本版 6 组，可后续扩充）**

| 缩写 | 全称 | 实测 |
|---|---|---|
| `WOCE` | `World Ocean Circulation Experiment` | 137 / 137 |
| `BLM` | `Bureau of Land Management` | 286 / 286 |
| `USGS` | `U.S. Geological Survey` | 207 / 65 |
| `DOI` | `Department of the Interior` | 285 / 0 |
| `NCI` | `National Computational Infrastructure` | 277 / 0 |

> 机器可读来源：`assets/audit-lexicon.json` → `r3.t3_abbr`（键为小写缩写，值为全称）

**为什么不自动推断**：`GA` 可能是 Geoscience Australia、Georgia、或 `Gadolinium`。
自动推断的误判率无法估计，而审计结论必须可复现。**封闭表 + 可审计的扩充记录。**
（`GA` 因此被排除在本版之外，同时也不进 ORG 缩写表——同一歧义不能两处不同待遇。）

**正例 / 反例**

| 关键词 | 结果 | 说明 |
|---|---|---|
| ✅ `WOCE` | 组键 `abbr:woce`，T3 | 与全称各 137 次，说明同一批记录两种写法混用 |
| ✅ `BLM` | 组键 `abbr:blm`，T3 | 与 `Bureau of Land Management` 各 286 次，完全一一对应 |
| ❌ `GA`（仅 3 次） | 组键 `solo:GA`，T0 | 频次过低且歧义大，本版不纳入对照 |

**待议**：`HUC`×307 ↔ `Hydrologic Unit Code`×306、`WBD`×306 ↔ `Watershed Boundary Dataset`×306
是两组频次完全对齐的缩写—全称对，价值很高但本版未纳入（纳入会改变 §7.1 的 R3 数字）。
若要加入，走 RG3 并让 A9 重跑。

### 4.6 T4｜跨语言

判定依据：**封闭对照表**。

**T4_LANG_MAP（本版 2 组 / 9 种写法 → 8 个小写键）**

> 机器可读来源：`assets/audit-lexicon.json` → `r3.t4_lang`（键为小写原写法，值为规范形式）
> 查表前必须先小写，因此 `Open Data` 与 `open data` 共用一个键，故 9 种写法只占 8 个键。

| 组 | 写法 | 实测 |
|---|---|---|
| `open data` | `opendata`×268 / `open data`×115 / `Open Data`×66 / `données ouvertes`×101 | 550 |
| `Bebauungsplan` | `Bebauungsplan`×286 / `Bebauungspläne`×249 / `B-Plan`×236 / `Bauleitplan`×256 / `Bauleitpläne`×245 | 1,272 |

> `B-Plan` 组是**最严重的一个**：同一概念（建设用地规划图）有 5 种写法、1,272 次出现，
> 且**全部非受控**。它同时是 T4（跨语言/简称）与 T2（德语复数）的叠加案例，
> 按 §4.2 顺序归 T4（先查对照表）。

---

## 5. 十词判定表（验收项）

以下 10 个词由人工从真实数据中挑出，覆盖全部类别。**按本文件规则必须给出唯一结论**：

| # | 关键词 | 实测频次 | R1 | R2 | 最终 verdict | 判定依据 |
|---|---|---|---|---|---|---|
| 1 | `Published_External` | 1,126 | free | FLAG | `JUNK:FLAG` | §3.2 白名单 |
| 2 | `geoscientificInformation` | 1,176 | free | CATEGORY | `JUNK:CATEGORY` | §3.5 ISO 19115 |
| 3 | `Oceanographic geographical features` | 708 | free | CATEGORY | `JUNK:CATEGORY` | §3.5 INSPIRE |
| 4 | `USGS Science Data Catalog (SDC)` | 390 | free | ORG | `JUNK:ORG` | §3.4 `catalog` 模式 |
| 5 | `grid` | 400 | free | FORMAT | `JUNK:FORMAT` | §3.6 封闭表 |
| 6 | `Australia` | 365 | free | GEO | `FACET:GEO` | §3.7 封闭表 |
| 7 | `2011` | 23 | free | IDENT | `JUNK:IDENT` | §3.3 纯年份 |
| 8 | `EARTH SCIENCES` | 472 | free | NONE | `TOPIC` | GCMD 是单数 `EARTH SCIENCE`，差一字母即不命中 |
| 9 | `Hydrography` | 318 | exact | — | `CONTROLLED` | §1.4 受控优先于 INSPIRE 类目 |
| 10 | `Από μετάπτωση` | 21 | free | NONE | `TOPIC` | 非拉丁文字，含 Unicode 字母，不判 IDENT |

**这 10 行必须与 C9 的实现逐行一致。** 不一致时以本文件为准，并开 issue 记录差异。

---

## 6. C9 实现约定

### 6.1 建议输出两张表（表结构由 C 在 `db/schema.sql` 定，此处只提字段需求）

**`audit_word`（词级，每去重词一行）**

| 字段 | 类型 | 说明 |
|---|---|---|
| `word` | TEXT | 原始写法（保留原样，不归一） |
| `n_instances` | INT | 出现次数（按实例） |
| `n_records` | INT | 出现在多少条记录里 |
| `r1_verdict` | TEXT | `exact` / `synonym` / `free` |
| `r2_class` | TEXT | `FLAG`/`IDENT`/`ORG`/`CATEGORY`/`FORMAT`/`GEO`/`NONE` |
| `r3_group` | TEXT | 组键 |
| `r3_type` | TEXT | `T1`/`T2`/`T3`/`T4`/`T0` |
| `final_verdict` | TEXT | `CONTROLLED` / `JUNK:<子类>` / `FACET:GEO` / `TOPIC` |

**`audit_record`（记录级，每记录一行）**

| 字段 | 说明 |
|---|---|
| `record_id` | |
| `n_kw` / `n_controlled` / `n_junk` / `n_facet_geo` / `n_topic` | 五类计数，**必须满足 `n_kw = 五者之和`** |
| `junk_classes` | 命中的子类集合，如 `"FLAG,CATEGORY"` |
| `n_syn_groups` | 该记录内存在同义冲突的组数 |

`n_kw = n_controlled + n_junk + n_facet_geo + n_topic` 是**强制不变量**，C9 必须断言。
断言失败说明 R1/R2 有未覆盖分支，报错而不是静默跳过。

### 6.2 复现要求

```bash
# 规则跑在 derived/kw.sqlite 的 records 表上，只读
python eval/audit_stats.py --db derived/kw.sqlite --out output/audit/
# 输出必须包含：类别分布、Top20 各子类词表、R3 组清单（含 ≥2 与 ≥20 两档）
```

**同一条命令跑两次，输出必须逐字节一致**（`audit_word` 排序键：`n_instances DESC, word ASC`）。

---

## 7. 规则自检

> ⚠️ **本节数字用于验证规则本身不退化，不是审计结论。**
> 正式口径与人工复核后的数字以 `T-A9` 的审计报告为准。

### 7.1 触发分布（20,000 条快照 / 11,991 条有词记录 / 114,160 实例 / 32,676 去重词）

> 本表由**附录 B 的 `run()` 直接产出**，不是手抄。改词表后重跑，表必须跟着更新。

| 类别 | 去重词 | 实例 | 占实例 |
|---|---|---|---|
| R1 `exact` 受控 | 1,353 | 9,960 | 8.72% |
| R1 `synonym` 受控 | 12 | 401 | 0.35% |
| **R1 受控合计** | 1,365 | **10,361** | **9.08%** |
| R2 `FLAG` | 19 | 1,931 | 1.69% |
| R2 `IDENT` | 711 | 1,215 | 1.06% |
| R2 `ORG` | 549 | 4,340 | 3.80% |
| R2 `CATEGORY` | 93 | 5,859 | 5.13% |
| R2 `FORMAT` | 48 | 2,755 | 2.41% |
| **垃圾合计**（上五类） | 1,420 | **16,100** | **14.10%** |
| `FACET:GEO`（单列） | 64 | 3,069 | 2.69% |
| `TOPIC`（NONE） | 29,827 | 84,630 | 74.13% |
| R3 T1 同义组 | 2,492 组 / 5,533 写法 | 46,494 | 40.72% |
| R3 T2 单复数组 | 422 组 | 8,312 | 7.28% |

**自检通过的三个判据**

1. **无未覆盖分支**：`受控 + 垃圾 + GEO + TOPIC = 114,160`（`TOPIC` 兜底，无 `None` 泄漏）
2. **规则不退化**：没有哪个子类吃掉 90% 以上——最大子类是 `TOPIC` 74%，符合"垃圾是少数、
   自由词未映射才是主体"的预期。若 `CATEGORY` 或 `ORG` 单独超过 30%，说明模式写宽了
3. **受控率与既有基线一致**：`exact` 8.72% ≈ `metrics.md §5.2` 记载的 8.7%（9,960/114,160），
   说明 R1 实现正确。**若两者不等，优先怀疑 R1 实现而不是 metrics 的口径**

### 7.2 已知局限（必须写进 A9 报告的方法学章节）

| 局限 | 表现 | 缓解 |
|---|---|---|
| 类目名与主题词同形 | `Elevation` 是 ISO 类目也是有效主题词，GCMD 无精确词 → 被判 `CATEGORY` | A9 报告时把 `CATEGORY` 的 Top10 词列出供人工复核，并声明误判方向（高估垃圾率） |
| 观测手段归入 ORG | `geophysical survey`×313、`research vessel`×214、`buoy`×147、`CTD`×127 被判 ORG | 属"平台/手段"，按卡片归入"平台名"；已统一口径（船与仪器都算），若 A9 要单列需另立子类 |
| 缩写含歧义者被排除 | `GA`×3、`HUC`×307、`WBD`×306 未入表，落入 `TOPIC` | 宁可漏判不误判。`HUC`/`WBD` 已列为待议（§4.5），纳入会改变 R3 数字 |
| 地理名靠封闭表 | 未收录地名（如 `Darling-Curnamona-Delamerian`）落入 `TOPIC` | 声明 GEO 是下界估计，实际非主题词量略高于本表 |
| 不规则复数不处理 | `fish`/`fishes`、`datum`/`data` 不并组 | 声明 R3 T2 是下界 |
| 非英文词不判 | 希腊/德/法词落入 `TOPIC`（除 T4 表内 2 组） | 声明多语言污染未系统识别，`B-Plan` 组是抽样发现的个例 |

---

## 8. 本规则不做什么（明确边界）

以下事项**不在本文件职责内**，C9 不得自行扩展判定：

| 不做 | 为什么 | 应该由谁做 |
|---|---|---|
| 判断关键词与记录内容**是否相关** | 需语义理解，规则无法保证可复现 | 标注（S1）与人工复核 |
| 用相似度/编辑距离做模糊匹配 | 会把"看起来像"变成"算作命中"，指标不可复现 | 方法层 M1/M2，且必须与审计口径隔离 |
| 判断两个词是否**语义**同义（如 `precipitation` 与 `rainfall`） | 同义判定需词典，本版只用封闭对照表 | 词表治理（A7），且必须留决策记录 |
| 给映射建议（"应该映射到哪个 GCMD 词"） | 那是 `mapping.csv` 的内容 | A7 |
| 清洗数据（删词、改词、去重） | 原始字段必须保持原样，否则审计与补全都失去基准 | 任何人都不做。见 `AGENTS.md` 禁止清单第 4 条 |
| 统计"垃圾词占 X%" | 本文件只给规则 | A9（且须附人工复核抽样） |

---

## 9. 变更记录

| 版本 | 日期 | 变更 | 原因 | 谁批准 |
|---|---|---|---|---|
| v1.0 | D7 | 首版：R1 三值、R2 六子类、R3 四子型，10 词判定表 | T-A8 交付 | RG2 初审 |
| v1.1 | D7 | 词表外置到 `assets/audit-lexicon.json`（199 条）；INSPIRE 补全至 34 条（+Addresses / Statistical units / Production and industrial facilities）；`CTD`/`ADCP`/`CASC` 纳入 ORG 缩写表（统一"平台/手段"口径）；`GA` 从 ORG 与 T3 两处同时移除（歧义） | RG2 审查的三条意见 | RG2 有条件通过 |

**改动引起的数字变化**（v1.0 → v1.1）

| 指标 | v1.0 | v1.1 | 差值 | 原因 |
|---|---|---|---|---|
| `ORG` 实例 | 4,154 | 4,340 | +186 | `CTD`127 + `CASC`71 + `ADCP`3 − `GA`3 − 其他 12 |
| `CATEGORY` 实例 | 5,857 | 5,859 | +2 | INSPIRE 补 3 条后，`Addresses` / `Statistical units` 各命中 |
| 垃圾合计 | 15,912 | 16,100 | +188 | 上两行之和 |

**修改本文件必须走 RG3。** 尤其注意：**任何词表的增补都会改变历史数字**，
如果 D9 之后还要加词，A9 报告必须重跑并说明差异，不许"只改一处"。

---

## 10. 文档与 JSON 的一致性校验

`docs/audit-rules.md`（人读）与 `assets/audit-lexicon.json`（机读）是同一份内容的两个视图。
**两者必须一致，且由脚本强制。** C9 在 `eval/audit_selftest.py` 里必须实现三条：

```python
# ① 词数一致
assert len(lex["r2"]["flag"]) == 14
assert len(lex["r2"]["org_abbr"]) == 30
assert len(lex["r2"]["category_iso19115"]) == 19
assert len(lex["r2"]["category_inspire"]) == 34
assert len(lex["r2"]["format"]) == 43
assert len(lex["r2"]["geo"]) == 46
assert len(lex["r3"]["t3_abbr"]) == 5
assert len(lex["r3"]["t4_lang"]) == 8      # 9 种写法压成 8 个小写键

# ② 词表无重复、无大小写冲突
for key in ("flag", "org_abbr", "format", "geo"):
    items = [x.lower() for x in lex["r2"][key]]
    assert len(set(items)) == len(items), f"{key} 有重复项"

# ③ 文档 §3/§4 里出现的每个词都在 JSON 里，反之亦然
#    （把 md 里 ``` 围栏中的词表解析出来做集合比对；不一致就报错并列出差集）
```

**为什么要这条校验**：一旦有人只改了 md 没改 JSON（或反之），
"文档说 14 条、代码里 13 条"这类错误不会报错，只会让某个词静默归错类。
**宁可启动时崩，不要静默错。**

### 10.1 需要 C 补的两件事（A 不改 `scripts/`）

1. **把 `assets/audit-lexicon.json` 加入 `scripts/review_gate.py` 的 `PROTECTED` 名单**
   理由同 `assets/mapping.csv`：改它会改变所有历史数字，必须走 RG3。
   在 C 补上之前，这个文件事实上只有 A 会改，属于**约定保护**而非**机制保护**。
2. **`eval/audit_selftest.py` 里落实本节的三条校验**，并在 `run_all.py` 开头调用一次。
   没有这一步，§10 就只是一段愿望。

---

## 附：本文件数字的复现方式

```bash
# 前置：derived/kw.sqlite 已建（python db/snapshot.py）
python - <<'PY'
import sqlite3, json, collections
con = sqlite3.connect('derived/kw.sqlite')
cnt = collections.Counter()
for (kw,) in con.execute("select keywords_raw from records where n_keywords>0"):
    for w in json.loads(kw):
        w = str(w).strip()
        if w: cnt[w] += 1
print(len(cnt), sum(cnt.values()))     # 期望 32676 114160
PY
```

R1/R2/R3 的完整自检脚本放在 `eval/audit_selftest.py`（C9 交付时同步提交），
断言三件事：① 四类和 = 实例总数 ② `exact` 命中率 = 8.7%±0.1 ③ 十词判定表逐行一致。

---

## 附录 B：参考实现（A 用于验证 §7 的数字）

> 这不是交付物，是**证伪入口**：C9 照它写，若跑出与 §7.1 不同的数，
> 说明规则理解有偏差，先对齐再写自己的实现。
> 允许改写结构，**不允许改判定逻辑**；三条断言必须保留。
>
> v1.1 起词表全部从 `assets/audit-lexicon.json` 读取，**代码里不再出现任何词表字面量**。

```python
# -*- coding: utf-8 -*-
"""docs/audit-rules.md 的参考实现。只读 derived/kw.sqlite，不写任何表。"""
import sqlite3, json, collections, csv, re

ROOT = '.'  # 仓库根目录
g = json.load(open(f'{ROOT}/assets/gcmd.json', encoding='utf-8'))
GCMD = set(g['by_name'])                       # 已小写，含 2,775 个去重词

SYN = {}                                       # ⚠️ 列名是 free_keyword / gcmd_term
for r in csv.DictReader(open(f'{ROOT}/assets/mapping.csv', encoding='utf-8-sig')):
    if r.get('relation') == 'synonym':
        SYN[r['free_keyword'].strip().lower()] = r['gcmd_term'].strip()

LEX = json.load(open(f'{ROOT}/assets/audit-lexicon.json', encoding='utf-8'))
R2, R3 = LEX['r2'], LEX['r3']                  # 词表唯一真相，禁止内联

ISO19   = R2['category_iso19115']
INSPIRE = R2['category_inspire']
FMT     = R2['format']
GEO     = R2['geo']
FLAG       = {x.lower() for x in R2['flag']}
ORG_ABBR   = {x.lower() for x in R2['org_abbr']}
ORG_PAT    = re.compile(R2['org_pattern'], re.I)
GEO_PAT    = re.compile(R2['geo_pattern'], re.I)

def norm_key(s):
    s = s.lower().strip()
    s = re.sub(r'[^a-z0-9\s]+', ' ', s)
    return re.sub(r'\s+', ' ', s).strip()

N_ISO  = {norm_key(x) for x in ISO19}
N_INS  = {norm_key(x) for x in INSPIRE}
N_FMT  = {norm_key(x) for x in FMT}
N_GEO  = {norm_key(x) for x in GEO}

def check_lexicon() -> None:
    """§10 一致性校验：词数 + 无重复。文档与 JSON 不一致时这里先崩。"""
    want = {'flag': 14, 'org_abbr': 30, 'category_iso19115': 19,
            'category_inspire': 34, 'format': 43, 'geo': 46}
    for k, n in want.items():
        assert len(R2[k]) == n, f'{k} 应为 {n} 条，实际 {len(R2[k])}'
    assert len(R3['t3_abbr']) == 5 and len(R3['t4_lang']) == 8
    for k in ('flag', 'org_abbr', 'format', 'geo'):
        low = [x.lower() for x in R2[k]]
        assert len(set(low)) == len(low), f'{k} 有重复项'


def r1(kw):
    k = kw.lower().strip()
    if k in GCMD: return 'exact'
    if k in SYN:  return 'synonym'
    return None

def r2(kw):
    k = kw.strip(); low = k.lower(); n = norm_key(k)
    if low in FLAG: return 'FLAG'
    if not any(ch.isalpha() for ch in k): return 'IDENT'      # ← 必须用 isalpha()
    if len(k) > 200 or '\n' in k or '\r' in k: return 'IDENT'
    if re.match(r'^(https?://|urn:|doi:)', low): return 'IDENT'
    if re.fullmatch(r'(19|20)\d{2}', k): return 'IDENT'
    if re.fullmatch(r'\d+([_\-\.]\d+)+[a-z]?', low): return 'IDENT'
    if re.fullmatch(r'[a-z]{2,4}[_\-]\d{3,}', low): return 'IDENT'
    if ORG_PAT.search(k) or (k.isupper() and 2 <= len(k) <= 8 and low in ORG_ABBR):
        return 'ORG'
    if n in N_ISO or n in N_INS: return 'CATEGORY'
    if n in N_FMT: return 'FORMAT'
    if n in N_GEO or GEO_PAT.match(low): return 'GEO'
    return 'NONE'

def run(db='derived/kw.sqlite'):
    check_lexicon()                            # §10：先确认词表与文档一致
    cnt = collections.Counter()
    for (kw,) in sqlite3.connect(db).execute(
            "select keywords_raw from records where n_keywords>0"):
        for w in json.loads(kw):
            w = str(w).strip()
            if w: cnt[w] += 1
    tot = sum(cnt.values())
    bucket = collections.Counter(); bw = collections.Counter()
    for w, n in cnt.items():
        v = r1(w)
        if v: bucket['R1_' + v] += 1; bw['R1_' + v] += n; continue
        c = r2(w); bucket[c] += 1; bw[c] += n

    # ---- 三条断言 ----
    ctl  = bw['R1_exact'] + bw['R1_synonym']
    junk = sum(bw[k] for k in ('FLAG','IDENT','ORG','CATEGORY','FORMAT'))
    assert ctl + junk + bw['GEO'] + bw['NONE'] == tot, '四类和 != 实例总数'
    assert abs(bw['R1_exact'] / tot - 0.0872) < 0.001, '受控率偏离既有基线 8.7%'

    # 十词判定表逐行核对（§5，唯一结论）
    expect = {
        'Published_External': 'JUNK:FLAG',
        'geoscientificInformation': 'JUNK:CATEGORY',
        'Oceanographic geographical features': 'JUNK:CATEGORY',
        'USGS Science Data Catalog (SDC)': 'JUNK:ORG',
        'grid': 'JUNK:FORMAT',
        'Australia': 'FACET:GEO',
        '2011': 'JUNK:IDENT',
        'EARTH SCIENCES': 'TOPIC',
        'Hydrography': 'CONTROLLED',
        'Από μετάπτωση': 'TOPIC',
    }
    for w, want in expect.items():
        v = r1(w)
        got = 'CONTROLLED' if v else ('FACET:GEO' if r2(w) == 'GEO'
              else ('TOPIC' if r2(w) == 'NONE' else 'JUNK:' + r2(w)))
        assert got == want, f'{w} 判定 {got} != {want}'
    return cnt, bucket, bw, tot
```

**四条断言的意义**

| 断言 | 拦住什么 |
|---|---|
| `check_lexicon()` 词数一致 | 有人只改 md 没改 JSON（或反之），导致某类静默少几条 |
| 四类和 = 实例总数 | R2 有未返回值的分支（漏了 `else`），或某类被重复计数 |
| 受控率 = 8.72% | `mapping.csv` 列名读错（静默得空字典）、或 `by_name` 键大小写没归一 |
| 十词表逐行一致 | 词表抄错/漏类，导致该类词全落入 `TOPIC`，垃圾率被低估 |

> 第四条是最实用的：它用 10 个覆盖全部类别的真实词做冒烟测试。
> 少抄一个 INSPIRE 主题、`GEO_PAT` 写成 `fullmatch` 但漏了 `$`，都会在这 10 行上立刻暴露。

