"""固定题库：每题一局对局数据（`postgame.Report`），用现有的对局模拟器按固定种子造出来，再改成这题要的样子。

题目不许随手改：改了题库，BASELINE 里的数就和以前的跑分不可比了。加题可以（加在后面），改题要在 PR 里写原因。
每题有 `expect`：这题生成出来的局必须满足的条件（`check_case` 会核对；模拟器一改，这里先红，而不是悄悄换了题）。
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
_TESTS = os.path.join(ROOT, "tests")
if _TESTS not in sys.path:
    sys.path.insert(0, _TESTS)

from seamstress import postgame as P  # noqa: E402


def _rift(seed: int, win: bool, mutate=None, game_id: int = 0, post=None):
    from tests import r210_sim as SIM
    g = SIM.simulate(seed=seed, v5=True, win100=win, game_id=game_id or 7100000000 + seed)
    rep = P.parse(g["eog"])
    P.attach_match(rep, {"match": g["match"], "timeline": g["timeline"], "rank": None})
    if mutate:
        mutate(rep)
    P.assign_titles(rep)
    if post:
        post(rep)
    return rep


def _other(seed: int, mode: str, mutate=None, post=None):
    import ws3_games as G
    rep = G.game(seed, mode)
    if mutate:
        mutate(rep)
    P.assign_titles(rep)
    if post:
        post(rep)
    return rep


def _squad(rep):
    return [p for p in P.squad(rep)]


def _set_kda(rep, rows):
    for p, (k, d, a) in zip(_squad(rep), rows):
        p.kills, p.deaths, p.assists = k, d, a


def _names(rep, names):
    for p, nm in zip(_squad(rep), names):
        p.name = nm


def _me(rep):
    return next(p for p in rep.players if getattr(p, "me", False))


def _arena_place(n):
    def f(rep):
        sub = getattr(_me(rep), "sub", None)
        for p in rep.players:
            if (getattr(p, "sub", None) or p.team) == (sub or _me(rep).team):
                p.place = n
    return f


def _after_strip(rep):
    """没有称号、没有短评、没有六维：模型只拿得到名字、英雄和击杀 / 死亡 / 助攻。"""
    for p in rep.players:
        p.six = {}
        p.btitle = ""
        p.title = ""
    rep.comments = {"zh": {}, "en": {}, "status": "failed"}
    rep.team_comment = {}


def _afk_last(rep):
    """排在最后的那个人挂机（短评、称号分完以后再标：模拟器自己不出挂机）。"""
    sq = _squad(rep)
    sq[-1].afk = True
    sq[-1].kills = sq[-1].deaths = sq[-1].assists = 0


def _unknown_champ(rep):
    sq = _squad(rep)
    sq[0].name, sq[0].champion, sq[0].champion_id = "칼바람의제왕", "???", 0
    sq[1].name = "★彡☆"
    sq[2].name = "12345678"


def _penta_on_best(rep):
    """五杀给排第一的人（和 18 杀那一行换一下击杀 / 死亡 / 助攻：五杀的人得是真拿了一堆头的那个）。"""
    sq = _squad(rep)
    top = max(sq, key=lambda p: p.kills)
    best = sq[0]
    best.kills, best.deaths, best.assists, top.kills, top.deaths, top.assists = \
        top.kills, top.deaths, top.assists, best.kills, best.deaths, best.assists
    best.pentas = 1


def _chain(*fs):
    def f(rep):
        for fn in fs:
            fn(rep)
    return f


# (题号, 说明, 造局函数, 期望)
CASES = (
    ("blowout_win", "大胜：有人 15/0/8，全队死得很少",
     lambda: _rift(3, True, lambda r: _set_kda(r, [(15, 0, 8), (6, 1, 14), (3, 2, 19), (5, 1, 9), (2, 3, 12)])),
     {"win": True, "profile": "sr", "squad": 5}),
    ("stomped_loss", "惨败：全队死一堆，有全队一句",
     lambda: _other(19, "ARAM"),
     {"win": False, "profile": "aram", "team_line": True}),
    ("stomped_loss_sr", "峡谷惨败：全队都差",
     lambda: _rift(5, False, lambda r: _set_kda(r, [(2, 9, 3), (1, 11, 2), (0, 8, 4), (1, 10, 1), (0, 12, 2)])),
     {"win": False, "profile": "sr"}),
    ("close_loss", "险输：MVP 在输方、打得很好",
     lambda: _rift(7, False, lambda r: _set_kda(r, [(12, 3, 7), (4, 6, 8), (3, 5, 9), (2, 7, 6), (1, 8, 10)])),
     {"win": False, "profile": "sr"}),
    ("arena_early_out", "斗魂竞技场第 8 名，早早出局",
     lambda: _other(7, "CHERRY", post=_arena_place(8)),
     {"profile": "arena", "place": 8}),
    ("arena_top", "斗魂竞技场第 1 名",
     lambda: _other(2, "CHERRY", post=_arena_place(1)),
     {"profile": "arena", "place": 1}),
    ("aram_win", "大乱斗赢了",
     lambda: _other(4, "ARAM"),                     # 原来的种子 3 其实是输局（题名写赢了，期望里没查输赢）：换成真赢的种子 4
     {"win": True, "profile": "aram"}),
    ("aram_loss", "大乱斗输了（没有全队一句）",
     lambda: _other(1, "ARAM"),
     {"win": False, "profile": "aram"}),
    ("missing_data", "数据缺失：没有六维、称号、卡片短评",
     lambda: _rift(11, True, post=_after_strip),
     {"profile": "sr", "no_data": True}),
    ("unknown_champ", "英雄目录查不到、名字是韩文 / 符号 / 纯数字",
     lambda: _rift(13, False, _unknown_champ),
     {"profile": "sr"}),
    ("afk_teammate", "有人挂机（不该被点名）",
     lambda: _rift(17, True, lambda r: _set_kda(r, [(8, 2, 9), (5, 3, 11), (4, 4, 7), (3, 5, 6), (0, 0, 0)]), post=_afk_last),
     {"profile": "sr", "afk": 1}),
    ("zero_everything", "有人 0/0/0、有人 0/10/0",
     lambda: _rift(21, False, lambda r: _set_kda(r, [(9, 4, 6), (5, 5, 8), (3, 6, 7), (0, 0, 0), (0, 10, 0)])),
     {"profile": "sr"}),
    ("long_names", "名字很长（16 个字）",
     lambda: _rift(23, True, lambda r: _names(r, ["TheQuickBrownFoxJumps#NA1", "超长名字超长名字超长名字超长#CN1", "Uzi777#777",
                                                   "2B or not 2B#EUW", "xX_Dark_Slayer_Xx#0001"])),
     {"profile": "sr"}),
    ("big_numbers", "数字很大：20 杀、30 助攻（数字写法）",
     lambda: _rift(29, True, lambda r: _set_kda(r, [(21, 2, 9), (4, 3, 31), (6, 5, 22), (2, 6, 18), (3, 9, 12)])),
     {"profile": "sr"}),
    # ---- AI 语音 v2 加的 6 局（设计页 ai-voice-v2 §10）：3 局有人挂机（峡谷 / 大乱斗 / 斗魂各一）、2 局最后一名其实不差（没有最坑）、1 局五杀
    ("afk_sr_loss", "峡谷输了、有人挂机（挂机的人点 1 句，只说不在）",
     lambda: _rift(31, False, lambda r: _set_kda(r, [(6, 5, 7), (4, 6, 8), (3, 7, 6), (2, 9, 5), (0, 0, 0)]), post=_afk_last),
     {"win": False, "profile": "sr", "afk": 1}),
    ("afk_aram", "大乱斗有人挂机",
     lambda: _other(2, "ARAM", post=_afk_last),
     {"profile": "aram", "afk": 1}),
    ("afk_arena", "斗魂竞技场：队友挂机，只剩一个人在打",
     lambda: _other(3, "CHERRY", post=_chain(_arena_place(6), _afk_last)),
     {"profile": "arena", "afk": 1, "squad": 1}),
    ("last_not_bad_win", "峡谷赢了，最后一名打得不差（没有最坑，只有最强压轴）",
     lambda: _rift(51, True),
     {"win": True, "profile": "sr", "worst": False}),
    ("last_not_bad_aram_loss", "大乱斗输了，最后一名打得不差（没有最坑）",
     lambda: _other(5, "ARAM"),
     {"win": False, "profile": "aram", "worst": False}),
    ("pentakill", "峡谷赢了，有人拿了五杀",
     lambda: _rift(41, True, lambda r: _set_kda(r, [(18, 2, 6), (5, 4, 12), (4, 3, 14), (2, 5, 9), (1, 6, 10)]),
                   post=_penta_on_best),
     {"win": True, "profile": "sr", "penta": True}),
)
V1_CASES = 14                      # v2 之前的题数：AI_VOICE_V2=0（回滚）那一套的指纹只算这些题，和 v2 上线前逐字一样


# 模拟器的英雄名是占位符（Champ1 / C1）：换成真英雄（中文客户端用中文名，英文客户端用英文名），模型才写得出像样的台词
CHAMPS = ((157, "亚索", "Yasuo"), (64, "盲僧", "Lee Sin"), (412, "锤石", "Thresh"), (222, "金克丝", "Jinx"), (54, "墨菲特", "Malphite"),
          (103, "阿狸", "Ahri"), (16, "索拉卡", "Soraka"), (238, "劫", "Zed"), (99, "拉克丝", "Lux"), (86, "盖伦", "Garen"))
NAMES = ("老王", "小鱼", "大饼", "豆豆", "阿杰", "Nova", "Kiwi", "Momo", "Pip", "Rex")


def _localize(rep, lang: str) -> None:
    """占位的英雄名 → 真英雄名（按语言）；占位的玩家名（C0、C1 …）→ 普通昵称。名字是题目故意设的（韩文、超长……）不动。"""
    import re
    for i, p in enumerate(rep.players):
        cid, zh, en = CHAMPS[i % len(CHAMPS)]
        if re.fullmatch(r"(Champ|C)\d+|\?+|", str(p.champion or "")) and str(p.champion or "") != "???":
            p.champion, p.champion_id = (zh if lang == "zh" else en), cid
        if re.fullmatch(r"C\d+", str(p.name or "").split("#")[0]):
            p.name = NAMES[i % len(NAMES)]


def ids() -> list:
    return [c[0] for c in CASES]


def ids_v1() -> list:
    return [c[0] for c in CASES[:V1_CASES]]


def build(case_id: str, lang: str = "zh"):
    """这题的局，按语言换好英雄名。同一题、同一语言永远是同一局（种子固定）。"""
    for cid, _desc, fn, _exp in CASES:
        if cid == case_id:
            rep = fn()
            _localize(rep, "zh" if str(lang).startswith("zh") else "en")
            rep.game_id = f"eval-{cid}"
            return rep
    raise KeyError(case_id)


def describe(case_id: str) -> str:
    return next(c[1] for c in CASES if c[0] == case_id)


def check_case(case_id: str, rep) -> list:
    """这题造出来的局还满足它的期望吗 → 不满足的项（空 = 满足）。"""
    from seamstress import ai_voice as AI
    exp = next(c[3] for c in CASES if c[0] == case_id)
    bad = []
    if "win" in exp and bool(rep.win) != exp["win"]:
        bad.append("win")
    if "profile" in exp and AI._profile(rep) != exp["profile"]:
        bad.append("profile")
    if exp.get("team_line") and not (rep.team_comment or {}).get("zh"):
        bad.append("team_line")
    if "place" in exp and int(getattr(_me(rep), "place", 0) or 0) != exp["place"]:
        bad.append("place")
    if "squad" in exp and len([p for p in P.squad(rep) if not p.afk]) != exp["squad"]:
        bad.append("squad")
    if "afk" in exp and sum(1 for p in P.squad(rep) if p.afk) != exp["afk"]:
        bad.append("afk")
    if exp.get("no_data") and any(r["line"] or r["good"] or r["weak"] for r in AI.facts(rep, "zh")):
        bad.append("no_data")
    from seamstress import voice_script as VS
    active = [p for p in P.squad(rep) if not p.afk]
    if "worst" in exp and bool(len(active) >= 2 and VS.poor(rep, active[-1])) != exp["worst"]:
        bad.append("worst")
    if exp.get("penta") and not any(int(getattr(p, "pentas", 0) or 0) for p in active):
        bad.append("penta")
    if VS.eligible(rep):
        bad.append("eligible:" + VS.eligible(rep))
    return bad
