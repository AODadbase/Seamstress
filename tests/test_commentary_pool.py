"""R210 round 3：短评句子池（seamstress/commentary_pool.json）与选句引擎（commentary.py）。

池文件的规格：每条 {"id", "mode", "band", "result", "trigger", "zh", "en"}；id / 中文 / 英文都不重复；中文 ≤ 18 字、
英文 ≤ 36 字符；大乱斗 / 斗魂的句子里没有峡谷专属的词，斗魂的句子不写死两个人；引擎能走到的每个
触发词 × 模式 × 胜负 至少两句。选句：按玩家这一局的真实数据（表驱动，含 QA round 2 的反例）。"""
import collections
import json
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from seamstress import commentary as C, postgame as P  # noqa: E402
from tests import r210_sim as SIM  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POOL = os.path.join(ROOT, "seamstress", C.POOL_FILE)
WORST = dict(k=25, d=15, a=30, kda=12.5, share=0.45, kp=1.0, cs=10.2, dead=12, heal=25300, tshare=0.45, cc=180, mins=45, damage=45200)
SR_WORDS = ("打野", "对线", "龙", "塔", "补刀", "兵线", "视野", "线上")
PROFILES = ("sr", "aram", "arena")


def raw():
    with open(POOL, encoding="utf-8") as f:
        return json.load(f)


def test_pool_file_ships_and_every_entry_is_valid():
    lines = raw()
    assert isinstance(lines, list) and len(lines) >= 100
    bad = [(o.get("id") if isinstance(o, dict) else o, C.valid_line(o)) for o in lines if C.valid_line(o)]
    assert not bad, bad[:10]
    # 加载时一条都没被跳过（代称那一组单独放在 alias_pool 里，平时的选句挑不到）
    assert len(C.load_pool(POOL)) + len(C.alias_pool(POOL)) == len(lines)
    assert {o["mode"] for o in lines} <= set(C.MODES) and {o["band"] for o in lines} <= set(C.BANDS)
    assert {o["result"] for o in lines} <= set(C.RESULTS)
    assert {o["trigger"] for o in lines} <= set(C.TOP_TRIGGERS + C.BOTTOM_TRIGGERS + (C.ALIAS_TRIGGER,))
    for spec in ("Seamstress_win.spec", "Seamstress_mac.spec"):       # 两个安装包都带上这个文件
        s = open(os.path.join(ROOT, "packaging", spec), encoding="utf-8").read()
        assert '"commentary_pool.json"), "seamstress")' in s, spec
    assert C.pool_path() == POOL


def test_pool_ids_and_texts_are_unique():
    lines = raw()
    for k in ("id", "zh", "en"):
        dup = [v for v, n in collections.Counter(o[k] for o in lines).items() if n > 1]
        assert not dup, (k, dup[:10])


def test_pool_lengths_and_hygiene():
    banned = ("傻", "蠢", "废物", "垃圾", "脑残", "智障", "妈", "爹", "滚", "死全家", "胖", "丑", "学历", "年龄",
              "idiot", "stupid", "trash", "retard", "dumb", "kys", "fat", "ugly")
    for o in C.load_pool(POOL):
        z, e = C.render(o, WORST, "zh"), C.render(o, WORST, "en")
        assert 4 <= len(z) <= C.MAX_LEN["zh"], (o["id"], z, len(z))
        assert 4 <= len(e) <= C.MAX_LEN["en"], (o["id"], e, len(e))
        assert "{" not in z + e and "\n" not in z + e and "@" not in z + e, o["id"]
        assert C.clean_comment(z, "zh") == z and C.clean_comment(e, "en") == e, o["id"]        # 清洗不会改它（没有 emoji / 网址）
        assert not re.search(r"\d+\.\d ?分|分数|评分|第 ?\d+ ?名|#\d|AI", z + e), (o["id"], z, e)   # 不写评分、名次、署名
        assert not any(b in z for b in banned), (o["id"], z)
        assert not any(re.search(rf"\b{b}\b", e.lower()) for b in banned if b.isascii()), (o["id"], e)


def test_mode_vocabulary():
    """大乱斗 / 斗魂的句子里没有峡谷专属的词；斗魂的句子不写死两个人；峡谷 / 斗魂专属的触发词只挂在自己的模式上。"""
    for o in raw():
        if o["mode"] in ("aram", "arena"):
            assert not any(w in o["zh"] for w in SR_WORDS), (o["id"], o["zh"])
            assert not C.sr_worded(o["zh"], o["en"]), (o["id"], o["en"])
        if o["mode"] == "arena":
            assert not any(w in o["zh"] or w in o["en"].lower() for w in ("你们俩", "duo", "双人")), o["id"]
        if o["trigger"] in C.SR_ONLY:
            assert o["mode"] == "sr", o["id"]
        if o["trigger"] in C.ARENA_ONLY:
            assert o["mode"] == "arena", o["id"]
    # mode = any 的句子带了峡谷词：只在峡谷用（运行时过滤），大乱斗 / 斗魂永远挑不到
    for o in C.load_pool(POOL):
        if o["mode"] == "any" and C.sr_worded(o["zh"], o["en"]):
            assert C.usable(o, "sr", "win") or C.usable(o, "sr", "loss")
            assert not any(C.usable(o, p, r) for p in ("aram", "arena", "generic") for r in ("win", "loss")), o["id"]
        if any(w in o["zh"] or w in o["en"].lower() for w in C.ARENA_BAN):
            assert not C.usable(o, "arena", "win") and not C.usable(o, "arena", "loss"), o["id"]


def test_coverage_two_lines_for_every_reachable_combination():
    pool = C.load_pool(POOL)
    thin = []
    for prof in PROFILES + ("generic",):
        for trig, results in C.reachable(prof).items():
            for res in results:
                # 带 `requires` 的句子不算（前提不成立时用不了）：每种组合都得有两句谁都能用的
                n = sum(1 for o in pool if o["trigger"] == trig and C.usable(o, prof, res) and not o["requires"])
                if n < 2:
                    thin.append((prof, trig, res, n))
    assert not thin, thin
    assert set(C.reachable("sr")) >= C.SR_ONLY and not (set(C.reachable("aram")) | set(C.reachable("arena"))) & C.SR_ONLY
    assert C.ARENA_ONLY <= set(C.reachable("arena")) and not set(C.reachable("sr")) & C.ARENA_ONLY


# ---------------------------------------------------------------- 选句准确度（表驱动）
def ctx(**kw):
    """一名玩家的本局事实（`commentary.player_context` 的形状）；没写的键 = 一局平平无奇的 30 分钟峡谷 5v5。"""
    c = dict(key="p", name="P", champion="X", role="MIDDLE", profile="sr", win=True, mvp=False, afk=False, rated=True, total=50.0,
             grank=3, n=5, pos=2, lobby_avg=50.0, med_deaths=5.0, k=4, d=5, a=6, best="", worst="", dims={}, share=0.20, tshare=0.20,
             mshare=0.20, kp=0.5, team_kills=25, cs=6.5, dead=3.0, mins=30.0, damage=18000.0, heal=0.0, cc=8.0, pentas=0, quadras=0,
             triples=0, gold_rank=3, gold_last=False, lane_cs=None, lane_adv=None, obj=None, vis=None, ganks=0, place=0, teams=2, band="top")
    c.update(kw)
    c["kda"] = (c["k"] + c["a"]) / max(1, c["d"])
    c.setdefault("dims", {})
    return c


D_HI = dict(kda=75, dmg=75, tank=55, farm=60, support=60, cc=40, map=50, survive=65)
D_LO = dict(kda=25, dmg=30, tank=35, farm=35, support=35, cc=30, map=35, survive=25)

# (说明, 事实, 必须是第一触发词 | None, 必须不出现的触发词)
PROFILES_TABLE = [
    ("QA 1b：全队第一但 0/10/10、低于平均 → 不夸 MVP", ctx(pos=0, mvp=True, win=False, total=44, k=0, d=10, a=10, role="UTILITY", dims=D_LO),
     "mediocre", ("mvp", "lost_but_best", "kda_clean", "support_enable")),
    ("QA 1b：1/3/1 的输局第一、低于平均", ctx(pos=0, mvp=True, win=False, total=47, k=1, d=3, a=1, dims=D_LO), "mediocre", ("mvp", "lost_but_best")),
    ("QA 1b：17/5/11 只是在强队里垫底", ctx(band="bottom", pos=3, total=66, k=17, d=5, a=11, share=0.3, dims=D_HI, lobby_avg=52),
     "decent_but_last", ("invisible", "feed", "carried", "no_damage", "absent")),
    ("QA 1b：9/3/10 的强队最低", ctx(band="bottom", pos=4, total=62, k=9, d=3, a=10, dims=D_HI), "decent_but_last", ("invisible", "feed", "carried")),
    ("真 MVP：赢、第一、高分", ctx(pos=0, mvp=True, total=72, k=13, d=1, a=5, share=0.33, dims=D_HI), "mvp", ("mediocre",)),
    ("输了但全队最好", ctx(pos=0, mvp=True, win=False, total=63, k=9, d=4, a=6, dims=D_HI), "lost_but_best", ("mvp", "mediocre")),
    ("第二名、伤害 38%", ctx(pos=1, total=61, k=11, d=6, a=5, share=0.38, dims=D_HI), "carry_damage", ("mvp", "mediocre")),
    ("QA 1c：没有控制的英雄不夸控制", ctx(pos=1, total=60, cc=3.0, dims=dict(D_HI, cc=80)), None, ("engage_cc",)),
    ("真的控到人：30 分钟 75 秒硬控", ctx(pos=1, total=60, cc=75.0, role="UTILITY", k=1, d=4, a=9, dims=dict(D_HI, cc=82, dmg=40, kda=55)),
     "engage_cc", ("mediocre",)),
    ("top 档但低于全场平均", ctx(pos=2, total=46, dims=D_LO), "mediocre", C.TOP_TRIGGERS[:13]),
    ("垫底、4/13/5 送", ctx(band="bottom", pos=4, win=False, total=30, k=4, d=13, a=5, dims=D_LO), "feed", ("decent_but_last", "carried")),
    ("垫底、赢了、表现差、没有具体毛病", ctx(band="bottom", pos=4, total=41, k=3, d=5, a=7, kp=0.5, dims=dict(D_LO, dmg=50)), "carried",
     ("decent_but_last", "feed", "dragged_down")),
    ("垫底、输了、参团 20%", ctx(band="bottom", pos=3, win=False, total=40, k=2, d=5, a=3, kp=0.2, dims=D_LO), "absent", ("carried", "decent_but_last")),
    ("垫底、核心位伤害 9%", ctx(band="bottom", pos=4, win=False, total=38, share=0.09, role="BOTTOM", dims=D_LO), "no_damage", ("carried",)),
    ("QA 1c：大乱斗里没有峡谷触发词", ctx(profile="aram", role="", band="bottom", pos=4, win=False, total=36, lane_cs=-60, lane_adv=-3000,
                               vis=0.0, obj=0.0, cs=1.0, dims=D_LO), None, tuple(C.SR_ONLY)),
    ("QA 应修 1：大乱斗死 11 次是常态（全场中位 11）", ctx(profile="aram", role="", band="bottom", pos=3, win=False, total=44, k=8, d=11, a=20,
                                         med_deaths=11.0, kp=0.6, dims=dict(D_LO, dmg=50)), None, ("feed",)),
    ("大乱斗真的送：19 死、全场中位 10", ctx(profile="aram", role="", band="bottom", pos=4, win=False, total=30, k=5, d=19, a=12,
                                med_deaths=10.0, kp=0.6, dims=dict(D_LO, dmg=50)), "feed", ()),
    ("QA 2：斗魂第 1 名", ctx(profile="arena", role="", n=3, pos=0, total=75, place=1, teams=6, dims=D_HI), "arena_first", ("mediocre",) + tuple(C.SR_ONLY)),
    ("斗魂第 5 名的队里垫底", ctx(profile="arena", role="", band="bottom", n=3, pos=2, win=False, total=30, place=5, teams=6, share=0.25, dims=D_LO),
     "arena_early_out", ("absent", "carried") + tuple(C.SR_ONLY)),
    ("斗魂第 2 名的队里伤害 12%", ctx(profile="arena", role="", band="bottom", n=3, pos=2, total=42, place=2, teams=6, share=0.12, dims=dict(D_LO, dmg=45)),
     "arena_passenger", ("arena_early_out", "absent")),
    ("挂机：没有短评", ctx(afk=True, total=0), "", ()),
]


@pytest.mark.parametrize("why,c,first,never", PROFILES_TABLE, ids=[r[0] for r in PROFILES_TABLE])
def test_trigger_selection_is_accurate(why, c, first, never):
    trigs = C.triggers_for(c)
    if first is not None:
        assert (trigs[0] if trigs else "") == first, (why, trigs)
    assert not set(trigs) & set(never), (why, trigs)
    assert all(C.TRIGGER_BAND[t] == c["band"] for t in trigs), trigs
    prof = c["profile"]
    assert not any((t in C.SR_ONLY and prof != "sr") or (t in C.ARENA_ONLY and prof != "arena") for t in trigs), trigs
    if c["afk"]:
        return
    assert set(trigs) <= set(C.reachable(prof)), trigs
    assert all(r in C.reachable(prof)[t] for t in trigs for r in (("win",) if c["win"] else ("loss",))), trigs
    # 挑出来的句子：档位、触发词、模式、胜负都对得上
    for lang in ("zh", "en"):
        g = {"lang": lang, "game_id": 7, "profile": prof}
        line = C.TemplateProvider().pick(g, dict(c, triggers=trigs))
        assert line["band"] == c["band"] and line["trigger"] in trigs, (why, line)
        assert C.usable(line, prof, "win" if c["win"] else "loss"), (why, line)
        assert 0 < len(C.render(line, c, lang)) <= C.MAX_LEN[lang]


def game(n=5, mode="CLASSIC", totals=(70, 60, 52, 45, 30), afk=(), profile="sr"):
    rep = P.sample_report()
    mine = [p for p in rep.players if p.mine][:n]
    others = [p for p in rep.players if not p.mine]
    rep.players = mine + others
    rep.mode = mode
    rep.score8 = {"profile": profile, "axes": list(C.DIM_ORDER), "na": []}
    for i, (p, t) in enumerate(zip(mine, totals)):
        p.total, p.afk, p.mvp, p.six = float(t), i in afk, i == 0, {k: int(t) for k in C.DIM_ORDER}
    for p in others:
        p.total, p.afk, p.mvp, p.six = 50.0, False, False, {k: 50 for k in C.DIM_ORDER}
    rep.sample = True
    return rep, mine


def test_bands_last_two_are_bottom_and_small_teams_follow_the_data():
    rep, mine = game()
    b = C.bands(rep)
    assert [b[p.key] for p in mine] == ["top", "top", "top", "bottom", "bottom"]
    rep, mine = game(totals=(70, 60, 52, 45, 0), afk=(4,))               # 挂机的人占着最后一名：毒舌不会顺移到第 3 名
    b = C.bands(rep)
    assert [b[p.key] for p in mine] == ["top", "top", "top", "bottom", "bottom"]
    assert mine[4] not in C.eligible(rep) and len(C.eligible(rep)) == 4
    rep, mine = game(n=3, totals=(70, 60, 30))                            # 3 人队（斗魂 3 × 6）：后 2 名
    assert [C.bands(rep)[p.key] for p in mine] == ["top", "bottom", "bottom"]
    rep, mine = game(n=2, totals=(70, 55))                                # 2 人：最后一名高于全场平均 → 不毒舌
    assert [C.bands(rep)[p.key] for p in mine] == ["top", "top"]
    rep, mine = game(n=2, totals=(70, 35))
    assert [C.bands(rep)[p.key] for p in mine] == ["top", "bottom"]
    rep, mine = game(n=1, totals=(20,))                                   # 单人：永远 top
    assert [C.bands(rep)[p.key] for p in mine] == ["top"]


def test_one_line_per_player_same_line_in_both_languages_and_no_repeats():
    for seed in range(1, 9):
        g = SIM.simulate(seed=seed, v5=True)
        rep = P.parse(g["eog"])
        P.attach_match(rep, {"match": g["match"], "timeline": g["timeline"], "rank": None})
        P.assign_titles(rep)
        st = rep.comments
        by_id = {o["id"]: o for o in C.load_pool()}
        keys = [p.key for p in C.eligible(rep)]
        assert set(st["zh"]) == set(st["en"]) == set(st["ids"]) == set(keys) and len(keys) == 5
        assert len(set(st["ids"].values())) == 5 and len(set(st["zh"].values())) == 5           # 一局内不重句
        b = C.bands(rep)
        for p in C.eligible(rep):
            line, c = by_id[st["ids"][p.key]], C.player_context(p, rep)
            assert line["band"] == b[p.key] == st["meta"][p.key]["band"]
            assert line["trigger"] in c["triggers"]
            assert st["zh"][p.key] == C.render(line, c, "zh") and st["en"][p.key] == C.render(line, c, "en")   # 中英是同一条
        again = P.parse(g["eog"])
        P.attach_match(again, {"match": g["match"], "timeline": g["timeline"], "rank": None})
        P.assign_titles(again)
        assert again.comments["ids"] == st["ids"]                                               # 同一局重算 = 同一句


def test_history_avoids_recent_lines_but_same_game_stays_put(tmp_path):
    rep, mine = game()
    P.rank_six(rep)
    path = str(tmp_path / "commentary_history.json")
    try:
        C.set_history(path)
        rep.sample, rep.game_id = False, 1001
        first = dict(C.assign(rep)["ids"])
        assert dict(C.assign(rep)["ids"]) == first                       # 同一局再算：历史里这一局自己不算数
        seen = {k: {v} for k, v in first.items()}
        for gid in range(1002, 1008):                                    # 同样的数据换对局 id：最近用过的句子先避开
            rep.game_id = gid
            ids = C.assign(rep)["ids"]
            for k, v in ids.items():
                c = C.player_context(next(p for p in mine if p.key == k), rep)
                free = [o for o in C.load_pool() if o["band"] == c["band"] and o["trigger"] in c["triggers"]
                        and C.usable(o, "sr", "win" if c["win"] else "loss")]
                if len(free) > len(seen[k]) + 4:                         # 池子够大时一定不重复
                    assert v not in seen[k], (gid, k, v)
                seen[k].add(v)
        data = json.load(open(path, encoding="utf-8"))
        chan = data.pop("ch:local")                                       # 频道历史：只存加盐散列 + 句子 id
        data.pop(C.SALT_KEY)
        assert all(len(rows) <= C.HISTORY_N for rows in data.values()) and set(data) == set(first)
        assert {r[0] for r in chan} == {C._history.token(g) for g in range(1001, 1008)} and all(r[1] in C.ids_of_pool() for r in chan)
        # 对局号不落盘：逐个字段比，不能在整串里找子串（十六进制散列里偶尔会碰巧含"1004"这样的数字串）
        assert not any(str(x) == str(g) for r in chan for x in r for g in range(1001, 1008))
        assert all(len(r) == 3 and len(r[0]) == 12 and len(r[2]) == 8 for r in chan)
        C.set_history(str(tmp_path / "missing" / "x.json"))              # 写不了也不影响出句
        rep.game_id = 2000
        assert C.assign(rep)["status"] == "ok"
    finally:
        C.set_history(None)


def test_missing_or_broken_pool_falls_back(tmp_path, monkeypatch):
    bad = tmp_path / "pool.json"
    bad.write_text("{not json", encoding="utf-8")
    monkeypatch.setattr(C, "pool_path", lambda: str(bad))
    rep, _mine = game()
    P.rank_six(rep)
    st = C.assign(rep)
    assert st["status"] in ("ok", "partial") and all(0 < len(s) <= 18 for s in st["zh"].values())
    bad.write_text(json.dumps([{"id": "x", "mode": "sr", "band": "top", "result": "any", "trigger": "feed", "zh": "错档", "en": "wrong band"},
                               {"id": "y", "mode": "any", "band": "top", "result": "any", "trigger": "lane_win", "zh": "峡谷词", "en": "x"}]),
                   encoding="utf-8")
    os.utime(bad, (1, 1))
    assert C.load_pool(str(bad)) == [dict(o) for o in C.FALLBACK]      # 不合格的条目全被跳过 → 保底


def test_ai_stub_gets_band_trigger_and_facts():
    rep, mine = game()
    P.rank_six(rep)
    seen = []

    class Fake(C.Provider):
        name = "ai"

        def generate(self, game_ctx, player_ctx, tone="roast"):
            seen.append(player_ctx)
            return "模型写的一句话。" if game_ctx["lang"] == "zh" else "A model line."
    try:
        C.set_provider("ai")
        assert C.AIProvider().generate({}, {}, "roast") == ""            # 2.1.0：空实现
        C.PROVIDERS["ai"] = Fake
        st = C.assign(rep)
        assert st["by"] == "ai" and set(st["zh"].values()) == {"模型写的一句话。"}
        assert all(c["band"] in C.BANDS and c["trigger"] in c["triggers"] and "k" in c and "share" in c for c in seen)
        assert {c["band"] for c in seen} == {"top", "bottom"}
    finally:
        C.PROVIDERS["ai"] = C.AIProvider
        C.set_provider("template")


def test_lines_that_say_last_only_go_to_the_last_player():
    """round 3 复看：倒数第二名拿到「垫底不丢人」是不准的——写着垫底 / 最后一名 / Last 的句子只给真的最后一名。"""
    pool = C.load_pool()
    last = [o for o in pool if C.says_last(o)]
    assert len(last) >= 5 and all(o["trigger"] == "decent_but_last" for o in last)
    assert not any(C.says_last(o) for o in pool if o["trigger"] == "no_farm")          # "经济垫底"说的不是名次
    for prof in ("sr", "aram", "arena"):                                             # 倒数第二也还有 ≥ 2 句可用
        for res in ("win", "loss"):
            ok = [o for o in pool if o["trigger"] == "decent_but_last" and C.usable(o, prof, res) and not C.says_last(o)]
            assert len(ok) >= 2, (prof, res)
    base = {"profile": "sr", "band": "bottom", "win": True, "triggers": ["decent_but_last"], "n": 5}
    for gid in range(40):
        g = {"game_id": gid, "lang": "zh"}
        fourth = C.TemplateProvider().pick(g, dict(base, key="a", pos=3))
        assert not C.says_last(fourth), fourth
    got = {C.TemplateProvider().pick({"game_id": gid, "lang": "zh"}, dict(base, key="b", pos=4))["id"] for gid in range(60)}
    assert got & {o["id"] for o in last}                                              # 最后一名照样能拿到这些句子
