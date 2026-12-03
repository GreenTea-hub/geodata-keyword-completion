<!--
task: T-B5
owner: B
day: D3
title: 端到端跑通（G2 门禁）
need:
  - pipeline/merge.py | T-B4 | 合并与入库
out:
  - output/probe_50.json
-->

# T-B5｜端到端跑通（G2 门禁）

**角色**：B　**日期**：D3　**前置**：`T-B4`

---

## 1. 你可以修改

```
output/probe_50.json        （新建）
```

## 2. 你只读、禁止修改

```
pipeline/ 下的所有脚本
db/schema.sql
```

## 3. 背景

G2 是五个门禁里的第二个：**"跑通"和"没跑通"的分界**。

它的意义不在于数字好看，而在于：C 从 D4 开始要写评测脚本，
他需要一个**非空的 `candidates_mapped` 表**才能动工。你这里不通，整条关键路径停摆。

所以本卡的目标是"能用"，不是"好用"。数字难看是正常的、也是预期的。

## 4. 输入

`pipeline/m1_vocab.py`、`pipeline/m3_stat.py`、`pipeline/merge.py` 三个脚本，
以及 `derived/kw.sqlite`。

## 5. 产出规格

一条命令跑完 50 条：

```bash
python pipeline/m1_vocab.py --limit 50 --out output/m1.jsonl
python pipeline/m3_stat.py  --limit 50 --out output/m3.jsonl
python pipeline/merge.py --inputs output/m1.jsonl output/m3.jsonl \
                         --db derived/kw.sqlite --topn 5
```

然后导出探针报告 `output/probe_50.json`：

```json
{
  "n_records": 50,
  "n_with_candidates": 43,
  "coverage": 0.86,
  "avg_candidates_per_record": 2.7,
  "n_mapped": 61,
  "mapped_rate": 0.45,
  "by_method": {"M1": 88, "M3": 106},
  "by_stratum": {"has_desc": 0.91, "title_only": 0.42},
  "reproducible": true
}
```

`by_stratum` 是给错误分析用的：**有描述 vs 仅标题的覆盖率差别**，
这个差别是全项目最重要的发现之一（主口径 7,163 条里有 3,666 条仅标题）。

## 6. 验收标准（这就是 G2 的通过条件）

- [ ] 三条命令能连着跑完，无报错
- [ ] `candidates_mapped` 表有数据，`SELECT COUNT(*) > 0`
- [ ] `probe_50.json` 六项指标齐全，且 `n_with_candidates` > 0
- [ ] **连跑两次 `probe_50.json` 内容一致**（去掉时间戳字段后逐字节比对）
- [ ] `by_stratum` 里 `title_only` 的覆盖率明显低于 `has_desc`
      （如果一样高，说明你哪里算错了——仅标题的覆盖率天然更低）
- [ ] 在 PR 里贴完整的探针报告 JSON

## 7. 禁止

- 不要为了让覆盖率好看而调整阈值/参数并只报调过的结果
- 不要在探针里用全量 7,163 条（那要几分钟，G2 只需要 50 条）
- 不要跳过 `by_stratum`（后面 C8 的错误分析依赖这个视角）
- 不要自己写评测代码（那是 C 的事，你只报覆盖率这类描述性统计）

## 8. 审查

```
开工前：RG1
完成后：RG2（这是 G2 门禁，A 或 C 必须看探针报告再放行）
合并前：RG5
```

---

## 卡住时

```bash
python scripts/task.py check T-B5
```

merge 报「表不存在」→ 说明 `derived/kw.sqlite` 没建：

```bash
python scripts/fetch_data.py && python db/snapshot.py
```

这个不属于"等队友"，是你本地环境没准备好，自己解决。
