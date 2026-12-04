# -*- coding: utf-8 -*-
"""人工审查闸门（RG1–RG5）的落地工具。

它解决一个具体问题：agent 说"我改好了"不可信，必须有人能看到
**真实改动的文件列表**、**是否越界**、**审查后有没有被偷改**。

用法：
    # 1) 生成审查卡所需的事实（自动带 diff 统计 + 越界检查）
    python scripts/review_gate.py open --task T-B2 --gate RG2

    # 2) 人给出结论，落盘到 docs/review-log.md
    python scripts/review_gate.py verdict --task T-B2 --gate RG2
    python scripts/review_gate.py verdict --task T-B2 --gate RG2 -v 打回 -n "长词优先会漏重叠词"

    # 3) 提交前自检（.githooks/pre-commit 会自动调用）
    python scripts/review_gate.py check

退出码：
    0 = 可以继续
    1 = 被闸门拦住
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE_DIR = ROOT / ".review"
LOG_PATH = ROOT / "docs" / "review-log.md"

# 文件所有权：前缀 -> 角色。与 AGENTS.md 铁律 1 保持一致。
OWNERSHIP = [
    ("assets/", "A"), ("tasks/", "A"),
    ("docs/metrics.md", "A"), ("docs/decision-log.md", "A"),
    ("docs/annotation-guide.md", "A"), ("docs/audit-rules.md", "A"),
    ("docs/audit-report.md", "A"),
    ("pipeline/", "B"), ("docs/candidate-schema.md", "B"),
    ("db/", "C"), ("service/", "C"), ("eval/", "C"), ("scripts/", "C"),
    ("data/", "C"), (".github/", "C"), (".githooks/", "C"),
    ("requirements.txt", "C"), ("README.md", "C"), ("run_all.py", "C"),
    ("docs/roles/C-eng.md", "C"),
    # 全员共管：改动需三人 approve
    ("AGENTS.md", "*"), ("CONTRIBUTING.md", "*"),
    ("docs/review-gates.md", "*"), ("docs/review-log.md", "*"),
]

# 受契约保护的文件：任何人不得单方面修改，改则必须走 RG3
# 清单必须与 AGENTS.md 第 2 节「D1 冻结的 8 个文件」+ 两个共管文件逐项对齐；
# 少一项就等于有一份冻结契约没有工具兜底（issue #9）。
PROTECTED = {
    "db/schema.sql": "表结构，只有 C 能改（需群内知会）",
    "data/fixture_50.json": "50 条样例契约，C 维护，改需 RG3",
    "docs/metrics.md": "指标口径唯一真相，只有 A 能改（需 RG3）",
    "assets/gcmd.json": "GCMD 25.3 词表，A 维护，改需 RG3",
    "assets/mapping.csv": "映射表，A 维护，格式变更需 RG3",
    "assets/audit-lexicon.json": "审计词表 199 条，A 维护，改需 RG3（会改变全部历史审计数字）",
    "docs/annotation-guide.md": "标注规范 v1，A 维护，改需 RG3",
    "docs/decision-log.md": "决策记录，新增可，改冻结项需 RG3",
    "docs/candidate-schema.md": "候选五元组与 evidence 结构，B 维护，改需 RG3",
    "AGENTS.md": "本约束，三人共管",
    "CONTRIBUTING.md": "协作流程，三人共管",
}


def sh(*args: str) -> str:
    try:
        return subprocess.run(args, cwd=ROOT, capture_output=True, text=True,
                              encoding="utf-8", errors="replace").stdout.strip()
    except Exception:
        return ""


def role_from_task(task: str) -> str:
    t = task.upper()
    if t.startswith("T-A"):
        return "A"
    if t.startswith("T-B"):
        return "B"
    if t.startswith("T-C"):
        return "C"
    return "?"


def changed_files() -> list[str]:
    files = []
    diff = sh("git", "diff", "--name-only", "HEAD")
    files += [l for l in diff.splitlines() if l.strip()]
    others = sh("git", "ls-files", "--others", "--exclude-standard")
    files += [l for l in others.splitlines() if l.strip()]
    seen, out = set(), []
    for f in files:
        if f not in seen:
            seen.add(f)
            out.append(f)
    return sorted(out)


def content_hash(files: list[str]) -> str:
    """计算改动指纹。

    排除 docs/review-log.md：记录审查结论这个动作本身会改它，
    若把它算进指纹，就形成「记录结论 -> 指纹变化 -> 审查失效」的死循环。
    """
    h = hashlib.sha256()
    for f in files:
        if f == "docs/review-log.md":
            continue
        p = ROOT / f
        h.update(f.encode("utf-8"))
        if p.exists() and p.is_file():
            h.update(p.read_bytes())
    return h.hexdigest()[:16]


def owner_of(path: str) -> str:
    for prefix, role in OWNERSHIP:
        if path == prefix or path.startswith(prefix):
            return role
    return "?"


def ownership_report(files: list[str], role: str) -> tuple[list[str], list[str]]:
    violations, protected_hits = [], []
    for f in files:
        o = owner_of(f)
        if o == "?":
            continue
        if o == "*":
            protected_hits.append(f)
        elif role in ("A", "B", "C") and o != role:
            violations.append(f"越界：{f} 属于 {o}，你是 {role}")
        if f in PROTECTED:
            protected_hits.append(f)
    # 去重但保持顺序：一个文件可能同时命中"共管"和"受保护"两条规则
    return (list(dict.fromkeys(violations)), list(dict.fromkeys(protected_hits)))


def cmd_open(a) -> int:
    STATE_DIR.mkdir(exist_ok=True)
    role = a.role or role_from_task(a.task)
    files = changed_files()

    if not files:
        print("没有检测到任何改动。先改代码，再来开审查。")
        return 1

    violations, protected = ownership_report(files, role)
    stat = sh("git", "diff", "--stat", "HEAD") or "(全部为新增文件)"

    print("=" * 66)
    print(f"审查卡事实 · 任务 {a.task} · 闸门 {a.gate} · 角色 {role}")
    print("=" * 66)
    print("\n【真实改动的文件】")
    for f in files:
        mark = "  ← 受契约保护" if f in PROTECTED else ""
        print(f"  {f}{mark}")
    print(f"\n【改动统计】\n{stat}")
    print(f"\n【改动指纹】{content_hash(files)}")
    print("   （审查后若代码再被改动，指纹会变，check 会拦下来）")

    if violations:
        print("\n【越界警告】")
        for v in violations:
            print(f"  ✗ {v}")
    else:
        print("\n【越界检查】通过，未发现跨目录修改")

    if protected:
        print("\n【契约保护命中】以下文件被改动，需走 RG3：")
        for p in protected:
            print(f"  ! {p} —— {PROTECTED.get(p, '共管文件，需三人 approve')}")

    state = {
        "task": a.task, "gate": a.gate, "role": role,
        "files": files, "hash": content_hash(files),
        "opened_at": datetime.now().isoformat(timespec="seconds"),
        "violations": violations, "protected": protected,
    }
    (STATE_DIR / "pending.json").write_text(
        json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")

    print("\n" + "-" * 66)
    print("下一步（agent 必做）：")
    print("  按 AGENTS.md 第 5 节的框式格式，把上面的内容连同")
    print("  【跑了什么】和【需要你判断的三件事】一起输出给人，然后停下等回复。")
    print("  人回复后运行： python scripts/review_gate.py verdict "
          f"--task {a.task} --gate {a.gate}")
    print("-" * 66)
    return 0


def cmd_verdict(a) -> int:
    pending_path = STATE_DIR / "pending.json"
    if not pending_path.exists():
        print("没有待审查的记录。先跑 review_gate.py open。")
        return 1
    state = json.loads(pending_path.read_text(encoding="utf-8"))

    verdict, note = a.v, a.note
    if not verdict:
        print("\n人请判断（输入序号）：")
        print("  [1] 通过")
        print("  [2] 打回")
        print("  [3] 有条件通过")
        try:
            choice = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n未输入，视为未审查。")
            return 1
        verdict = {"1": "通过", "2": "打回", "3": "有条件通过"}.get(choice, "")
        if not verdict:
            print(f"无法识别的输入：{choice!r}")
            return 1
        if verdict != "通过" and not note:
            try:
                note = input("原因/条件（必填）：").strip()
            except (EOFError, KeyboardInterrupt):
                note = ""

    if verdict in ("打回", "有条件通过") and not note:
        print("[fail] 打回或条件通过必须写原因，否则无法追溯。")
        return 1

    LOG_PATH.parent.mkdir(exist_ok=True)
    if not LOG_PATH.exists():
        LOG_PATH.write_text(
            "# 人工审查记录\n\n"
            "> 本文件是《AI 使用记录》的核心证据：每一次闸门都有人判断。\n"
            "> 由 `scripts/review_gate.py verdict` 自动追加，不要手改历史行。\n\n"
            "| 时间 | 任务 | 闸门 | 角色 | 改动文件 | 指纹 | 结论 | 原因/条件 |\n"
            "|---|---|---|---|---|---|---|---|\n",
            encoding="utf-8")

    ts = datetime.now().strftime("%Y-%m-%d %H:%M")
    files = state.get("files", [])
    files_s = f"{len(files)} 个" + (f"（{', '.join(Path(f).name for f in files[:2])}…）"
                                    if len(files) > 2 else f"（{', '.join(files)}）")
    row = (f"| {ts} | {state['task']} | {state['gate']} | {state['role']} "
           f"| {files_s} | `{state.get('hash','')}` | **{verdict}** | {note or '—'} |\n")
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(row)

    (STATE_DIR / "approved.json").write_text(json.dumps({
        "task": state["task"], "gate": state["gate"], "hash": state.get("hash"),
        "verdict": verdict, "ts": ts,
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    pending_path.unlink()

    print(f"\n[ok] 已记录：{verdict}")
    print(f"     {LOG_PATH.relative_to(ROOT)}")
    if verdict != "通过":
        print("     改完后请重新走 open → verdict。")
        return 1 if verdict == "打回" else 0
    return 0


GUIDE = """
──────────────────────────────────────────────────────────────
 提交被拦住：本次改动未通过人工审查，或审查后代码被改动过。

 正确流程：
   python scripts/review_gate.py open --task T-xx --gate RG2
   （把审查卡输出给人，等人判断）
   python scripts/review_gate.py verdict --task T-xx --gate RG2

 不要用 git commit --no-verify 绕过。RG5 会看到。
──────────────────────────────────────────────────────────────
"""


REVIEW_LOG = "docs/review-log.md"


def cmd_check(a) -> int:
    pending_path = STATE_DIR / "pending.json"
    approved_path = ROOT / ".review" / "approved.json"

    # 审查日志由 verdict 自己追加，它必然是「审批指纹之外」的改动。
    # 若把它算进来，结论刚记录完就永远提交不上去（自己卡自己）。
    # 所以这里和 content_hash 保持一致：忽略它。
    files = [f for f in changed_files() if f != REVIEW_LOG]
    if not files:
        print("[review_gate] 没有待提交的改动，放行。")
        return 0

    if pending_path.exists():
        state = json.loads(pending_path.read_text(encoding="utf-8"))
        print(f"[review_gate] 任务 {state['task']} 的 {state['gate']} 审查尚未给出结论。")
        print(GUIDE)
        return 1

    if not approved_path.exists():
        print("[review_gate] 未开启审查记录。")
        if a.strict:
            print(GUIDE)
            return 1
        return 0

    appr = json.loads(approved_path.read_text(encoding="utf-8"))
    if appr.get("verdict") == "打回":
        print(f"[review_gate] 任务 {appr['task']} 上次审查结论为「打回」，不许提交。")
        print(GUIDE)
        return 1

    cur_hash = content_hash(files)
    if appr.get("hash") and cur_hash != appr["hash"]:
        print("[review_gate] 代码在审查之后又被改动过。")
        print(f"  审查时指纹 {appr['hash']} / 当前指纹 {cur_hash}")
        print("  审查的是旧版本，不算数。请重新 open → verdict。")
        print(GUIDE)
        return 1

    print(f"[review_gate] 通过：{appr['task']} {appr['gate']} 结论「{appr['verdict']}」。")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="人工审查闸门")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("open", help="生成审查卡所需事实")
    p.add_argument("--task", required=True)
    p.add_argument("--gate", required=True, choices=["RG1", "RG2", "RG3", "RG4", "RG5"])
    p.add_argument("--role", choices=["A", "B", "C"], help="默认从任务号推断")
    p.set_defaults(func=cmd_open)

    p = sub.add_parser("verdict", help="记录人的审查结论")
    p.add_argument("--task", required=True)
    p.add_argument("--gate", required=True, choices=["RG1", "RG2", "RG3", "RG4", "RG5"])
    p.add_argument("-v", "--v", help="通过 / 打回 / 有条件通过")
    p.add_argument("-n", "--note", help="原因或条件")
    p.set_defaults(func=cmd_verdict)

    p = sub.add_parser("check", help="提交前自检（pre-commit 调用）")
    p.add_argument("--strict", action="store_true", help="无记录时也阻断")
    p.add_argument("--allow-untracked", action="store_true")
    p.set_defaults(func=cmd_check)

    a = ap.parse_args()
    return a.func(a)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
