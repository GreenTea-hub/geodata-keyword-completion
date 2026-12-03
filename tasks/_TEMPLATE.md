# 任务卡模板

> 用法：复制本文件为 `tasks/T-B2.md`，填满六段，然后把这个文件路径交给 agent。
> **没填满的段落留 `TODO`，不要删掉标题**——agent 看到空段落会自己发挥。

---

# T-XX｜任务标题（一句话，动词开头）

**角色**：A / B / C
**日期**：D?
**依赖**：等谁的哪个产出（写清文件名）
**产出**：产出文件的完整路径

---

## 1. 你可以修改

```
pipeline/m1_vocab.py
```

> 只列文件或目录。**必须与 AGENTS.md 铁律 1 的所有权一致**，否则会被 review_gate 拦下。

## 2. 你只读、禁止修改

```
db/schema.sql
docs/metrics.md
assets/gcmd.json
data/fixture_50.json
```

> 把这次任务会读到的契约文件全列上。agent 只有看到"禁止修改"才不会顺手改。

## 3. 背景（为什么做这个）

写清三件事：
- 现状是什么（带数字）
- 这个问题为什么值得做
- 这一步在整条流水线里的位置（上游是谁、下游是谁）

> 例：8,009 条记录缺关键词，其中 STAC 源的 227 个去重词有 185 个精确命中 GCMD，
> 说明 STAC 用的是标准词表。M1 的任务是在 title+description 里做 GCMD 术语的
> 子串匹配，命中即视为受控词候选。下游是 merge.py，它会把三路候选合并去重。

## 4. 输入（附真实样例）

写清字段和给一小段真实数据，不要让 agent 去猜格式。

```
assets/gcmd.json：
  { "terms": [ { "name": "SEA ICE", "level": "Term", "level_num": 3,
                 "path": ["EARTH SCIENCE","CRYOSPHERE","SEA ICE"],
                 "path_str": "EARTH SCIENCE > CRYOSPHERE > SEA ICE",
                 "uuid": "..." } ], "count": 3783 }

data/fixture_50.json：
  { "records": [ { "record_id": "pangaea_xxx", "title": "...",
                   "description": "...", "keywords_raw": "[]" } ] }
```

## 5. 产出规格

CLI 形式 + 输出格式 + 一行真实样例。

```
python pipeline/m1_vocab.py --limit 50 --out output/m1.jsonl

每行：
{"record_id":"...","method":"M1","keyword":"SEA ICE","score":1.0,
 "evidence":{"matched_term":"SEA ICE","gcmd_level":"Term",
             "gcmd_path":"EARTH SCIENCE > CRYOSPHERE > SEA ICE",
             "field":"title","match_type":"exact","offset":12}}
```

## 6. 验收标准（可机器检查，不许写"效果良好"）

- [ ] `--limit 50` 跑通，退出码 0
- [ ] 每行都有 `evidence`，且能被 `json.loads` 解析
- [ ] `score` ∈ [0,1]
- [ ] `SEA ICE` 不被 `ICE` 抢走（长词优先）
- [ ] 报告出产出条数与均值，贴真实输出

## 7. 禁止（针对本任务的具体红线）

- 不要写数据库（只输出文件，入库由 merge.py 负责）
- 不要顺手做数据清洗
- 不要扩充同义词表（那是 A7 的任务）
- 不要引入需要下载模型的依赖

## 8. 审查要求

```
开工前：RG1（回答"我理解的任务/我改哪些文件/我不做什么"）
完成后：RG2（跑 review_gate.py open，输出审查框，停下等人）
合并前：RG5（由非作者审查）
```
