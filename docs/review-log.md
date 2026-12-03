# 人工审查记录

> 本文件是《AI 使用记录》的核心证据：每一次闸门都**有人**做出判断。
> 由 `scripts/review_gate.py verdict` 自动追加。**不要手改历史行**——
> 审查记录被篡改，这门课的 15%（AI 使用规范）直接归零。

## 怎么用

```bash
# 1. agent 改完代码，生成审查事实（含真实 diff、越界检查、改动指纹）
python scripts/review_gate.py open --task T-B2 --gate RG2

# 2. agent 按 AGENTS.md 第 5 节格式输出审查框，停下等人

# 3. 人看完，记录结论（交互式，会问 通过/打回/有条件通过）
python scripts/review_gate.py verdict --task T-B2 --gate RG2

# 4. 提交时 hook 自动校验：没审查、被打回、或审查后代码又改了，都会被拦
git commit -m "..."
```

## 记录表

| 时间 | 任务 | 闸门 | 角色 | 改动文件 | 指纹 | 结论 | 原因/条件 |
|---|---|---|---|---|---|---|---|
| 2026-12-03 09:36 | T-C1 | RG2 | C | 28 个（pre-commit, CODEOWNERS…） | `ae67027ed97b48b8` | **通过** | D1 契约冻结：10 表 2 视图对齐设计说明 3.1，新增 meta/runs/sample_list 三表已记 decision-log D7；GCMD 25.3 实测 3783 行/2775 去重词；快照 20000 行可重建；资产重跑逐字节一致 |
| 2026-12-03 09:38 | T-C1 | RG2 | C | 4 个（.gitattributes, pre-commit…） | `1ffe77710c903a3b` | **通过** | 复查：实测发现 CRLF 使 pre-commit 静默失效（钩子打印拦截提示但提交仍成功）。已加 .gitattributes 强制 LF、钩子改用 exec 传递退出码、修正 open 截断 bug。实测未审查提交被拦、放行路径正常 |
| 2026-12-03 09:43 | T-C13 | RG2 | C | 7 个（CODEOWNERS, AGENTS.md…） | `c225f0fb4f48e1cf` | **通过** | 替换 CODEOWNERS 占位为真实账号：GreenTea-hub/wwt1733/Krinph；同步 README 角色表与 roles 文档；补 .gitattributes/.gitignore 归属。另修 review_gate 契约保护名录重复输出的小 bug。共同文件 AGENTS.md 的改动仅为加入账号与 PR 规则说明 |
| 2026-12-03 09:53 | T-C13 | RG2 | C | 5 个（CODEOWNERS, pull_request_template.md…） | `706a77c47f002a25` | **通过** | 新增 CONTRIBUTING.md（人向流程页）与 PR 模板；CODEOWNERS 增补 CONTRIBUTING.md 共管、.gitattributes/.gitignore 归属；review_gate.py 所有权表补 CONTRIBUTING.md。首次误标 T-A6 被越界检查拦下（改的是 C 的 .github 与 README），已改为 T-C13 |
