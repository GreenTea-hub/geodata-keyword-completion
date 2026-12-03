<!--
task: T-A8
owner: A
day: D7
title: 审计判定规则
need:
  - assets/gcmd.json | T-A2 | GCMD 词表
  - docs/metrics.md | T-A3 | 指标口径（定义 non-controlled 的口径）
out:
  - docs/audit-rules.md
-->

# T-A8｜审计判定规则

**角色**：A　**日期**：D7　**前置**：无（`gcmd.json` 已就绪，可随时开工）

---

## 1. 你可以修改

```
docs/audit-rules.md        （新建）
```

## 2. 你只读、禁止修改

```
assets/gcmd.json
docs/metrics.md
docs/decision-log.md
```

## 3. 背景

现有关键词字段质量很差，但要"证明它差"必须有**可执行的判定规则**，
不能靠举例说明。这一步的产出是 `T-C9`（audit_stats）的直接输入：
C 拿到你的规则后，要能写出代码、跑出数字，不需要再问你。

规则写不清，C9 就会卡住，A9 的报告就只能写定性描述——20% 的评测分拿不到。

## 4. 输入

现有关键词的实际形态（先自己抽 30 条看，别凭想象）：

```json
["Dinoflagellates", "Macroecology", "Marine ecology", "Sediment"]        ← 正常
["geoscientificInformation"]                                            ← ISO 主题类目
["Published_External"]                                                  ← 内部标志位
["grid"]                                                                ← 数据格式
["USGS Science Data Catalog (SDC)"]                                     ← 机构/平台名
["EARTH SCIENCE", "CRYOSPHERE", "SEA ICE"]                              ← 标准 GCMD
```

实测频次最高的几个：`geoscientificInformation` 1,176 次、
`Published_External` 1,126 次、`Oceanographic geographical features` 708 次、
`grid` 400 次、`USGS Science Data Catalog (SDC)` 390 次。

## 5. 产出规格

`docs/audit-rules.md` 必须写清**三类判定**，每类给出：

1. **判定函数签名**（输入 → 布尔/枚举）
2. **判定逻辑**（用自然语言 + 伪代码，不用写实现）
3. **阈值**（如果依赖频次/长度）
4. **至少 2 个正例 + 2 个反例**（用真实关键词）

### 必需的三类

| 类别 | 要回答的问题 | 提示 |
|---|---|---|
| **R1 非受控词** | 这个词能否映射到 GCMD？ | 查 `mapping.csv` + `gcmd.json`；未命中即非受控 |
| **R2 垃圾词** | 它是"主题词"吗？ | 需拆出子类：内部标志位、机构/平台名、数据格式、地理名、ISO/INSPIRE 类目 |
| **R3 同义不统一** | 同一概念有几种写法？ | 归一后分组，组内 >1 种写法即算；报组数与涉及记录数 |

R2 的子类必须有**可判定的依据**，例如：

- 内部标志位：出现在已知标志位白名单里（`Published_External` 等）
- 数据格式：在格式词表里（`grid` `NetCDF` `CSV` `raster` `vector` …）
- 机构名：含 `Data Center` / `Catalog` / 全大写缩写 + 括号 等模式
- 类目词：命中 ISO 19115 topic category 列表

把这些**词表/模式本身**写进文档，C9 才能实现。

## 6. 验收标准

- [ ] 三类规则都有"函数签名 + 逻辑 + 阈值 + 正反例"
- [ ] R2 的每个子类都有明确的词表或模式，不是"看情况"
- [ ] 拿 10 个你手挑的真实关键词，按你的规则能给出唯一结论（列成表放文档末尾）
- [ ] 规则之间不打架：说明当一条词同时命中 R1 和 R2 时按哪个算
- [ ] 明确写出"本规则不做什么"（例如不判断语义相关性，那需要人）

## 7. 禁止

- 不要在这里下结论（"非受控词占 87%"是 A9 的事，这里只给规则）
- 不要写"视情况而定""明显是垃圾词则…"这类不可执行的话
- 不要改 `assets/gcmd.json` 或 `mapping.csv`

## 8. 审查

```
开工前：RG1
完成后：RG2（重点让人判断"规则是否可执行"，这是本卡唯一价值）
合并前：RG5
```

---

## 卡住时

本卡无外部依赖。若 `gcmd.json` 缺失，说明 D1 契约没到位，
直接找人，不要自己重新下载词表（版本会不一致）。
