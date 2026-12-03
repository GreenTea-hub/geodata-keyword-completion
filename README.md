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

# 4. 一键跑全流程（流水线齐备后可用）
python run_all.py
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
│   ├── schema.sql             ← 契约①10 张表 + 2 视图（只有 C 能改）
│   └── snapshot.py            ← 契约①建库 + SHA256 校验 + 快照
├── data/
│   ├── _archive/
│   │   └── geodata-teaching-v1.0.zip ← 数据包本体，8.6MB，随仓库分发
│   ├── geodata-teaching/      ← 解压产物（43MB，不入库，由 fetch_data.py 生成）
│   ├── fixture_50.json        ← 契约②50 条开发样例（11 源全覆盖）
│   └── sample_300.csv         ← 契约②300 条标注清单（轮转双标）
├── assets/
│   ├── gcmd.json              ← 契约④GCMD 25.3，3,783 行 / 2,775 去重词
│   └── mapping.csv            ← 契约⑤自由词→受控词，1,362 条种子
├── docs/
│   ├── metrics.md             ← 契约③指标口径（唯一真相）
│   ├── decision-log.md        ← 契约⑦八条已冻结的决策
│   ├── annotation-guide.md    ← 契约⑥标注规范
│   ├── candidate-schema.md    ← 契约⑧候选结构与 evidence
│   ├── review-gates.md        ← RG1–RG5 人工审查闸门规范
│   ├── review-log.md          ← 审查记录（AI 使用记录的核心证据）
│   └── roles/{A,B,C}.md       ← 三个角色的任务表与边界
├── pipeline/                  ← B：M1/M2/M3/merge（待实现）
├── service/                   ← C：Flask 标注与审计接口（待实现）
├── eval/                      ← C：基线/评测/消融/Kappa（待实现）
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
└── run_all.py                 ← 一键复现（待实现）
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

**换机测试**是 15% 的评分项。做法：新建 venv → `pip install -r requirements.txt`
→ `python scripts/fetch_data.py` → `python run_all.py` → 把耗时和截图贴进本节。

---

## 数据边界声明

- 样本 20,000 / 可选池 91,591 = 21.8%
- 小类学科全量收入（古气候 77、土壤土地 415、人文 524），故在本数据集中被高估
- 缺陷记录人为富集至 12%，高于自然水平
- Crossref 的 37,797 条文献记录已整源排除

**凡涉及分布型结论，必须声明"仅针对本数据集"或按覆盖率加权。不声明就是错的。**
x
<!-- t -->
