# 协作指南（人看这一页）

> 三份文档分工，别搞混：
>
> | 文档 | 给谁看 | 讲什么 |
> |---|---|---|
> | **CONTRIBUTING.md**（本页） | **人** | 每天怎么干、PR 怎么走、卡住了怎么办 |
> | `AGENTS.md` | **agent** | 行为约束、禁止清单、审查框格式 |
> | `docs/review-gates.md` | 人 + agent | 五个闸门的细则与理由 |
>
> 人不需要读完 `AGENTS.md`，但要知道它管着 agent 的什么事。

---

## 1. 第一次上手（5 分钟）

```bash
git clone https://github.com/GreenTea-hub/geodata-keyword-completion.git
cd geodata-keyword-completion

# 关键一步：开钩子（不做这步，本地永远不会拦，数据也不会自动补）
git config core.hooksPath .githooks
chmod +x .githooks/pre-commit .githooks/post-checkout

# 装依赖
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 解压数据包（8.6MB zip -> 43MB db，约 1 秒，自带 SHA256 校验）
python scripts/fetch_data.py

# 建派生库
python db/snapshot.py
```

数据包以 zip 形式随仓库分发（`data/_archive/`），不直接提交 43MB 的 db——
解压后 43MB 的文件进 Git 历史，每个 clone 都要拖一遍，没必要。

开了 `post-checkout` 钩子之后，每次切分支或 pull 发现数据缺失会自动补上，
正常情况下你只需要在上面跑那一次。

验证四件事都对：

```bash
# 1. 数据包是否解压 + 校验通过
python scripts/fetch_data.py --check
# 期望 [ok] 数据已就绪 ... 43.2MB

# 2. 钩子是否生效（应该打印拦截信息并让 commit 失败）
echo x >> README.md && git commit -am "test" ; git checkout -- README.md

# 3. 快照是否建对
python -c "import sqlite3;c=sqlite3.connect('derived/kw.sqlite');print(c.execute('select count(*) from records').fetchone())"
# 期望 (20000,)

# 4. 待标注队列是否就绪
python -c "import sqlite3;c=sqlite3.connect('derived/kw.sqlite');print(c.execute('select count(*) from v_pending').fetchone())"
# 期望 (300,)
```

---

## 2. 每天怎么干（五步，别跳）

```
① 认领任务卡         tasks/T-B2.md（27 张卡，见 tasks/README.md）
        ↓
② 查依赖（必做）      python scripts/task.py check T-B2
        ↓
③ agent 开工 + 自检    RG1 确认范围 → 在 fixture 50 条上跑通
        ↓
④ 人工审查 RG2        review_gate.py open → 看 diff → verdict
        ↓
⑤ 推分支 + 开 PR      ← 这一步之后就别再动代码了
```

### 具体命令

```bash
# ① 看今天能干什么（按日排序，标出可开工/阻塞/完成）
python scripts/task.py list
python scripts/task.py list --owner B -v     # 只看 B 的，连缺什么一起看

# ② 查这张卡的输入齐了没
python scripts/task.py check T-B2

# ③ 把任务卡丢给 agent，让它先复述（RG1），确认后再开工
#    卡在 tasks/T-B2.md，八节结构，agent 直接读

# ④ 生成审查事实（自动带 diff、越界检查、改动指纹）
python scripts/review_gate.py open --task T-B2 --gate RG2
#    看三件事：改了哪些文件 / 有没有越界 / 有没有动契约文件
#    agent 必须按 AGENTS.md 第 5 节的框输出"跑了什么"+"三件待判断的事"

#    人给出结论
python scripts/review_gate.py verdict --task T-B2 --gate RG2

# ⑤ 提交（钩子会校验指纹）
git add -A && git commit -m "feat(m1): 词表匹配首版，50 条样例产出 137 候选"
git push -u origin feat/b2-m1
```

### 卡住了怎么办（重要）

**不要硬扛，也不要自己造一个假输入凑合。** 两条命令解决：

```bash
python scripts/task.py block T-B2 --why "等 A7 的映射表"
```

它会打印一段**可以直接粘给队友的话**（含任务卡路径、需要他做什么、要他什么时候回），
并记进 `docs/blockers.md`。发完就换个不依赖他的卡做：

```bash
python scripts/task.py list        # 找一个标着"可开工"的
```

**打回之后**：改代码 → 重新 `open` → 重新 `verdict`。
不许 `git commit --no-verify` 绕过，RG5 会看到。

---

## 3. PR 规则

开 PR 时 GitHub 会自动带出模板（`.github/pull_request_template.md`），四段必须填：

1. **任务编号**（T-B2）
2. **输入**（依赖了谁的哪个产出）
3. **改了什么**（一句话）
4. **跑了什么 / 数字是多少**（真实命令 + 真实输出）

> 第 4 段是重点。agent 很容易写出"看起来对但从没跑过"的代码，
> 只有贴出真实输出，人才能在 30 秒内判断它到底动了没有。

### 谁审谁

| PR 作者 | 必须由谁 approve |
|---|---|
| A 谢嘉辉 | B 或 C |
| B 王文挺 | A 或 C |
| C 邱润峰 | A 或 B |

**自己不能批自己的 PR**（GitHub 也不允许）。
涉及契约文件的 PR，除 owner 外还需**三人一致同意**（走 RG3）。

### 合并顺序（反序必冲突）

```
db/schema.sql → assets/ + docs/ → pipeline/ → service/ → eval/ → 报告
```

多个 PR 同时待合并时，按这个顺序合。前面的没合，后面的先别合。

### 合并方式

用 **Squash and merge**。理由：agent 常常一个任务产生 5–10 个碎提交，
squash 之后 `main` 上一个任务一条记录，回溯起来干净。

---

## 4. 谁管哪些文件

| 角色 | 目录 | 一句话 |
|---|---|---|
| **A** 谢嘉辉 `@GreenTea-hub` | `assets/` `docs/` `tasks/` | 定口径、做词表、写报告。不写算法 |
| **B** 王文挺 `@wwt1733` | `pipeline/` | 只产候选。不写评测 |
| **C** 邱润峰 `@Krinph` | `db/` `service/` `eval/` `scripts/` | 建库、评测、复现。不定口径 |

完整名单见 `.github/CODEOWNERS`。要改别人的文件 → 开 issue，别自己动。

**四个文件是全组禁区**（改了必须三人同意）：

- `db/schema.sql` —— 只有 C 能改，改完全员重跑
- `docs/metrics.md` —— 只有 A 能改，改了所有人的数字作废
- `docs/decision-log.md` —— 可新增，改已冻结条目需 RG3
- `AGENTS.md` —— 三人共管

---

## 5. 卡住了怎么办（先查这张表）

| 症状 | 原因 | 解决 |
|---|---|---|
| `task.py check` 说缺文件 | 前置任务没做完 | `task.py block <任务> --why "..."`，把生成的消息发给那个人 |
| 不知道该干什么 | 没看全景 | `python scripts/task.py list`，挑标着「可开工」的 |
| `git commit` 报「未开启审查记录」 | 没走审查 | 先 `open` → `verdict`，再 commit |
| `db/snapshot.py` 说找不到 `geodata-teaching.db` | 数据包没解压 | `python scripts/fetch_data.py` |
| `fetch_data.py` 报「仓库内 zip 校验失败」 | clone 不完整，或 zip 被改过 | `git checkout -- data/_archive` 后重试；仍失败就重新 clone |
| 钩子没反应，提交直接成功 | 没设 `core.hooksPath`，或钩子被转成 CRLF | `git config core.hooksPath .githooks`；确认 `.gitattributes` 里有 `.githooks/* text eol=lf` |
| 报「代码在审查之后又被改动过」 | 审查后 agent 又改了文件 | 重新 `open` → `verdict`。**这是特性，不是 bug** |
| PR 显示 *Waiting for code owner* 但没人能批 | 三人没有 write 权限 | Settings → Collaborators，确认三人都已接受邀请且角色是 **Write** |
| `git push origin main` 报 `GH006` | 分支保护生效 | 正常。改走分支 + PR |
| 审查卡里标红「越界」 | 改了别人目录 | 回滚那次改动，开 issue 让 owner 改 |
| 两个人算出不同的 F1 | 口径不一致 | **停下**，走 RG3，由 A 裁定。不要各自报自己的数 |
| 合并冲突 | 两人改了同一文件 | **谁后改谁解**。`git pull --rebase origin main` 后手工解，不要 `push -f` |
| 换机跑不起来 | 依赖或路径写死 | 15% 的分数就在这。用相对路径、锁依赖、README 写清步骤 |

### 三个不要

1. **不要 `git push -f`**（分支保护会拦，但别试）
2. **不要 `git commit --no-verify`**（绕过审查，RG5 会看到）
3. **不要为了指标好看去调测试集**（20% 的评测分直接归零）

---

## 6. 每周例会看三个数

```bash
# 1. 审查有没有在真做（打回率 0% 说明没人看）
grep -c "通过" docs/review-log.md
grep -c "打回" docs/review-log.md

# 2. 标注进度（每人应到 200 条）
python -c "
import sqlite3;c=sqlite3.connect('derived/kw.sqlite')
print(c.execute('select annotator,count(*) from annotations group by 1').fetchall())"

# 3. 门禁走到哪了（G1 D1 / G2 D3 / G3 D7 / G4 D10 / G5 D12）
git log --oneline main | head -20
```

| 打回率 | 说明 |
|---|---|
| 0% | **审查是走过场。** 三个人都没真的看 |
| 10–25% | 健康 |
| > 40% | 契约没定清，agent 在反复猜，回头改 `docs/metrics.md` 或任务卡 |

---

## 7. 交作业前

- [ ] `python run_all.py` 在干净 venv 里跑通，耗时和截图贴进 README
- [ ] `docs/review-log.md` 里每个任务都有记录，且打回率不是 0
- [ ] `git clone` 到另一个目录能跑（换机测试）
- [ ] 报告里每个数字都能追到一条命令
- [ ] 报告里有边界声明：「仅限 20,000 条教学样本」
- [ ] 三个人的贡献系数在 D10 前公示过，不是最后才评

---

## 8. 一句话原则

> **宁可停下来问三分钟，不要猜错做三小时。**
>
> 契约优先于个人判断。要改契约，走 RG3，不要先改了再说。
