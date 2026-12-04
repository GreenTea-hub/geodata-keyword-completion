# 角色 A｜谢嘉辉（组长）· 口径 / 词表 / 报告 · `@GreenTea-hub`

> 你是组长。你的活不是"写最多的代码"，是**保证三个人报的是同一套数**。
> 三条主线：把人冻住的口径定下来、把自由词映射到 GCMD、把报告写清楚。

---

## 一、你能改什么

| ✅ 可改 | ❌ 绝对不能碰 |
|---|---|
| `assets/`（gcmd.json、mapping.csv） | `pipeline/`（B 的算法） |
| `docs/metrics.md` `decision-log.md` `annotation-guide.md` | `service/` `eval/`（C 的工程与评测） |
| `docs/audit-rules.md` `audit-report.md` | `db/schema.sql` |
| `tasks/` | 任何 `.py` 算法或评测代码 |

**你不写代码。** 你的产出是 JSON / CSV / Markdown 和**判定规则**。
如果 agent 给你交了一个 `.py`，那不是你的活，转给 B 或 C。

---

## 二、你的任务表

D1 的四项已由项目初始化完成，你从 A6 开始。

| # | 阶段 | 任务 | 前置：等谁 | 产出 | 验收标准 | 状态 |
|---|---|---|---|---|---|---|
| A1 | D1 | 八条决策 | 无 | `docs/decision-log.md` | 每条能回答"为什么不是另一个" | ✅ 已完成 |
| A2 | D1 | GCMD 解析（含 6 层路径） | 无 | `assets/gcmd.json` | 3,783 行 / 2,775 去重词 | ✅ 已完成 |
| A3 | D1 | 指标口径 | A1 | `docs/metrics.md` | 分母、N、分层维度写死 | ✅ 已完成 |
| A4 | D1 | 标注规范 | A1 | `docs/annotation-guide.md` | 含粒度准则与预裁定规则 | ✅ 已完成 |
| A5 | D1 | 映射表 v1（精确匹配种子） | A2 | `assets/mapping.csv` | 1,362 条，加权命中率 8.7% | ✅ 已完成（12-04 由 v2 替换，见 D13） |
| **A6** | **D1** | **八契约签字确认** | **C1 + B1 都 merge** | PR comment | 8 个文件都在 main，你逐条确认 | ⬜ 待做 |
| **A7** | **D4–D6** | **映射表 v2（覆盖流水线候选）** | **等 B8 的 `candidate_vocab.csv`** | `assets/mapping.csv` 增补 | 候选词映射率 ≥ 43.5%（8.7%×5） | ⬜ |
| **A8** | **D7** | **审计判定规则** | A2 | `docs/audit-rules.md` | 非受控词 / 垃圾词 / 同义不统一三类判定可执行 | ⬜ |
| **A9** | **D8–D9** | **审计报告** | **等 C9 的 `audit_stats` 表** + A8 | `docs/audit-report.md` | 三项指标有具体数字，非定性描述 | ⬜ |
| **A10** | **D10–D13** | **统稿 + PPT + AI 记录** | **等 C11 指标定稿 + B9 结果** | 报告 / PPT / `docs/ai-log.md` | 报告不依赖口头补充即可读懂 | ⬜ |

---

## 三、你在等谁（只有 3 个真阻塞点）

| 你要做 | 必须等 | 等不到会怎样 |
|---|---|---|
| A6 签字 | C1 和 B1 的 PR 都 merge | 没资格宣布 D1 结束 |
| **A7 映射 v2** | **B8 导出 `output/candidate_vocab.csv`** | 不知道流水线产出哪些词，映射无从下手 |
| A9 审计报告 | C9 建好 `audit_stats` 表 | 只能写定性描述，20% 评测分拿不到 |

**A7 是你最容易空转的地方。** 在等 B8 的两天里不要闲着——先做 A8（审计判定规则），
它只依赖 A2 的 gcmd.json，可以并行。

---

## 四、你的审查义务（RG）

| 你要审别人 | 时机 | 审什么 |
|---|---|---|
| **RG4 数字确认** | C 或 B 报出任何指标数字时 | 分母、N、micro/macro、CI 是否按记录重采样 |
| RG5 合并 | B/C 的 PR | 四段描述齐全、未越界、review-log 有记录 |
| RG1 开工 | 你派活给 B/C 时 | agent 有没有说出"我不做的事" |

**RG4 是你的专属闸门，也是你最容易被追责的地方。**
别人报的数字错了，报告上署的是你的名字。

审 RG4 时照 `docs/metrics.md` 逐条对，五项：
1. Σ|P| 还是 Σ|G|，空 gold 剔没剔
2. N 是不是 5
3. micro 还是 macro
4. CI 是不是按记录重采样、有没有配对
5. 归一化是不是 4.2 节那套

---

## 五、A6 之后第一件该做的事

**A7 的前置是 B8，但 B8 在 D6 才有。所以 D2–D5 你的真实任务是：**

1. **D2–D3**：手工扩充同义词表。
   现状只有 9 条（因为 GCMD 官方 CSV 不含同义词列）。
   目标：把 `assets/gcmd.json` 的 `synonyms` 扩到 **150–300 条**，
   覆盖 STAC 那 227 个去重词里未命中的 42 个，加上头部高频词。
   → 这是纯人工活，**不要让 agent 编**。agent 编的同义词会在答辩时被你解释不清。
2. **D4–D5**：写 A8 的审计判定规则（不依赖任何人）。
3. **D6**：拿到 B8 的候选词表，做 A7。

---

## 六、你的 agent prompt 起始指令

每次给 agent 派活，开头贴上这一段：

```
你在 geodata-keyword-completion 仓库工作，角色是 A（组长，口径/词表/报告）。

开工前必须按顺序读完：
  AGENTS.md（尤其第 2、3、5 节）
  docs/roles/A-pm.md（本角色）
  docs/metrics.md（口径唯一真相）
  docs/decision-log.md（已冻结的决策，不要重新讨论）

硬约束：
  你只能修改 assets/、docs/（除 candidate-schema.md）、tasks/ 下的文件。
  禁止修改 pipeline/、service/、eval/、db/ 下的任何文件。
  禁止写 .py 形式的算法或评测代码——那不是 A 的活。
  禁止修改 docs/metrics.md 的指标定义或分母（已冻结，改需 RG3）。

产出要求：
  你的产出是 JSON / CSV / Markdown 和判定规则，不是程序。
  每份文档必须能让另一个人在不问你的情况下照着执行。

审查：
  写完先跑 python scripts/review_gate.py open --task T-A7 --gate RG2
  然后按 AGENTS.md 第 5 节的框输出审查请求，停下等人判断。
```

---

## 七、你的验收自查（每个任务交之前）

- [ ] 我只改了 `assets/` `docs/` `tasks/`
- [ ] 我没有改指标定义（`metrics.md` 只增说明，不改规则）
- [ ] 我写的规则别人能照着执行（不是"视情况而定"）
- [ ] 我给出的数字能追溯到一条具体命令
- [ ] `docs/review-log.md` 里有这次的记录
