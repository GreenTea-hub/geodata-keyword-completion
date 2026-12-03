# 角色 C｜邱润峰 · 工程与评测 · `@Krinph`

> 你是**裁判位**。整个项目谁都能出错，只有你的数字不能错——
> 因为报告上每一个 F1、每一个 Kappa、每一句"优于基线"，都是从你的脚本里出来的。
>
> 所以有两条反而要忍住的冲动：**不写算法**（避免运动员兼裁判）、
> **不自己定口径**（口径是 A 的事，你只负责实现它）。

---

## 一、你能改什么

| ✅ 可改 | ❌ 绝对不能碰 |
|---|---|
| `db/`（schema、snapshot） | `pipeline/`（B 的算法） |
| `service/`（Flask） | `assets/`（A 的词表与映射） |
| `eval/`（基线、评测、消融、Kappa） | `docs/metrics.md`（口径由 A 定） |
| `scripts/` `data/` `.github/` `.githooks/` | |
| `requirements.txt` `README.md` `run_all.py` | |

**`db/schema.sql` 只有你能改**——这是特权也是责任：
你改一次，全员要重跑。改完必须在群里说一声。

---

## 二、你的任务表

D1 的三项已由项目初始化完成。

| # | 阶段 | 任务 | 前置：等谁 | 产出 | 验收标准 | 状态 |
|---|---|---|---|---|---|---|
| C1 | D1 | schema + snapshot + fixture | 无 | `db/schema.sql` `db/snapshot.py` `data/fixture_50.json` | 20,000 行快照可重建 | ✅ 已完成 |
| C2 | D1 | 抽样清单 300 条 | C1 | `data/sample_300.csv` | 300 条 / 135 分层 / 每人 200 | ✅ 已完成 |
| C3 | D1 | 全量快照 | C1 | `derived/kw.sqlite` | `records` 20,000 行 | ✅ 已完成 |
| **C4** | **D2–D3** | **Flask 5 API + 标注页** | C1（已就绪） | `service/app.py` | 5 个端点全通，能标注能提交 | ⬜ |
| **C5** | **D3** | **基线 1（朴素词频 Top-N）** | A3 的 `metrics.md`（已就绪） | `eval/baseline.py` | 同口径出 P/R/F1 | ⬜ |
| **C6** | **D4–D6** | **评测脚本（三方对比）** | **等 B5 的 candidates + S1 的 gold** | `eval/evaluate.py` | 基线0/基线1/本方案三行数字 | ⬜ |
| **C7** | **D5** | **kappa.py** | **等 S1 标注过半** | `eval/kappa.py` | 3 组 pairwise + 1 组 Fleiss | ⬜ |
| **C8** | **D7** | **分层错误分析（6 维度）** | C6 | `eval/error_analysis.py` | 每格有 n 和 F1，可导 CSV | ⬜ |
| **C9** | **D7** | **audit_stats 表** | **等 A8 的审计判定规则** | `audit_stats` 有数据 | A9 能直接拿去写报告 | ⬜ |
| **C10** | **D8** | **消融（按 method 过滤）** | C6 | 4–5 行 F1 表 | 一键生成，不重跑算法 | ⬜ |
| **C11** | **D9–D10** | **指标定稿 + 置信区间** | C6 + C10 | `output/metrics.json` | bootstrap 1000 次，按记录重采样 | ⬜ |
| **C12** | **D10–D11** | **run_all + README + 换机测试** | 全链路 | `run_all.py` `README.md` | 干净 venv 10 分钟跑通（截图存档） | ⬜ |
| **C13** | **D12** | **仓库整理 + 演示环境** | 全部 | 干净 main | 从零 clone 能跑 | ⬜ |

---

## 三、你在等谁（只有 3 个真阻塞点）

| 你要做 | 必须等 | 等不到会怎样 |
|---|---|---|
| **C6 评测** | **B5 的 `candidates` + S1 的 `gold`** | 没有候选和 gold，算不了 F1 |
| **C7 Kappa** | **S1 标注过半（D5）** | 至少要两组重叠标完才能算配对 Kappa |
| **C9 audit_stats** | **A8 的审计判定规则** | 不知道什么算"垃圾词"，统计无从下手 |

**C5 和 C4 都不等任何人**，D2 就能开工。**D2–D3 是你唯一不阻塞的窗口，把 Flask 和基线做完。**

---

## 四、你必须实现的口径（照 `docs/metrics.md` 抄，不许自己理解）

### 4.1 归一化（第 4.2 节）

```python
def norm(s: str) -> str:
    s = s.strip().lower()
    s = re.sub(r"\s+", " ", s)        # 连续空白 -> 单空格
    s = s.strip(".,;:!?\"'()[]{}")    # 去首尾标点
    return s
```

保留词内部 `-` 和 `/`。**不做**词干化、**不做**同义词合并、**不做**翻译。

### 4.2 主指标（micro 为主）

```
micro_P = Σ_r |P(r) ∩ G(r)| / Σ_r |P(r)|
micro_R = Σ_r |P(r) ∩ G(r)| / Σ_r |G(r)|
```

- `P(r)` = `results.keywords_final` 前 N 个（N=5）
- `G(r)` = `gold.label_json` 的 `keywords ∪ free_keywords`
- 空 gold 记录不计入 R 分母，但必须单列条数
- macro-F1 作为附录

### 4.3 受控词命中率（两个口径都要出）

```
口径 A（结果级）= Σ mapped=1 的词数 / Σ 补全词数
口径 B（记录级）= 至少 1 个 mapped=1 的记录 / 有补全结果的记录
```

**必须在输出里带 `baseline_hit_rate: 0.087` 这个常量**，
否则 A 写报告时又要回来找你要。

### 4.4 消融的正确做法

```
对：按 method 过滤 candidates 表 → 重新走 merge → 重新取 Top-N
错：在已合并结果上删掉该路的词（N 会变少，指标不可比）
```

### 4.5 置信区间

bootstrap 1000 次，**按记录重采样**（不是按关键词），且**必须配对**
（同一次重采样里同时算两个方案）。

---

## 五、你的审查义务（RG）

| 你要审 | 时机 |
|---|---|
| RG5 合并 | A、B 的 PR（你不能自己合自己的） |
| RG2 被审 | 每个模块写完 |
| **RG4 申请** | 你出任何指标数字前，主动找 A 确认 |

**RG4 是你必须主动发起的。** 不要等 A 来问。
你的数字错了，报告上署的是 A 的名字，但根因在你。

发起时写清五行：数字 / 公式 / 分母 / 排除了什么 / 可复现命令。

---

## 六、你的 agent prompt 起始指令

```
你在 geodata-keyword-completion 仓库工作，角色是 C（工程与评测）。

开工前必须按顺序读完：
  AGENTS.md（尤其第 2、3、5 节）
  docs/roles/C-eng.md（本角色）
  docs/metrics.md（你实现的唯一口径，不许自己定义指标）
  db/schema.sql（你维护，但改动需群内知会）
  docs/review-gates.md（你要主动发起 RG4）

硬约束：
  你只能修改 db/、service/、eval/、scripts/、data/、.github/、.githooks/、
  requirements.txt、README.md、run_all.py。
  禁止修改 pipeline/（那是 B 的算法）。
  禁止修改 assets/ 下的词表和映射。
  禁止修改 docs/metrics.md——口径由 A 定，你只实现。若实现中发现问题，
  停下来走 RG3，不要自己改口径。

实现要求：
  所有脚本必须有 --limit / --seed / --n 参数，能小规模快跑。
  指标计算严格照 docs/metrics.md 的公式，不许简化。
  消融必须按 method 过滤后重跑 merge，不许在结果上直接删词。
  bootstrap 必须按记录重采样且配对。

审查：
  写完先跑 python scripts/review_gate.py open --task T-C6 --gate RG2
  然后按 AGENTS.md 第 5 节的框输出审查请求，停下等人判断。
  出任何指标数字前，先发 RG4 给 A 确认口径。
```

---

## 七、你的验收自查

- [ ] 我只改了 `db/ service/ eval/ scripts/ data/` 和三个根文件
- [ ] 我没有在 `eval/` 里写算法（评测只读 `candidates`，不产候选）
- [ ] 我的指标公式和 `metrics.md` 逐字对应
- [ ] 消融是按 method 过滤重跑，不是删词
- [ ] bootstrap 按记录重采样且配对
- [ ] `python run_all.py` 在干净 venv 里能跑通（D12 前必做）
- [ ] 换机测试有截图，贴进 README
