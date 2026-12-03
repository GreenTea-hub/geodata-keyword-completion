# 任务卡索引

> 一个任务一张卡。**把卡的路径丢给对应的 agent，它就能开工。**
> 卡头的 HTML 注释是机器读的依赖声明，不要删。

---

## 一、先记住三条规则

**规则 1｜开工前必须 check**

```bash
python scripts/task.py check T-B2
```

输入齐了才动手。没齐就去 `block`，**不要自己造一个假的输入凑合**。

**规则 2｜卡住了就发消息，不要硬扛**

```bash
python scripts/task.py block T-B2 --why "等不到 A7 的映射表"
```

它会打印一段可直接粘给队友的话，并记进 `docs/blockers.md`。
发完就**换个不依赖他的任务做**（`python scripts/task.py list` 看哪个能开工）。

**规则 3｜做完必须走审查**

```bash
python scripts/review_gate.py open --task T-B2 --gate RG2
# 把审查框输出给人 → 等人判断
python scripts/review_gate.py verdict --task T-B2 --gate RG2
git add -A && git commit -m "feat(m1): ..."
```

---

## 二、全景

```bash
python scripts/task.py list          # 谁该做什么、现在卡在哪
python scripts/task.py list -v       # 连"缺哪个文件"一起看
python scripts/task.py list --owner B
```

---

## 三、依赖关系

```
C1 契约(已完成) ─┬─→ B1 骨架 ─→ B2 M1 ─┐
A2 gcmd(已完成) ─┘                      ├─→ B4 merge ─→ B5 端到端
                 B3 M3 ────────────────┘        │
                                                 ↓
C3 快照(已完成) ─→ B6 M2 ──┐              B8 候选词频 ──→ A7 映射v2
                 B7 仅标题 ─┘                                    │
                                                                ↓
C4 Flask ─┐                                              B9 全量补全 ─→ B10 M4
S1 标注 ──┴─→ S2 仲裁(gold) ─→ C6 评测 ─→ C10 消融 ─→ C11 指标定稿
                                  │                        │
                                  ├─→ C8 错误分析           ↓
                                  └─→ C7 Kappa        A10 统稿/PPT
A8 审计规则 ─→ C9 audit_stats ─→ A9 审计报告
```

**关键路径**（决定总工期）：
`C4/S1 → S2 → C6 → C10 → C11 → A10`

**两条可立即并行、互不依赖的线**：
- `B1 → B2`（只需已就绪的 `gcmd.json` + `fixture_50.json`）
- `C4 Flask`（只需 `schema.sql` + `sample_300.csv`）

---

## 四、任务表

### A 谢嘉辉 `@GreenTea-hub`

| 卡 | 日 | 任务 | 依赖 |
|---|---|---|---|
| `T-A7` | D4–D6 | 映射表 v2（覆盖流水线候选） | B8 |
| `T-A8` | D7 | 审计判定规则 | A2（已就绪） |
| `T-A9` | D8–D9 | 审计报告 | C9 + A8 |
| `T-A10` | D10–D13 | 报告 + PPT + AI 记录 | C11 + B9 + C8 |

### B 王文挺 `@wwt1733`

| 卡 | 日 | 任务 | 依赖 |
|---|---|---|---|
| `T-B1` | D1 | 骨架 + 读 fixture | C1（已就绪） |
| `T-B2` | D2 | M1 词表匹配 | B1 + A2 |
| `T-B3` | D2 | M3 统计提取 | B1 |
| `T-B4` | D3 | 合并去重 | B2 + B3 |
| `T-B5` | D3 | 端到端跑通（G2 门禁） | B4 |
| `T-B6` | D4 | M2 相似度迁移 | C3（已就绪） |
| `T-B7` | D5 | 仅标题策略 | B4 + C3 |
| `T-B8` | D6 | 导出候选词频表 | B2 + B3 + B6 |
| `T-B9` | D8–D9 | 全量补全 | A7 |
| `T-B10` | D10 | M4 去重传播（附录） | B9 |
| `T-B11` | D11 | 数字核对 | C11 |

### C 邱润峰 `@Krinph`

| 卡 | 日 | 任务 | 依赖 |
|---|---|---|---|
| `T-C4` | D2–D3 | Flask 标注界面 | C1（已就绪） |
| `T-C5` | D3 | 基线 1 | A3（已就绪） |
| `T-C6` | D4–D6 | 评测脚本 | S2 + B5 |
| `T-C7` | D5 | Kappa | S1 |
| `T-C8` | D7 | 分层错误分析 | C6 |
| `T-C9` | D7 | audit_stats | A8 |
| `T-C10` | D8 | 消融 | C6 |
| `T-C11` | D9–D10 | 指标定稿 | C6 + C10 |
| `T-C12` | D10–D11 | run_all + 换机测试 | C11 + B9 |
| `T-C13` | D12 | 仓库整理 | C12 |

### S 三人共同

| 卡 | 日 | 任务 | 依赖 |
|---|---|---|---|
| `T-S1` | D4–D6 | 标注 300 条（每人 200） | C4 + A4 |
| `T-S2` | D7 | 仲裁 → gold | S1 + C7 |

---

## 五、已完成（不需要再开工）

| 项 | 产出 | 状态 |
|---|---|---|
| 八项契约 | `db/schema.sql` 等 | ✅ D1 冻结 |
| 数据资产 | `assets/gcmd.json`、`mapping.csv`、`fixture_50.json`、`sample_300.csv` | ✅ seed 固定可复现 |
| 派生库 | `derived/kw.sqlite`（records 20,000） | ✅ 由 `db/snapshot.py` 生成 |
| 数据分发 | `data/_archive/*.zip` + `fetch_data.py` | ✅ |

---

## 六、卡的结构

每张卡固定八节：可改文件 / 禁改文件 / 背景 / 输入 / 产出规格 / 验收 / 禁止 / 审查。
写卡规范见 `tasks/_TEMPLATE.md`。

**卡头的机器可读块**如下，`scripts/task.py` 靠它算依赖：

```
<!--
task: T-B2
owner: B
day: D2
title: M1 词表匹配
need:
  - assets/gcmd.json | T-A2 | GCMD 词表（含 6 层路径）
out:
  - pipeline/m1_vocab.py
-->
```
