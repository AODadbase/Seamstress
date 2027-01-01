"""AI 台词提到阵容外的英雄（George 12-30：云端语音说了提莫，那局没有提莫）。规则在 seamstress/ai_champs.py。"""
from __future__ import annotations

import json
import logging
import os
import sys
import types

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
from seamstress import ai_champs as A, ai_comments as AC, ai_facts as F, ai_voice as AV, voice_script as VS  # noqa: E402

OURS = ("Yasuo", "Lee Sin", "Thresh", "Jinx", "Malphite")
THEIRS = ("Ahri", "Soraka", "Zed", "Lux", "Garen")


def rep(ours=OURS, theirs=THEIRS, mode="CLASSIC", names=None):
    ps = [types.SimpleNamespace(champion=c, champion_id=0, name=(names or {}).get(c, f"P{i}"), team=100 if i < len(ours) else 200)
          for i, c in enumerate(list(ours) + list(theirs))]
    return types.SimpleNamespace(players=ps, mode=mode, win=True)


def game(**k):
    return F.of(rep(**k), "")


def blocked(text, lang, **k):
    return F.contradicts(text, lang, game(**k)) == "foreign_champ"


# ---------------------------------------------------------------- 名表
def test_table_is_bundled_with_version_and_zh_names():
    t = A.table()
    assert len(t) >= 170 and A.version().count(".") >= 1
    assert t["Teemo"]["zh"] == "提莫" and t["Teemo"]["zh_title"] == "迅捷斥候" and t["MonkeyKing"]["en"] == "Wukong"
    assert all(r["zh"] and r["en"] for r in t.values())


def test_generator_builds_from_summaries():
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
    import gen_champ_names as G
    en = [{"id": 17, "name": "Teemo", "alias": "Teemo"}, {"id": -1, "name": "None", "alias": "None"},
          {"id": 60012, "name": "Variant", "alias": "Jade_Alistar"}]
    zh = [{"id": 17, "name": "迅捷斥候", "description": "提莫", "alias": "Teemo"}]
    d = G.build(en, zh, "16.24")
    assert d["patch"] == "16.24" and list(d["champs"]) == ["17"]
    assert d["champs"]["17"] == {"alias": "Teemo", "en": "Teemo", "zh": "提莫", "zh_title": "迅捷斥候"}


def test_resolve_by_any_name_and_zh_name():
    for s in ("Teemo", "teemo", "提莫", "迅捷斥候"):
        assert A.resolve(s) == "Teemo", s
    assert A.resolve("", 17) == "Teemo" and A.resolve("提姆", 17) == "Teemo"       # 名字认不出（繁体 / 韩文客户端）→ 用 id
    assert A.resolve("???", 0) == ""
    assert A.zh_name("MonkeyKing") == "孙悟空" and A.zh_name("Lee Sin") == "李青"


# ---------------------------------------------------------------- 第 2 步：中文台词给中文英雄名
def test_zh_prompt_gets_chinese_champion_names_from_english_ids():
    """云端拿到的是 match-v5 的英文代号：中文台词里给中文名，不让模型自己翻。"""
    assert VS.champ_spoken("Teemo", "zh", 17) == "提莫"
    assert VS.champ_spoken("MonkeyKing", "zh", 62) == "孙悟空"
    assert VS.champ_spoken("迅捷斥候", "zh") == "迅捷斥候" and VS.champ_spoken("盲僧", "zh") == "盲僧"   # 中文客户端的名字原样用
    assert VS.champ_spoken("提莫", "en") == "Teemo"                                # 没有客户端目录（云端）也念得出英文名
    assert VS.champ_spoken("Teemo", "en") == "Teemo"


# ---------------------------------------------------------------- 中文
ZH_BLOCK = [
    "提莫这把种满了蘑菇", "迅捷斥候今天真能苟", "这局的易大师切得太狠", "剑圣进场直接秒人", "对面的猴子，一棍子打穿",
    "玩猴子的那位太猛了", "选蝎子的那位今天真行", "猴子的大招控了三个", "机器人的大招钩中了", "玩狗头的那位拉满了", "女警的大招一枪带走", "卡牌的大招传送过来",
    "孙悟空一棍子敲晕三个", "盖伦之外还有个德莱厄斯", "蛮王开大硬扛", "Teemo 这把真能苟", "风女一个大招全吹飞",
    "刀妹进场五杀", "诺手这把拉满了", "火男一个大全场着火", "妖姬秒了对面后排", "冰鸟一堵墙封路",
]
ZH_PASS = [
    "亚索这把真能扛", "李青的大招踢得好", "盲僧进场踢人", "瞎子这把真行", "锤石钩子钩得准", "金克丝五杀",
    "墨菲特一个大招全场起飞", "石头人敲不动", "对面的阿狸太能跑", "劫的大招秒了我们后排", "拉克丝一个光棱全收",
    "索拉卡奶不过来", "盖伦转圈转晕了", "石头都比你硬", "这局像只猴子上蹿下跳", "蘑菇长满了野区", "下次别送了",
    "队里的机器人都比你会玩", "宝石一样的操作", "大树底下好乘凉", "老鼠见了都绕路", "狐狸尾巴露出来了",
    "像个探险家到处逛", "酒桶都喝空了", "这把真的有点东西", "伤害高得离谱", "全场最佳就是你", "人在场上魂在泉水",
    "一套连招打满", "开团时机太准", "蔚蓝的天空下送了八个", "易如反掌拿下", "劫后余生的一局", "刀锋般的走位",
    "寒冰一样的手感", "风一样的男子", "小炮仗点得响", "牛头不对马嘴的团", "卡牌打得很臭", "暴走的节奏",
    "狗头保命，这把真菜", "像上了发条一样", "女警都来了也救不了", "挖掘机技术哪家强", "像个稻草人站着",
    # reviewer 12-30 找出来的误拦
    "你这个机器人", "你这个瞎子地图都不看", "你这个猴子", "你这个石头脑袋", "那个老鼠", "你就是那个寡妇", "这个狼人杀",
    "这个蜘蛛侠", "这个宝石不值钱", "你这个大树杈", "开发条件太差", "拿武器也打不过", "瞎子大概都比你看得清", "机器人的大脑",
    "太容易被秒了", "交易闪现", "晚霞的大片", "你真是个大发明家", "法外狂徒一样乱冲", "堕落天使下凡", "时间刺客偷走了你的操作",
    "曙光女神都照不亮你", "赏金猎人来收账了", "武器大师级别的乱砍", "你这个皇子病", "对面的石头脑袋真硬",
    # 复审 2：骂人句式、普通名词里的英雄名
    "对面那个瞎子都看不见我", "对面那个大嘴一直在喷", "我们那个船长又在乱指挥", "我们的大头把把送", "对面那个寡妇又在骂人",
    "对面的牛头在乱叫", "我方的机器人都比你有感情", "对面的猴子就会乱跳", "德玛西亚！冲啊", "你就是个祖安狂人",
    "小法师别急", "开着兰博基尼送人头", "凯尔特人都没你会跑", "扎克伯格来了也救不了", "机械公敌一样的操作",
]


@pytest.mark.parametrize("t", ZH_BLOCK)
def test_zh_foreign_champion_is_blocked(t):
    assert blocked(t, "zh"), t


@pytest.mark.parametrize("t", ZH_PASS)
def test_zh_lineup_and_plain_words_pass(t):
    assert not blocked(t, "zh"), t


# ---------------------------------------------------------------- 英文
EN_BLOCK = [
    "Teemo shroomed the whole jungle", "Master Yi cleaned up the fight", "The enemy Wukong cloned through us",
    "MF ulted the whole team", "Cait trapped everyone", "J4 dropped the cage", "TF ulted top and stole it",
    "Darius dunked twice", "Brand's ult hit five", "played Karma and won lane", "Kha jumped the carry",
    "Fiora split the map open", "the enemy Blitz hooked our support", "on Twitch he shredded", "Ezreal poked all game",
    "their Kat reset into a penta", "Heimer turrets everywhere", "Riven's combo deleted us",
]
EN_PASS = [
    "Yasuo carried hard", "Lee Sin kicked the carry", "Lee kicked their mid", "Thresh hooked everything", "Jinx got a penta",
    "Malphite ulted five", "Ahri charmed our jungler", "Zed's ult killed our ADC", "Lux rooted three", "Garen spun to win",
    "Soraka kept them alive", "That was a jinx on the whole team", "What a brand new way to lose", "Bad karma this game",
    "He'll twitch every time he sees a gank", "A real graves-diving performance", "Rumble in the jungle again",
    "Poppy music in the lobby", "Talon-sharp timing", "A vex of a game", "Thresh the grain", "The fizz went flat",
    "Pure karma for that flash", "Diamond hands, bronze plays", "Total sightseeing tour", "Held the front like a wall",
    "Assists everywhere", "Never died, never mattered", "Five kills, nine assists", "He was the brand ambassador of feeding",
    "No one outplayed him", "MVP and it shows", "Shotcalling saved us", "Vision was a dream", "The comeback was real",
    "Perfect engage timing", "Damage maxed out", "A clean sweep", "Good game everyone", "Pure carry energy",
    "Ez game.", "That's an MF move", "Blitz through the jungle", "GP and gold lead", "LB for pounds", "Kat nap after laning",
    "Sera, sera, whatever", "Cass is short for cassette", "Kass and Kalm", "Noc noc, who's there",
]


@pytest.mark.parametrize("t", EN_BLOCK)
def test_en_foreign_champion_is_blocked(t):
    assert blocked(t, "en"), t


@pytest.mark.parametrize("t", EN_PASS)
def test_en_lineup_and_plain_words_pass(t):
    assert not blocked(t, "en"), t


# ---------------------------------------------------------------- 阵容口径
def test_enemy_champions_may_be_mentioned():
    assert not blocked("对面的阿狸太能跑", "zh") and not blocked("Zed's ult killed our ADC", "en")


def test_arena_counts_the_whole_lobby():
    lobby = ("Yasuo", "Lee Sin", "Teemo", "Jinx", "Malphite", "Ahri", "Soraka", "Zed", "Lux", "Garen", "Darius", "Fiora",
             "Caitlyn", "Ezreal", "Riven", "Brand")
    g = F.of(rep(ours=lobby[:2], theirs=lobby[2:], mode="CHERRY"), "arena")
    assert F.contradicts("提莫那组先出局了", "zh", g) == ""
    assert F.contradicts("孙悟空那组先出局了", "zh", g) == "foreign_champ"


def test_aram_counts_both_teams():
    g = F.of(rep(mode="ARAM"), "aram")
    assert F.contradicts("对面的拉克丝一直在放光", "zh", g) == "" and F.contradicts("提莫一直在放蘑菇", "zh", g) == "foreign_champ"


def test_player_named_like_a_champion_is_not_foreign():
    assert not blocked("Teemo carried this one", "en", names={"Yasuo": "Teemo"})


def test_unknown_lineup_is_not_checked():
    assert not blocked("提莫这把种满了蘑菇", "zh", ours=("Yasuo", "???", "Thresh", "Jinx", "Malphite"))


def test_lineup_names_are_masked_before_looking_for_others():
    """本局的「李青」先抹掉：不会把它的一部分当成别的英雄；中文台词里夹着英文名也认。"""
    assert not blocked("李青和Lee Sin说的是同一个人", "zh")
    assert blocked("Teemo这把真能苟", "zh")


# ---------------------------------------------------------------- 接到语音和短评
def _voice_game():
    return game()


def test_voice_clean_rejects_foreign_champion_with_its_own_code(caplog):
    with caplog.at_level(logging.INFO, logger="seamstress.ai_voice"):
        with pytest.raises(AV.AIError) as e:
            AV.clean("提莫这把种满了蘑菇，亚索也拉满了。", "zh", 20.0, game=_voice_game())
    assert e.value.detail == "text_champ"
    msg = "\n".join(r.getMessage() for r in caplog.records)
    assert "Teemo" in msg and "P0" not in msg and "提莫这把" not in msg                   # 只记代号，不记台词和玩家名


def test_voice_clean_keeps_lineup_champions():
    assert AV.clean("亚索这把真能扛，墨菲特一个大招全场起飞。", "zh", 20.0, game=_voice_game())


def test_pass_log_lists_mentioned_champions_only(caplog):
    with caplog.at_level(logging.INFO, logger="seamstress.ai_voice"):
        AV._champ_ok_log("亚索这把真能扛", "zh", _voice_game())
    msg = "\n".join(r.getMessage() for r in caplog.records)
    assert "Yasuo" in msg and "亚索这把" not in msg and "认出 10 个" in msg


def test_comment_check_rejects_foreign_champion_and_rewrite_explains_it():
    with pytest.raises(AC._Bad, match="champ"):
        AC.check("提莫这把真能苟", "zh", 18, game=game())
    _, user = AC.rewrite_prompt("s", "u", {"p1": "champ"})
    assert "没有的英雄" in user


def test_mentioned_lists_aliases():
    assert A.mentioned("亚索和提莫", "zh") == frozenset({"Yasuo", "Teemo"})
    assert A.mentioned("nothing here", "en") == frozenset()


def test_replay_tool_counts_blocked_sentences(tmp_path):
    import ai_eval as E
    rows = [{"id": "a", "case": "blowout_win", "lang": "zh", "target": "voice", "text": "提莫这把真能苟。"},
            {"id": "b", "case": "blowout_win", "lang": "zh", "target": "comments",
             "text": json.dumps({"p1": {"zh": "亚索这把真能扛", "en": "Yasuo held it."}, "p1b": {"zh": "孙悟空一棍子", "en": "Wukong."}},
                                ensure_ascii=False)}]
    (tmp_path / "records.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")
    r = E.champ_replay([str(tmp_path), str(tmp_path / "missing")])
    assert r["sentences"] == 5 and r["blocked"] == 3 and r["rate"] == 0.6


def test_lineup_title_containing_another_nickname_is_not_foreign():
    """「德玛西亚之翼」（奎因的称号）里有盖伦的外号「德玛」：本局有奎因、没有盖伦 → 先抹掉本局的名字，不误拦。"""
    k = dict(ours=("Yasuo", "Quinn", "Thresh", "Jinx", "Malphite"), theirs=("Ahri", "Soraka", "Zed", "Lux", "Darius"))
    assert not blocked("德玛西亚之翼一路飞过来", "zh", **k)
    assert blocked("德玛的大招砍死了后排", "zh", **k)


def test_lineup_names_are_masked_before_looking_for_foreign_ones(monkeypatch):
    """只有「先抹掉本局英雄的名字」这一步能挡住：本局小鱼人的「小鱼人」里含（假设的）别人强外号「鱼人」。"""
    monkeypatch.setitem(A.NICK_ZH, "Nami", (("鱼人",), ()))
    k = dict(ours=("Fizz", "Quinn", "Thresh", "Jinx", "Malphite"), theirs=("Ahri", "Soraka", "Zed", "Lux", "Darius"))
    assert not blocked("小鱼人这波秀了", "zh", **k)
    assert blocked("鱼人这波秀了", "zh", **k)


def test_reviewer_r3_plain_words_and_slang_are_not_foreign():
    """复审 3：普通名词 / 人名里含英雄名，英文 TF 当脏话缩写。"""
    k = dict(ours=("Yasuo", "Quinn", "Thresh", "Jinx", "Malphite"), theirs=("Ahri", "Soraka", "Zed", "Lux", "Darius"))
    for t in ("他今天像小龙女一样仙", "像洛克王国里一样", "跟洛克人似的", "洛克菲勒都没你有钱", "维克托雨果说过", "梅尔吉布森", "格温·史蒂芬妮"):
        assert not blocked(t, "zh", **k), t
    for t in ("TF was that play?", "TF just happened"):
        assert not blocked(t, "en", **k), t
    assert blocked("played TF and got gold card", "en", **k) or blocked("TF's ult saved us", "en", **k)
    assert blocked("稻草人的大招开得好", "zh", **k)
    assert blocked("Fiddle came out of the bush", "en", **k)
    assert "Garen" not in A.mentioned("德玛西亚！", "zh")


def test_master_yi_is_spoken_as_yi_dashi():
    assert VS.champ_spoken("MasterYi", "zh", 11) == "易大师"


def test_english_short_names_in_hero_context_are_still_caught():
    for t in ("on MF he carried", "Ez's ult sniped our ADC", "Blitz's hook landed", "played Kat and got reset"):
        assert blocked(t, "en"), t


def test_replay_cli_fails_over_max_rate_and_tolerates_no_runs(tmp_path, capsys):
    import ai_eval as E
    (tmp_path / "records.jsonl").write_text(json.dumps({"id": "a", "case": "blowout_win", "lang": "zh", "target": "voice",
                                                         "text": "提莫这把真能苟。"}, ensure_ascii=False), encoding="utf-8")
    assert E.main(["champ-replay", "--max-rate", "0.01", str(tmp_path)]) == 1
    assert E.main(["champ-replay", "--max-rate", "0.01"]) == 0


KNOWN_MISS_ZH = ["对面的猴子一棍子打穿", "对面的机器人又钩中了", "对面的女警又架了夹子"]


@pytest.mark.parametrize("t", KNOWN_MISS_ZH)
def test_known_misses_are_accepted_to_avoid_false_blocks(t):
    """宁可漏（PM 12-30）：「对面的 + 普通词外号 + 又 / 都 / 一棍子」和骂人句式分不开，不拦。"""
    assert not blocked(t, "zh"), t


def test_lineup_short_name_does_not_erase_a_longer_foreign_name():
    """PM 01-01：本局有洛（Rakan，单字名），先抹「洛」会把阵容外的「俄洛伊」「瓦洛兰之盾」抹坏、查不出来。"""
    k = dict(ours=("Rakan", "Yasuo", "Thresh", "Jinx", "Malphite"), theirs=("Ahri", "Soraka", "Zed", "Lux", "Darius"))
    assert blocked("俄洛伊这把十杀两死，伤害全队最高。", "zh", **k)
    assert blocked("瓦洛兰之盾站得很稳。", "zh", **k)
    assert not blocked("洛这把开团开得好。", "zh", **k)


def test_every_lineup_name_inside_a_longer_foreign_name_is_still_caught():
    """全表扫一遍：阵容里任何一个英雄的名字（强 / 弱，含单字名劫、蔚、洛、霞、烬）只要被阵容外某个英雄的强名字包含，
    那个强名字照样拦得住。表里有这种包含关系的对数也钉住，名表更新多出新的就会看到。"""
    t = A.table()
    base = ["Thresh", "Jinx", "Malphite", "Ahri", "Soraka", "Zed", "Lux", "Darius"]
    pairs = []
    for lg in ("zh", "en"):
        for x in t:
            mine = [m for m in sum(A._names(x, lg), ()) if m]
            for y in t:
                if y == x:
                    continue
                for big in A._names(y, lg)[0]:
                    if any(m != big and m in big for m in mine):
                        pairs.append((lg, x, y, big))
                        allowed = frozenset([x] + [b for b in base if b not in (x, y)][:7])
                        line = f"{big}这把打得很好。" if lg == "zh" else f"{big} played well."
                        assert A.foreign(line, lg, allowed), (lg, x, y, big)
    assert len(pairs) >= 7, pairs


def test_latin_nickname_in_chinese_needs_letter_boundaries():
    """中文句子里的英文外号（VN = 薇恩）前后不能是字母：「OVN」「VNC」不算，「对面VN」算。"""
    k = dict(ours=("Yasuo", "Quinn", "Thresh", "Jinx", "Malphite"), theirs=("Ahri", "Soraka", "Zed", "Lux", "Darius"))
    assert blocked("对面VN这把打得很凶。", "zh", **k)
    assert not blocked("这波OVN的信号不太好。", "zh", **k)
    assert not blocked("连上VNC看了一眼回放。", "zh", **k)
