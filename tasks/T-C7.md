<!--
task: T-C7
owner: C
day: D5
title: Kappa 一致性计算
need:
  - output/labels_xjh.csv | T-S1 | 谢嘉辉的标注
  - output/labels_wwt.csv | T-S1 | 王文挺的标注
  - output/labels_qrf.csv | T-S1 | 邱润峰的标注
out:
  - eval/kappa.py
-->

# T-C7｜Kappa 一致性计算

**角色**：C　**日期**：D5（标注过半即可开工）　**前置**：等 `T-S1`

---

## 1. 你可以修改

```
eval/kappa.py
```

## 2. 你只读、禁止修改

```
output/labels_*.csv
docs/annotation-guide.md
docs/metrics.md      ← 第 6 节定义了报法
```

## 3. 背景

金标的质量决定一切。Kappa 就是"金标可信吗"的证据。

本项目的标注设计是**轮转双标**：

| 记录区间 | 标注人 | 重叠情况 |
|---|---|---|
| seq 1–100 | XJH + WWT | 这两人的重叠 |
| seq 101–200 | WWT + QRF | 这两人的重叠 |
| seq 201–300 | XJH + QRF | 这两人的重叠 |

所以能算 **3 组配对 Cohen's Kappa**，每组 100 条。再抽 60 条三人全标算 Fleiss'。

## 4. 输入

```csv
# output/labels_xjh.csv
record_id,label_json,seconds,ts
pangaea_xxx,"{""v"":1,""keywords"":[""SEA ICE""],""free_keywords"":[]}",143,2026-12-05T10:11:00
```

## 5. 产出规格

```bash
python eval/kappa.py --labels output/labels_xjh.csv output/labels_wwt.csv \
                     --out output/kappa.json
```

### 算什么

```
pairwise：XJH-WWT / WWT-QRF / XJH-QRF，各在重叠子集上算 Cohen's Kappa
fleiss  ：60 条三人全标子集（若未标满则跳过并注明）
```

### 标签粒度（关键决定，照 metrics.md 第 6 节）

Kappa 按**关键词集合**算，不是按字符串算。推荐实现：

```
对每条记录，把 label_json 的 keywords ∪ free_keywords 归一后视为一个集合
两个标注者在该记录上的"一致度"用 Jaccard 定义：
    agree = |A∩B| / |A∪B|
二值化：agree >= 0.5 记为"一致"，否则"不一致"
再对 100 条算 Cohen's Kappa
```

**必须在输出里写明用了什么粒度**，否则这个数无法解释。
如果用别的粒度（比如逐词匹配），也要写清。

### 输出

```json
{"pairs": [{"a":"XJH","b":"WWT","n":100,"kappa":0.78,"agreement":0.86},
           {"a":"WWT","b":"QRF","n":100,"kappa":0.72,"agreement":0.81},
           {"a":"XJH","b":"QRF","n":100,"kappa":0.81,"agreement":0.88}],
 "median": 0.78, "min": 0.72,
 "fleiss": null,
 "granularity": "jaccard>=0.5",
 "threshold": 0.75, "passed": true}
```

## 6. 验收标准

- [ ] 3 组 pairwise 都输出 `n` 和 `kappa`，`n` 应为 100
- [ ] 同时输出 `median` 和 **`min`**（禁止只报最高的那组）
- [ ] 写明 `granularity`（Kappa 的计算粒度）
- [ ] 用一个小手算样例验证（自己构造 10 条，人工算出 Kappa，对比脚本）
- [ ] Kappa < 0.75 时输出分歧清单（`record_id` 对 + 两人各自标了什么）
- [ ] 若某人某条未标，明确报"缺失"而不是当成空集

## 7. 禁止

- 不要只报最高的那组配对
- 不要在算之前"统一"两人的答案（那是仲裁，是 S2 的事）
- 不要用 Kappa 之外的指标冒充（F1、准确率都不叫一致性）
- 不要把 Kappa 低当成 bug 去调参——它是**结果**，该报就报

## 8. 审查

```
开工前：RG1
完成后：RG2（手算样例必须贴出来，这是唯一能证明实现对的方式）
合并前：RG5
```

---

## 卡住时

```bash
python scripts/task.py check T-C7
```

标注过半（每人 ≥100 条）就能先算两组。若 Kappa 明显异常低（< 0.4），
**先怀疑自己的粒度设计**，再怀疑标注质量。
