"""名人堂 ③ 期加固测试：随机战报数据的生成器（L3 暴力 / L4 压力 / L5 开关关着逐字节对照共用）。

一组数据 = 一个整数种子。`build(seed)` 用 random.Random(seed) 决定一切（模式、人数、胜负 / 重开、称号组合、名字、短评、
数值、语言、版式），返回交给 charts.render_card 的全部参数。同一个种子在任何一份代码（main / 分支）上得到同样的输入：
  - 只用 main 上也有的模块（charts、postgame、report_skin、title_visual、bets，tests/r210_sim、tests/ws3_games），
    **不导入 seamstress.report_diamond**（main 上没有）；
  - 用哪一份 seamstress 由调用方的 sys.path 决定（tests/tools/hof_identity_fuzz.py 在子进程里分别指向两个目录）。

数据刻意偏向会出事的地方：十人 / 斗魂 16 人、行数 1、全队同一个钻石、第一名和第二名都是钻石、已下架的称号 id、
超长 Riot ID、中日韩和表情符号名字、空名字、0 / 负数 / 超大 / NaN 的评分、没有计分的行、重开、长短评、横版 / 竖版 /
本机小窗 / 老横版。版本号 GEN 变了，冻结的参照（tests/fixtures/hof_fuzz_main.json）要在 main 上重新生成。
"""
from __future__ import annotations

import math
import os
import random
import sys

GEN = 1                                    # 生成器版本：改了生成规则就加一（参照表跟着重生成）

HERE = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------- 素材池
NAMES = {
    "plain": ["Sona", "Gwen", "Faker", "Doublelift", "格温宝宝", "Sona酱", "影流之主", "Tyler1", "imaqtpie", "Ångström"],
    "long": ["Thunderlord Malzahar", "xX Shadow Reaper Xx", "Bartholomew the 3rd", "Quintessential Mid", "NoFlashNoProblem77",
             "QQQQQQQQgggggggg#12345", "WWWWWWWWWWWWWWWW#WWWWW", "MMMMMMMMMMMMMMMM", "llllllllllllllll#11111"],
    "cjk": ["一二三四五六七八九十一二三四五六", "ミッドレーンの魔術師", "탑라이너최고다", "ＡＢＣｇｊｐｑｙ", "龘龘龘龘龘龘龘龘", "格温的针线盒子里有什么"],
    "emoji": ["😀🔥💀", "Gwen✂️🧵", "👑👑👑👑👑👑👑👑", "🇨🇳🇺🇸", "a\u200db\u200dc", "ZalgoT\u0337\u0335e\u0338\u0336x\u0335t"],
    "edge": ["", " ", "#tag", "?", "\t", "名字#", "#", "x" * 64, "Ñ" * 30, "\u202eRTL\u202c", "دا دا", "gjpqy gjpq"],
}
COMMENTS = {
    "zh": ["队内最佳，没什么好争的。", "对面来抓，你早就走了。", "这一局你一个人扛住了整条线，队友都看在眼里，下次记得早点叫人帮忙。",
           "😀🔥 表情符号也要画得出来", "一二三四五六七八九十" * 6],
    "en": ["Best on the team. No debate.", "A win that actually means something, gjpqy.",
           "Held the front line through every single fight and still found time to ward the river, quite remarkable really.",
           "gjpqy " * 14, "WWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWW"],
}
LINES = ["", "峡谷之巅", "Summoner's Rift", "斗魂竞技场 · 8 队 · 每队 2 人", "一二三四五六七八九十" * 4, "😀🔥" * 6, "W" * 60]
ROLES = ["TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY", "", "NONE", "???"]
NUMS = [0, 0.0, -1, -50.5, 100, 100.0, 1e9, 99999, 1e-9, 50.05, float("nan"), float("inf")]
CANVAS = ("hf_couture", "hf_twin_souls", "hf_dragon_robe")    # PR 120 的三个钻石画布（新加的钻石不改这里：参照会变）
RETIRED = ["hf_retired_needle", "hf_", "HF_COUTURE", "hf_couture ", "0", "None"]
LAYOUTS = (("wide", 66), ("tall", 10), ("local", 10), ("arena", 9), ("classic", 5))
MODES = (("rift", 52), ("CLASSIC", 14), ("ARAM", 20), ("URF", 14))


def _pick(rng, table):
    return rng.choices([k for k, _w in table], [w for _k, w in table])[0]


def titles():
    """{层: [称号 id]}，按 title_visual 的登记（main 和分支上一样）。"""
    from seamstress import title_visual as V
    out: dict = {t: [] for t in V.TIERS}
    for tid, t in V.TITLES.items():
        out[t.tier].append(tid)
    return out


def _report(rng, mode: str, win: bool):
    """模拟一局（main 上也有的模拟器）。"""
    from seamstress import postgame as P
    import r210_sim as SIM              # noqa: E402  调用方把目标仓库的 tests/ 放进 sys.path
    import ws3_games as G               # noqa: E402
    s = rng.randrange(1, 10 ** 6)
    if mode == "rift":
        g = SIM.simulate(seed=s, v5=True, win100=win, minutes=rng.choice([31.5, 15.2, 44.0]))
        rep = P.parse(g["eog"])
        P.attach_match(rep, {"match": g["match"], "timeline": g["timeline"], "rank": None})
    else:
        rep = G.game(s, mode)
    P.assign_titles(rep)
    for i, p in enumerate(rep.players):
        p.puuid = p.puuid or f"pu-{i}"
    return rep


def _name(rng) -> str:
    kind = rng.choices(["plain", "long", "cjk", "emoji", "edge"], [40, 20, 15, 12, 13])[0]
    return rng.choice(NAMES[kind])


def _fames(rng, n: int, tiers: dict) -> list:
    """一队 n 行的称号组合。"""
    dia = tiers["T1"]
    canvas = list(CANVAS)                 # 写死（main 上没有 title_visual.DIAMOND）：两边取随机数的次数必须一样
    plat_base = ["hf_red_thread", "hf_lighthouse"]

    def one():
        k = rng.choices(["none", "T3", "T2", "base", "T1", "canvas", "T0", "retired"], [22, 10, 10, 10, 6, 26, 8, 8])[0]
        if k == "none":
            return None
        if k == "base":
            return rng.choice(plat_base)
        if k == "canvas":
            return rng.choice(canvas)
        if k == "retired":
            return rng.choice(RETIRED)
        return rng.choice(tiers[k] if k != "T1" else dia)
    shape = rng.choices(["mixed", "all_same", "top_two", "none", "owner_only", "holder_not_first"], [45, 10, 10, 10, 15, 10])[0]
    if shape == "all_same":
        t = rng.choice(canvas + plat_base)
        return [t] * n
    if shape == "top_two":
        return [rng.choice(canvas), rng.choice(canvas)] + [one() for _ in range(n - 2)]
    if shape == "none":
        return [None] * n
    if shape == "owner_only":
        return [rng.choice(canvas + plat_base + tiers["T0"])] + [None] * (n - 1)
    if shape == "holder_not_first":
        out = [rng.choice([None, None] + tiers["T3"])] + [None] * (n - 1)
        for i in rng.sample(range(1, n), min(n - 1, rng.choice([1, 1, 2, 3, 4]))) if n > 1 else []:
            out[i] = rng.choice(canvas)
        return out
    return [one() for _ in range(n)]


def build(seed: int) -> dict:
    """种子 → {"rows", "head", "lang", "curve", "layout", "kw"（render_card 的其余参数）, "desc"（写进报告的摘要）}。"""
    from seamstress import charts
    rng = random.Random(seed * 7919 + GEN)
    tiers = titles()
    layout = _pick(rng, LAYOUTS)
    mode = "CHERRY" if layout == "arena" else _pick(rng, MODES)
    win = rng.random() < .55
    lang = rng.choice(["zh", "en"])
    rep = _report(rng, mode, win)
    arena = rep.mode == "CHERRY"
    rows = charts.rank_rows_from_report(rep, "all" if arena else "mine", lang)
    head = charts.head_from_report(rep, lang)
    from seamstress import postgame as P
    curve = None if rep.mode in ("ARAM", "CHERRY") else P.curve_of(rep)
    notes = []

    # 行数：1–5（峡谷 / 大乱斗 / 无限火力），斗魂整场 16 行或少一些
    if not arena and rng.random() < .25:
        n = rng.choice([1, 1, 2, 3, 4])
        rows = rows[:n]
        notes.append(f"rows={n}")
    elif arena and rng.random() < .3:
        rows = rows[:rng.choice([2, 4, 8, 12])]
        notes.append(f"rows={len(rows)}")
    mine = [r for r in rows if r.get("mine", True)] or rows
    # 称号
    fames = _fames(rng, len(mine), tiers)
    for r, t in zip(mine, fames):
        r["fame"] = t
    if rng.random() < .05:                                   # 对抗：别人的行也带称号（线上不会发生）
        for r in rows:
            if not r.get("mine", True) and rng.random() < .5:
                r["fame"] = rng.choice(tiers["T1"] + tiers["T2"])
        notes.append("fame_on_enemy")
    # 名字、英雄、分路、本局称号
    for r in rows:
        if rng.random() < .6:
            r["name"] = _name(rng)
        if rng.random() < .15:
            r["champion"] = rng.choice(["", "Kha'Zix", "Nunu & Willump", "千珏", "W" * 30, "😀"])
        if rng.random() < .1:
            r["role"] = rng.choice(ROLES)
        if rng.random() < .1:
            r["title"] = rng.choice(["", "三项登顶", "W" * 40, "一二三四五六七八九十一二", "😀称号"])
            r["how"] = rng.choice(["", "八维里至少 3 项全场第一", "x" * 80])
    # 短评
    cm = rng.random()
    for r in rows:
        if r.get("comment") is not None and r.get("scored") and rng.random() < .5:
            r["comment"] = rng.choice(COMMENTS[lang] + COMMENTS["en" if lang == "zh" else "zh"][:2])
        if cm < .1:
            r["comment"] = ""
    # 极端数值
    if rng.random() < .3:
        for r in rows:
            if rng.random() < .4:
                r["total"] = rng.choice(NUMS)
                notes.append(f"total={r['total']}")
            if rng.random() < .2 and isinstance(r.get("six"), dict):
                key = rng.choice(list(r["six"]) or ["kda"])
                r["six"][key] = rng.choice(NUMS)
                notes.append(f"six.{key}={r['six'][key]}")
    if rng.random() < .12:                                   # 没计分的行（挂机）：含第一名没计分
        for r in rng.sample(rows, min(len(rows), rng.choice([1, 1, 2]))):
            r["scored"] = False
            notes.append("unscored")
    if rng.random() < .05:
        for r in rows:
            r["scored"] = False
        notes.append("all_unscored")
    if rng.random() < .1 and len(mine) > 1:                  # 主角（发送者 / 我）不在第一行，负场主角
        rng.choice(mine)["me"] = True
    # 页眉
    res = rng.random()
    if res < .07:
        head = dict(head, result="remake")
        notes.append("remake")
    elif res < .1:
        head = dict(head, result="end")
    if rng.random() < .15:
        head = dict(head, l1=[rng.choice(LINES) for _ in range(rng.choice([1, 2, 4]))], l2=[rng.choice(LINES)])
        head["info"] = " · ".join(head["l1"] + head["l2"])
        notes.append("head_text")
    if rng.random() < .3:
        head = dict(head, roast=rng.choice(["", "全队一句：稳住，我们能赢。", "The whole team showed up today, gjpqy.", "W" * 90,
                                            "一二三四五六七八九十" * 5]))
    if curve is not None and rng.random() < .08:
        curve = None
        notes.append("no_curve")
    comments = rng.random() < .75
    # 版式
    if layout in ("wide", "arena"):
        kw = {"dims": True, "me_mark": False, "motion": "gif"}
    elif layout == "tall":
        kw = {"dims": True, "me_mark": False, "motion": "gif", "layout": "tall"}
    elif layout == "local":
        kw = {"dims": False, "mark": False, "motion": "webp", "theme": rng.choice([None, None, "ink"])}
    else:                                                   # 老横版（不带维度条；带结果字标、带我）
        kw = {"dims": False, "motion": rng.choice(["gif", ""])}
    kw["comments"] = comments
    tid_of = [r.get("fame") for r in mine]
    desc = {"seed": seed, "mode": rep.mode, "layout": layout, "lang": lang, "result": head.get("result"), "n": len(rows),
            "fames": tid_of, "comments": comments, "notes": sorted(set(notes))[:12]}
    return {"rows": rows, "head": head, "lang": lang, "curve": curve, "kw": kw, "desc": desc}


def render(case: dict, motion: str | None = None, info: dict | None = None, **over):
    """按线上的调法出一张（Discord：skin = report_skin.skin_for(rows) or False）。→ (png, info)。motion=None = 用这组数据的版式默认。"""
    from seamstress import charts, report_skin as RS
    kw = dict(case["kw"])
    mo = kw.pop("motion") if motion is None else motion
    kw.pop("motion", None)
    kw.update(over)
    info = {} if info is None else info
    rows = [dict(r, six=dict(r["six"]) if isinstance(r.get("six"), dict) else r.get("six")) for r in case["rows"]]
    skin = kw.pop("skin", None)
    if skin is None:
        skin = RS.skin_for(rows) or False
    layout = kw.pop("layout", "wide")
    png = charts.render_card(rows, dict(case["head"]), case["lang"], case["curve"], layout, info, motion=mo, skin=skin, **kw)
    return png, info


def setup_path(repo: str) -> None:
    """让这个进程用 repo 那一份 seamstress（和它的 tests/ 模拟器）。必须在任何 seamstress 导入之前调。"""
    for p in (os.path.join(repo, "tests"), repo):
        if p in sys.path:
            sys.path.remove(p)
        sys.path.insert(0, p)


def finite(x) -> bool:
    return isinstance(x, (int, float)) and math.isfinite(x)
