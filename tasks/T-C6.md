<!--
task: T-C6
owner: C
day: D4-D6
title: 评测脚本（三方对比）
need:
  - output/gold_300.csv | T-S2 | 仲裁后的金标
  - output/probe_50.json | T-B5 | 端到端跑通的证据（candidates 表已有数据）
out:
  - eval/evaluate.py
-->

# T-C6｜评测脚本（三方对比）

**角色**：C　**日期**：D4–D6　**前置**：等 `T-S2` 的 gold + `T-B5` 的候选

---

## 1. 你可以修改

```
eval/evaluate.py
output/predictions.csv
```

## 2. 你只读、禁止修改

```
docs/metrics.md        ← 口径唯一真相，逐字照抄
output/gold_300.csv
pipeline/common.py     ← norm_text 必须复用
```

## 3. 背景

这是 20% 评测严谨性的核心。要求只有一条：**同一把尺子量三个方案。**

最容易出的错不是算法错，是**口径漂移**：算基线时用了一套归一化，
算本方案时顺手改了一行，两个数字就不可比了。所以这个脚本必须：
一套归一化、一个 N、一次算完。

## 4. 输入

```csv
# output/gold_300.csv
record_id,label_json,adjudicated,reason
pangaea_xxx,"{""v"":1,""keywords"":[""SEA ICE""],""free_keywords"":[]}",1,"分歧裁定：粒度取 Term"
```

预测文件三份，同格式：

```
output/baseline0.csv   output/baseline1.csv   output/results_full.csv
record_id,n_keywords,keywords_final,source_methods
```

## 5. 产出规格

```bash
python eval/evaluate.py --gold output/gold_300.csv \
                        --pred output/results_full.csv \
                        --n 5 --out output/metrics_main.json
```

### 必须实现的指标（照 `metrics.md` 第 4 节）

```python
# 集合定义
G(r) = gold 的 keywords ∪ free_keywords，经 norm_text 归一后去重
P(r) = pred 的 keywords_final 前 N 个，经 norm_text 归一后去重

# micro（主）
micro_P = Σ|P∩G| / Σ|P|
micro_R = Σ|P∩G| / Σ|G|
micro_F1 = 2PR/(P+R)

# macro（附录）
macro_F1 = mean over r of F1(r)
```

**空 gold 处理**：`|G(r)|=0` 的记录不进 R 的分母，但必须输出条数。

### 受控词命中率

```
口径 A = Σ(mapped=1 的补全词) / Σ(补全词)
口径 B = 至少含 1 个受控词的记录数 / 有补全结果的记录数
```

输出里必须带 `"baseline_hit_rate": 0.087` 这个常量（改造前基线）。

### 置信区间

bootstrap 1000 次，**按记录重采样**，**且必须配对**：

```python
for _ in range(1000):
    idx = rng.choice(n_records, n_records, replace=True)
    # 同一次抽样里同时算 A 和 B 两个方案 —— 这才叫配对
    f1_a = micro_f1(idx, pred_a); f1_b = micro_f1(idx, pred_b)
```

### 输出的 metrics.json

```json
{"n_records": 300, "n_empty_gold": 0, "sum_P": 14980, "sum_G": 15120,
 "main":     {"micro_p":0.41,"micro_r":0.43,"micro_f1":0.42,"ci95":[0.40,0.44]},
 "baseline0":{"micro_f1":0.0},
 "baseline1":{"micro_f1":0.18,"ci95":[0.16,0.20]},
 "controlled_hit_rate_A":0.73, "controlled_hit_rate_B":0.81,
 "paired_delta": {"delta":0.24,"ci95":[0.21,0.27],"significant":true}}
```

> **12-10 口径变更（D22）**：上面的数字全是占位示例。实际按 `R_eval` 算——
> 只取主方案有输出的记录（现为 127/300，`coverage=0.4233`），三个方案裁到同一子集。
> 必报字段：`n_records`（R_eval 条数）、`coverage`、`n_empty_gold`（R_eval 内 18）、
> `sum_P`、`sum_G`（R_eval 内 207）。详见 `docs/metrics.md` §4.0。

## 6. 验收标准

- [ ] 三个方案用**同一份 gold、同一个 N、同一个 norm_text**
- [ ] `sum_P` / `sum_G` 明确输出（分母必须可见）
- [ ] `n_empty_gold` 输出（哪怕是 0）
- [ ] bootstrap 按记录重采样且配对（代码里能看出来）
- [ ] `paired_delta.significant` 的判据写死：CI 下界 > 0
- [ ] 抽 3 条记录手工核对 F1（人算一遍，对比脚本结果）
- [ ] 连跑两次 `metrics.json` 除时间戳外一致

## 7. 禁止

- 不要在 `eval/` 里生成候选（评测只读预测，不产预测）
- 不要对三个方案用不同的 N 或不同的归一化
- 不要把 micro 和 macro 混报（哪个是主必须明确）
- 不要用测试集调 N（N 在开发集上定，decision-log D3 已冻结为 5）
- 不要把空 gold 记录悄悄丢掉而不报数

## 8. 审查

```
开工前：RG1
完成后：RG2
数字出来：RG4（必须主动找 A 确认分母与口径，不要等他来问）
合并前：RG5
```

---

## 卡住时

```bash
python scripts/task.py check T-C6
python scripts/task.py block T-C6 --why "等 S2 的 gold_300.csv"
```

gold 没出来时，**可以用自己临时标的 20 条先验证脚本逻辑**（不提交、不报数），
但正式数字必须等 §300 条金标。
