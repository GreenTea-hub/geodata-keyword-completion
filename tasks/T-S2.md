<!--
task: T-S2
owner: S
day: D7
title: 分歧仲裁 → 金标
need:
  - output/labels_xjh.csv | T-S1 | 谢嘉辉的标注
  - output/labels_wwt.csv | T-S1 | 王文挺的标注
  - output/labels_qrf.csv | T-S1 | 邱润峰的标注
  - eval/kappa.py | T-C7 | 分歧清单
out:
  - output/gold_300.csv
-->

# T-S2｜分歧仲裁 → 金标

**角色**：三人共同　**日期**：D7　**前置**：`T-S1` + `T-C7`

---

## 1. 谁能修改

```
output/gold_300.csv        （三人讨论后，由 A 统一写入）
```

## 2. 禁止修改

```
output/labels_*.csv        ← 原始标注，永不修改（它是 Kappa 的证据）
docs/annotation-guide.md
```

## 3. 背景

两人标完必然有分歧。分歧本身不是坏事——**它暴露了规范里没写清的地方**。

这一步产出 `gold_300.csv`，后面所有 F1 都基于它。所以：
**仲裁的质量 = 评测的质量。**

## 4. 输入

C7 输出的分歧清单（`kappa.json` 里的分歧记录 + 两人各自的标注）：

```
| record_id | XJH 标的 | WWT 标的 | 差异类型 |
|---|---|---|---|
| pangaea_a1 | SEA ICE, ICE THICKNESS | SEA ICE | 粒度 |
| dataone_b2 | SNOW COVER | (空) | 相关性判断 |
```

差异类型分三种，处理方式不同：

| 类型 | 处理 |
|---|---|
| **粒度**（该标 Topic 还是 Term） | 不算谁错，取更具体的一层。若同类分歧反复出现 → 修订规范第 5 节 |
| **相关性**（这条该不该标） | 以"能否帮用户按主题找到它"为准，偏向**保守**（不标） |
| **漏标 / 错字 / 大小写** | 直接改，无需讨论 |

## 5. 产出规格

`output/gold_300.csv`：

```
record_id,label_json,adjudicated,reason
pangaea_a1,"{""v"":1,""keywords"":[""SEA ICE"",""ICE THICKNESS""],""free_keywords"":[]}",1,"粒度分歧，取 Term"
dataone_b2,"{""v"":1,""keywords"":[""SNOW COVER""],""free_keywords"":[]}",1,"相关性分歧，保留（标题明确含 snow cover）"
```

`reason` 必填。**一致条目**的 `reason` 填 `"两人一致"`，`adjudicated=1`。

## 6. 验收标准

- [ ] 300 行，覆盖全部抽样记录
- [ ] 每一行都有 `reason`
- [ ] 分歧条目的 `reason` 写清了**依据**（不是"讨论后决定"这种空话）
- [ ] 修订过规范的话，`docs/annotation-guide.md` 末尾有修订记录
- [ ] 仲裁后重算一次 Kappa（仅作记录，不作为筛选依据）
- [ ] 报出：分歧条数、分歧率、三类差异各占多少

## 7. 禁止

- 不要修改原始 `labels_*.csv`（改了 Kappa 就假了）
- 不要"取交集"当金标（那会系统性低估召回）
- 不要"取并集"当金标（那会系统性高估召回）
- 不要用第三人投票的简单多数决代替讨论（有些分歧是规范问题，不是对错问题）
- 不要因为时间紧就只仲裁一部分（未仲裁的要标注 `adjudicated=0` 并说明）

## 8. 审查

```
开工前：RG1
完成后：RG2（A 必须看 reason 的质量，而不是只看数量）
合并前：RG5
```

---

## 卡住时

标注未齐 → 先仲裁已齐的区间，**分批推进**，不要等全部标完再开始。
但 `gold_300.csv` 缺行时，C6 的评测只能跑子集，此时**所有报告数字必须标注 `n=<实际条数>`**。
