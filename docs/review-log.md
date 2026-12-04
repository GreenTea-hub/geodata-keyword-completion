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
| 2026-12-03 16:39 | T-A8 | RG2 | A | 3 个（audit-lexicon.json, audit-rules.md…） | `4bec1da323305b36` | **有条件通过** | 条件：词表外置为 assets/audit-lexicon.json（199 条），md 只留判定逻辑+人读镜像，代码读 JSON 不内联；已落实，并加 check_lexicon() 四条断言（词数/无重复/四类和/十词表）。同批处理：INSPIRE 补全至 34 条；CTD/ADCP/CASC 纳入 ORG 统一平台口径；GA 从 ORG 与 T3 两处移除（歧义）；GEO 保持单列不计入垃圾（口径已在 §3.7 与 §7 声明）。decision-log 新增 D9 记录该选择（新增条目，未改冻结项） |
| 2026-12-03 20:49 | T-A7 | RG2 | A | 5 个（build_mapping_v2.py, mapping_candidates.csv…） | `e8bc17a5711a1365` | **有条件通过** | 条件1已完成：138 条 manual 队列逐条复核，通过 82 / 否决 56（否决率 40.6%，集中在域错配22、地理专名14、限定词8、丢子类6、多值串4、机构名2），每条否决均写 note。否决率本身即结论：部分匹配规则精确率仅 59%，直接入库会让 56 条错映射静默流入 merge。覆盖率 12.4%→15.5%，距 43.5% 还差 750 词，理由与工作量入 D11。条件2/3（验收改键唯一、不追43.5%）已记 decision-log D11 与 mapping-rules §5.1 |
| 2026-12-03 21:00 | T-A7 | RG2 | A | 2 个（docs/decision-log.md, docs/mapping-rules.md） | `abe7565c1e6ff05b` | **通过** | 命名消歧：映射批次 B0-B3 改为 P0-P3（Pass 轮次），避免与任务卡 T-B1/T-B3（王文挺的骨架与 M1/M3）混淆。仅改批次标识符与一处交叉引用，未改 D11 的任何结论、阈值或数字；mapping-rules §4.3 补命名说明防后续 agent 误读。用户提问暴露此混淆，属文档可读性缺陷 |
| 2026-12-04 09:07 | T-A7 | RG3 | A | 3 个（decision-log.md, mapping-rules.md…） | `67478b927adf040b` | **有条件通过** | 条件=仅限口径订正，不得放宽映射标准。内容：① 分母换 B8 真实候选集（4792 词→4629 真主题词/115240 实例），覆盖率 15.5%→10.0%(词)/20.0%(实例)，15.5% 作废；② 新增 mapping-rules §3.5 本体粒度错配（11 个高频词 GCMD 全无对应）与 §4.4 43.5% 不可达证明（4165 未映射词里可映射仅 489，全做完上限 20.6%）；③ D11 修订（原 750 词/7-8h 作废）、D12 新增并选定方案①如实报上限；④ T-A7.md §6 验收标准去掉 43.5% 下限，改为双口径如实报告。流程如实记录：D12 由 A 单独决定，未经三人一致同意，事后群内补通知，王/邱有异议则按方案②重出数字。另发现 metrics.md §5.3 口径A≥70% 同样不可达（probe_50 实测 18.3%，口径B 86%），未纳入本次改动，建议单开 RG3 |
| 2026-12-03 15:00 | T-B2 | RG2 | B | 1 个（pipeline/m1_vocab.py） | `ac61a96f66afb844` | **通过** | 人工确认(2026-12-03)：①验收改为『SEA ICE 必须出现』——ICE CONCENTRATION 与 ICE 均不在 GCMD 词表（by_name 实测查无），字面验收不可达；②主口径用 nested（父子词都留），maximal 留作消融；③stac 0/1408 与 eu-dcat 7.4% 不作 M1 规则修补，留给 B7 仅标题策略单独报；④--limit 改为 seed=20261203 随机抽样，同 seed 两次逐行一致，50 条样本覆盖率由 80% 落到 34%（全量 43.1%，不再虚高）。实测全量 7163 条→8615 候选、score 全 1.0、唯一键重复 0、ambiguous 3263 行 |
| 2026-12-03 15:07 | T-B3 | RG2 | B | 1 个（pipeline/m3_stat.py） | `f6547c9abc4cc188` | **通过** | 人工确认(2026-12-03)：①接受当前精度（fixture 10 例中 5 例像样），不收紧阈值——M3 定位是兜底，误差由 merge 排序消化；②保留三条清理：同分变体去重、2 字符 token 当边界、长编号当边界；③语料用全库 17,233 条（含已有关键词记录）算 idf，输出只覆盖 7,163 条缺失记录，--limit 只抽目标记录。实测 46,992 候选、evidence 四字段 100%、tf 计数 336/336 一致、idf 反解 doc_freq 与真实计数 0 处不一致 |
| 2026-12-03 15:16 | T-B4 | RG2 | B | 1 个（pipeline/merge.py） | `46fc3d6feb81d6cf` | **通过** | 人工确认(2026-12-03)：①接受 candidates_mapped 的『当前视图』语义——schema 唯一键不含 run_id，与『每记录≤5行』叠加后无法按 run 追加历史；本次按记录清旧行再写，首次删 0 行、不碰其他记录，若要历史快照需 C 改唯一键（RG3）；②merge 保留 mapping 表为空时回落 assets/mapping.csv（只读，836 键），等 C 载入库后自动切换；③不加跨方法配额，先跑通 B5 看真实数字。实测 55,607 行输入→31,425 行入库、7,163 条、每记录≤5 行、重复键 0、methods 顺序全对、同 run_id 连跑两次指纹 036f87ca9d968b86 一致 |
| 2026-12-03 15:26 | T-B5 | RG2 | B | 1 个（output/probe_50.json） | `33260d57ea470848` | **通过** | 人工确认(2026-12-03)：①两个口径都报——by_stratum 保留 1.0/1.0 并在 coverage_by_method 里给出真实分层差异（M1 63.6% vs 10.7%，M3 两侧均 1.0），不把 by_stratum 改成 M1 口径；②50 条结果够 C 起步（221 行、50 条、≤5 行/条），C6 评测前如需全量由 B9 再跑；③output/ 的 gitignore 属 C（CODEOWNERS），本次不越界修改，probe_50.json 以 git add -f 入库，后续由 C 加白名单 !output/probe_50.json。实测三命令连跑两次探针除 generated_at 外逐字节一致，rows_sha256=64bc38a6…d0d115a |
| 2026-12-03 16:17 | T-B6 | RG2 | B | 2 个（docs/candidate-schema.md, pipeline/m2_similar.py） | `b6766ab27c2bb41c` | **通过** | 人工确认(2026-12-03)：①不加父子词去重——boundaries/oceans/transportation 三个 ISO 类目在 GCMD 是真术语，不拉黑，候选里残留 2,330 行(1.2%) Topic 级粗词，接受并留给 A8 审计；②support 已写入 evidence 成为第 6 字段，并同意走 RG3 改 merge 排序规则为 (-best_score, -support, keyword)；③黑名单先写死在 pipeline/m2_similar.py(39 条，逐条标注 annotation-guide §4/§5 出处)，是否挪到 assets/ 由 A 决定，B 不动 assets。实测：全量 7,163 条→190,398 候选、6,539 条有候选(91.3%)、黑名单挡 18,387 个(记录,词)、输出命中黑名单 0 行、evidence 六字段齐备、检索 39.8ms/条(P95 45.3)、200 条连跑两次逐行一致 |
| 2026-12-03 16:27 | T-B4 | RG3 | B | 3 个（candidate-schema.md, probe_50.json…） | `d55d9ed4343fa1d0` | **通过** | 契约变更(2026-12-03)：candidate-schema 第4节 merge 排序由 (-best_score, keyword) 改为 (-best_score, method_rank, -support, keyword)。发起人 B，项目推进人 @wwt1733 已确认方案③；按三人一致原则仍需 A/C 在 PR 上复核，未获确认前不合入 main。依据：三路最高分常并列 1.0，旧口径 Top-5 实由字母序决定。同一 246,005 行输入实测三档：旧 17.8% mapped/含M1记录 2,644；纯 support 12.7%/1,631（support 仅 M2 提供，跨方法比较等于 M2 必胜，已否决）；method_rank(M1<M2<M3<M4)+support 24.0%/3,087（M1 覆盖记录 100% 保留）。method_rank 依据 annotation-guide 第6节受控词优先，属 decision-log 意义的手工权重，需 A 补记 decision-log |
| 2026-12-03 16:31 | T-B4 | RG2 | B | 4 个（candidate-schema.md, review-log.md…） | `d55d9ed4343fa1d0` | **通过** | 人工确认(2026-12-03)：①探针替换为三路（M1+M2+M3）——M2 已交付，端到端应含它；与 B5 原两路口径不再严格可比，旧数字保留在 git 历史；②开 issue 提醒 C 在 scripts/review_gate.py 的 PROTECTED 清单补 docs/candidate-schema.md（AGENTS 列为 8 个冻结契约之一，当前工具未覆盖）；③不加每记录 M1 配额，552 条记录 Top-5 全为 M1 可接受（均为受控词）。实测：三档口径同一 246,005 行输入 priority 24.0% mapped、含M1记录 3,087（100% 保留）；50 条端到端 1,849→247 行、mapped 44(17.8%)、重复键0、methods乱序0、连跑两次探针逐字节一致 rows_sha256=6e548cdf4770e922 |
| 2026-12-03 16:46 | T-B7 | RG3 | B | 4 个（candidate-schema.md, probe_50.json…） | `9549beac1038b847` | **通过** | 契约变更(2026-12-03)：candidate-schema 第4节新增『仅标题层(3,666 条, has_description=0)候选来源』规则，merge 默认 --title-only-policy=m1_if_hit。发起人 B，@wwt1733 选定方案[2]。授权跨卡修改 merge.py（B7 卡原写『pipeline/ 下其他脚本只读』，故走本闸门而非绕过）。三档实测同一 246,005 行输入：keep 33,507 行/7,163 记录/24.0% mapped；m1_if_hit 31,308 行/7,163/25.1%；m1_only 18,368 行/4,118/39.2% 但 3,045 条记录零候选、召回上限降至 57.5%。选 m1_if_hit：既消掉该层有 M1 的 621 条被 M2 淹没，又不让无 M1 的 3,045 条清零。该层 record_id 可由 records 表复算，不改 schema |
| 2026-12-03 16:51 | T-B7 | RG2 | B | 5 个（candidate-schema.md, review-log.md…） | `6b1505139b04deb6` | **通过** | 人工确认(2026-12-03)：①人工复核修正结论写进报告 sample_review——seed=7 抽 10 条，ok 8 / partial 2（ISLANDS、PLATEAU 均为地理区域，规范允许标但应排后）/ wrong 0，并注明加泛词表前同法抽检出现过 SOURCE、PARK 误匹配；②combined 阈值仍按卡的 ≥2 不改（PRIOR 占比 88%，等价 class_prior，chosen 由代码判定为 m1_only）；③泛词表扩充口子已记入报告 generic_terms 并拟追加至 issue #9。实测：title_only m1_only 876 行/602 条、offset 876/876、与 M1 差集恰为 34 行（泛词表挡掉的）；merge 默认 m1_if_hit 全量 31,308 行/7,163 记录/25.1% mapped；50 条端到端 235 行、探针连跑两次 rows_sha256=6cc2040b 一致 |
| 2026-12-03 17:01 | T-B8 | RG2 | B | 2 个（output/candidate_vocab.csv, pipeline/export_vocab.py） | `4ccc31e8cba4d746` | **通过** | 人工确认(2026-12-03)：①交付版为 Top-5 子集（5,762 行），PR 里标注为『超出卡规格的增强』并给出全量版命令（不带 flag 为 15,671 行）；②output/candidate_vocab.csv 与 probe_50.json 一并并入给 C 的 .gitignore 白名单请求；③文件名沿用 candidate_vocab.csv 不改名，内容差异写在文档与 PR 里。实测：15,671 freq>=3 词中留 5,762 行（4,786 归一词），剔除 9,909；待 A 处理 4,880 行；未导出的 3,655 个 Top-5 词仅占 12.1% 槽位；连跑两次字节一致 668,354 bytes |
| 2026-12-03 21:00 | T-C4 | RG2 | C | 2 个（service/app.py, service/templates/annotate.html） | `824edbe7789e5f21` | **通过** | agent 自查 26 项验收全过；用户 2026-12-03 授权代行，非人工审查，RG5 仍需他人复核 |
| 2026-12-03 21:00 | T-C5 | RG2 | C | 1 个（eval/baseline.py） | `366c9f669b156358` | **通过** | agent 自查：300/7163 两档实跑、两次结果逐字节一致、切词与 m3_stat.py 对拍 80 条 0 差异；用户 2026-12-03 授权代行，非人工审查，RG5 仍需他人复核 |
| 2026-12-04 09:23 | ISSUE-9,12 | RG2 | C | 2 个（.gitignore, scripts/review_gate.py） | `0938f4a0075275ce` | **通过** | agent 自查代行（用户授权）：8 个冻结契约全覆盖、白名单只放行 probe_50.json 与 candidate_vocab.csv，其余 output 仍忽略；非人工审查，RG5 待他人复核 |
| 2026-12-04 09:40 | T-C9 | RG2 | C | 6 个（.gitignore, audit.py…） | `edc31949b5dae172` | **通过** | agent 自查代行（用户授权）：自检 31 项全过，全量口径与 A8 §7.1 逐项对齐（114160/32676/9960/401/六类分布全等），300 条两次运行逐字节一致；非人工审查，RG4/RG5 待 A 复核 |
| 2026-12-04 09:41 | T-C9 | RG2 | C | 1 个（eval/audit.py） | `9f5034d599ec16f7` | **通过** | 补丁：--rules 参数对齐任务卡第 5 节命令行；实跑同一命令，audit_stats.csv 与上一版逐字节相同（无逻辑变更）；非人工审查 |
| 2026-12-04 16:45 | T-S1-TOOL | RG2 | C | 1 个（scripts/export_labels.py） | `2d6081eedddb4136` | **通过** | agent 自查：临时库造 3 条标注（含 1 条越界）验证只导出本队列、格式照 T-S1 §5、缺行会告警；非人工审查 |
| 2026-12-04 17:25 | T-C4 | RG2 | C | 1 个（service/templates/annotate.html） | `c7b73430f8a4d13b` | **通过** | 补丁：修 busy 锁导致提交后不前进；空词+note 放行；新增上一条（回填+覆盖需 note）；换人清栈、计数器同步、重编辑累加耗时、重复词去重。浏览器实测提交后同秒 GET /next，回退回填正确；node --check 通过。非人工审查 |
