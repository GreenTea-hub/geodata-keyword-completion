<!--
task: T-B2
owner: B
day: D2
title: M1 词表匹配
need:
  - pipeline/common.py | T-B1 | 统一的读取/归一化/输出
  - assets/gcmd.json | T-A2 | GCMD 词表（含 6 层路径与同义词）
out:
  - pipeline/m1_vocab.py
-->

# T-B2｜M1 词表匹配

**角色**：B　**日期**：D2　**前置**：`T-B1`（同一天可串行完成）

---

## 1. 你可以修改

```
pipeline/m1_vocab.py        （新建）
```

## 2. 你只读、禁止修改

```
pipeline/common.py
assets/gcmd.json
docs/candidate-schema.md
db/schema.sql
```

## 3. 背景

8,009 条记录缺关键词。其中 STAC 源的 227 个去重关键词里，**185 个（81.5%）精确命中 GCMD**，
说明 STAC 用的是标准词表——这就给了我们对齐的锚点。

M1 的任务很简单：在 title + description 里找 GCMD 的词。**命中即视为受控词候选，得分 1.0。**
它是最可解释的一路，也是唯一"命中即受控"的一路，所以先做它、先让它端到端跑通。

## 4. 输入

```json
// assets/gcmd.json 摘录
{"count": 3783,
 "terms": [{"name": "SEA ICE", "level": "Term", "level_num": 3,
            "path": ["EARTH SCIENCE","CRYOSPHERE","SEA ICE"],
            "path_str": "EARTH SCIENCE > CRYOSPHERE > SEA ICE",
            "uuid": "..."}],
 "ambiguous_names": {"SNOW": 4, "ICE": 3, ...},   // 585 个同名多义
 "synonyms": [{"free": "sea-ice", "gcmd": "SEA ICE"}]}
```

## 5. 产出规格

```bash
python pipeline/m1_vocab.py --limit 50 --out output/m1.jsonl
python pipeline/m1_vocab.py --limit 200 --min-level 3 --out output/m1.jsonl
```

每行：

```json
{"record_id":"...","method":"M1","keyword":"SEA ICE","score":1.0,
 "evidence":{"matched_term":"SEA ICE","gcmd_level":"Term",
             "gcmd_path":"EARTH SCIENCE > CRYOSPHERE > SEA ICE",
             "field":"title","match_type":"exact","offset":12}}
```

### 两个必须处理的坑

**坑 1：长词优先。** `SEA ICE` 不能被 `ICE` 抢走。做法：候选词表按**长度降序**匹配，
命中后在原文对应区间打标记，已覆盖的区间不再接受更短的匹配。

**坑 2：同名多义。** GCMD 有 **585 个同名多义词**（同一个词出现在不同父路径下）。
`evidence.gcmd_path` 必须记下命中的那条路径，否则下游映射无法消歧。
不知道该选哪条时，取 `level_num` 最小（最靠上）的那条，并记 `"ambiguous": true`。

### 同义词

`gcmd.json` 的 `synonyms` 目前只有 9 条（GCMD 官方 CSV 不含同义词列）。
先接上，**不要自己扩充**——扩充是 A7 的任务。这是已声明的边界。

## 6. 验收标准

- [ ] `--limit 50` 跑通，退出码 0，输出行数 > 0
- [ ] 每行 `score` = 1.0（M1 是"命中即确定"）
- [ ] 每行 `evidence` 可被 `json.loads` 解析，含 6 个字段
- [ ] 构造一个测试：标题含 `SEA ICE CONCENTRATION`，结果里必须有 `SEA ICE`
      和 `ICE CONCENTRATION`，且不能只有 `ICE`
- [ ] 在 50 条 fixture 上报告：产出候选总数、平均每条的候选数、
      有候选的记录占比（贴真实输出）
- [ ] 不写数据库，只输出 JSONL

## 7. 禁止

- 不要只输出 Top-N（`candidates` 要存完整池子，截断在 merge 阶段做）
- 不要在这里做 GCMD 映射（`keyword` 存命中的原文/词表项，不做二次映射）
- 不要扩充同义词表
- 不要为了"提高召回"对短词（长度 < 3）做匹配，会大量误命中
- 不要引入需要下载模型的依赖

## 8. 审查

```
开工前：RG1
完成后：RG2（必须写清"三件需要人判断的事"，例如长词优先的实现方式、
             同义词边界、同名多义的取舍策略）
合并前：RG5
```

---

## 卡住时

```bash
python scripts/task.py check T-B2
```

若 `pipeline/common.py` 还没有，先做 `T-B1`（半天），不要自己复制一份 IO 代码。
