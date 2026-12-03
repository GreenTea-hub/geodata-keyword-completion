# 候选结构契约（candidates 表）

> Owner：B（王文挺）｜冻结：D1
> 所有向 `candidates` 表写数据的脚本必须遵守本文件。
> `db/schema.sql` 由 C 维护，B 若需要新字段**必须走 RG3 闸门**，不要自己加列。

---

## 1. 一行 = 一个 (记录, 方法, 关键词) 三元组

```
record_id | method | keyword | score | evidence | run_id
```

| 列 | 约束 |
|---|---|
| `record_id` | 必须存在于 `records` 表 |
| `method` | 只能是 `M1` / `M2` / `M3` / `M4` |
| `keyword` | 候选原文，**不做 GCMD 映射**（映射是 merge 之后的事） |
| `score` | ≥ 0，同一 record 内**必须归一化到 [0,1]** |
| `evidence` | JSON 字符串，结构见第 3 节。**必填** |
| `run_id` | 对应 `runs.run_id`，用于追溯 |

**唯一约束** `(record_id, method, keyword)`：同一路方法对同一记录不能重复吐同一个词。
重复提交会报错——这是特性不是 bug，说明你的去重没做好。

---

## 2. 分数归一化规则（不做归一化 = 消融实验失效）

三路的原始分数不可比（M1 是命中即 1.0，M2 是余弦相似度，M3 是 TF-IDF 权重）。
在**写入 candidates 之前**，各自归一化到 [0,1]：

```python
def normalize(scores: list[float]) -> list[float]:
    lo, hi = min(scores), max(scores)
    if hi - lo < 1e-9:
        return [1.0 for _ in scores]     # 全部同分时统一给 1.0
    return [(s - lo) / (hi - lo) for s in scores]
```

- 归一化的范围是**单条记录内**，不是全库
- M1 若全部命中，分数自然全为 1.0（这就是 M1 的语义：命中即确定）
- **禁止**：为了让某一路占优而手工调权重。权重只能在 `merge.py` 里做，
  且必须记入 `decision-log.md`

---

## 3. evidence 结构（按方法区分，字段名不得自创）

### M1 词表匹配

```json
{
  "matched_term": "SEA ICE",
  "gcmd_level": "Term",
  "gcmd_path": "EARTH SCIENCE > CRYOSPHERE > SEA ICE",
  "field": "title",
  "match_type": "exact",
  "offset": 12
}
```

- `match_type`：`exact`（子串精确命中）| `synonym`（经同义词表命中）
- `offset`：在原文中的起始字符位置。**长词优先匹配时用它验证没被短词抢走**

### M2 相似度迁移

```json
{
  "neighbor_id": "dataone_a1b2c3",
  "similarity": 0.7341,
  "from_keyword": "SEA ICE",
  "neighbor_title": "Arctic sea ice concentration 1978-2015",
  "rank": 1,
  "support": 3
}
```

- `neighbor_id` 必须是**有关键词的真实记录**的 record_id
- `rank`：该邻居在 Top-K 里的名次，用于分析 K 的影响
- `support`：Top-K 邻居里**有几个给出了同一个词**（`neighbor_id` 记的是相似度最高那次）。
  同一邻居的所有词共享同一相似度，归一化后必然形成"高分平台"（实测 25% 的行 score=1.0），
  只按 score 排序时平台内部实际由字母序决定。`support` 提供平台内的区分依据：
  merge 排序可用 `(-best_score, -support, keyword)`，优先多邻居共识的词。
- **源词黑名单**：邻居的关键词来自人工标注，混有 `Published_External` 这类
  "绝对不标"的形态（规范第 4 节）。M2 在搬运前按规范第 4、5 节过滤，
  规则表在 `pipeline/m2_similar.py` 的 `NON_TOPIC_KEYWORDS`，`--no-blacklist` 可关。
  这是**搬运时的过滤**，不改邻居库本身。

### M3 统计提取

```json
{
  "tf": 3,
  "tfidf": 0.2214,
  "field": "description",
  "doc_freq": 47
}
```

- `doc_freq`：该短语在全库多少条记录中出现。用于人工判断它是不是"泛词"

### M4 去重传播（仅附录实验）

```json
{
  "dup_of": "pangaea_9d2ec73881c8",
  "title_sim": 1.0,
  "inherited_from": "keywords_raw"
}
```

- `dup_of` 必须是**标题完全相同**的另一条记录
- M4 结果**不得进入主结果**（见 decision-log P1）

---

## 4. 合并与去重规则（`pipeline/merge.py` 的职责）

```
输入：candidates 表（三路或多路）
规则：
  1. 同一 (record_id, keyword) 只保留一行
  2. 分数取各路最高分，不是求和（求和会让"三路都弱命中"压过"一路强命中"）
  3. methods 字段记录所有来源方法，JSON 数组，按固定顺序 ["M1","M2","M3","M4"]
  4. 按 (-best_score, method_rank, -support, keyword) 排列，截断到 N=5
     method_rank = M1(0) < M2(1) < M3(2) < M4(3)
输出：candidates_mapped 表
```

**固定顺序的理由**：消融实验要按 method 过滤后重跑，
若顺序不固定，同一份数据两次运行的 Top-5 可能不同，实验不可复现。

### 排序为什么不是"只看 best_score"（RG3 · 2026-12-03）

三路的最高分都经常是 1.0（M1 命中即 1.0；M2/M3 记录内归一化后头部也是 1.0），
只看 best_score 时 Top-5 实际由 `keyword` 的字母序决定，等于随机截断。
因此追加两个 tie-break 维度：

| 维度 | 依据 | 作用范围 |
|---|---|---|
| `method_rank` | annotation-guide 第 6 节"先想受控词，实在没有才用自由词" | 跨方法同分 |
| `support` | M2 的 Top-K 邻居共识数（其他方法无此字段，记 0） | **同一方法内部**，打破 M2 的高分平台 |

**`support` 不能单独用于跨方法排序**。它只有 M2 提供，跨方法比较等于"M2 必胜"，
与 M2 是否更准无关。实测纯 support 排序会把 M1 行数从 5,362 压到 2,644、
映射率从 17.8% 降到 12.7%，所以 method_rank 必须排在 support 之前。

三档口径都保留在 `merge.py --sort`（`priority` 默认 / `support` / `score`），
供 C10 消融对照。

### 仅标题层（3,666 条）的候选来源（RG3 · 2026-12-03）

主口径 7,163 条里有 3,666 条 `has_description = 0`（T-B7 的分层）。
这一层没有描述上下文，M2/M3 的候选质量显著低于其他层，因此 merge 默认对它做过滤：

| 策略 | 规则 | 输出行 | 有候选记录 | mapped |
|---|---|---|---|---|
| `m1_if_hit`（默认） | 该层有 M1 候选时只放行 M1，否则三路都留 | 31,308 | 7,163 | 25.1% |
| `m1_only` | 该层一律只放行 M1 | 18,368 | 4,118 | 39.2% |
| `keep` | 三路全参与（旧行为） | 33,507 | 7,163 | 24.0% |

选 `m1_if_hit` 的理由：既消掉「有 M1 的记录被 M2 淹没」（该层 621 条），
又不让「没有 M1 的 3,045 条」变成零候选——`m1_only` 会把召回上限压到 57.5%，
而"这些记录本来就答不对"只有 10 条抽检支撑，不足以承担清零的代价。

该层 record_id 由 `records` 表算出（`is_deleted=0 AND n_keywords=0 AND has_description=0`），
评测侧可自行复算，**不需要新增字段**。

> 本条已按 RG3 批准（发起人 B，2026-12-03）。`method_rank` 属于 decision-log
> 意义上的"手工调权重"，需在 `docs/decision-log.md` 补一条记录（A 维护）。

### 写入 candidates_mapped 时

| 列 | 填法 |
|---|---|
| `keyword_raw` | 候选原文（小写归一前） |
| `keyword_gcmd` | 查 `mapping` 表命中则填受控词，否则 `NULL` |
| `mapped` | 命中 = 1，未命中 = 0 |
| `best_score` | 合并后的最高分 |
| `methods` | JSON 数组，如 `["M1","M3"]` |

**未映射的词必须保留**（`mapped=0` 但行存在）。
理由：丢弃未映射词会让召回率虚低，且违反设计说明"不因强求受控而丢弃语义"。

---

## 5. 禁止事项（agent 最容易犯错的地方）

| 禁止 | 为什么 |
|---|---|
| 在 `candidates` 里存已映射的受控词 | `keyword` 必须是候选原文，映射后写 `candidates_mapped`。混在一起无法做"映射带来多少增益"的分析 |
| 自己往 `records` 表写数据 | `records` 是 `db/snapshot.py` 的专属产物，下游只读 |
| 给 `candidates` 加列 | 走 RG3 闸门，由 C 改 `schema.sql` |
| 把 `score` 保留成原始量纲 | 三路分数不可比，消融实验会得出反直觉结论 |
| 用 `INSERT OR REPLACE` 覆盖旧结果 | 用 `run_id` 区分多次运行，不要覆盖。覆盖后无法复现历史数字 |
| 只输出 Top-5 | `candidates` 要保留完整候选池，Top-N 的截断发生在 merge 阶段。否则改 N 要重跑全部算法 |

---

## 6. 自检脚本（写完后自己先跑一遍）

```bash
python - <<'PY'
import sqlite3, json
c = sqlite3.connect("derived/kw.sqlite")
# 1) 三路是否都有数据
for m in ("M1","M2","M3"):
    print(m, c.execute("select count(*) from candidates where method=?", (m,)).fetchone()[0])
# 2) 分数是否在 [0,1]
print("越界分数:", c.execute("select count(*) from candidates where score<0 or score>1").fetchone()[0])
# 3) evidence 是否都能解析
bad = 0
for (e,) in c.execute("select evidence from candidates where evidence is not null"):
    try: json.loads(e)
    except Exception: bad += 1
print("evidence 非法 JSON:", bad)
# 4) 每条记录的候选数分布
print(c.execute("select min(n),avg(n),max(n) from (select count(*) n from candidates group by record_id)").fetchone())
PY
```

第 2 项和第 3 项必须为 0。不为 0 就不许提交 PR。
