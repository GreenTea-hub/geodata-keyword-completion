# 阻塞记录

> 由 `scripts/task.py block` 自动追加。解决后在对应行末标 `✅ 已解除`。
>
> 一条阻塞记录意味着「有个人在等另一个人」。堆积超过 2 条就要在例会上问：
> 是不是前置任务拆得太大？

| 时间 | 任务 | 卡在哪 | 需要谁 | 给队友的消息 |
|---|---|---|---|---|
| 2026-12-04 09:27 | T-A9 | `audit_stats.csv` 未交付；`audit-rules.md` 已完成但 PR 未合并 | **T-C9（邱润峰）**；T-A8 待合并 | 见下方 |

**T-A9 的实际阻塞说明（人工修正，覆盖上面工具生成的通知）**

工具按「第一个缺失项」判定收件人，因此把通知发给了 A（我自己）——因为
`docs/audit-rules.md` 属 T-A8（A 的任务）。这条通知是无效的。真实情况：

- `docs/audit-rules.md` + `assets/audit-lexicon.json`：**已完成**，在 `feat/a8-audit-rules`
  分支上，只差 PR 合并。**不需要重做，只需要合并。**
- `output/audit_stats.csv`：**未交付**，属 T-C9（C）。A9 的「按源 / 按学科拆分」缺这一项。

→ **真正要等的人是 C（邱润峰 @Krinph），要等的是 T-C9。**

工具 bug 已记录：`scripts/task.py::cmd_block` 取 `missing[0]` 的 owner，
当第一项是自己的前置任务时会生成「找自己」的通知。应改为按 owner 分组，
或优先选非本人的缺失项。属 C 的目录，请 C 修（见 issue）。
| 2026-12-11 18:34 | T-C11 | 等 T-C10 的 output/ablation.csv；candidates 表0行且 m1/m2/m3_full.jsonl 不在仓库，C10 脚本已就绪但无候选数据可跑 | T-C10 | 见下方「T-C11 的阻塞消息」 |
