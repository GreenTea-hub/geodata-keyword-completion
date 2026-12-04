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
| 2026-12-03 10:02 | T-C12 | RG2 | C | 9 个（post-checkout, .gitignore…） | `b8234d47492480f4` | **通过** | 数据包改为 zip 随仓库分发（96MB 中 54MB flat/ 与 DB 重复，剔除后 zip 仅 8.6MB，重打包字节一致）。fetch_data.py 解压+SHA256 双校验、幂等 0.5s、支持 --url 备用路径；pack_data.py 可复现重打包；post-checkout 钩子缺数据自动补；snapshot.py --src 默认 data/geodata-teaching。共管文件 AGENTS/CONTRIBUTING 仅补数据分发说明与禁止条目，未改规则 |
| 2026-12-03 10:03 | T-C12 | RG2 | C | 2 个（docs/review-log.md, scripts/review_gate.py） | `010ec6ed3a13fbe5` | **通过** | 补丁：verdict 追加的 review-log 行此前无法通过自身闸门（审批指纹必然不包含它），导致每次审查记录都滞留在工作区。已在 check 中与 content_hash 保持一致地排除该文件。实测：记录完可直接提交 |
| 2026-12-03 10:31 | T-C13 | RG2 | C | 34 个（CODEOWNERS, AGENTS.md…） | `02708d9062b81cc6` | **通过** | 新增 27 张任务卡（A4/B11/C10/S2）+ task.py（list/check/block）+ tasks/README.md 依赖图 + docs/blockers.md。实测 list 输出 4 可开工 23 阻塞，与真实依赖一致；check/block 端到端可用。修了三个自测发现的 bug：need 行无冒号被跳过、角色码提取错误、提示语句 join 为空。共管文件 AGENTS/CONTRIBUTING 仅补 task.py 用法与停手规则 |
| 2026-12-03 14:53 | T-B1 | RG2 | B | 1 个（pipeline/common.py） | `802258d3ae6f230e` | **通过** | 人工确认(2026-12-03)：①iter_records 用 record_id 字典序，开发期足够；②--selftest 不写 runs 表（_new_run_id register=False），实测 runs 行数 0；③norm_text 在 metrics 4.2 之后补一次空白压缩，'sea ice .' -> 'sea ice'，此条与 4.2 逐字实现有偏差，需 A 确认后回写 metrics 并同步 eval 口径（已提请 RG3）。实测 20000/17233 条、fixture 回落 50/44、6 个签名齐备 |
| 2026-12-03 20:49 | T-A7 | RG2 | A | 5 个（build_mapping_v2.py, mapping_candidates.csv…） | `e8bc17a5711a1365` | **有条件通过** | 条件1已完成：138 条 manual 队列逐条复核，通过 82 / 否决 56（否决率 40.6%，集中在域错配22、地理专名14、限定词8、丢子类6、多值串4、机构名2），每条否决均写 note。否决率本身即结论：部分匹配规则精确率仅 59%，直接入库会让 56 条错映射静默流入 merge。覆盖率 12.4%→15.5%，距 43.5% 还差 750 词，理由与工作量入 D11。条件2/3（验收改键唯一、不追43.5%）已记 decision-log D11 与 mapping-rules §5.1 |
| 2026-12-03 21:00 | T-A7 | RG2 | A | 2 个（docs/decision-log.md, docs/mapping-rules.md） | `abe7565c1e6ff05b` | **通过** | 命名消歧：映射批次 B0-B3 改为 P0-P3（Pass 轮次），避免与任务卡 T-B1/T-B3（王文挺的骨架与 M1/M3）混淆。仅改批次标识符与一处交叉引用，未改 D11 的任何结论、阈值或数字；mapping-rules §4.3 补命名说明防后续 agent 误读。用户提问暴露此混淆，属文档可读性缺陷 |
| 2026-12-04 09:07 | T-A7 | RG3 | A | 3 个（decision-log.md, mapping-rules.md…） | `67478b927adf040b` | **有条件通过** | 条件=仅限口径订正，不得放宽映射标准。内容：① 分母换 B8 真实候选集（4792 词→4629 真主题词/115240 实例），覆盖率 15.5%→10.0%(词)/20.0%(实例)，15.5% 作废；② 新增 mapping-rules §3.5 本体粒度错配（11 个高频词 GCMD 全无对应）与 §4.4 43.5% 不可达证明（4165 未映射词里可映射仅 489，全做完上限 20.6%）；③ D11 修订（原 750 词/7-8h 作废）、D12 新增并选定方案①如实报上限；④ T-A7.md §6 验收标准去掉 43.5% 下限，改为双口径如实报告。流程如实记录：D12 由 A 单独决定，未经三人一致同意，事后群内补通知，王/邱有异议则按方案②重出数字。另发现 metrics.md §5.3 口径A≥70% 同样不可达（probe_50 实测 18.3%，口径B 86%），未纳入本次改动，建议单开 RG3 |
