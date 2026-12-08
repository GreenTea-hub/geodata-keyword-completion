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

所以能算 **3 组配对 Cohen's Kappa**，每组 100 条（两两交集实测各 100，见下）。

**Fleiss' Kappa 不可算**：轮转双标的设计下，每条记录恰好由 2 人标注，三人全标的重叠为 **0 条**
（12-08 实测：`|XJH∩WWT∩QRF| = 0`）。原卡写的"再抽 60 条三人全标"从未发生，
也不允许为凑这个数去补标——那会改变已完成的 300 条设计。
`kappa.json` 的 `fleiss` 固定输出 `null`，并在 `fleiss_reason` 里写清"轮转双标，三人重叠 0 条"。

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
pairwise：XJH-WWT / WWT-QRF / XJH-QRF，各在重叠子集（100 条）上算 Cohen's Kappa
fleiss  ：不可算，固定 null + fleiss_reason（见 §3）
```

### 标签粒度（关键决定，**D17 已改为逐词全词表，勿按旧版实现**）

> **旧版（D1–12-07）**写的"逐条 Jaccard ≥ 0.5 二值化后再算 Cohen's Kappa"**在数学上算不出来**：
> 二值化后只剩一个"一致/不一致"标志，`Pe` 需要两个评分者各自的边际分布，无从计算。
> 这是契约缺陷，已由 D17 修正。若你手上的版本还是旧措辞，以本节为准。

**判定单位 = `(记录, 词)` 一对**，不是"一条记录一个判断"。

**词域 = GCMD 全词表**（`assets/gcmd.json`：3,783 行，去重 **2,777** 个词名，
归一化后 **2,775** 个——两个数都写，别只写一个），
**不是**"两人实际标出来的那些词"。这一点是本节最容易搞错的地方，见 §7 第 5 条。

**主口径的标签集合 = `keywords`（受控词）**：

```
S(r) = { norm(k) for k in keywords }
```

`free_keywords` **不进入主口径**。理由不是"free 不重要"，而是**它在词域里没有列**：
自由词按定义就不在 GCMD 词表内，`(记录, free词)` 不是一个合法的判定单元，
把它塞进集合会让 `n11+n10+n01 > N`，行列和与 `N` 不相等，Kappa 被系统性压低（见 §7 第 6 条）。
free 对一致性的影响单独用**敏感性口径**度量，见下。

**敏感性口径（必须同时输出）**：把词域扩到 `V ∪ 全部标注词`，自由词获得自己的列，再算一次：

```
V_ext = V ∪ { 所有标注里出现过的关键词与自由词 }
S_ext(r) = keywords(r) ∪ free_keywords(r)
```

**主口径与敏感性口径之差 = 自由词造成的分歧**，这个差本身是可解释的发现，写进 `sensitivity`，
不写进结论、也不参与 0.75 门限。

**归一化必须做，且三人一致**：

```python
norm = lambda s: re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s/]+", " ", s.lower())).strip()
```

不做归一化，`SOIL MOISTURE` 与 `soil moisture` 会被判成两个不同的词，Kappa 凭空掉 0.1 以上。

**指标**：标准 Cohen's Kappa，逐词二值判定累加成 2×2 表：

```
n11 = 两人都标   n10 = 只 A 标   n01 = 只 B 标   n00 = 两人都没标（= |V| − n11 − n10 − n01）
Po = (n11 + n00) / N
p_A = (n11 + n10) / N      p_B = (n11 + n01) / N
Pe = p_A·p_B + (1−p_A)(1−p_B)
kappa = (Po − Pe) / (1 − Pe)
```

**`agreement` 字段放逐条 Jaccard 均值**（`|A∩B|/|A∪B|` 的平均），**不是 `Po`**——
`Po` 与 `kappa` 一一对应、信息重复，Jaccard 均值才是读者能看懂的"两人平均重合多少"。
它是**辅助可读指标，不参与 0.75 门限判定**。

### 参考值（12-08 实测，A 侧独立实现 `assets/verify_kappa.py`，与 `eval/kappa.py` 逐位一致）

| 组 | 主口径 κ | 敏感性 κ（含 free） | Jaccard 均值（主） | Po（主） |
|---|---|---|---|---|
| XJH–WWT | **0.585** | 0.467 | 0.558 | 0.99949 |
| XJH–QRF | **0.433** | 0.377 | 0.368 | 0.99923 |
| WWT–QRF | **0.478** | 0.366 | 0.366 | 0.99944 |

中位 **0.478**、最小 **0.433**（主口径）；含 free 时中位 0.377、最小 0.366。
实现与上表差在 **±0.02** 以内算口径一致；差得远先查归一化与词域，
**不要先去改标注**。标注仍在修订，这组数会随 `output/labels_*.csv` 变化，重跑即可。

### 输出

```json
{"vocab_size": 2775,
 "granularity": "word-level-fullvocab",
 "normalization": "lower + [^a-z0-9\\s/] -> space + collapse-ws",
 "label_set": "keywords (controlled only)",
 "threshold": 0.75,
 "pairs": [{"a":"XJH","b":"WWT","n":100,"kappa":0.585,"agreement":0.558},
           {"a":"XJH","b":"QRF","n":100,"kappa":0.433,"agreement":0.368},
           {"a":"WWT","b":"QRF","n":100,"kappa":0.478,"agreement":0.366}],
 "median": 0.478, "min": 0.433, "passed": false,
 "fleiss": null,
 "fleiss_reason": "轮转双标设计，三人全标重叠 0 条，Fleiss 不可算",
 "sensitivity": {"including_free": {"median": 0.377, "min": 0.366,
                                    "pairs": [{"a":"XJH","b":"WWT","kappa":0.467},
                                              {"a":"XJH","b":"QRF","kappa":0.377},
                                              {"a":"WWT","b":"QRF","kappa":0.366}]}}}
```

- `granularity` 必须写死成 `"word-level-fullvocab"`，半年后有人问"这个 0.478 怎么来的"只有它能回答；
- `label_set` 必须写明是 `keywords (controlled only)`——主口径不含 free 是这个指标的关键约定；
- `agreement` 是逐条 Jaccard 均值，**不是 `Po`**（`Po` 与 kappa 冗余）；
- `sensitivity.including_free` 说明自由词对一致性的影响有多大，供 A10 在方法局限里引用，
  也是"WWT 那批自由词该不该算"这个争论的量化答案。

## 6. 验收标准

- [ ] 3 组 pairwise 都输出 `n` 和 `kappa`，`n` 应为 100
- [ ] 同时输出 `median` 和 **`min`**（禁止只报最高的那组）
- [ ] `granularity` = `"word-level-fullvocab"`，并附 `normalization` / `vocab_size` / `label_set` 三个字段
- [ ] `label_set` = `"keywords (controlled only)"`：主口径不含 free，且 `n11+n10+n01 ≤ N` 必须成立
- [ ] `sensitivity.including_free` 三组的中位、最小与逐对 κ 齐全
- [ ] `agreement` 是逐条 Jaccard 均值（不是 `Po`）
- [ ] `fleiss` = `null` 且 `fleiss_reason` 写明"三人重叠 0 条"
- [ ] 用一个小手算样例验证（自己构造 10 条、6 个词的小词表，人工算出 Po/Pe/Kappa，对比脚本）；样例写进 docstring 或 `eval/tests/`，**PR 里贴出来**
- [ ] 与 §5 参考值表比对，差在 ±0.02 以内（不一致要说明原因，不许直接改标注对齐数字）
- [ ] Kappa < 0.75 时输出分歧清单 `output/kappa_divergence.csv`：`record_id, 组, 类型, 只在 A 侧的词, 只在 B 侧的词, 两侧都有的词`
- [ ] 若某人某条未标，明确报"缺失"而不是当成空集

## 7. 禁止

- 不要只报最高的那组配对
- 不要在算之前"统一"两人的答案（那是仲裁，是 S2 的事）
- 不要用 Kappa 之外的指标冒充（F1、准确率、逐条 Jaccard 都不叫 Kappa）
- 不要把 Kappa 低当成 bug 去调参——它是**结果**，该报就报
- **不要只在"两人实际标出来的词"上算**（并集口径）。那样一边标空的记录没有任何 `n00`，
  Po 与 Pe 同时塌掉，会得到 **−0.487 / −0.552 / −0.694** 的负数。负数不是"一致性极差"，
  是口径错。词域必须是全词表（见 §5）
- **不要把不在词域内的自由词并进集合、却仍用 `|V|` 当总格数**。这是 A 在 12-08 犯过的错：
  `n11+n10+n01 > N`，行列和与 N 不等，Kappa 被压低约 0.1。
  主口径只取 `keywords`；要用 free 就把词域一起扩（§5 的敏感性口径）
- **不要用逐条 Jaccard 的均值去和 0.75 比**。`agreement` 只是给读者看的辅助量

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

标注已全部完成（三人各 200 条，两两交集各 100），可以直接算三组。
若算出的 Kappa 与 §5 参考值差很远（比如差 0.1 以上），**先怀疑自己的归一化与词域**，再怀疑标注质量；
若差在 ±0.02 内但数值偏低（主口径 0.30–0.46 区间），那不是 bug，是**真实结果**——
按 `docs/metrics.md` §6 的处理顺序走（先分类分歧，再修规范，再只重标分歧部分），不许调参凑数。
