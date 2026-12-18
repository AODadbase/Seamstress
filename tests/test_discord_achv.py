"""Discord「本局成就」段（2026-12-18 George 反馈）：档位带表情、每项一句说明、隐藏称号最前、不剧透、路人不记不显示、
机器人按看的人把自己的成就放最前；Webhook（V2 / embed）和机器人用同一个 postgame.ach_text，内容一致。"""
import json
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from seamstress import discord_bot as D  # noqa: E402
from seamstress import postgame as P  # noqa: E402
from seamstress import titles as T  # noqa: E402

TIERS = ("🌈", "🥇", "🥈")
TIER_WORDS = {"zh": r"棱彩|黄金|白银", "en": r"\b(?:Prismatic|Gold|Silver)\b"}
MEDALS = ("🏅", "🎖", "🥇", "🥈", "🥉", "🏆", "🏵")          # 奖牌类：成就段里一行最多一个（= 档位）
BOT = {"discord_mode": "bot", "discord_bot_token": "MTA" + "a" * 40 + ".Gx_yz-1", "discord_channel_id": "234567890123456789"}


def george_rep():
    """George 截图那一局的形状：4 人开黑 + 1 个路人；25 个组排称号、8 个解锁、隐藏称号有队友的也有路人的。"""
    rep = P.sample_report()
    names = ["scottstew", "Ako", "MaxCCfordinner", "AOD", "We Win Those"]
    for p, n in zip(rep.mine, names):
        p.name, p.tag = n, "NA1"
        p.party = n != "We Win Those"
    me = rep.mine[0]
    me.unlocked = ["games_10", "games_50", "wins_10"]
    rep.mine[1].unlocked = ["games_10", "games_50"]
    rep.mine[3].unlocked = ["games_10", "games_50", "wins_10"]
    me.hidden, me.new_hidden = ["nemesis"], ["nemesis"]
    rep.mine[2].hidden = ["first_blood", "penta"]
    rep.mine[4].hidden = ["nemesis", "bully"]                # 路人：不记、不显示
    rep.mine[4].unlocked = ["games_10"]                      # 就算有人塞进来也不显示
    rep.party_titles = [t[0] for t in T.PARTY[:25]]
    rep.new_party = rep.party_titles[:2]
    return rep


def items_of(text):
    """成就段里每一项的第一行（后面紧跟一行 -# 说明）。"""
    ls = text.split("\n")
    return [ln for i, ln in enumerate(ls) if i + 1 < len(ls) and ls[i + 1].startswith("-# ") and not ln.startswith(("**", "-# ")) and ln]


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_order_tiers_and_explanations(lang):
    rep = george_rep()
    s = P.ach_text(rep, lang, 1500)
    at = P.ACH_TX[lang]
    i_h, i_u, i_p = s.index(at["hid"]), s.index(at["unl"]), s.index(at["party"])
    assert i_h < i_u < i_p                                     # 隐藏称号最前 → 本局解锁 → 组排称号
    assert s.startswith(f"**{P.DTEXT[lang]['ach_title'].format(n=P.ach_count(rep))}**")
    its = items_of(s)
    assert its and all(sum(ln.count(t) for t in TIERS) == 1 for ln in its)     # 每项正好一个档位表情
    assert not re.search(TIER_WORDS[lang], "\n".join(its))     # 档位只出表情，不写"黄金 / Gold"
    lines = s.split("\n")
    for ln in lines:                                           # 奖牌只有档位那一个（图标、段标题都不用奖牌类表情）
        assert sum(ln.count(m) for m in MEDALS) <= 1, ln
    for ln in its:                                             # 每项下面一行说明（-# 小字），说明短、白话（不用 ≥ / ≤）
        expl = lines[lines.index(ln) + 1][3:]
        assert expl and len(expl) <= (24 if lang == "zh" else 60), expl
    assert not re.search(r"[≥≤]", s)
    assert "、" not in "".join(ln for ln in lines if ln.startswith("-# ")) or lang == "en"   # 说明里没有顿号名单
    assert "…" not in s and "||" not in s
    # 组排称号：前 3 项带说明，其余一行名字（"、"连，不带说明 / 档位），1500 字放得下 → 不写"另有 N 项"
    party = s[s.index(P.ACH_TX[lang]["party"]):].split("\n")
    assert len(items_of("\n".join(party))) == 3
    names = party[-1]
    sep = P.TEXT[lang]["sep"]
    want = [T.PARTY_BY_ID[t][2 if lang == "zh" else 3] for t in sorted(rep.party_titles, key=lambda t: (t not in rep.new_party, P._ACH_ORDER[T.rarity(t)]))]
    assert names == sep.join(P.md_escape(n) for n in want[3:])
    assert not names.startswith("-# ") and not any(t in names for t in TIERS)
    assert not re.search(r"-# 另有 \d+ 项" if lang == "zh" else r"-# \+\d+ more", s)
    tight = P.ach_text(rep, lang, 450)                         # 放不下名字行 → 才退回"另有 N 项"
    assert re.search(r"-# 另有 \d+ 项" if lang == "zh" else r"-# \+\d+ more", tight) and len(tight) <= 450


def test_explanations_are_short_for_the_whole_catalog():
    from seamstress import achgen as A
    cat = A.build()
    zh = [t[4] for t in T.HIDDEN] + [t[4] for t in T.PARTY] + [e["dzh"] for e in cat.entries]
    ls = [len(P.ach_explain(x, "zh")) for x in zh]
    assert sum(n <= 18 for n in ls) / len(ls) >= 0.9 and max(ls) <= 32
    assert P.ach_explain("被同一个敌人杀了 5 次以上") == "被同一敌人杀了 5 次以上"
    assert P.ach_explain("落后 8 个人头以上后翻盘获胜") == "落后 8 个人头以上后翻盘获胜"
    assert P.ach_explain("0 死且击杀 + 助攻 ≥ 10") == "0 死且击杀 + 助攻至少 10"
    assert P.ach_explain("有死亡但 KDA ≥ 15") == "有死亡但 KDA 至少 15"
    assert P.ach_explain("Lost with a KDA ≥ 5", "en") == "Lost with a KDA at least 5"
    assert not any(re.search(r"[≥≤]", P.ach_explain(x, "zh")) for x in zh)
    assert P.ach_explain("每位组排成员助攻都是击杀的两倍以上（10 助攻以上）") == "每人助攻都是击杀的两倍以上"
    assert P.ach_explain("累计对英雄伤害 1,000,000") == "累计伤害 100 万"
    assert P.ach_explain("Won after being 8+ kills behind (ARAM 6+)", "en") == "Won after being 8+ kills behind"


def test_randoms_are_not_shown_or_recorded(tmp_path):
    rep = george_rep()
    s = P.ach_text(rep, "zh", 4000)
    assert "We Win Those" not in s and "宿敌克星" not in s
    rnd = rep.mine[4]
    n = P.ach_count(rep)
    rnd.hidden, rnd.unlocked = [], []
    assert P.ach_count(rep) == n == 3 + 3 + 25          # 同一项几个人拿到算一项（初来乍到 ×3 → 1）
    rnd.hidden = ["nemesis", "bully"]
    d = P.game_detail(rep)
    rows = [q for t in d["teams"] for q in t["players"]]
    assert next(q for q in rows if q["name"] == rnd.name)["hidden"] == []
    assert next(q for q in rows if q["name"] == "MaxCCfordinner")["hidden"] == ["first_blood", "penta"]
    assert all(q["hidden"] == [] for q in rows if not q["me"] and not q["party"])
    # 名人堂：路人不进 players / hidden 首次记录
    hof = P.HallOfFame(str(tmp_path / "h.json"))
    rep.sample, rep.game_id = False, 42
    for p in rep.players:
        p.unlocked, p.new_hidden = [], []
    hof.record(rep)
    assert rnd.key not in hof.data["players"] and "bully" not in hof.data["hidden"]
    assert not rnd.unlocked and not rnd.new_hidden


def test_cloud_bound_player_counts_even_alone():
    """云端机器人：一个人绑定（不算开黑）也显示他自己的隐藏称号；没绑定的同队路人不显示。"""
    rep = george_rep()
    for p in rep.players:
        p.party, p.me, p.unlocked = False, False, []
    rep.party_titles = []
    assert P.ach_count(rep) == 0 and P.ach_text(rep, "zh") == ""
    rep.bound = {rep.mine[2].key}
    s = P.ach_text(rep, "zh")
    assert "MaxCCfordinner" in s and "We Win Those" not in s and P.ach_count(rep) == 2


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_no_spoilers_and_limits_on_every_path(lang):
    rep = george_rep()
    v2, _f = P.webhook_v2(rep, lang, {})
    assert "spoiler" not in json.dumps(v2) and "||" not in json.dumps(v2, ensure_ascii=False)
    texts = [c["content"] for box in v2["components"] for c in box["components"] if c["type"] == 10]
    assert sum(len(x) for x in texts) <= P.V2_TEXT_MAX <= 4000
    ach_box = v2["components"][-1]["components"][0]["content"]
    assert ach_box.startswith("**" + P.DTEXT[lang]["ach_title"].format(n=P.ach_count(rep))) and "…" not in ach_box
    for pl in (P.discord_payload(rep, lang), P.with_images(rep, P.discord_payload(rep, lang), lang)[0]):
        es = pl["embeds"]
        s = json.dumps({k: v for k, v in pl.items() if k != "_plain"}, ensure_ascii=False)
        assert "||" not in s
        assert all(len(e.get("description", "")) <= 4096 and len(e.get("title", "")) <= 256 for e in es)
        assert all(len(f["value"]) <= 1024 and len(f["name"]) <= 256 for e in es for f in e.get("fields", []))
        assert sum(P._embed_len(e) for e in es) <= 2200 <= 6000
        assert sum(e.get("description", "").count("\n") + 1 for e in es) <= P.EMBED_LINES
        ach = es[-1]
        assert ach["title"] == P.DTEXT[lang]["ach_title"].format(n=P.ach_count(rep)) and "…" not in ach["description"]
        assert ach["description"].startswith("**" + P.ACH_TX[lang]["hid"])
    b = D.bundle(rep, {**BOT, "language": lang})
    assert "||" not in b["ach"] and len(b["ach"]) <= 1500 and b["has_ach"]
    assert b["ach_by"] and all(len(t) <= 1500 and "||" not in t for t in b["ach_by"].values())


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_webhook_and_bot_show_the_same_items_in_the_same_order(lang):
    """机器人的"成就"按钮（1500 字）和 Webhook（按剩余预算）是同一个函数：Webhook 列出的每一项都是机器人那份的同一行、
    同一顺序；段标题（含总数）一样；少列的写进"另有 N 项"。"""
    rep = george_rep()
    bot = D.ach_text(rep, lang)
    v2 = P.webhook_v2(rep, lang, {})[0]["components"][-1]["components"][0]["content"]
    emb = P.discord_payload(rep, lang)["embeds"][-1]
    emb_full = f"**{emb['title']}**\n\n" + emb["description"]
    heads = lambda s: [ln for ln in s.split("\n") if ln.startswith("**")]          # noqa: E731
    for hook in (v2, emb_full):
        assert heads(hook) == heads(bot)
        hi, bi = items_of(hook), items_of(bot)
        pos = [bi.index(x) for x in hi]
        assert pos == sorted(pos) and len(hi) >= 3


def test_per_viewer_puts_their_own_first_and_default_otherwise():
    rep = george_rep()
    default = P.ach_text(rep, "zh")
    views = P.ach_views(rep, "zh")
    assert set(views) == {"scottstew#na1", "ako#na1", "maxccfordinner#na1", "aod#na1"}       # 路人没有自己的一份
    v = views["maxccfordinner#na1"]
    secs = [ln for ln in v.split("\n") if ln.startswith("**")]
    assert secs[1].startswith("**⭐ 你的成就 · 2**")                                         # 自己的最前
    own = v.split("\n\n")[1]
    assert "第一滴血" in own and "五杀传说" in own and "隐藏称号" in own and "MaxCCfordinner" not in own
    rest = v.split("\n\n", 2)[2]
    assert not any("MaxCCfordinner" in ln for ln in items_of(rest))                          # 自己的不重复列
    assert P.ach_text(rep, "zh", viewer="someone#else") == default                           # 对不上 → 默认版
    assert P.ach_text(rep, "zh", viewer=None) == default
    b = D.bundle(rep, {**BOT, "language": "zh"})
    assert b["ach"] == default and b["ach_by"] == views
    for v in (1, 2, 3, 4):                                                                    # 旧中转不认识 → 不发
        assert "ach_by" not in D.downgrade(b, v)


def test_per_viewer_keys_by_puuid_hash_when_known():
    """有 puuid → 键是 "p:" + friends.pid(puuid)（中转按绑定表的 puuid 算同一个值；改名也对得上、不存 Riot ID）。"""
    from seamstress.friends import pid
    rep = george_rep()
    for i, p in enumerate(rep.mine):
        p.key = f"puuid-{i}-" + "x" * 70
    views = P.ach_views(rep, "zh")
    want = {"p:" + pid(p.key) for p in rep.mine[:4]}
    assert set(views) == want and not any("#" in k for k in views)
    mx = rep.mine[2]
    v = views["p:" + pid(mx.key)]
    assert "⭐ 你的成就 · 2" in v
    mx.name = "RenamedLater"                                                     # 改名：键不变
    assert P.ach_vid(mx) == "p:" + pid(mx.key)
    assert P.ach_text(rep, "zh", viewer="maxccfordinner#na1") == P.ach_text(rep, "zh")


def test_relay_mock_picks_the_same_view_as_the_worker():
    """tests/mock_relay.ach_by_of / ach_for（= Worker 的 achByOf / achFor，relay_parity.md §4）：客户端发的键原样能存下，
    按绑定表的 puuid 挑到本人那份；绑定的 riot_id 旧了也不影响；没绑定 → ""（默认版）。"""
    import mock_relay as M
    rep = george_rep()
    for i, p in enumerate(rep.mine):
        p.key = f"puuid-{i}-" + "x" * 70
    b = D.bundle(rep, {**BOT, "language": "zh"})
    by = M.ach_by_of(b["ach_by"])
    assert by == b["ach_by"]
    me = rep.mine[2]
    assert "⭐ 你的成就" in M.ach_for(by, {"puuid": me.key, "riot_id": "OldName#NA1"})
    assert M.ach_for(by, {"puuid": "someone-else", "riot_id": "nobody#na1"}) == "" and M.ach_for(by, None) == ""
    junk = {"Ako #NA1": "a", "bad": 5, **{f"x{i}#1": "t" for i in range(12)}}
    got = M.ach_by_of(junk)
    assert len(got) == 10 and "ako#na1" in got and "bad" not in got


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_randoms_hidden_titles_absent_from_detail_view(lang):
    """路人不记（端到端）：discord_full 我方阵容每人一段（机器人详情 / 押注按钮的来源）里，路人的隐藏称号不出；队友的照出。"""
    rep = george_rep()
    li = 2 if lang == "zh" else 3
    full = P.discord_full(rep, lang, False, None)
    team = next(e for e in full["embeds"] if e.get("title") == P.DTEXT[lang]["team"])["description"]
    rnd = team[team.index("### We Win Those"):]
    assert T.HIDDEN_BY_ID["bully"][li] not in rnd and T.HIDDEN_BY_ID["nemesis"][li] not in rnd
    assert T.HIDDEN_BY_ID["penta"][li] in team and T.HIDDEN_BY_ID["nemesis"][li] in team    # 开黑队友的照出
    hl = json.dumps(full["embeds"], ensure_ascii=False)
    assert "— **We Win Those**" not in hl                                                     # 路人的解锁也不出
    d = D.detail
    assert callable(d)
