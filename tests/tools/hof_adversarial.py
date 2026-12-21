"""对抗清单（名人堂 ③ 期加固）：「可能把战报弄坏」的场景，逐条出图，过 hof_brute.check_case 的全部不变量，另加每条自己的断言。
    python tests/tools/hof_adversarial.py [--only 名字,…] > /tmp/p3hard-logs/adversarial.txt
每条输出一行 JSON：{"name", "ok", "fails", "notes"}。不改产品代码；会临时 monkeypatch（每条结束还原）。"""
from __future__ import annotations

import argparse
import contextlib
import dataclasses
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (HERE, os.path.join(HERE, ".."), os.path.join(HERE, "..", "..")):
    if os.path.abspath(p) not in sys.path:
        sys.path.insert(0, os.path.abspath(p))

import hof_brute as B  # noqa: E402
import hof_fuzz as F  # noqa: E402
import hof_identity as H  # noqa: E402
from seamstress import charts, postgame as P, report_diamond as RD, report_skin as RS, title_visual as V  # noqa: E402
from seamstress.report_diamond import core  # noqa: E402

LONG = ["Thunderlord Malzahar", "xX Shadow Reaper Xx", "Bartholomew the 3rd", "Quintessential Mid", "NoFlashNoProblem77"]
T0 = next(t for t in V.TITLES if V.TITLES[t].tier == "T0")
T3 = next(t for t in V.TITLES if V.TITLES[t].tier == "T3")


def case(fames, rep="win", lang="zh", layout="wide", names=None, mutate=None, comments=True, motion="gif", kw=None):
    """和 hof_fuzz.build 同样结构的一组数据。rep: win / lose / aram / arena / urf。"""
    r = {"win": lambda: H.rift(3, True), "lose": lambda: H.rift(5, False), "aram": lambda: H.mode(7, "ARAM"),
         "arena": lambda: H.mode(3, "CHERRY"), "urf": lambda: H.mode(11, "URF")}[rep]()
    rows = H.rows_of(r, list(fames), lang, names)
    if mutate:
        mutate(rows)
    head = charts.head_from_report(r, lang)
    curve = None if r.mode in ("ARAM", "CHERRY") else P.curve_of(r)
    k = {"wide": {"dims": True, "me_mark": False}, "tall": {"dims": True, "me_mark": False, "layout": "tall"},
         "local": {"dims": False, "mark": False}}[layout]
    k.update(kw or {})
    k["motion"] = motion if layout != "local" else "webp"
    k["comments"] = comments
    return {"rows": rows, "head": head, "lang": lang, "curve": curve, "kw": k,
            "desc": {"fames": list(fames), "rep": rep, "layout": layout, "lang": lang}}


def on_off(c, motion=None):
    out = {}
    for on in (False, True):
        RD.ENABLED = on
        try:
            out[on] = F.render(c, motion=motion)
        finally:
            RD.ENABLED = False
    return out


def _set(field, value, rows_idx=(0,)):
    def m(rows):
        for i in rows_idx:
            if i < len(rows):
                rows[i][field] = value
    return m


def scenarios() -> dict:
    """{名字: (说明, 造数据 / 环境的函数 → (case, 额外断言 fn(case) → list[失败] | None, monkeypatch 设置 | None))}"""
    S = {}

    def add(name, why, mk, extra=None, patch=None):
        S[name] = (why, mk, extra, patch)
    D = tuple(RD.CANVAS)
    add("all_same_diamond", "本队 5 人全装同一个钻石（峡谷之星）", lambda: case(["hf_couture"] * 5))
    add("all_same_diamond_twin_lose", "5 人全是灵魂羁绊、负场、英文长名", lambda: case(["hf_twin_souls"] * 5, "lose", "en", names=LONG))
    add("top_two_diamond", "第一名和第二名都是钻石（不同称号）", lambda: case(["hf_dragon_robe", "hf_couture", None, None, None]))
    add("top_two_same", "第一名和第二名同一个钻石", lambda: case(["hf_couture", "hf_couture", None, None, None]))
    add("holder_unscored", "钻石持有者在第一行但没计分（挂机），第二行计分", lambda: case(["hf_couture", "hf_dragon_robe", None, None, None],
                                                                     mutate=_set("scored", False)))
    add("holder_total_none", "持有者的总分 / 八维是空的", lambda: case(["hf_couture", None, None, None, None],
                                                         mutate=lambda rows: rows[0].update(total=None, six={}, ranks={})))
    add("holder_total_nan", "持有者的总分 NaN、八维里有负数和超大值", lambda: case(["hf_dragon_robe", "hf_twin_souls", None, None, None],
                                                                     mutate=lambda rows: (rows[0].update(total=float("nan")),
                                                                                          rows[1]["six"].update(kda=-50, dmg=1e9))))
    add("one_row", "行数 1（只有持有者自己）", lambda: case(["hf_couture"], mutate=lambda rows: rows.__delitem__(slice(1, None))))
    add("one_row_plat", "行数 1、铂金基座", lambda: case(["hf_red_thread"], "lose", mutate=lambda rows: rows.__delitem__(slice(1, None))))
    add("arena_8_teams", "斗魂 8 队 16 行、我方两人都是钻石（开着也必须 = 关着）",
        lambda: case(["hf_dragon_robe", "hf_couture"], "arena"), extra=lambda c: _same_on_off(c))
    add("tall_diamond", "竖版里钻石（开着也必须 = 关着）", lambda: case(["hf_couture", "hf_twin_souls", None, None, None], layout="tall"),
        extra=lambda c: _same_on_off(c))
    add("local_diamond_ink", "本机小窗、墨白主题、钻石（开着 = 关着）", lambda: case(["hf_twin_souls", "hf_couture", None, None, None],
                                                                 layout="local", kw={"theme": "ink"}), extra=lambda c: _same_on_off(c))
    add("lose_owner_me", "负场主角（第一名就是「我」）", lambda: case(["hf_dragon_robe", None, None, None, None], "lose",
                                                         mutate=_set("me", True)))
    add("long_title_name", "超长称号名（称号名牌、胶囊）：称号的显示名换成 40 字", lambda: case(["hf_couture", "hf_dragon_robe", "hf_red_thread", None, None], "lose", "en"),
        patch=lambda mp: mp.setattr(RS, "_title_name", lambda tid, lang="zh": "Supercalifragilistic Expialidocious Couture"))
    add("long_title_name_zh", "超长称号名（中文 16 字）", lambda: case(["hf_twin_souls", "hf_couture", None, None, None]),
        patch=lambda mp: mp.setattr(RS, "_title_name", lambda tid, lang="zh": "一二三四五六七八九十一二三四五六"))
    add("long_round_title", "本局称号（胶囊里的字）超长", lambda: case(["hf_couture", "hf_dragon_robe", "hf_lighthouse", None, None],
                                                       mutate=lambda rows: [r.update(title="W" * 40) for r in rows]))
    add("gif_edge_worst", "1 MB 边缘：大乱斗英文长名 + 三个钻石 + 宗师 + 铂金（test_gif_lean 的最坏组合）",
        lambda: case(["hf_dragon_robe", "hf_couture", "hf_twin_souls", T0, "hf_red_thread"], "aram", "en", names=LONG))
    add("gif_edge_rift_en", "1 MB 边缘：峡谷英文长名、5 行都有称号、短评", lambda: case(["hf_couture", "hf_twin_souls", "hf_dragon_robe", "hf_lighthouse", "hf_red_thread"],
                                                                         "win", "en", names=LONG))
    add("gif_off", "不出动图（motion 关）", lambda: case(["hf_couture", "hf_dragon_robe", None, None, None], motion=""))
    add("gif_lean_off", "GIF_LEAN 总闸关掉（一律 Pillow 写法）", lambda: case(["hf_dragon_robe", "hf_couture", None, None, None]),
        patch=lambda mp: mp.setattr(charts, "GIF_LEAN", False))
    add("tiny_budget", "动图预算压到 300 KB（硬线：放不下就整层退回）", lambda: case(["hf_couture", "hf_twin_souls", None, None, None],
                                                                     kw={"gif_budget": 300 * 1024}))
    add("retired_from_titles", "开关开着，但 DIAMOND 里的称号从 title_visual.TITLES 里下架了（目录没了，画布还在）",
        lambda: case(["hf_couture", "hf_dragon_robe", None, None, None]),
        patch=lambda mp: mp.delitem(V.TITLES, "hf_couture"))
    add("retired_from_canvas", "开关开着，DIAMOND 里的称号从画布注册表里撤了（CANVAS / PILOT 没有它）→ 该按原铂金画法",
        lambda: case(["hf_couture", "hf_dragon_robe", None, None, None]),
        patch=lambda mp: (mp.delitem(RD.CANVAS, "hf_couture"), mp.setattr(RD, "PILOT", tuple(t for t in RD.PILOT if t != "hf_couture"))),
        extra=lambda c: _owner_is_plain(c, "hf_couture"))
    add("retired_id_in_row", "行上是一个已下架 / 不认识的称号 id", lambda: case(["hf_gone_forever", "hf_couture", "", "HF_COUTURE", None]))
    add("quiet_four_holders", "4 个非第一名的持有者（≥ 3 行降安静版）", lambda: case([T3, "hf_couture", "hf_dragon_robe", "hf_twin_souls", "hf_couture"]))
    add("own_row_b_long", "变体 B（George 12-21 定为钻石默认）× 最长英文名 × 4 行", lambda: case([None, "hf_couture", "hf_dragon_robe", "hf_twin_souls", None],
                                                                                   "lose", "en", names=LONG),
        patch=lambda mp: mp.setattr(RD, "OWN_ROW", "B"))
    add("own_row_b_cjk", "变体 B × 全角名 / 表情名", lambda: case([None, "hf_twin_souls", None, "hf_dragon_robe", None],
                                                     names=[None, "ＡＢＣｇｊｐｑｙ", "一二三四五六七", "👑👑👑👑👑👑", "ミッドレーンの"]),
        patch=lambda mp: mp.setattr(RD, "OWN_ROW", "B"))
    add("emoji_hero_name", "主角行（大一号名字）是表情 / 空名字 / 64 个字符", lambda: case(["hf_dragon_robe", "hf_couture", None, None, None],
                                                                          mutate=lambda rows: [r.update(name=n) for r, n in zip(rows, ["👑🔥💀👑🔥💀", "", " ", "x" * 64, "\u200b"])]))
    add("plat_owner_diamond_rows", "铂金基座主人 + 下面 3 行钻石", lambda: case(["hf_lighthouse", "hf_couture", "hf_twin_souls", "hf_dragon_robe", None], "lose"))
    add("grandmaster_owner", "宗师第一名 + 钻石行（宗师没做：只有行装饰）", lambda: case([T0, "hf_couture", None, "hf_dragon_robe", None]))
    add("urf_diamond", "无限火力 + 钻石", lambda: case(["hf_twin_souls", "hf_twin_souls", None, None, None], "urf"))
    add("remake_head", "页眉是「重开」、钻石主人", lambda: case(["hf_couture", None, None, None, None],
                                                    mutate=None), patch=None)
    add("all_unscored", "全队没计分", lambda: case(["hf_couture", "hf_dragon_robe", None, None, None],
                                                  mutate=lambda rows: [r.update(scored=False) for r in rows]))
    add("no_curve", "峡谷但没有时间线（没有曲线）+ 钻石", lambda: dict(case(["hf_dragon_robe", "hf_couture", None, None, None]), curve=None))
    add("no_comments_desc", "不带短评、降部最多的名字、钻石", lambda: case(["hf_couture", "hf_twin_souls", None, None, None], "lose", "en",
                                                           names=["gjpqy gjpq", "Gumayusi", "yyyyy", "pqpqpq", "jjjggg"], comments=False))
    return S


EXPECT_WARN = {"retired_from_titles"}


def _same_on_off(c) -> list:
    got = on_off(c)
    a, b = got[False], got[True]
    bad = []
    if a[0] != b[0]:
        bad.append("png 开关开着 ≠ 关着")
    if a[1].get("motion") != b[1].get("motion"):
        bad.append("动图 开关开着 ≠ 关着")
    return bad


def _owner_is_plain(c, tid) -> list:
    got = on_off(c, motion="")
    return [] if "diamond_state" not in got[True][1] else ["撤了画布的称号仍画了钻石画布"]


def run_one(name: str) -> dict:
    import pytest
    why, mk, extra, patch = scenarios()[name]
    mp = pytest.MonkeyPatch()
    try:
        if patch:
            patch(mp)
        c = mk()
        if name == "remake_head":
            c["head"] = dict(c["head"], result="remake")
        save = os.path.join("/tmp/p3hard-logs/adversarial", name)
        r = B.check_case(c, name, save_dir=save, tier_live=True)
        more = extra(c) if extra else []
        # 出一张开着的图留档
        RD.ENABLED = True
        try:
            png, info = F.render(c)
        finally:
            RD.ENABLED = False
        os.makedirs(save, exist_ok=True)
        if png:
            open(os.path.join(save, "on.png"), "wb").write(png)
        if info.get("motion"):
            open(os.path.join(save, "on." + ("webp" if c["kw"].get("motion") == "webp" else "gif")), "wb").write(info["motion"])
    except Exception as e:
        import traceback
        return {"name": name, "why": why, "ok": False, "fails": [f"exception {type(e).__name__}: {e}"], "tb": traceback.format_exc()[-1500:]}
    finally:
        mp.undo()
        RD.ENABLED = False
    fails = r["fails"] + (more or [])
    if name in EXPECT_WARN:                       # 按设计走退路的场景：退路的 warning 是应有的，不算失败（单独记下）
        r["expected_warn"] = [f for f in fails if f.startswith("warn:")]
        fails = [f for f in fails if not f.startswith("warn:")]
    return {"name": name, "why": why, "ok": not fails, "fails": fails, "layers": r.get("layers"), "motion": r.get("motion"),
            "min_contrast": r.get("min_contrast"), "clear_px": r.get("clear_px"), "png_kb": round(len(png or b"") / 1024),
            "state": info.get("diamond_state"), "dropped": info.get("diamond"), "expected_warn": r.get("expected_warn")}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--only")
    a = ap.parse_args()
    core.KEEP.set(False)
    names = a.only.split(",") if a.only else list(scenarios())
    n_ok = 0
    for n in names:
        r = run_one(n)
        n_ok += r["ok"]
        print(json.dumps(r, ensure_ascii=False, default=str), flush=True)
    print(json.dumps({"total": len(names), "ok": n_ok}))
