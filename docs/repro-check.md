# 复现自查与实测记录（T-C13）

答辩前仓库整理：证明"别人拿到仓库能跑通、能逐字节核对数字"。
本次在**全新 clone + 全新 venv** 从零跑通，全部数字为实测，不是估计。

## 环境

- **OS**：Windows 11（10.0.26300）
- **Python**：3.13.14
- **是否全新 venv**：是。`python -m venv tc13_venv` 新建，`pip install -r requirements.txt`
  安装依赖（scikit-learn 1.10.0 / pandas 2.3.3 / jieba 0.42.1 / numpy 2.5.5 / flask 3.1.3）。
- **clone 来源**：本地仓库全新 `git clone`（HEAD = `90f945d`，含 D24 的 `run_all.py`），
  复制入本次 T-C13 的三个交付改动（README.md / .gitignore / baseline0-1.csv）后实测。
- **从 clone 到跑完的总耗时**：**163s（2m43s）**；脚本内计时表合计 2m43.1s
  （env 1.6 + fetch 0.5 + snapshot 0.6 + m1 1.4 + m3 7.4 + m2 144.0 + merge 3.6 +
  baseline0 0.2 + baseline1 2.0 + evaluate 0.5 + ablation 0.7 + error 0.4 + finalize 0.2）。
  m2 全量相近词召回占 88%，是耗时大头。

## 逐步验证

| 步骤 | 命令 | 结果 | 耗时 |
|---|---|---|---|
| 建全新 venv + 装依赖 | `python -m venv .venv && pip install -r requirements.txt` | ✅ 全部 import 通过 | 80s |
| 全新 clone | `git clone <repo> test_clone` | ✅ HEAD `90f945d` | 2s |
| 解压数据 | `python scripts/fetch_data.py`（run_all 内） | ✅ data 43.2MB，SHA256 校验通过 | 0.5s |
| 建库 | `python db/snapshot.py`（run_all 内） | ✅ 20000 行 / sample 300 条 | 0.6s |
| 流水线 m1 | `python pipeline/m1_vocab.py --out output/m1_full.jsonl` | ✅ 7163 条 → 8615 候选 | 1.4s |
| 流水线 m3 | `python pipeline/m3_stat.py --out output/m3_full.jsonl` | ✅ 7163 条 → 46992 候选 | 7.4s |
| 流水线 m2 | `python pipeline/m2_similar.py --only-missing --out output/m2_full.jsonl` | ✅ 190398 候选 / 6539 条有候选 | 2m24.0s |
| 合并 | `python pipeline/run_full.py --mapping assets/mapping.csv --topn 5 --title-only-policy m1_if_hit --sort priority --out output/results_full.csv` | ✅ 7163/7163，与主方案 sha256 一致 | 3.6s |
| 基线 b0 | `python eval/baseline.py --mode b0 --limit 300 --out output/baseline0.csv` | ✅ 300 行，全空 | 0.2s |
| 基线 b1 | `python eval/baseline.py --mode b1 --limit 300 --out output/baseline1.csv` | ✅ 300 行，F1=0.0414 | 2.0s |
| 重算评测 | `python eval/evaluate.py ... --out output/metrics_main_recomputed.json` | ✅ 不覆盖冻结终稿 | 0.5s |
| 四项校验 | run_all 内 `verify_recompute()` | ✅ 四项逐字段一致 | — |
| 消融 | `python eval/ablation.py` | ✅ 5 行（full/-M1/-M2/-M3/+M4） | 0.7s |
| 错误分析 | `python eval/error_analysis.py` | ✅ 22 行 | 0.4s |
| 定稿 | `python eval/finalize.py` | ✅ metrics.json + metrics_final.json 同份 | 0.2s |
| **全流程** | `python run_all.py` | ✅ **exit 0，四项一致** | **2m43.1s** |

**四项逐字段核对**（冻结值 vs 全新 clone 重算值）：

```
main.micro_f1            0.225122  /  0.225122  一致
baseline1.micro_f1       0.041379  /  0.041379  一致
delta_vs_b1.delta        0.183743  /  0.183743  一致
delta_vs_b1.ci95         [0.135642, 0.235493]  /  [0.135642, 0.235493]  一致
```

**一致性结论**：全新 clone 产出的 `output/metrics_final.json` 与 main 分支冻结版逐字段比对，
只有 `git_commit`（生成时的 HEAD，天然不同）与 `generated_at`（生成时间）两处动态字段不同，
其余全一致。

## 仓库体积

| 项 | 大小 | 是否应入库 |
|---|---|---|
| .git | 14M | — （门槛 30MB，余量充足） |
| data/_archive/geodata-teaching-v1.0.zip | 8.3M | ✅ 应（README 靠它 fetch） |
| output/results_ab_full.csv | 2.1M | ✅ 应（D23 / C10 消融复现） |
| output/results_ab_noM1.csv | 2.3M | ✅ 应（同上） |
| output/results_ab_noM2.csv | 1.6M | ✅ 应（同上） |
| output/results_ab_noM3.csv | 2.1M | ✅ 应（同上） |
| output/results_full.csv | 2.1M | ✅ 应（主方案预测，C6 消费） |
| output/baseline0.csv | 8.2KB | ✅ 应（本次新增白名单，逐字节核对基准） |
| output/baseline1.csv | 67KB | ✅ 应（同上） |
| derived/ | 0（已忽略，由 snapshot 重建） | ❌ 不应 |
| output/ 其余中间产物 | 已忽略（白名单除外） | ❌ 不应 |
| .venv/ | 已忽略 | ❌ 不应 |
| .review/ | 已忽略 | ❌ 不应 |

`git ls-files | grep -E "\.db$|derived/|\.pyc$|\.venv|\.review"` 输出为空——无误跟踪的
派生库 / 数据库 / 缓存 / 审查状态文件。

## 发现的问题与处理

1. **baseline0/1.csv 此前未入库 → 已加白名单并提交**（本次唯一实质性改动）。
   后果：任何人拿报告里的 baseline1=0.0414 都无法逐字节核对，B11 当时只能靠"逐位吻合"
   反推口径（`--limit 300` / 300 条金标语料）。本次在 `.gitignore` 追加
   `!output/baseline0.csv` / `!output/baseline1.csv`，按 D24 口径
   （`--limit 300`，**不是** `--scope main`，后者得 0.0331）重新生成并直接 `git add`
   （未用 `-f`），`git check-ignore` 无忽略命中。重算验证 baseline1 F1=0.0414、
   delta=0.183743 / CI[0.135642,0.235493]，与冻结终稿逐位一致。
2. **`output/metrics_main_recomputed.json` 会由一键链反复写入** → 保持忽略
   （`output/*` 默认忽略，已确认 `git check-ignore -v` 命中），不是入库产物，
   避免每次跑出无尽差异。
3. **README 四处过时**（T-C13 修正）：契约①表数 10→11、`mapping.csv` 1,362→987 行、
   `roles/{A,B,C}.md`→实际文件名、`pipeline/service/eval` 的"（待实现）"删除。
4. **依赖版本带来数字漂移风险**：baseline1 数字对 `--limit/--scope` 参数敏感（sample 0.0414
   vs main 0.0331），D24 已定稿 `--limit 300`。`requirements.txt` 中 scikit-learn 为
   `>=1.3,<2.0`，未锁死小版本——本次换机装到 1.10.0，四项校验仍一致；是否锁版本留给 A 决策
   （不在本卡边界）。
