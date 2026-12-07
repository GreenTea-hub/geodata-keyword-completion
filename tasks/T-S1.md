<!--
task: T-S1
owner: S
day: D4-D6
title: 标注 300 条（每人 200 条，轮转双标）
need:
  - service/app.py | T-C4 | 标注界面
  - docs/annotation-guide.md | T-A4 | 标注规范
  - data/sample_300.csv | T-C2 | 抽样清单
out:
  - output/labels_xjh.csv
  - output/labels_wwt.csv
  - output/labels_qrf.csv
-->

# T-S1｜标注 300 条

**角色**：三人共同　**日期**：D4–D6　**前置**：等 `T-C4` 的标注工具

---

## 1. 谁能修改

```
output/labels_xjh.csv     ← 只有谢嘉辉
output/labels_wwt.csv     ← 只有王文挺
output/labels_qrf.csv     ← 只有邱润峰
```

**每个人只能写自己那份。** 不要替别人标，也不要"帮他改一下"。

## 2. 禁止修改

```
data/sample_300.csv        ← 抽样清单，改了金标就不可复现
docs/annotation-guide.md   ← 规范，有意见走 RG3
derived/kw.sqlite 的 records / candidates 表
```

## 3. 背景

300 条是金标，金标决定所有 F1 和 Kappa。**这一步是纯人工，AI 不能代劳。**

分工（见 `data/sample_300.csv` 的 `annotators` 列）：

| 区间 | 标注人 | 条数 |
|---|---|---|
| seq 1–100 | XJH + WWT | 各 100 |
| seq 101–200 | WWT + QRF | 各 100 |
| seq 201–300 | XJH + QRF | 各 100 |

每人共 **200 条**。

## 4. 输入

- `docs/annotation-guide.md`：**先读完再标第一条**。特别是第 4 节（什么算相关）、
  第 5 节（粒度准则）、第 7 节（预裁定规则）
- `python service/app.py` 启动后打开 `http://127.0.0.1:5000`

## 5. 产出规格

每人交一份 `output/labels_<角色>.csv`：

```
record_id,label_json,seconds,ts
pangaea_xxx,"{""v"":1,""keywords"":[""SEA ICE"",""ICE THICKNESS""],""free_keywords"":[],""note"":""""}",143,2026-12-05T10:11:00
```

`label_json` 结构（严格照规范第 2 节）：

```json
{"v": 1,
 "keywords": ["SEA ICE", "ICE THICKNESS"],
 "free_keywords": [],
 "note": ""}
```

## 6. 三条纪律（破坏任何一条，Kappa 作废）

1. **各自标完落库之后才允许讨论。**
   标到一半在群里问"这条你标了啥"，会让两人趋同，Kappa 变成虚假的高分。

2. **第一轮不看候选建议。** 界面的 `suggestions` 默认是空的，
   不要用 `?suggest=1` 打开。

3. **提交后不改。** 发现标错不要悄悄改，在 `note` 里写"原标注有误：xxx"，保留痕迹。

## 7. 验收标准

- [ ] 三份 CSV 都存在，各 200 行
- [ ] 合起来覆盖 300 个不同的 `record_id`，每人恰好 200 条
- [ ] 每条记录恰好被**两个人**标过（`GROUP BY record_id HAVING COUNT(*)=2`）
- [ ] 抽查 20 行：`keywords` 全大写、1–8 个（12-07 起下限由 3 改为 1，见 D14）、没有 `EARTH SCIENCE`
- [ ] `note` 为空的记录占多数（说明大部分不需要特别说明）
- [ ] 每人的平均标注耗时记录在 PR 里（用于分析标注成本）

## 8. 禁止

- 不要用 AI 预标注后再"审核"（那 Kappa 就变成 human-AI 一致性，与本设计不符）
- 不要互相看对方的 CSV
- 不要修改 `data/sample_300.csv`
- 不要为了让 Kappa 好看而回头统一答案

## 9. 审查

```
开工前：RG1（确认你只改自己那份 CSV）
完成后：RG2（三个人一起看：数量、覆盖、格式）
合并前：RG5
```

---

## 卡住时

`service/app.py` 未就绪 → **不要等**。用 CSV 分三份手工标也能进行：

```bash
python -c "
import csv, json, sqlite3
c = sqlite3.connect('derived/kw.sqlite')
rows = [r for r in csv.DictReader(open('data/sample_300.csv', encoding='utf-8-sig'))]
mine = [r for r in rows if 'XJH' in r['annotators']]
for r in mine[:5]:
    t = c.execute('select title, description from records where record_id=?', (r['record_id'],)).fetchone()
    print(r['seq'], t[0][:80])
"
```

但要先 `block` 告诉 C「标注已手工启动，工具好了再切」，避免他以为你在等他。
