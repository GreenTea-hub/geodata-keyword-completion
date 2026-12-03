# -*- coding: utf-8 -*-
"""任务卡工具：看全景、查依赖、报阻塞。

三个命令，对应 agent 每天会用到的三个动作：

    python scripts/task.py list              # 全景：谁该做什么、现在卡在哪
    python scripts/task.py check T-B2        # 开工前：我的输入齐了吗
    python scripts/task.py block T-B2 --why "等不到 A7 的映射表"

设计要点：
    1. 不引入 pyyaml。任务卡的依赖声明写在文件头部的 HTML 注释里，
       格式固定，用几行正则解析，零依赖。
    2. check 只判断「产出文件是否存在」。这是最粗但最可靠的判据——
       文件不在就是没做完，agent 不能靠"我觉得他做完了"开工。
    3. block 会生成一段可以直接粘给队友的消息，并记进 docs/blockers.md。
       三个 agent 之间没有消息通道，这是最接近"发消息"的做法。
"""
from __future__ import annotations

import argparse
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TASKS = ROOT / "tasks"
BLOCKERS = ROOT / "docs" / "blockers.md"

HANDLE = {"A": "@GreenTea-hub", "B": "@wwt1733", "C": "@Krinph", "S": "（三人共同）"}
NAME = {"A": "谢嘉辉", "B": "王文挺", "C": "邱润峰", "S": "三人"}


# --------------------------------------------------------------------------- #
# 解析任务卡
# --------------------------------------------------------------------------- #
def parse_card(path: Path) -> dict:
    """从任务卡头部的 HTML 注释里抽元信息。

    支持两种写法：
        key: value            ← 标量
        key:
          - a | b | c         ← 列表（need / out 用这种）
    列表项里没有冒号，所以不能简单地用 "有冒号" 判断有效行。
    """
    text = path.read_text(encoding="utf-8")
    m = re.match(r"\s*<!--(.*?)-->", text, re.S)
    if not m:
        return {}
    block = m.group(1)
    card = {"path": path, "need": [], "out": []}
    cur_list = None                      # 当前正在收集的列表字段

    for raw in block.splitlines():
        line = raw.rstrip()
        if not line.strip() or line.strip().startswith("#"):
            continue

        stripped = line.strip()
        if stripped.startswith("- "):
            val = stripped[2:].strip()
            if not val or cur_list is None:
                continue
            if cur_list == "need":
                parts = [p.strip() for p in val.split("|")]
                card["need"].append({
                    "file": parts[0],
                    "from": parts[1] if len(parts) > 1 else "?",
                    "desc": parts[2] if len(parts) > 2 else "",
                })
            elif cur_list == "out":
                card["out"].append(val)
            continue

        if ":" not in stripped:
            continue
        key, val = stripped.split(":", 1)
        key, val = key.strip(), val.strip()
        if key in ("need", "out"):
            cur_list = key
            if val:                       # 支持 need: a|b 的单行写法
                parts = [p.strip() for p in val.split("|")]
                if key == "need":
                    card["need"].append({"file": parts[0],
                                         "from": parts[1] if len(parts) > 1 else "?",
                                         "desc": parts[2] if len(parts) > 2 else ""})
                else:
                    card["out"].append(val)
        else:
            cur_list = None
            card[key] = val

    card.setdefault("id", path.stem)
    card.setdefault("owner", "?")
    card.setdefault("day", "D?")
    card.setdefault("title", "")
    return card


def load_all() -> list[dict]:
    cards = []
    for p in sorted(TASKS.glob("T-*.md")):
        c = parse_card(p)
        if c:
            cards.append(c)
    return cards


def day_key(d: str) -> tuple:
    m = re.search(r"(\d+)", d or "")
    return (int(m.group(1)) if m else 99, d or "")


# --------------------------------------------------------------------------- #
# list
# --------------------------------------------------------------------------- #
def cmd_list(a) -> int:
    cards = load_all()
    if not cards:
        print("tasks/ 下没有任务卡。")
        return 1

    cards.sort(key=lambda c: (day_key(c["day"]), c["id"]))
    only = a.owner.upper() if a.owner else None

    print(f"{'任务':<8}{'角色':<5}{'日':<10}{'状态':<10}{'标题'}")
    print("-" * 78)
    counts = {"done": 0, "ready": 0, "blocked": 0}
    for c in cards:
        if only and c["owner"] != only:
            continue
        missing = [n for n in c["need"] if not (ROOT / n["file"]).exists()]
        done = all((ROOT / o).exists() for o in c["out"]) and c["out"]
        if done:
            state, mark = "✅ 完成", "done"
        elif missing:
            state, mark = "⛔ 阻塞", "blocked"
        else:
            state, mark = "▶ 可开工", "ready"
        counts[mark] += 1
        print(f"{c['id']:<8}{c['owner']:<5}{c['day']:<10}{state:<10}{c['title']}")
        if missing and a.verbose:
            for n in missing:
                print(f"          缺 {n['file']}（来自 {n['from']}：{n['desc']}）")
    print("-" * 78)
    print(f"完成 {counts['done']}｜可开工 {counts['ready']}｜阻塞 {counts['blocked']}")
    if counts["blocked"]:
        print("\n阻塞的任务先别碰。用 `python scripts/task.py check <任务号>` 看缺什么，")
        print("再用 `python scripts/task.py block <任务号> --why \"...\"` 生成给队友的消息。")
    return 0


# --------------------------------------------------------------------------- #
# check
# --------------------------------------------------------------------------- #
def cmd_check(a) -> int:
    path = TASKS / f"{a.task}.md"
    if not path.exists():
        print(f"[fail] 找不到任务卡 {path.relative_to(ROOT)}")
        return 1
    c = parse_card(path)

    print(f"{c['id']}｜{c['title']}｜owner {c['owner']}｜{c['day']}")
    print("=" * 70)

    if not c["need"]:
        print("本任务无外部依赖，可直接开工。")
    missing = []
    for n in c["need"]:
        ok = (ROOT / n["file"]).exists()
        print(f"  {'✅' if ok else '❌'} {n['file']:<42} ← {n['from']}  {n['desc']}")
        if not ok:
            missing.append(n)

    if missing:
        print("\n缺 " + "、".join(f"{m['file']}" for m in missing) + "，现在不能开工。")
        owners = sorted({owner_code(m["from"]) for m in missing})
        for o in owners:
            tasks_of_o = "、".join(m["from"] for m in missing if owner_code(m["from"]) == o)
            print(f"  → 需要 {o}（{NAME.get(o, o)} {HANDLE.get(o, '')}）先完成 {tasks_of_o}")
        print(f"\n下一步：python scripts/task.py block {c['id']} --why \"等 {missing[0]['from']} 的 {missing[0]['file']}\"")
        return 1

    print("\n输入齐全，可以开工。")
    print(f"开工前先走 RG1：把任务范围、要改的文件、不做的事复述给 {HANDLE.get(c['owner'], '')}")
    return 0


# --------------------------------------------------------------------------- #
# block
# --------------------------------------------------------------------------- #
def cmd_block(a) -> int:
    path = TASKS / f"{a.task}.md"
    if not path.exists():
        print(f"[fail] 找不到任务卡 {path.relative_to(ROOT)}")
        return 1
    c = parse_card(path)
    missing = [n for n in c["need"] if not (ROOT / n["file"]).exists()]
    if not missing:
        print("依赖都齐了，没有阻塞可报。先跑 check 看看。")
        return 1

    blocker_owner = owner_code(missing[0]["from"])
    msg = build_message(c, missing, a.why or "", blocker_owner)

    BLOCKERS.parent.mkdir(exist_ok=True)
    if not BLOCKERS.exists():
        BLOCKERS.write_text(
            "# 阻塞记录\n\n"
            "> 由 `scripts/task.py block` 自动追加。解决后在对应行末标 `✅ 已解除`。\n\n"
            "| 时间 | 任务 | 卡在哪 | 需要谁 | 给队友的消息 |\n"
            "|---|---|---|---|---|\n", encoding="utf-8")
    ts = datetime.now().strftime("%Y-%m-%d %H:%M")
    need = "、".join(m["from"] for m in missing)
    with open(BLOCKERS, "a", encoding="utf-8") as f:
        f.write(f"| {ts} | {c['id']} | {a.why or '依赖缺失'} | {need} "
                f"| 见下方「{c['id']} 的阻塞消息」 |\n")

    print(msg)
    print("\n" + "─" * 66)
    print(f"上面这段已记入 {BLOCKERS.relative_to(ROOT)}。")
    print("把它发给队友（微信/群里都行），然后**停在这里**，不要自己动手补。")
    return 0


def owner_code(task_id: str) -> str:
    """T-B8 -> B，T-S2 -> S。"""
    parts = (task_id or "").split("-")
    return parts[1][0].upper() if len(parts) > 1 and parts[1] else "?"


def build_message(c: dict, missing: list[dict], why: str, owner: str) -> str:
    lines = []
    lines.append("┌" + "─" * 62 + "┐")
    lines.append(f"│ 阻塞通知 · {c['id']}｜{c['title']}")
    lines.append("├" + "─" * 62 + "┤")
    lines.append(f"│ 发给：{owner}（{NAME.get(owner, owner)} {HANDLE.get(owner, '')}）")
    lines.append(f"│ 状态：我在做 {c['id']}（我的角色 {c['owner']}），卡住了")
    lines.append("│")
    lines.append("│ 我缺：")
    for m in missing:
        lines.append(f"│   · {m['file']}")
        lines.append(f"│     来自 {m['from']}：{m['desc']}")
    if why:
        lines.append("│")
        lines.append(f"│ 原因：{why}")
    lines.append("│")
    lines.append("│ 你这边的任务：")
    lines.append(f"│   {missing[0]['from']}（见 tasks/{missing[0]['from']}.md）")
    lines.append("│")
    lines.append("│ 我需要你：")
    lines.append(f"│   1. 按 tasks/{missing[0]['from']}.md 做完，PR 合并进 main")
    lines.append(f"│   2. 在群里说一声「{missing[0]['from']} 已合并」")
    lines.append("│   3. 如果做不完，告诉我预计什么时候能好，我好安排别的活")
    lines.append("│")
    lines.append("│ 我先去做：")
    lines.append("│   （填一个不依赖你的任务，见 python scripts/task.py list）")
    lines.append("└" + "─" * 62 + "┘")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
def main() -> int:
    ap = argparse.ArgumentParser(description="任务卡工具")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("list", help="任务全景")
    p.add_argument("--owner", choices=["A", "B", "C", "a", "b", "c"])
    p.add_argument("-v", "--verbose", action="store_true", help="显示缺什么")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("check", help="检查某任务的依赖")
    p.add_argument("task")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("block", help="报阻塞并生成给队友的消息")
    p.add_argument("task")
    p.add_argument("--why", help="一句话说明卡在哪")
    p.set_defaults(func=cmd_block)

    a = ap.parse_args()
    return a.func(a)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
