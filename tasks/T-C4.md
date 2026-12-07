<!--
task: T-C4
owner: C
day: D2-D3
title: Flask 标注界面（5 个 API）
need:
  - db/schema.sql | T-C1 | 表结构（v_pending 视图）
  - data/sample_300.csv | T-C2 | 300 条抽样清单
out:
  - service/app.py
-->

# T-C4｜Flask 标注界面

**角色**：C　**日期**：D2–D3　**前置**：无（契约已就绪，可立即开工）

---

## 1. 你可以修改

```
service/app.py
service/templates/         （可选）
```

## 2. 你只读、禁止修改

```
db/schema.sql          ← 表结构已定，不要加字段
docs/annotation-guide.md
docs/metrics.md
derived/kw.sqlite
```

## 3. 背景

三个人要在 D4–D6 标 300 条，每人 200 条。没有工具就只能用 Excel，
那样标注结果要手工合并，极易出错，而且 Kappa 算不出来。

**目标不是"做个好看的界面"，是"让三个人能独立标、结果能自动进库"。**

时间是 D3 之前必须能用——S1 标注 D4 就启动。

## 4. 输入

```sql
-- 待标注队列（视图已建好，直接用）
SELECT seq, record_id, annotators, title, description,
       source_adapter, data_type, has_description
FROM v_pending
ORDER BY seq;

-- 我的队列（示例：annotators 列过滤）
-- seq 1-100   → XJH+WWT
-- seq 101-200 → WWT+QRF
-- seq 201-300 → XJH+QRF
```

## 5. 产出规格

五个端点，路径和语义**必须与设计说明第五节一致**：

| 方法 | 路径 | 功能 |
|---|---|---|
| GET | `/next?annotator=XJH` | 取一条该标注人未标的记录 + 已有候选建议 |
| POST | `/annotate` | 提交标注，写 `annotations` 表，**幂等**（同记录同标注人覆盖） |
| GET | `/progress` | 各标注人进度 + 已标条数 + 平均耗时 |
| GET | `/audit/keywords?dimension=source_adapter` | 关键词质量统计（先返回占位，C9 再填） |
| GET | `/record/<record_id>` | 单条全链路追溯（查 `v_trace` 视图） |

### `/next` 的返回

```json
{"seq": 1, "record_id": "pangaea_xxx",
 "title": "...", "description": "...",
 "source_adapter": "pangaea", "data_type": "cryosphere",
 "has_description": 1,
 "suggestions": ["SEA ICE", "ICE THICKNESS"],
 "done": 0, "total": 200}
```

### 两条关键设计

**① 第一轮不给候选建议。** `annotation-guide.md` 第 3 节明确要求：
第一轮关闭候选，避免三人趋同导致 Kappa 虚高。
所以 `suggestions` 默认返回 `[]`，`?suggest=1` 才给。

**② `/annotate` 必须幂等。** 用 `INSERT OR REPLACE` 或 `ON CONFLICT DO UPDATE`，
同一 `(record_id, annotator)` 重复提交只保留最后一次，并记 `ts`。

### 校验

提交的 `label_json` 必须校验结构（`v` / `keywords` / `free_keywords`）：

- `keywords` 全大写、1–8 个（**0 个要求 `note` 非空**；1–2 个不需要解释，见 D14）
- `free_keywords` ≤ 3
- 总数 ≤ 10
- 不合法返回 400 + 具体原因

## 6. 验收标准

- [ ] 五个端点全部可用（用 `curl` 或浏览器验证，贴输出）
- [ ] `/next` 对该标注人已标的记录会跳过（不会重复推同一条）
- [ ] `/annotate` 幂等：同一条提交两次，`annotations` 只有一行
- [ ] 结构校验生效：提交 `{"keywords":["a"]}` 返回 400 并说明原因
- [ ] `/progress` 显示三个人各自的 已完成/总数
- [ ] `/record/<id>` 能返回原始值 → 候选 → 映射 → 标注 → 结果 的全链路
- [ ] 启动时校验 `derived/kw.sqlite` 存在且 `records` 有 20,000 行，否则拒绝启动
- [ ] 标注页能显示换行、HTML 残留（不做渲染，按纯文本 `textContent` 展示）

## 7. 禁止

- 不要加字段到 `db/schema.sql`（要加走 RG3，由你改并告知全员）
- 不要在 `service/` 里写算法（那是 B 的）
- 不要在 `/audit/keywords` 里自己算审计指标（等 A8 的规则 + C9 的统计）
- 不要做登录/权限（内部工具，三个人自己用）
- 不要把 `description` 用 `innerHTML` 渲染（里面有 HTML 残留，会破坏页面）

## 8. 审查

```
开工前：RG1
完成后：RG2（重点：幂等性和校验，这两点错了会污染标注数据）
合并前：RG5
```

---

## 卡住时

本卡无外部依赖（`schema.sql` 和 `sample_300.csv` 都已就绪）。

若 `derived/kw.sqlite` 不存在：

```bash
python scripts/fetch_data.py && python db/snapshot.py
```

这不是等队友，是本地环境问题，自己解决。
