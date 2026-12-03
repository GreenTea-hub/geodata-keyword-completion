<!--
task: T-C8
owner: C
day: D7
title: 分层错误分析（6 个维度）
need:
  - eval/evaluate.py | T-C6 | 评测逻辑（复用其中的 F1 计算）
  - output/gold_300.csv | T-S2 | 金标
out:
  - output/error_analysis.csv
-->

# T-C8｜分层错误分析

**角色**：C　**日期**：D7　**前置**：`T-C6`

---

## 1. 你可以修改

```
eval/error_analysis.py
output/error_analysis.csv
```

## 2. 你只读、禁止修改

```
eval/evaluate.py
docs/metrics.md        ← 第 9 节定义了 6 个维度
output/gold_300.csv
```

## 3. 背景

总体 F1 是 0.42，这个数字本身没有信息量——**它没说哪里好、哪里差**。

20% 的评测严谨性里，"做没做错误分析"是明确列出的评分点。
而且本项目有一个天然的强主轴：**51.2% 的记录只有标题没有描述**。
这一层的 F1 一定明显更低，能不能讲清楚为什么，是答辩的关键。

## 4. 输入

`docs/metrics.md` 第 9 节规定的 6 个维度：

| 维度 | 取值 | 注意 |
|---|---|---|
| `data_type` | 10 类 | 古气候仅 77 条，样本少 |
| `source_adapter` | 11 源 | emodnet 仅 11 条 |
| `has_html` | 0/1 | 描述含 HTML 残留 |
| `is_truncated` | 0/1 | 描述长度 ≥1000 |
| **`has_description`** | 0/1 | **主轴，优先级最高** |
| `title_len` | ≤40 / 41–80 / >80 | 分箱 |

## 5. 产出规格

```bash
python eval/error_analysis.py --gold output/gold_300.csv \
                             --pred output/results_full.csv \
                             --out output/error_analysis.csv
```

### CSV 格式（固定 6 列）

```
dimension,bucket,n,micro_p,micro_r,micro_f1,mean_pred_len,mean_gold_len
data_type,paleoclimate,7,0.31,0.28,0.29,2.1,4.3
has_description,0,148,0.22,0.31,0.26,1.4,4.8
has_description,1,152,0.51,0.49,0.50,3.6,4.1
```

`mean_pred_len` / `mean_gold_len` 很有用：能看出"是预测太少还是标得太少"。

### 小样本处理

`n < 10` 的 bucket **合并到 `other`** 并在 CSV 里保留一行 `dimension,other,n,...`。
不要直接删掉不报——那等于隐藏了样本不足这个事实。

## 6. 验收标准

- [ ] 6 个维度全部输出，每个 bucket 有 `n` 和 `micro_f1`
- [ ] `has_description` 的 0/1 两组数字有明显差距（若没差距，说明分组有问题）
- [ ] `n < 10` 的桶合并为 `other` 并注明
- [ ] 每个维度内 `Σn` 等于 300（或等于有效记录数，说明剔除规则）
- [ ] 导出后能直接用 pandas 读（列名固定、无空行）
- [ ] CSV 里有一行 `dimension=overall`，作为总体的对照

## 7. 禁止

- 不要只输出 F1 不给 `n`（`n=3` 的 0.9 和 `n=100` 的 0.4 意义完全不同）
- 不要删掉小样本桶
- 不要在这里解释"为什么"（解释是 A10 报告的事，你只出事实）
- 不要修改 `evaluate.py` 里的口径（要改就改一处，两边同步）

## 8. 审查

```
开工前：RG1
完成后：RG2（重点看 Σn 是否对得上、小样本怎么处理的）
合并前：RG5
```

---

## 卡住时

`gold_300.csv` 未就绪 → 等 S2。期间可以把维度的分组逻辑先写好、用假数据跑通框架，
但**不要提交任何基于假数据的 CSV**。
