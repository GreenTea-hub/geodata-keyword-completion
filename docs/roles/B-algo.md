# 角色 B｜王文挺 · 算法主线 · `@wwt1733`

> 你只做一件事：把「标题+描述」变成「候选关键词」。
> **你不做评测。** 不是不信任你，是"运动员不能兼裁判"——
> 消融实验说"M2 贡献 0.08"，这句话由 M2 的作者说出来，答辩时说服力天然打折。

---

## 一、你能改什么

| ✅ 可改 | ❌ 绝对不能碰 |
|---|---|
| `pipeline/`（m1/m3/m2/merge/title_only） | `eval/`（C 的评测，含基线和消融） |
| `docs/candidate-schema.md` | `service/`（C 的 Flask） |
| `output/` 下的中间产物 | `db/schema.sql`（表结构只有 C 能改） |
| | `assets/`（gcmd 和 mapping 是 A 的） |
| | `docs/metrics.md` |

**特别提醒**：你需要新字段时，**不要自己加列**。开 issue 给 C，由他改 schema。
你在 `pipeline/` 里写的任何东西，都不许直接改表结构。

---

## 二、你的任务表

D1 的骨架由项目初始化完成，你从 B2 开始。

| # | 阶段 | 任务 | 前置：等谁 | 产出 | 验收标准 | 状态 |
|---|---|---|---|---|---|---|
| B1 | D1 | 读契约 + 搭骨架 + 跑通 fixture | C1（已就绪） | `pipeline/` 空实现 | 能读 fixture 打印 50 条 | ⬜ |
| **B2** | **D2** | **M1 词表匹配** | A2 的 `gcmd.json`（已就绪） | `pipeline/m1_vocab.py` | 50 条出候选，长词优先 | ⬜ |
| **B3** | **D2** | **M3 统计提取** | 无（用 fixture） | `pipeline/m3_stat.py` | 输出自由词 + 归一化权重 | ⬜ |
| **B4** | **D3** | **合并去重 + source_methods** | **B2 + B3** | `pipeline/merge.py` | 同词只留最高分，methods 全留 | ⬜ |
| **B5** | **D3** | **端到端跑通（G2 门禁）** | B4 | `candidates` 表有数据 | `--limit 50` 跑完不报错 | ⬜ |
| **B6** | **D4** | **M2 相似度迁移** | **等 C3 全量快照**（已就绪） | `pipeline/m2_similar.py` | 单条 <50ms；仅标题不崩 | ⬜ |
| **B7** | **D5** | **仅标题 3,666 条策略** | B4 + C3 | `pipeline/title_only.py` | 该分层单独出统计 | ⬜ |
| **B8** | **D6** | **导出候选词频表给 A** | B6 + B7 | `output/candidate_vocab.csv` | A 能直接拿去做映射 v2 | ⬜ |
| **B9** | **D8–D9** | **全量补全 7,163 条** | **等 A7 映射 v2 合并** | `results` 表 + CSV | 每条带 source_methods | ⬜ |
| **B10** | **D10** | **M4 去重传播（仅附录）** | B9 | `output/m4_ablation.csv` | 增益单独报，不混主结果 | ⬜ |
| **B11** | **D11–D12** | **消融数据核对 + 答辩数字核对** | **等 C10 的消融表** | 核对记录 | 每个数字能追到脚本输出 | ⬜ |

---

## 三、你在等谁（只有 3 个真阻塞点）

| 你要做 | 必须等 | 等不到会怎样 |
|---|---|---|
| B2 | A2 的 `assets/gcmd.json` | 已就绪，可直接开工 |
| **B6 M2** | **C3 的全量快照 `derived/kw.sqlite`** | M2 要在全量语料上建 TF-IDF，没快照做不了 |
| **B9 全量补全** | **A7 的映射 v2 合并** | 没有映射就出不了 `keyword_gcmd`，补全结果不完整 |

**B6 有风险**：如果 C3 慢了，你 D4 会空转。
提前跟 C 说好：**C3 只需 records 表有数据就行，不需要等 sample_list。**
或者你自己先用 fixture 50 条把 M2 跑通，D4 再切全量。

---

## 四、你的技术边界（三路的定义，别自己发挥）

| 方法 | 做什么 | 不做什么 |
|---|---|---|
| **M1** | title+description 与 GCMD 词表项/同义词做子串匹配，命中得分 1.0 | 不做语义推断、不做翻译、不扩充同义词表（那是 A7） |
| **M2** | 全量 TF-IDF 向量化，对缺失记录检索 Top-K 相似且有关键词的记录，迁移其词 | 不用深度学习向量模型（decision-log P2） |
| **M3** | 词频 + TF-IDF 关键短语提取 Top-N，输出自由词 | 不做命名实体识别、不接外部词典 |
| **合并** | 同 (record_id, keyword) 取最高分，methods 记录全部来源 | 不求和、不手工调权重（权重改动须记 decision-log） |

**M1 必须处理的两个坑**：
1. **长词优先**：`SEA ICE` 不能被 `ICE` 抢走。按长度倒序匹配。
2. **同名多义**：GCMD 有 **585 个同名多义词**（同一个词出现在不同父路径下）。
   evidence 里必须记 `gcmd_path`，否则映射时无法消歧。

---

## 五、你的审查义务（RG）

| 你要审 | 时机 |
|---|---|
| RG5 合并 | C 的 PR（他不能自己合自己的） |
| RG2 被别人审 | 你写完每个模块，必须走一次 |

**你的 agent 最容易犯的三个错，必须自查**：

1. **只输出 Top-5** → 错。`candidates` 要存完整候选池，Top-N 截断发生在 merge。
   否则改 N 就要重跑全部算法。
2. **score 没归一化** → 错。三路原始量纲不可比，不归一化消融实验会得出反直觉结论。
3. **顺手把未映射的词丢了** → 错。`mapped=0` 必须保留，否则召回虚低。

---

## 六、你的 agent prompt 起始指令

```
你在 geodata-keyword-completion 仓库工作，角色是 B（算法主线）。

开工前必须按顺序读完：
  AGENTS.md（尤其第 2、3、4、5 节）
  docs/roles/B-algo.md（本角色）
  docs/candidate-schema.md（你必须遵守的候选契约）
  docs/metrics.md（N=5 等口径，不要自己定义）
  db/schema.sql（表结构，只读）

硬约束：
  你只能修改 pipeline/ 和 docs/candidate-schema.md。
  禁止修改 eval/、service/、db/、assets/、docs/metrics.md。
  禁止修改 db/schema.sql 的表结构——需要新字段就停下来，开 issue 给 C。
  禁止在 candidates.keyword 里存已映射的受控词（存原文）。
  禁止只输出 Top-N（要存完整候选池）。
  禁止丢弃未映射的自由词。

技术边界：
  只用 requirements.txt 里的依赖（pandas / scikit-learn / jieba / flask / numpy）。
  禁止引入需要下载预训练模型的依赖。
  所有脚本必须有 --limit 和 --seed 参数，能在 data/fixture_50.json 上快跑。

审查：
  写完先跑 python scripts/review_gate.py open --task T-B2 --gate RG2
  然后按 AGENTS.md 第 5 节的框输出审查请求（必须含"跑了什么"和"三件待判断的事"），
  停下等人判断。不许输出框之后继续做下一步。
```

---

## 七、你的验收自查

- [ ] 我只改了 `pipeline/`
- [ ] 我的脚本能在 `--limit 50` 上跑通，并贴出了真实输出
- [ ] `score` 已归一化到 [0,1]，越界数为 0
- [ ] 每条候选都有 `evidence`，且能解析
- [ ] 我保留了完整候选池，没有提前截断
- [ ] 未映射的词保留了（`mapped=0`）
- [ ] 我跑了 `docs/candidate-schema.md` 第 6 节的自检脚本，第 2、3 项为 0
