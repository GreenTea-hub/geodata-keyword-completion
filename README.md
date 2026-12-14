# geodata-keyword-completion

基于标题与描述的地学数据集**关键词自动补全与质量改进**。

> 计算机工程实训 · 第二层：分类与标注质量改进
>
> | 角色 | 姓名 | GitHub | 负责 |
> |---|---|---|---|
> | A | 谢嘉辉（组长） | [@GreenTea-hub](https://github.com/GreenTea-hub) | 口径 / 词表 / 报告 |
> | B | 王文挺 | [@wwt1733](https://github.com/wwt1733) | 算法 M1/M2/M3 |
> | C | 邱润峰 | [@Krinph](https://github.com/Krinph) | 工程 / 评测 |

---

## 这个项目做什么

20,000 条地学数据集目录里，**8,009 条（40%）完全没有关键词**。
关键词是研究者按主题发现数据集的主入口，缺了它，这些记录在检索里等于不存在。

本项目为其中 **7,163 条活跃记录**自动生成候选关键词，
并映射到 **GCMD Science Keywords** 受控词表，同时审计已有关键词的质量。

---

## 三条必须先知道的事

**1. 数据包随仓库分发，解压后才可用。** `data/_archive/geodata-teaching-v1.0.zip`
（8.6MB）是原始数据包，`scripts/fetch_data.py` 负责解压到 `data/geodata-teaching/`。
解压和建库都会做 SHA256 校验（`fd0e8ff3…`），数据不对直接拒绝运行——
这样三个人手上的数据一定一致。

**2. 这是有缺陷的真实数据，缺陷就是题目。** 描述含 HTML 残留、字段语义错误、
关键词里有内部标志位混入——这些不是 bug，是分析对象。详见 `docs/metrics.md`。

**3. 结论只限这 20,000 条教学样本。** 抽样对小学科做了全量收入、对缺陷记录做了富集，
不能推广到「全球地学元数据」。这条边界必须写在每份报告里。

---

## 快速开始

```bash
# 0. 依赖
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 1. 启用钩子（每个 clone 各做一次）
git config core.hooksPath .githooks
chmod +x .githooks/pre-commit .githooks/post-checkout

# 2. 解压数据包（8.6MB zip -> 43MB db，约 1 秒，带 SHA256 校验）
python scripts/fetch_data.py

# 3. 建派生库（快照 20,000 条 + 300 条抽样清单）
python db/snapshot.py

# 4. 一键跑全流程（已实现，换机实测见「换机测试」一节）
python run_all.py
#   --skip-full      跳过全量补全，用已有 results_full.csv（日常验证）
#   --from eval      从某一步开始断点重跑（env/fetch/snapshot/pipeline/eval/finalize）
```

> 数据包不直接放进 Git（96MB 里有 54MB 的 `flat/` 与 DB 内容重复），
> 而是打成 `data/_archive/geodata-teaching-v1.0.zip`（8.6MB）随仓库分发。
> `fetch_data.py` 解压并校验 SHA256，重复运行会秒返回；
> 启用钩子后，每次 `git checkout`/`pull` 发现数据缺失会自动补。
>
> 想从网络取而不是用仓库内副本：`python scripts/fetch_data.py --url <zip 地址>`。

验证快照正确：

```bash
python -c "
import sqlite3; c=sqlite3.connect('derived/kw.sqlite')
print(c.execute('select count(*) from records').fetchone())        # (20000,)
print(c.execute('select count(*) from sample_list').fetchone())    # (300,)
print(c.execute('select count(*) from v_pending').fetchone())      # (300,)
"
```

---

## 目录结构

```
.
├── CONTRIBUTING.md            ← 人看这一页：每天怎么干、PR 怎么走
├── AGENTS.md                  ← 三个 agent 的共同约束（必读）
├── db/
│   ├── schema.sql             ← 契约①11 张表 + 2 视图（7 业务 + meta/runs/sample_list 三张基础设施 + audit_stats，只有 C 能改）
│   └── snapshot.py            ← 契约①建库 + SHA256 校验 + 快照
├── data/
│   ├── _archive/
│   │   └── geodata-teaching-v1.0.zip ← 数据包本体，8.6MB，随仓库分发
│   ├── geodata-teaching/      ← 解压产物（43MB，不入库，由 fetch_data.py 生成）
│   ├── fixture_50.json        ← 契约②50 条开发样例（11 源全覆盖）
│   └── sample_300.csv         ← 契约②300 条标注清单（轮转双标）
├── assets/
│   ├── gcmd.json              ← 契约④GCMD 25.3，3,783 行 / 2,775 去重词
│   └── mapping.csv            ← 契约⑤自由词→受控词，987 行（exact 827 + synonym 91 + manual 69），改 v2 时已重生成
├── docs/
│   ├── metrics.md             ← 契约③指标口径（唯一真相）
│   ├── decision-log.md        ← 契约⑦八条已冻结的决策
│   ├── annotation-guide.md    ← 契约⑥标注规范
│   ├── candidate-schema.md    ← 契约⑧候选结构与 evidence
│   ├── review-gates.md        ← RG1–RG5 人工审查闸门规范
│   ├── review-log.md          ← 审查记录（AI 使用记录的核心证据）
│   └── roles/*.md             ← 三个角色任务表：A-pm.md / B-algo.md / C-eng.md
├── pipeline/                  ← B：M1/M2/M3/merge
├── service/                   ← C：Flask 标注与审计接口
├── eval/                      ← C：基线/评测/消融/Kappa
├── scripts/
│   ├── fetch_data.py          ← 解压数据包 + SHA256 校验（clone 后先跑这个）
│   ├── pack_data.py           ← 把数据包重打成 zip（带校验和，可复现）
│   ├── task.py                ← 任务全景 / 依赖检查 / 报阻塞
│   ├── build_assets.py        ← 生成 assets 与 data（seed 固定）
│   └── review_gate.py         ← 审查闸门工具
├── tasks/
│   ├── README.md              ← 27 张任务卡的索引与依赖图
│   ├── T-A*.md T-B*.md T-C*.md T-S*.md
│   └── _TEMPLATE.md           ← 新卡的模板
└── run_all.py                 ← 一键复现（已实现，见「换机测试」实测）
```

---

## 三个角色与文件所有权

| 角色 | 可改目录 | 不做什么 |
|---|---|---|
| **A** 谢嘉辉 `@GreenTea-hub` | `assets/` `docs/` `tasks/` | 不写算法、不写 Flask |
| **B** 王文挺 `@wwt1733` | `pipeline/` | 不写评测（避免运动员兼裁判） |
| **C** 邱润峰 `@Krinph` | `db/` `service/` `eval/` `scripts/` | 不定口径（只实现 A 定的） |

完整规则见 `AGENTS.md` 铁律 1，名单见 `.github/CODEOWNERS`。

**CODEOWNERS 只在 PR 上生效，直接 push 到 main 不受约束。**
所以 main 必须开 Branch protection 并勾选 *Require review from Code Owners*，
否则文件所有权保护形同虚设。

---

## 人工审查闸门（重要）

三个人都把活丢给 agent，最大的风险不是写不出来，而是**没人真的看过代码**。

所以设了 5 个强制闸门：

| 闸门 | 时机 | 谁审 |
|---|---|---|
| RG1 | 开工前 | 派活的人 |
| RG2 | 代码写完、提交前 | 交叉 reviewer |
| RG3 | 要改契约时 | 三人 |
| RG4 | 产出任何指标数字 | A |
| RG5 | 合并 PR 前 | 非作者 |

```bash
python scripts/review_gate.py open   --task T-B2 --gate RG2   # 生成审查事实
python scripts/review_gate.py verdict --task T-B2 --gate RG2  # 记录人的结论
python scripts/review_gate.py check                            # 提交前自检
```

钩子会拦下三种情况：**没审查就提交**、**结论是打回**、**审查后代码又被改过**（指纹不一致）。

结论全部落盘到 `docs/review-log.md`，这是《AI 使用记录》的核心证据。
详见 `docs/review-gates.md`。

---

## 指标口径（摘要，完整见 `docs/metrics.md`）

| 项 | 值 |
|---|---|
| 主口径 | 7,163 条（`is_deleted=0` 且关键词为空） |
| 分层 | 有描述 3,497 / 仅标题 3,666 |
| N | 5（冻结） |
| 主指标 | micro-F1（P/R 同名口径） |
| 受控词命中率 | 口径 A（结果级）≥ 70%，同时报口径 B |
| 改造前基线 | **8.7%**（现有 11,991 条关键词的精确 GCMD 命中率） |
| Kappa | 3 组 pairwise，报中位数与最小值；Fleiss 作附录 |
| 置信区间 | bootstrap 1000 次，按记录重采样，配对 |
| 错误分析 | 6 维度，`has_description` 为主轴 |

---

## 已冻结的决策

见 `docs/decision-log.md`，八条。最容易被误解的三条：

- **只做 7,163 条**，不是 8,009 条（846 条为软删除）
- **不做 32,677 个自由词的全量映射**（73% 的词只出现 1 次）
- **仅标题的 3,666 条纳入主评测**，但必须分层报告

改这些要走 RG3，且 D7 之后只许改措辞不许改规则。

---

## 可复现性

```bash
# 数据包：解压 + SHA256 校验（幂等，重复运行秒返回）
python scripts/fetch_data.py
python scripts/fetch_data.py --check          # 只校验不修改

# 数据资产：seed=20261203，重跑逐字节一致（已验证）
python scripts/build_assets.py \
  --src data/geodata-teaching \
  --gcmd <GCMD sciencekeywords CSV>

# 快照：SHA256 硬校验 + 行数校验
python db/snapshot.py

# 全流程
python run_all.py
```

三个校验和构成一条链，任何一环不对都会立刻失败：

| 环节 | 校验对象 | 值 |
|---|---|---|
| `fetch_data.py` | 仓库内 zip | `9386ef8a…` |
| `fetch_data.py` / `snapshot.py` | 解压出的 db | `fd0e8ff3…` |
| `snapshot.py` | 记录数 | 20,000 |

## 换机测试（15% 可复现性评分项，已实测）

2026-12-14 在 Windows / Python 3.13.14 上，从**干净 clone + 全新 venv** 实测通过。
命令（照做即可复现）：

```bash
python -m venv clean_venv
clean_venv\Scripts\activate          # macOS/Linux: source clean_venv/bin/activate
pip install -r requirements.txt
git clone <repo> test_clone && cd test_clone
python run_all.py                    # fetch_data 已内含，无需单独跑
```

> 注：`run_all.py` 第 2 步会调用 `scripts/fetch_data.py`（解压 + SHA256 校验），
> 所以 clone 后直接 `python run_all.py` 即可；单独先跑 `fetch_data.py` 也不冲突（幂等秒返回）。

**完整输出**（真实采集，exit 0，墙钟 167s；路径中的 `tc12_test_clone` 即干净 clone）：

```
========================================================
T-C12 一键复现 run_all
Python 3.13.14  ROOT=C:\Users\14870\AppData\Local\Temp\tc12_test_clone
========================================================

[1/6] 校验环境 ...

[2/6] 数据包解压 ...
    $ python scripts/fetch_data.py
[ok] 数据已就绪：data\geodata-teaching\geodata-teaching.db  43.2MB
     后续：python db/snapshot.py

[3/6] 建派生库 ...
    $ python db/snapshot.py
[1/4] 原始库 SHA256 = fd0e8ff31057f2d86248d8eb243cf41f2625f51d2e3b6f744091cb8e7f6967ca
[2/4] 记录数 = 20000
[3/4] schema 已应用 -> derived/kw.sqlite
[4/4] records=20000  sample_list=300
[ok] 快照完成。下游所有脚本只读这个库。

[4/6] 流水线 m1→m3→m2→merge ...
    $ python pipeline/m1_vocab.py --out output/m1_full.jsonl
M1 完成：7163 条记录 -> 8615 个候选，有候选的记录平均 2.791 个/条
  有候选 3087 条 / 无候选 4076 条（扫描 17233 条，跳过有词的 10070 条）
  exact 8427 / synonym 188；title 3015 / description 5600
  同名多义命中 3263（已写 ambiguous=true）
  词表：entries=2779｜跳过短词 2｜跳过低层级 2｜同义词跳过 9
  用时 1193 ms｜overlap=nested｜min_level=2｜scope=missing｜seed=20261203｜样本=全量
  -> output/m1_full.jsonl
    $ python pipeline/m3_stat.py --out output/m3_full.jsonl
M3 完成：语料 17233 条（full）→ 处理 7163 条，产出 46992 个候选（6.56 个/条）
  有候选 7163 条 / 无候选 0 条（跳过有词的 10070 条）
  词表 421133（1–4 元组）｜title 35245 / description 11747
  topn=8，被 topn 截断 4832 条；同分变体去重 59764 条
  用时 5.5 s｜seed=20261203｜scope=missing｜gcmd v25.3
  -> output/m3_full.jsonl
    $ python pipeline/m2_similar.py --only-missing --out output/m2_full.jsonl
M2 完成：7163 条目标 → 190398 个候选
  有候选 6539 条 / 无候选 624 条（其中无正相似邻居 624 条）
  有候选记录平均 29.12 个词；平均邻居相似度 0.0852
  邻居池 11991 条｜语料 20000 条｜K=20｜topn=30｜词表 174448
  源词黑名单：39 条规则，挡掉 18387 个（记录,词）候选
  建成向量化 3.0 s；检索单条 平均 19.9 ms、P95 23.7 ms｜总耗时 146.8 s
  -> output/m2_full.jsonl
    $ python pipeline/run_full.py --mapping assets/mapping.csv --topn 5 --title-only-policy m1_if_hit --sort priority --out output/results_full.csv
全量补全完成（3.2s）
  输入 246,005 行；仅标题策略=m1_if_hit 丢 23,238 行
  merge 后 31,308 行；candidates_mapped 入库 31,308 行
  results 行数            7,163 / 7,163
  受控词率（口径A-2 GCMD 词表） 9,181 / 31,271 = 29.36%
  映射命中率（口径A-1 mapping）8,045 / 31,271 = 25.73%（差额 1,136 词为 M1 直出正名）
  受控词率（口径B-2 记录级）   3,780 / 7,163 = 52.77%
  映射命中率（口径B-1 记录级） 3,560 / 7,163 = 49.70%
  空结果记录              0 / 7,163
  映射表 mapping.csv（985 条，mapping 表为空时的回落）｜键 985
  run_id = 20261214T095710_run_full
  -> output\results_full.csv
  sha256 = e64e740baa1da914062a611e2a69dc95922320d3c2289a4ba9438b51650a2804

[5/6] 评测 baseline / evaluate 重算校验 / ablation / error_analysis ...
    $ python eval/baseline.py --mode b0 --limit 300 --out output/baseline0.csv
mode=b0  scope=sample  n=5  记录数=300
平均每条产出 0.0 个词；空产出 300 条 （100.0%）
输出 output\baseline0.csv（300 行 + 表头）
    $ python eval/baseline.py --mode b1 --limit 300 --out output/baseline1.csv
mode=b1  scope=sample  n=5  记录数=300
平均每条产出 4.84 个词；空产出 0 条 （0.0%）
输出 output\baseline1.csv（300 行 + 表头）
    $ python eval/evaluate.py --gold output/gold_300.csv \
        --pred baseline0=output/baseline0.csv --pred baseline1=output/baseline1.csv \
        --pred main=output/results_full.csv --n 5 --out output/metrics_main_recomputed.json
[ok] output\metrics_main_recomputed.json
  R_eval 127 / gold 300（coverage=0.4233）｜有效 109 / 空 gold 18｜ΣG=207｜N=5
  main       P=0.1700 R=0.3333 F1=0.2251 macro=0.2504
  baseline1  P=0.0290 R=0.0725 F1=0.0414 macro=0.0406
    [verify] 冻结值 vs 重算值（四项）：
      main.micro_f1            0.225122  /  0.225122  一致
      baseline1.micro_f1       0.041379  /  0.041379  一致
      delta_vs_b1.delta        0.183743  /  0.183743  一致
      delta_vs_b1.ci95         [0.135642, 0.235493]  /  [0.135642, 0.235493]  一致
    [verify] 四项逐字段一致 ✓
    $ python eval/ablation.py
R_eval=127  valid=109  full F1=0.225122
full   n=127 F1=0.225122 delta=+0.000000
-M1    n=127 F1=0.002721 delta=-0.222401
-M2    n=127 F1=0.236273 delta=+0.011151
-M3    n=127 F1=0.229885 delta=+0.004763
+M4    n=127 F1=0.219313 delta=-0.005809
    $ python eval/error_analysis.py
[ok] output\error_analysis.csv（22 行）
  R_eval=127 / 有 gold=109 / 空 gold=18
  has_description: 0 → F1=0.2145 / 1 → F1=0.2365

[6/6] 指标定稿 ...
    $ python eval/finalize.py --out output/metrics.json
[ok] output/metrics.json
  n_gold=300 n_records=127 coverage=0.423333 git_commit=d4b17df
  main F1=0.225122 vs ablation[full]=0.225122 vs error[overall]=0.225122  ← 三处一致
  delta_vs_b1.significant=True (CI 下界 0.135642)
    [copy] metrics.json -> metrics_final.json（两份一致，消除不同步）

========================================================
耗时表
--------------------------------------------------------
  env 校验                                     1.3s
  fetch_data                                 0.3s
  snapshot                                   0.6s
  m1                                         1.3s
  m3                                         7.0s
  m2                                         2m34.0s
  merge                                      3.5s
  baseline0                                  0.2s
  baseline1                                  1.6s
  evaluate                                   0.5s
  ablation                                   0.6s
  error_analysis                             0.3s
  finalize                                   0.2s
--------------------------------------------------------
  总计                                         2m51.5s
========================================================

[done] 全部完成，定稿：...\output\metrics_final.json
  核对：metrics_final.json 与 main 分支版本应逐字段一致（generated_at/git_commit 除外）
```

**耗时表**（m2 占 88%，是全流程瓶颈）：

| 步骤 | 耗时 |
|---|---|
| env 校验 | 1.3s |
| fetch_data | 0.3s |
| snapshot | 0.6s |
| m1 | 1.3s |
| m3 | 7.0s |
| m2 | 2m34.0s |
| merge | 3.5s |
| baseline0 | 0.2s |
| baseline1 | 1.6s |
| evaluate | 0.5s |
| ablation | 0.6s |
| error_analysis | 0.3s |
| finalize | 0.2s |
| **总计** | **2m51.5s** |

**一致性核对**（换机产出的 `metrics_final.json` vs main 分支版本）：逐字段比对仅 2 处差异，
均为允许的动态字段——`generated_at`（生成时间）与 `git_commit`（各自 HEAD）。
其余全部一致：main F1=0.225122、coverage=0.423333、baseline1、配对 delta、
kappa、ablation 五行（含 +M4）、错误分析摘要。同机 `metrics.json` 与
`metrics_final.json` 由同一次 finalize 产出后复制，内容逐字节相同。

**从数据到数字的可复现校验（D24）**：baseline 用 T-C5 §5 原命令口径 `--limit 300`
（300 条金标语料），不是 `--scope main`。两种口径的 baseline1 分别是 0.0414 / 0.0331
（B11 已逐位证明，差异是参数不是 sklearn 版本漂移），D24 定稿取 `--limit 300`。

run_all 把 evaluate 重算到独立文件 `output/metrics_main_recomputed.json`，**不覆盖**
入库的冻结终稿 `output/metrics_main.json`，然后逐字段比对四项，不一致即 fail 并打印两侧值：

| 校验项 | 冻结值 | 重算值 |
|---|---|---|
| `main.micro_f1` | 0.225122 | 0.225122 |
| `baseline1.micro_f1` | 0.041379 | 0.041379 |
| `delta_vs_b1.delta` | 0.183743 | 0.183743 |
| `delta_vs_b1.ci95` | [0.135642, 0.235493] | [0.135642, 0.235493] |

换机实测四项全部一致（见上方 `[verify]` 真实输出）。`metrics_main_recomputed.json`
是运行时产物，不入 git（`output/*` 默认忽略）。这条校验才是"从数据到数字"真的复现——
不只是脚本能跑，而是重算出的数字与报告引用值逐字段相同。

**遗留建议（C13）**：baseline0/1.csv 目前每次现生成、不在仓库，没有可比对的基准文件；
B11 当时只能靠"逐位吻合"反推口径。建议给这两份加 gitignore 白名单入库。

---

## 数据边界声明

- 样本 20,000 / 可选池 91,591 = 21.8%
- 小类学科全量收入（古气候 77、土壤土地 415、人文 524），故在本数据集中被高估
- 缺陷记录人为富集至 12%，高于自然水平
- Crossref 的 37,797 条文献记录已整源排除

**凡涉及分布型结论，必须声明"仅针对本数据集"或按覆盖率加权。不声明就是错的。**
x
<!-- t -->
