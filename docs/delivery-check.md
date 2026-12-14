# 交付自检（T-A10 收尾）

答辩前的最后一遍：**确认报告里每一个数字都能追到文件、每一个引用都能落到行、
仓库里没有塞不该塞的东西**。本文件由 A 在 T-C13 合入后执行，全部结论来自实跑，不是目测。

时间：2026-12-14　基线：`main` @ `f65db0c`（含 T-C13）

---

## 一、交付物清单

### 1.1 文档（7 份，共 2,441 行）

| 文件 | 行数 | 来源任务 | 是否可单独读懂 |
|---|---|---|---|
| `docs/report.md` | 659 | T-A10 | 九章 + 附录 A/B，不需口头补充 |
| `docs/ppt-outline.md` | 263 | T-A10 | 12 页大纲 + 末页 Q&A 预演 5 问 |
| `docs/ai-log.md` | 172 | T-A10 | AI 使用记录（主表 + 闸门索引） |
| `docs/audit-report.md` | 305 | T-A9 | 现状质量审计（受控率 9.18% 等） |
| `docs/number-check.md` | 205 | T-B11 | 第三方数字核对（19 项 + 5 组独立复算） |
| `docs/repro-check.md` | 91 | T-C13 | 换机复现实测（2m43s） |
| `docs/decision-log.md` | 637 | 全程 | D1–D24，每条含选择/放弃/代价/回退 |

过程凭证：`docs/review-log.md`（每道闸门一条记录，共 85 条并在继续增长，每条带改动指纹）、
`docs/blockers.md`（阻塞与解除记录）。

### 1.2 数据产物（`output/`，入库部分）

| 文件 | 行数 | 说明 |
|---|---|---|
| `gold_300.csv` | 300 | 金标（300 条 / 569 词 / 均值 1.90 / 39 条空标，`[D20]`） |
| `results_full.csv` | 7,163 | 主方案预测（31,271 词，0 条空结果） |
| `baseline0.csv` / `baseline1.csv` | 300 / 300 | 两个基线（`--limit 300`，`[D24]`；T-C13 起入库） |
| `ablation.csv` | 5 | full / −M1 / −M2 / −M3 / +M4 |
| `error_analysis.csv` | 22 | 6 维分层 + overall，Σn = 109 |
| `metrics.json` / `metrics_final.json` | — | 唯一数字源，两份逐字节一致（见 §四） |

---

## 二、数字一致性：三处独立产出必须相同

主指标在三个地方各算一次，任何一处不同就说明有实现漂移：

| 来源 | 值 | 命令 |
|---|---|---|
| `metrics_main.json → main.micro_f1` | **0.225122** | `eval/evaluate.py --n 5` |
| `ablation.csv → full.micro_f1` | **0.225122** | `eval/ablation.py` |
| `error_analysis.csv → overall.micro_f1` | **0.225122** | `eval/error_analysis.py` |

`eval/finalize.py` 每次运行都会重做这个校验并打印结论，本次实跑输出：

```
[ok] output/metrics.json
  n_gold=300 n_records=127 coverage=0.423333 git_commit=f65db0c
  main F1=0.225122 vs ablation[full]=0.225122 vs error[overall]=0.225122  ← 三处一致
  delta_vs_b1.significant=True (CI 下界 0.135642)
```

**主结论数字**（报告 §5、要点页、答辩 PPT 第 4 页三处必须一致）：

```
micro P/R/F1   0.169951 / 0.333333 / 0.225122    CI [0.171975, 0.279793]
baseline1 F1   0.041379                          CI [0.021828, 0.063014]
配对差值       +0.183743                         CI [0.135642, 0.235493]  → 显著
coverage       0.423333（127/300）    sum_P 406 / sum_G 207 / 命中 69
```

---

## 三、引用完整性：不许有悬空标记

报告正文用四种标记指向证据，逐个验证：

| 标记 | 数量 | 验证方法 | 结果 |
|---|---|---|---|
| `[M:字段路径]` | 10 个不同字段 | 逐条查 `metrics_final.json` 是否存在该路径 | **全部存在** |
| `[RL:行号]` | 16 处（38–98） | 查 `review-log.md` 行数（109） | **全部落在文件内** |
| `[Dnn]` | 33 处（最大 D23） | 查 `decision-log.md` 条目（D1–D24） | **全部存在** |
| `[AUD:…]` | — | 指向 `output/audit_stats.csv` 的统计键 | 存在 |

`[RL:nn]` 是**行号**不是序号，这一点容易误读：`[RL:38]` 指 `review-log.md` 第 38 行
（2026-12-03 15:00 · T-B2 · RG2）。引用的是行号，最大 98，文件在收尾提交后会超过 100 行，不会越界。

---

## 四、收尾时发现并修掉的两处

### 4.1 `metrics.json` 与 `metrics_final.json` 不同步（已修）

入库的 `metrics.json` 停在 12-12 11:11 那版：`ablation` 只有 4 行、缺 `+M4`，
`notes` 少两条。`metrics_final.json` 是 11:27 的 5 行版。

`eval/finalize.py` 默认只写 `metrics.json`，`metrics_final.json` 是另一次 `--out` 的产物，
两者之间没有自动同步。C12 的 `run_all.py` 里有 `[copy] metrics.json -> metrics_final.json`，
但入库的那份在 C13 之前没有被重跑覆盖。

**处理**：以 `metrics_final.json` 为准覆盖 `metrics.json`，两份现逐字节一致：

```
23c938051db4fe22dcac6ff917c04598  output/metrics.json
23c938051db4fe22dcac6ff917c04598  output/metrics_final.json
```

未改任何数字，只消除了"仓库里存在两份不同的指标文件"这个隐患——B11 核对时正是踩在这里
（`number-check.md` §六）。

### 4.2 README 四处过时（T-C13 已修，此处复核）

| 项 | 修前 | 修后 |
|---|---|---|
| 表数量 | 10 张 + 2 视图 | **11 张** + 2 视图 |
| 映射表规模 | 1,362 条种子 | **987 行**（827 + 91 + 69） |
| 角色文档路径 | `roles/{A,B,C}.md` | **`A-pm.md` / `B-algo.md` / `C-eng.md`** |
| 三个目录标记 | `pipeline/` `service/` `eval/`（待实现） | 已删"待实现" |

---

## 五、仓库卫生

| 检查项 | 命令 | 结果 |
|---|---|---|
| 误跟踪派生库/缓存 | `git ls-files \| grep -E "\.db$\|derived/\|\.pyc$\|\.venv\|_backup"` | **空** |
| 硬编码绝对路径 | `grep -rn "C:/Users\|/home/" --include=*.py pipeline/ eval/ scripts/` | **空** |
| 仓库体积 | `du -sh .git` | **15MB**（门槛 30MB） |
| 大文件是否该入库 | `data/_archive/*.zip` 8.6MB、`results_ab_*.csv` 约 8MB | **应入库**（数据包 + `[D23]` 要求） |

`.gitignore` 现覆盖：`data/` 解压产物、`derived/`、`output/*`（22 条白名单精确放行）、
`.venv`、`.review`、`_backup-arb/`。

---

## 六、任务状态

```
完成 27 ｜ 可开工 0 ｜ 阻塞 0
```

收尾阶段解除的三个阻塞：T-C11（等 `ablation.csv`）→ T-B11（等报告）→ T-C13（等 `run_all.py`），
已全部 ✅。`python scripts/task.py list` 可复现。

---

## 七、已知遗留（不是缺陷，但答辩前要知道）

1. **跑 `run_all.py` 会让 `git status` 变脏。** 它每次重写 `baseline0/1.csv`、
   `metrics.json`、`ablation.csv`、`error_analysis.csv`（这些都已入库）。
   数值不变，但 `generated_at` / `git_commit` 会变，属正常。
   评审若在仓库里跑一遍再 `git status`，看到改动不是"仓库坏了"。
2. **指标文件有两份同名兄弟。** `metrics.json`（`finalize.py` 的默认产物）与
   `metrics_final.json`（报告与 README 引用的那份）。当前逐字节一致，
   但**下次只跑 `finalize.py` 而不跑 `run_all.py`，两者会再次分叉**。
   要么始终走 `run_all.py`，要么只认 `metrics_final.json`。
3. **`results_ab_*.csv` 四份共约 8MB 在仓库里。** 这是 `[D23]` 的决定（C10 复现依赖原始预测），
   不是误提交。要瘦身只能重写历史，`[T-C13 §7]` 明确禁止。
4. **`R_eval` 只有 127/300**（`[D22]`）。主指标覆盖 42%，其余 173 条原本已有词、
   不在主口径内。报告 §4.0 与 §8 已写明，答辩须主动说。

---

## 八、复现入口

```bash
python scripts/fetch_data.py     # 解压数据包 + SHA256 校验（只需一次）
python run_all.py                # 建库 → 三路候选 → 合并 → 评测 → 消融 → 定稿
```

干净 clone + 全新 venv 实测 **2m43s**，四项逐字段一致（`docs/repro-check.md`）。
分步命令见报告 §9.2 的 `<details>`。

---

**结论：可以交付。** 报告数字三方一致、引用无悬空、仓库无违规文件、任务全绿。
两个"遗留"都是设计选择的结果（双指标文件、预测入库），已在 §七 写明适用条件。
