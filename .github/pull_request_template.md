<!--
标题格式：<类型>(<范围>): <一句话>
  类型：feat / fix / docs / eval / chore
  范围：m1 / m2 / m3 / merge / schema / flask / eval / docs
例：feat(m1): 词表匹配首版，50 条样例产出 137 候选
-->

## 任务编号

<!-- 对应 tasks/ 下的任务卡，如 T-B2 -->

## 输入

<!-- 依赖了谁的哪个产出，确认已在 main 上 -->

- [ ] `assets/gcmd.json`
- [ ] `data/fixture_50.json`

## 改了什么

<!-- 一句话。如果超过三句，说明这个 PR 应该拆开 -->

## 跑了什么 / 数字是多少

<!-- 必须贴真实输出。没有这一段，PR 直接关闭。 -->

```
$ python pipeline/m1_vocab.py --limit 50
...
```

## 没做什么 / 已知问题

<!-- 边界声明。写清这次故意没做的事，避免 reviewer 反复问 -->

## 自查

- [ ] 只改了自己角色目录下的文件（看 Files changed）
- [ ] 没有修改 `db/schema.sql` / `docs/metrics.md` / `assets/mapping.csv`
- [ ] 审查已通过，`docs/review-log.md` 里有这次的记录
- [ ] 指标用的是 `docs/metrics.md` 里的定义，没有自创

## Reviewer 请重点看

<!-- 主动指出你最不确定的地方，这比藏着更能拿到有价值的 review -->
