# -*- coding: utf-8 -*-
"""S2 仲裁：逐词决策表的填表校验（A 侧试填用）。

只读，不改文件。三件事：

  1. 完成度 —— 该填的行填了没有
  2. 硬错误 —— keep 无法解析 / keep 有值但 why 空（这两类会让 build_gold 失败或产出无依据的 gold）
  3. 软告警 —— 与 §4.2 / §5.1 / §5.2 可能冲突，建议回看，但不阻断

用法
----
    python assets/check_words.py                 # 查全表
    python assets/check_words.py --rows 50       # 只查前 50 行（试填）
    python assets/check_words.py --rows 50 -v    # 附逐行明细
    python assets/check_words.py --project       # 附 gold 平均词数预估
"""

from __future__ import annotations

import argparse
import collections
import csv
import json
import re
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORDS = ROOT / "output" / "arbitration_words.csv"
MERGED = ROOT / "output" / "arbitration_300.csv"
VOCAB = ROOT / "assets" / "gcmd.json"
DB = ROOT / "derived" / "kw.sqlite"

OK = ("1", "y", "yes", "是", "收", "留")
NO = ("0", "n", "no", "否", "删", "弃")


def norm(s: str) -> str:
    """与 eval/kappa.py、arbitration_sheet.py 的 norm 一致。"""
    s = s.lower()
    s = re.sub(r"[^a-z0-9\s/]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def parse_keep(v: str):
    v = (v or "").strip().lower()
    if v in OK:
        return 1
    if v in NO:
        return 0
    return None


def load_vocab():
    """词名(归一化) -> 路径字符串列表。"""
    terms = json.loads(VOCAB.read_text(encoding="utf-8"))["terms"]
    paths = collections.defaultdict(list)
    for t in terms:
        paths[norm(t["name"])].append(t["path_str"])
    return paths


def load_texts() -> dict[str, tuple[str, int]]:
    """record_id -> (归一化后的 标题+描述, 原始描述长度)。没有库就返回空。"""
    if not DB.exists():
        return {}
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    try:
        return {
            r[0]: (norm((r[1] or "") + " " + (r[2] or "")), len(r[2] or ""))
            for r in con.execute("select record_id,title,description from records")
        }
    finally:
        con.close()


def only_embedded(w: str, t: str) -> bool:
    """词在原文里出现的位置是否全被字母包住（如 iron 命中 environment）。

    返回 True = 只在别的词内部命中，说明「依据=强」是子串假阳性。
    """
    if not w or not t:
        return False
    pos = [m.start() for m in re.finditer(re.escape(w), t)]
    if not pos:
        return False
    for p in pos:
        before = t[p - 1] if p > 0 else " "
        after = t[p + len(w)] if p + len(w) < len(t) else " "
        if not (before.isalnum() or after.isalnum()):
            return False
    return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--words", default=str(WORDS))
    ap.add_argument("--rows", type=int, default=0, help="只查前 N 行，0 = 全表")
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--project", action="store_true", help="预估 gold 平均词数")
    a = ap.parse_args()

    rows = list(csv.DictReader(open(a.words, encoding="utf-8-sig")))
    scope = rows[: a.rows] if a.rows else rows
    vocab = load_vocab()
    texts = load_texts()

    hard: list[str] = []
    soft: list[str] = []
    kept = dropped = 0
    filled = 0

    for i, r in enumerate(scope, 1):
        tag = f"L{i} seq{r['seq']} {r['词']}"
        raw = (r.get("keep") or "").strip()
        why = (r.get("why") or "").strip()
        k = parse_keep(raw)

        if not raw:
            hard.append(f"{tag}：keep 未填")
            continue
        filled += 1
        if k is None:
            hard.append(f"{tag}：keep 取值无法识别（{raw!r}，只认 1/0）")
            continue
        if not why:
            hard.append(f"{tag}：keep={k} 但 why 为空（必须写一句依据）")
        elif len(why) < 4:
            soft.append(f"{tag}：why 过短（{why!r}），看不出依据")

        if k == 1:
            kept += 1
        else:
            dropped += 1

        # §5.2 禁止 Topic 级
        if k == 1 and r["level"] == "Topic":
            soft.append(f"{tag}：keep=1 但 level=Topic（§5.2 应取子节点）")

        # §5.1 父子重复：该词是某个已保留词的祖先
        own = [p.strip() for p in (r["路径"] or "").split(" > ") if p.strip()]
        own_str = " > ".join(own)
        for kw in [x.strip() for x in (r["已保留词"] or "").split(";") if x.strip()]:
            for kp in vocab.get(norm(kw), []):
                if own_str and kp.startswith(own_str + " > "):
                    if k == 1:
                        soft.append(
                            f"{tag}：keep=1 但它是已保留词 {kw!r} 的祖先（§5.1 只留更具体的一层）"
                        )
                    break

        # 「强」可能是子串假阳性：iron 命中 environment、pelagic 命中 hemipelagic
        if k == 1 and r["原文依据"] == "强":
            t = texts.get(r["record_id"], ("", 0))[0]
            w = norm(r["词"])
            if only_embedded(w, t):
                p = t.find(w)
                ctx = t[max(0, p - 12): p + len(w) + 12] if p >= 0 else ""
                soft.append(
                    f"{tag}：keep=1 且依据=强，但该词只嵌在别的词内部出现（…{ctx}…），确认是变体还是撞名"
                )

        # 依据与结论相反
        if k == 1 and r["原文依据"] == "无":
            soft.append(f"{tag}：keep=1 但原文依据=无（确认不是只因高频/词表撞名）")
        if k == 0 and r["原文依据"] == "强":
            soft.append(f"{tag}：keep=0 但原文依据=强（可能是错义，why 里写清理由）")

    n = len(scope)
    print(f"范围：{a.words}  行 1..{n}（表内共 {len(rows)} 行）")
    print(f"完成度：{filled}/{n}" + ("  全部填完" if filled == n else f"  还差 {n - filled}"))
    if filled:
        print(f"已填判定：keep=1 {kept} ／ keep=0 {dropped}  （收率 {kept / filled:.0%}）")

    cap = 10 ** 9 if a.verbose else 20
    print(f"\n硬错误 {len(hard)} 项" + ("" if hard else "（无）"))
    for s in hard[:cap]:
        print("  ! " + s)
    if len(hard) > cap:
        print(f"  ... 另有 {len(hard) - cap} 项，加 -v 看全部")

    print(f"\n软告警 {len(soft)} 项" + ("" if soft else "（无）"))
    for s in soft[:cap]:
        print("  ~ " + s)
    if len(soft) > cap:
        print(f"  ... 另有 {len(soft) - cap} 项，加 -v 看全部")

    # 数据可靠性：描述在入库时截断到 1000 字符，「无」可能是假无
    trunc = 0
    if texts:
        for r in scope:
            if r["原文依据"] == "无" and texts.get(r["record_id"], ("", 0))[1] >= 999:
                trunc += 1
    if trunc:
        print(f"\n注意 {trunc} 条的「原文依据=无」来自描述被截断的记录（入库上限 1000 字符），"
              f"词可能在截断之后，判 0 前先扫标题")

    if a.project:
        merged = list(csv.DictReader(open(MERGED, encoding="utf-8-sig")))
        keep_map = {}
        for r in rows:
            k = parse_keep(r.get("keep", ""))
            if k is not None:
                keep_map[(r["record_id"], r["词"])] = k
        per = []
        for m in merged:
            base = [w.strip() for w in m["机械合并后"].split(";") if w.strip()]
            for w in [x.strip() for x in m["仍需人判"].split(";") if x.strip()]:
                if keep_map.get((m["record_id"], w)) == 1:
                    base.append(w)
            per.append(len(dict.fromkeys(base)))
        miss = sum(1 for r in rows if parse_keep(r.get("keep", "")) is None)
        print(f"\n预估 gold（未填按 0 计，缺 {miss} 个词）：")
        print(f"  300 条均值 {sum(per) / len(per):.2f} 词／条；0 词记录 {sum(1 for x in per if x == 0)} 条")

    return 1 if hard else 0


if __name__ == "__main__":
    raise SystemExit(main())
