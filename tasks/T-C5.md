<!--
task: T-C5
owner: C
day: D3
title: 基线 1（朴素词频 Top-N）
need:
  - docs/metrics.md | T-A3 | 指标口径（N=5、micro-F1 定义）
out:
  - eval/baseline.py
-->

# T-C5｜基线 1（朴素词频 Top-N）

**角色**：C　**日期**：D3　**前置**：无（`metrics.md` 已冻结）

---

## 1. 你可以修改

```
eval/baseline.py
```

## 2. 你只读、禁止修改

```
docs/metrics.md
pipeline/common.py     ← 归一化要用它的 norm_text
```

## 3. 背景

"你的方案比原来好"这句话，只有对比才成立。项目有两个基线：

| 基线 | 是什么 | 作用 |
|---|---|---|
| 基线 0 | 零填充（现状，什么都不做） | 下限的绝对值 = 0 |
| **基线 1** | 直接从 title+description 取最高频词 | **"不用任何方法也能达到"的水平** |
| 本方案 | 三路召回 + 词表映射 | 要显著超过基线 1 |

基线 1 是最关键的一个：**如果本方案打不过它，那整套设计就没有意义。**
所以它必须由**不写算法的人**来实现——避免"故意把基线做弱"。

## 4. 输入

`records` 表（title / description / n_keywords），以及 `docs/metrics.md` 的指标定义。

## 5. 产出规格

```bash
python eval/baseline.py --mode b1 --limit 300 --n 5 --out output/baseline1.csv
python eval/baseline.py --mode b0 --limit 300 --out output/baseline0.csv
```

### 基线 1 的做法（固定，不要"优化"）

```
1. 对每条记录的 title + description 做 norm_text
2. 切成 1-2 词的 n-gram，去掉停用词和纯数字
3. 按语料 TF-IDF 排序，取前 N=5
4. 输出格式与 results_full.csv 一致，便于用同一套评测代码
```

**语言上的一致性要求**：基线的分词、停用词、归一化必须和 M3 用同一套
（可以直接 `import` M3 的辅助函数），否则对比不公平——这是最容易出争议的地方。

### 输出 CSV

```
record_id,n_keywords,keywords_final,source_methods
```

`source_methods` 统一填 `{"<kw>":["B1"]}`。

### 基线 0

直接输出空列表（`n_keywords=0`），用来在表里占一行，说明"什么都不做"的水位。

## 6. 验收标准

- [ ] `--mode b1` 在 300 条金标集上能出预测文件
- [ ] 与 `results_full.csv` **同列同格式**（这样评测脚本不用改）
- [ ] 每条最多 5 个词
- [ ] 分词/停用词与 M3 同源（在 PR 里说明怎么保证的）
- [ ] 报告：平均每条产出多少个词、有多少条产出为空
- [ ] 基线 0 输出行数正确、`n_keywords` 全为 0

## 7. 禁止

- 不要为了"让本方案好看"而故意把基线做弱（例如胡乱分词）
- 不要在基线里用 GCMD 词表（那它就变成 M1 了，不是基线）
- 不要用 TF-IDF 之外的复杂方法（基线要朴素，才具备"下限"意义）
- 不要在 `eval/` 里写候选生成算法

## 8. 审查

```
开工前：RG1
完成后：RG2（A 必须看：基线是不是真的"朴素"，有没有被无意做弱）
合并前：RG5
```

---

## 卡住时

本卡无外部依赖。若 `pipeline/common.py` 的 `norm_text` 还不存在，
**不要自己实现一份**——等 B1，或者向 B 要函数签名。
两份归一化实现会导致基线和大方案的数字不可比。
