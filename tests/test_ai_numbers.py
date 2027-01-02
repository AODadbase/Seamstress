"""AI 文案的数字核对（seamstress/ai_numbers.py）：单元用例、PM 点名的误判写法（RULING-ai-eval 必须补 1）、暴力随机。

暴力部分（L3）：固定种子随机造 ≥ 10,000 句「数 + 统计词」的句子（随机击杀 / 死亡 / 助攻 × 随机句式 × 中英 × 数字写法），
数对的必须全过、改错一个数的必须全拦。种子写在 SEED。
"""
from __future__ import annotations

import os
import random
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from seamstress import ai_numbers as N  # noqa: E402

SEED = 20261221


def P(names, k, d, a):
    return N.player(names, k, d, a)


@pytest.mark.parametrize("s,v", [("零", 0), ("〇", 0), ("一", 1), ("两", 2), ("十", 10), ("十五", 15), ("二十", 20), ("二十三", 23),
                                 ("四十八", 48), ("一百", 100), ("一百零二", 102), ("7", 7), ("31", 31)])
def test_zh_int(s, v):
    assert N.zh_int(s) == v


@pytest.mark.parametrize("s", ["一二", "十十", "百", "零五十", "", "x"])
def test_zh_int_rejects(s):
    assert N.zh_int(s) is None


@pytest.mark.parametrize("s,v", [("zero", 0), ("no", 0), ("one", 1), ("fifteen", 15), ("twenty-one", 21), ("thirty two", 32), ("12", 12)])
def test_en_int(s, v):
    assert N.en_int(s) == v


SQUAD = [P(["星妈", "索拉卡"], 2, 3, 15), P(["石头人", "墨菲特"], 1, 10, 4), P(["劫"], 5, 6, 0), P(["瑟提"], 8, 1, 5), P(["娜美"], 0, 2, 15)]
SQUAD_EN = [P(["Soraka"], 2, 3, 15), P(["Malphite"], 1, 10, 4), P(["Zed"], 5, 6, 0), P(["Sett"], 8, 1, 5), P(["Nami"], 0, 2, 15)]


@pytest.mark.parametrize("t", [
    "石头人死了十次，碎成沙了。", "最离谱的是劫，零助攻，单机版。", "瑟提就倒一次；薇恩跟在后面捡人头。", "十五个助攻全是娜美唱出来的。",
    "娜美 0/2/15，全是助攻。", "瑟提八个头，就送了一次。", "劫五个头，死了六次。", "星妈助攻十五个，跑断腿。",
    "星妈十几个助攻。", "这局输了一整局，一口锅。", "全队死了二十二次。",
])
def test_right_numbers_pass(t):
    assert N.check(t, "zh", SQUAD) == []


@pytest.mark.parametrize("t", [
    "石头人死了九次，碎成沙了。", "最离谱的是劫，三个助攻。", "瑟提就倒两次。", "十四个助攻全是娜美唱出来的。", "娜美 0/2/14。",
    "石头人十五个助攻。",            # 归错人：十五个助攻是星妈 / 娜美的
    "八次白给，奶的是对面吧。",        # 谁都没死八次
    "瑟提一次没死。",                # 瑟提死了一次
])
def test_wrong_numbers_are_caught(t):
    assert N.check(t, "zh", SQUAD, loose=True)          # 评测（loose）都记；线上只拦明确点名的，见 test_production_blocks_only_named_numbers


@pytest.mark.parametrize("t", [
    "Ten deaths on Malphite. He's gravel.", "And Zed? Zero assists.", "Sett died once.", "Nami had fifteen assists.",
    "Malphite 1/10/4.", "A few deaths on Soraka.", "Zed got a penta kill.", "Sett: eight kills, one death.",
])
def test_right_numbers_pass_en(t):
    assert N.check(t, "en", SQUAD_EN) == []


@pytest.mark.parametrize("t", [
    "Sett died twice.", "Eight deaths. Healing the other team?", "Zed never died.", "Malphite 1/9/4.", "Nami had fourteen assists.",
    "Sett had eight kills and two deaths.",
])
def test_wrong_numbers_are_caught_en(t):
    assert N.check(t, "en", SQUAD_EN, loose=True)


# PM RULING-ai-eval 必须补 1：这些都不是击杀 / 死亡 / 助攻数，不许被当成数核对（这个人 4/2/6，哪个都对不上也不能拦）
ME = P(["Uzi777", "2B", "卡莎", "Kai'Sa"], 4, 2, 6)
NOT_STATS_ZH = ["双杀拿了", "三杀收尾", "四杀差一点", "五杀！", "两杀", "一血送了", "二十分钟就投了", "6级就来了", "六级抓下",
                "1v1单挑赢了", "三路都崩", "拿了两条龙", "推了三个塔", "Uzi777 一波", "2B 稳", "被抓了两次", "一杀一个准", "连杀五个",
                "助攻一个没落下", "一个头都不给", "头一回这么稳", "两个人一起冲", "十分钟一条龙", "第三波团", "三级就去入侵", "一打二",
                "十几个头", "好几次白给", "两三个助攻"]
NOT_STATS_EN = ["Double kill.", "triple kill", "Quadra kill!", "Penta kill on Kai'Sa", "first blood", "gg at twenty minutes",
                "level 6 spike", "won the 1v1", "three lanes fell", "two dragons", "three towers", "Uzi777 popped off", "2B was fine",
                "a double kill and a penta", "a few deaths", "a couple of kills", "several assists", "lots of deaths", "1v2 and won",
                "two people dove", "level three invade"]


@pytest.mark.parametrize("t", NOT_STATS_ZH)
def test_not_stats_zh(t):
    assert N.check(t, "zh", [], own=ME) == [], N.extract(t, "zh")


@pytest.mark.parametrize("t", NOT_STATS_EN)
def test_not_stats_en(t):
    assert N.check(t, "en", [], own=ME) == [], N.extract(t, "en")


def test_names_with_digits_are_masked_before_extracting():
    assert N.check("Uzi777 四个头", "zh", [], own=ME) == []
    assert N.check("Uzi777 五个头", "zh", [], own=ME)
    assert N.check("2B kills: four kills for 2B", "en", [], own=ME) == []
    assert N.check("Two kills for 2B", "en", [], own=ME, loose=True)


# ---------------------------------------------------------------- L3 暴力：≥ 10,000 句
ZH_DIGIT = "零一二三四五六七八九"


def zh_num(n: int, rng) -> str:
    if rng.random() < 0.2:
        return str(n)
    if n < 10:
        return "两" if n == 2 and rng.random() < 0.5 else ZH_DIGIT[n]
    t, u = divmod(n, 10)
    return ("" if t == 1 else ZH_DIGIT[t]) + "十" + ("" if u == 0 else ZH_DIGIT[u])


EN_WORD = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
           "eighteen nineteen twenty").split()


def en_num(n: int, rng) -> str:
    if n <= 20 and rng.random() < 0.7:
        return EN_WORD[n]
    if 20 < n < 40 and rng.random() < 0.5:
        tens = "twenty" if n < 30 else "thirty"
        return tens if n % 10 == 0 else f"{tens}-{EN_WORD[n % 10]}"
    return str(n)


ZH_FORMS = {"k": ("{n}个头", "拿了{n}个头", "{n}个人头", "{n}次击杀"), "d": ("死了{n}次", "{n}次白给", "倒了{n}次", "送了{n}个头", "{n}次阵亡"),
            "a": ("{n}个助攻", "{n}次助攻", "助攻{n}个")}
EN_FORMS = {"k": ("{n} kills",), "d": ("{n} deaths", "died {n} times"), "a": ("{n} assists",)}
ZH_ZERO = {"k": ("零杀", "零个头"), "d": ("零死", "一次没死", "一次都没死"), "a": ("零助攻",)}
EN_ZERO = {"k": ("zero kills", "no kills"), "d": ("zero deaths", "no deaths", "never died"), "a": ("zero assists", "no assists")}
# direct = 名字在数前面、同一个小句：必须按这个人核对；loose = 名字在别的小句或者数后面：归不准，只要全队有人是这个数就放过
ZH_FRAMES = (("{w}{b}，", True), ("{w}这局{b}。", True), ("至于{w}，{b}。", False), ("{b}，说的就是{w}。", False))
EN_FRAMES = (("{w} with {b}. ", True), ("{w} had {b}. ", True), ("{w}: {b}. ", False), ("{b} on {w}. ", False))


def sentence(rng, lang: str, who: str, stat: str, n: int) -> tuple:
    if lang == "zh":
        if n == 0 and rng.random() < 0.5:
            body = rng.choice(ZH_ZERO[stat])
        else:
            body = rng.choice(ZH_FORMS[stat]).format(n=zh_num(n, rng))
        frame, direct = rng.choice(ZH_FRAMES)
        return frame.format(w=who, b=body), direct
    if n == 0 and rng.random() < 0.5:
        body = rng.choice(EN_ZERO[stat])
    else:
        body = rng.choice(EN_FORMS[stat]).format(n=en_num(n, rng))
    if body.startswith(("died", "never")):
        return f"{who} {body}. ", True
    frame, direct = rng.choice(EN_FRAMES)
    return frame.format(w=who, b=body), direct


ZH_NAMES = ("亚索", "盲僧", "锤石", "金克丝", "墨菲特")
EN_NAMES = ("Yasuo", "Lee Sin", "Thresh", "Jinx", "Malphite")


def test_brute_force_10000_sentences():
    rng = random.Random(SEED)
    n_ok = n_bad = n_direct = 0
    misses, false = [], []
    for i in range(5200):
        lang = "zh" if i % 2 else "en"
        names = ZH_NAMES if lang == "zh" else EN_NAMES
        squad = [P([nm], rng.randint(0, 25), rng.randint(0, 15), rng.randint(0, 35)) for nm in names]
        j = rng.randrange(5)
        stat = rng.choice("kda")
        true = squad[j].get(stat)
        good, _ = sentence(rng, lang, names[j], stat, true)
        if N.check(good, lang, squad) or N.check(good, lang, squad, loose=True):
            false.append(good)
        n_ok += 1
        wrong = true + rng.choice((-3, -2, -1, 1, 2, 3, 5))
        if wrong < 0:
            wrong = true + 4
        bad, direct = sentence(rng, lang, names[j], stat, wrong)
        held = any(p.get(stat) == wrong for p in squad) or sum(p.get(stat) for p in squad) == wrong
        must = direct or not held               # 点名在前：必须拦；归不准：全队没人是这个数也必须拦
        n_direct += direct
        if must and not N.check(bad, lang, squad, strict=True):      # 评测口径（strict）：都要记下
            misses.append((bad, squad[j]))
        n_bad += 1
    assert n_ok + n_bad >= 10000 and n_direct >= 2000
    assert not false, f"{len(false)} 句数对的被误拦，例：{false[:5]}"
    assert not misses, f"{len(misses)} 句数错的没拦住，例：{misses[:5]}"


def test_extract_is_fast():
    """L4：一段 20 秒的台词抽数字 + 核对，2,000 次总共不到 4 秒（单次 < 2 ms 的预算，留 CI 余量）。"""
    import time
    t = ("这局赢得没悬念。墨菲特就倒了一次，亚索跟着收人头；盲僧到处跑，助攻一个没落下。金克丝躺着也赢了，"
         "至于锤石，十五个头一次没死，到底谁才是C。下把锤石别玩辅助了。")
    squad = [P(["墨菲特"], 5, 1, 9), P(["亚索"], 6, 1, 14), P(["盲僧"], 2, 3, 12), P(["金克丝"], 3, 2, 19), P(["锤石"], 15, 0, 8)]
    t0 = time.perf_counter()
    for _ in range(2000):
        assert N.check(t, "zh", squad) == []
    assert time.perf_counter() - t0 < 4.0


# reviewer 第 1 轮找出来的误判（成语、比较、等级、否定、位置词、被字句）：都不许拦
SQ = [P(["亚索"], 3, 9, 4), P(["金克丝"], 12, 2, 8), P(["Uzi"], 12, 3, 5), P(["锤石"], 1, 5, 14)]


@pytest.mark.parametrize("t", ["亚索一头扎进人堆，九次白给。", "一头雾水的亚索九次白给。", "金克丝三头六臂，十二个头。",
                               "被Uzi收了十二个头的对面已经退游了。", "Uzi十二杀，辅助死了五次。", "亚索冲进去死了九次。",
                               "被对面拿了九个头的亚索。", "金克丝比亚索多九个头。", "金克丝将近十几个头。", "亚索三个头，死了九次。",
                               "瞎子两次倒地，十四个助攻全送给了锤石。", "亚索和锤石加起来死了十四次。"])
def test_reviewer_round1_zh_not_flagged(t):
    assert N.check(t, "zh", SQ) == [], N.extract(t, "zh")


SE = [P(["Yasuo"], 4, 9, 4), P(["Jinx"], 0, 2, 8), P(["Lee Sin"], 2, 4, 0)]


@pytest.mark.parametrize("t", ["Yasuo was one more kill away from a penta.", "Yasuo had two more kills than Jinx.",
                               "Yasuo got a level 6 kill.", "Jinx: not a single kill.", "No kill was safe around Yasuo.",
                               "Jinx with a 5-kill lead.", "Lee died four times, Yasuo nine.", "Jinx and Yasuo combined for eleven deaths.",
                               "Lee Sin: not a single assist.", "Over twenty kills on the board."])
def test_reviewer_round1_en_not_flagged(t):
    assert N.check(t, "en", SE) == [], N.extract(t, "en")


def test_forty_and_up_parse():
    assert N.en_int("forty-eight") == 48 and N.en_int("fifty one") == 51 and N.en_int("ninety") == 90
    assert [m.value for m in N.extract("forty-eight assists", "en")] == [48]


def test_bei_flip_counts_as_deaths():
    """「亚索被对面拿了九个头」= 亚索死了九次（变异 M8：去掉被字翻转，这里要红）。"""
    assert N.check("亚索被对面拿了九个头。", "zh", SQ) == []
    assert N.check("亚索被对面拿了八个头。", "zh", SQ)


def test_masking_names_matters():
    """玩家名「七杀」：不先遮名字会读成 7 杀（变异 M9：mask_names 什么都不做，这里要红）。"""
    sq = [P(["七杀", "金克丝"], 12, 4, 2), P(["亚索"], 3, 9, 4)]
    assert N.check("七杀十二个头。", "zh", sq) == []
    assert N.check("七杀十个头。", "zh", sq)


# ---------------------------------------------------------------- 第 2 轮 reviewer / 盲测：每条保护配一个反例（阵容里没人有那个数）
LINE = [P(["金克丝"], 12, 2, 8), P(["亚索"], 3, 9, 4), P(["锤石"], 1, 5, 13), P(["盲僧"], 6, 4, 2)]


def test_nickname_between_name_and_number_is_not_attributed():
    """「金克丝旁边的托儿索九次白给」：九次是亚索（托儿索）的，不能按金克丝核对（变异：vague 恒为 False，这里要红）。"""
    assert N.check("金克丝旁边的托儿索九次白给。", "zh", LINE) == []
    assert N.check("金克丝旁边的托儿索十次白给。", "zh", LINE, loose=True)    # 全队没人死十次：评测照记
    assert N.check("金克丝旁边的托儿索十次白给。", "zh", LINE, invented=True)  # 「凭空编的数」那一层也拦
    assert N.check("Jinx's buddy Yas died nine times.", "en", [P(["Jinx"], 12, 2, 8), P(["Yasuo"], 3, 9, 4)]) == []


def test_name_after_the_number_is_not_attributed():
    """「十三个助攻全送给了亚索」：亚索在数后面，是收礼的人（变异：去掉 not after，这里要红）。"""
    assert N.check("十三个助攻全送给了亚索。", "zh", LINE) == []


def test_team_total_is_accepted_when_unattributed():
    """没点到人的小句：全队合计也算对（全队死 9+2+5+4=20；变异：去掉按合计核对，这里要红）。"""
    assert N.check("这把死了二十次。", "zh", LINE) == []
    assert N.check("这把死了二十一次。", "zh", LINE, loose=True)


def test_no_kill_was_safe_is_not_zero_kills():
    sq = [P(["Jinx"], 12, 2, 8), P(["Yasuo"], 3, 9, 4)]
    assert N.check("No kill was safe around Yasuo.", "en", sq) == []
    assert N.check("Yasuo had no kills.", "en", sq)


@pytest.mark.parametrize("t", ["Lee Sin died four times without a single assist.", "Lee Sin died four times without one assist.",
                               "Lee Sin didn't get a single kill.", "Twelve deaths, not one kill. That's Lee Sin.",
                               "Lee Sin didn't touch a single kill."])
def test_english_negated_single_is_zero(t):
    sq = [P(["Lee Sin"], 0, 4, 0), P(["Yasuo"], 2, 12, 1)]
    assert N.check(t, "en", sq) == [], N.extract(t, "en")


def test_bei_only_flips_with_a_take_verb():
    sq = [P(["金克丝"], 12, 2, 8), P(["盲僧"], 6, 4, 2), P(["亚索"], 3, 9, 4)]
    assert N.check("被金克丝保着的盲僧六个头。", "zh", sq) == []
    assert N.check("盲僧被对面拿了四个头。", "zh", sq) == []
    assert N.check("盲僧被对面拿了五个头。", "zh", sq)
    assert N.check("全队三十一个头，对面就拿了十五个。", "zh", sq) == []      # 对面拿了 = 我们全队死了 2+4+9
    assert N.check("对面就拿了十五个。", "zh", sq) == []                      # 没有「全队」也翻（变异：翻转去掉「对面」，这里要红）


def test_upper_bound_phrases_are_skipped():
    assert N.check("盲僧二十杀都不到。", "zh", LINE) == []
    assert N.check("金克丝十个头以上。", "zh", LINE) == []


def test_went_k_and_d():
    sq = [P(["Malphite"], 0, 13, 2), P(["Jinx"], 3, 6, 9)]
    assert N.check("Malphite went 0 and 13.", "en", sq) == []
    assert N.check("Jinx went 3-6.", "en", sq) == []
    assert N.check("Malphite went 0 and 12.", "en", sq)


def test_strict_mode_carries_the_name_across_a_comma():
    """评测用的严格归属：「亚索拉了一波，八次白给」按亚索核对；线上（不 strict）放过（盲僧死了 8 次）。
    「亚索，八次白给」这种前一个小句只有名字的（标签）线上也按亚索核对（第 7 轮）。"""
    sq = [P(["亚索"], 3, 3, 4), P(["盲僧"], 6, 8, 2)]
    assert N.check("亚索拉了一波，八次白给，这把有点难。", "zh", sq) == []
    assert N.check("亚索拉了一波，八次白给，这把有点难。", "zh", sq, strict=True)
    assert N.check("亚索拉了一波，三次白给，这把有点难。", "zh", sq, strict=True) == []
    assert N.check("亚索，八次白给，这把有点难。", "zh", sq)
    assert N.check("至于亚索，三次白给。", "zh", sq) == []


def test_a_second_name_after_the_number_blocks_attribution():
    """「盲僧把十三个助攻让给锤石」：前后都点了人，归不准 → 对全队（锤石 13 助攻）（变异：去掉 not after，这里要红）。"""
    assert N.check("盲僧把十三个助攻让给锤石。", "zh", LINE) == []
    assert N.check("盲僧拿了十三个助攻。", "zh", LINE)


# ---------------------------------------------------------------- 第 3 轮 reviewer / 盲测
def test_english_comparison_after_the_stat_word_is_skipped():
    """"two kills short of"：数后面跟比较词 → 不核对（变异：去掉 _SKIP_AFTER_EN 的第二处，这里要红）。"""
    assert N.check("Jinx finished two kills short of a record.", "en", LINE) == []
    assert N.check("Jinx finished with two kills.", "en", LINE, loose=True)


def test_takedowns_and_involvement_are_not_kills():
    """takedowns = 击杀 + 助攻；"involved in / assisted on / set up N kills" 是参与数；"our N kills" 是全队。"""
    for t in ("Jinx had 12 kills and 8 assists for 20 takedowns.", "Lee Sin was involved in 8 kills.",
              "Thresh assisted on 13 kills.", "Thresh set up 14 kills.", "Thresh had one of our 22 kills."):
        assert N.check(t.replace("Lee Sin", "盲僧").replace("Thresh", "锤石").replace("Jinx", "金克丝"), "en", LINE) == [], t
    assert N.check("金克丝 had 20 kills.", "en", LINE)


def test_zh_multikill_word_in_a_kda_line_is_checked():
    """「一杀两死」「五杀零死」：后面紧跟 N 死 / N 助攻 → 是战绩，按击杀核对；单独的「五杀」还是连杀名，不核对。"""
    assert N.check("盲僧六杀四死，金克丝十二杀两死。", "zh", LINE) == []
    assert N.check("盲僧五杀四死。", "zh", LINE)
    assert N.check("亚索三杀九死四助攻。", "zh", LINE) == []
    assert N.check("亚索一杀九死。", "zh", LINE)
    assert N.check("亚索五杀了。", "zh", LINE) == [] and N.check("金克丝拿了五杀。", "zh", LINE) == []


def test_zh_differences_and_carried_sums_are_not_checked():
    """「多死一次」是差值；「加起来……，N 次阵亡」后一个小句接着说合计；「二十个头还多一个」是凑数说法。"""
    assert N.check("金克丝两次阵亡，锤石多死三次。", "zh", LINE) == []
    assert N.check("锤石和亚索加起来四个人头，十四次阵亡。", "zh", LINE) == []
    assert N.check("锤石和亚索加起来四个人头，盲僧十四次阵亡。", "zh", LINE)      # 换了人：照常核对
    assert N.check("金克丝拿了十个头还多两个。", "zh", LINE) == []


# ---------------------------------------------------------------- 第 4 轮 reviewer：自然写法的误杀
def test_round4_natural_phrasings_are_not_false_kills():
    sq = [P(["亚索", "Yasuo"], 7, 10, 3), P(["盲僧", "Lee Sin"], 2, 4, 9), P(["锤石", "Thresh"], 1, 5, 14),
          P(["金克丝", "Jinx"], 12, 2, 8), P(["墨菲特", "Malphite"], 5, 2, 3)]
    for t in ("亚索死了一次又一次，一共十次。", "盲僧倒了一次又一次。", "对面拿了亚索十个头。", "对面拿了你四个头。",
              "下路拿了三个塔。", "锤石拿了两个大龙。", "金克丝捡了两个兵线。", "十个头全送给对面了。", "七死八活的亚索。"):
        assert N.check(t, "zh", sq) == [], t
    for t in ("Yasuo fed 10 kills.", "Yasuo gave up ten kills.", "Yasuo handed the enemy 10 kills.", "Yasuo donated ten kills.",
              "Jinx went 2 for 2 on flashes."):
        assert N.check(t, "en", sq) == [], t
    # 照样拦：数对不上
    assert N.check("对面拿了亚索七个头。", "zh", sq) and N.check("Yasuo fed 7 kills.", "en", sq)
    assert N.check("金克丝拿了十三个人头。", "zh", sq)


def test_short_ascii_names_are_masked_as_whole_words_only():
    """玩家叫 Al / Ab / Nearly：遮名字不能把 almost / about / nearly 一起遮掉；名字后面紧跟数字照样遮（Uzi7779个头）。"""
    sq = [P(["Al", "Sett"], 9, 3, 4), P(["Ab", "Jinx"], 12, 2, 8), P(["Uzi777", "Vayne"], 9, 1, 1)]
    for t in ("Sett had almost twenty kills.", "Jinx had about twenty kills.", "Al had almost no deaths, just three."):
        assert N.check(t, "en", sq) == [], t
    assert N.check("Uzi7779个头，最后还是输了。", "zh", sq) == []
    assert N.check("Uzi7778个头，最后还是输了。", "zh", sq)


def test_natural_sentence_fuzz_false_kill_rate():
    """自然句式随机造句（句子里的数都对）：误杀 ≤ 0.5%（PM 硬线 2%）。句式来自第 4 轮 reviewer 的生成器。"""
    import random
    rng = random.Random(4242)
    dg = "零一二三四五六七八九"

    def zn(n):
        if rng.random() < 0.25:
            return str(n)
        if n < 10:
            return "两" if n == 2 and rng.random() < .5 else dg[n]
        t, u = divmod(n, 10)
        return ("" if t == 1 else dg[t]) + "十" + ("" if u == 0 else dg[u])
    ew = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
          "seventeen eighteen nineteen twenty").split()

    def en(n):
        return ew[n] if n <= 20 and rng.random() < .7 else str(n)
    zhn = ["亚索", "盲僧", "锤石", "金克丝", "墨菲特", "瑟提", "娜美", "劫", "薇恩", "阿利斯塔", "牛头", "星妈", "伊泽瑞尔", "卡莎", "烬", "洛", "霞"]
    enn = ["Yasuo", "Lee Sin", "Thresh", "Jinx", "Malphite", "Sett", "Nami", "Zed", "Vayne", "Alistar", "Ezreal", "Kai'Sa", "Jhin",
           "Rakan", "Xayah", "Miss Fortune", "Twisted Fate"]
    handles = ["Uzi777", "Faker", "Al", "Ov3r", "Bo", "Kim", "Doinb", "TheShy", "Rookie", "小明", "阿杰", "Ab", "Nearly", "Ar", "Fu", "Shi"]
    zt = ["{n}这把{k}个头，{d}次阵亡。", "{n}{k}杀{d}死{a}助攻。", "{n}送了{d}个头。", "{n}死了{d}次。", "{n}一个人拿了{k}个头。",
          "{n}被对面拿了{d}个头。", "{n} {k}/{d}/{a}。", "{n}，{k}个头，{a}个助攻。", "{n}{a}个助攻，全队最多。", "{n}拿了{k}个人头，死了{d}次。",
          "{d}次白给的{n}。", "{n}{d}次阵亡，人都麻了。", "{n}的{k}个头全是抢的。", "{n}倒了{d}次。", "{n}助攻{a}个。", "{n}只死了{d}次。",
          "{n}被杀了{d}次。", "{n}死了一次又一次，一共{d}次。", "{n}{k}个头，最后还是输了。", "{n}助攻拿了{a}个，跑断腿。", "对面拿了{n}{d}个头。",
          "{n}{k}个头，{n2}{d2}次阵亡。", "{n}的十个手指头都在操作，{k}个头。", "{n}的大招救了三次人，{a}个助攻。",
          "开局{n}就送了一血，最后{d}次阵亡。", "{n}拿了三个塔，{k}个头。", "{n}{d}个头都是送的。"]
    et = ["{n} finished {k} and {d}.", "{n} fed {d} kills.", "{n} with {k} kills and {d} deaths.", "{n}'s {d} deaths hurt.",
          "{d} deaths from {n}.", "{n} died {d} times.", "{n} racked up {a} assists.", "{n} picked up {k} kills.",
          "{n}: {k} kills, {d} deaths.", "{n} went {k} and {d}.", "{n} had {a} assists and {k} kills.", "{n} gave up {d} kills.",
          "{n} handed the enemy {d} kills.", "{n} {k}/{d}/{a}.", "Shoutout to {n}: {a} assists.", "{n} ended the game with {k} kills.",
          "{n} had almost no deaths, just {d}.", "{n} got {k} kills, {n2} got {k2}.", "{n} died again and again, {d} times total.",
          "{n} was everywhere: {a} assists.", "{n} carried with {k} kills.", "{n} had about as many deaths as kills: {d}."]
    n_all = bad = 0
    ex = []
    for i in range(6000):
        lg = "zh" if i % 2 else "en"
        names = rng.sample(zhn if lg == "zh" else enn, 5)
        calls = [rng.choice(handles) if rng.random() < .3 else nm for nm in names]
        st = [(rng.randint(0, 20), rng.randint(1, 15), rng.randint(0, 20)) for _ in range(5)]
        sq = [N.player((c, nm), *x) for c, nm, x in zip(calls, names, st)]
        j, j2 = rng.sample(range(5), 2)
        f = zn if lg == "zh" else en
        k, d, a = st[j]
        t = rng.choice(zt if lg == "zh" else et).format(n=rng.choice([calls[j], names[j]]), n2=names[j2], k=f(k), d=f(d), a=f(a),
                                                       k2=f(st[j2][0]), d2=f(st[j2][1]))
        n_all += 1
        if N.check(t, lg, sq):
            bad += 1
            ex.append(t)
    assert bad / n_all <= 0.005, (bad, ex[:10])


# ---------------------------------------------------------------- 第 5 轮 reviewer：自然说法
R5_ZH = [P(["格温宝宝", "墨菲特"], 5, 1, 9), P(["Sona酱", "亚索"], 6, 7, 14), P(["缝纫机", "盲僧"], 2, 3, 12),
         P(["下路炮台", "金克丝"], 3, 2, 19), P(["Lux", "锤石"], 15, 0, 8)]
R5_EN = [P(["Malphite"], 5, 1, 9), P(["Yasuo"], 6, 7, 14), P(["Lee Sin"], 2, 3, 12), P(["Jinx"], 3, 2, 19),
         P(["Lux", "Thresh"], 15, 0, 8), P(["Dr. Mundo"], 4, 4, 4), P(["Ten Ton", "Garen"], 21, 10, 9)]


@pytest.mark.parametrize("t", ["亚索又死了一次，这已经是第七次了。", "亚索每死一次，对面打野就多一件装备。", "盲僧参与了十四次击杀。",
                               "亚索又送了一个头。", "锤石又拿了一个头。", "亚索死一次，对面笑一次。", "再死一次就要被骂了。",
                               "亚索喂了七个头。", "亚索送掉了七个头。", "亚索给对面贡献了七个人头。", "亚索送出去七个人头。",
                               "金克丝被锤石保着拿了三个头。", "亚索三番五次白给。", "亚索又白给了一次。", "盲僧协助了十四次击杀。"])
def test_round5_zh_phrasings(t):
    assert N.check(t, "zh", R5_ZH) == [], N.check(t, "zh", R5_ZH)


@pytest.mark.parametrize("t", ["Yasuo died once again.", "Yasuo died once every four minutes.", "Yasuo died once per fight.",
                               "Yasuo died twice as often as Jinx.", "Lee Sin had a hand in 14 kills.", "Lee Sin took part in 14 kills.",
                               "Lee Sin was in on 14 kills.", "Lee Sin helped secure 14 kills.", "Lee Sin assisted 14 kills.",
                               "Garen had twenty-one kills, ten deaths and 9 assists.", "Dr. Mundo fed four kills, you did not."])
def test_round5_en_phrasings(t):
    assert N.check(t, "en", R5_EN) == [], N.check(t, "en", R5_EN)


def test_round5_teammates_sum_and_real_errors_still_caught():
    me = R5_ZH[1]
    assert N.check("队友送了二十五个头。", "zh", R5_ZH, own=me) == []
    assert N.check("Your teammates fed 26 kills.", "en", R5_EN, own=R5_EN[1]) == []
    assert N.check("亚索死了九次。", "zh", R5_ZH) and N.check("Yasuo died nine times.", "en", R5_EN)
    assert N.check("亚索喂了九个头。", "zh", R5_ZH)


def test_total_word_skips_the_clause():
    """「一共」后面的数是合计，不核对（变异：从 _SUM_ZH 删掉「一共」，这里要红）。"""
    assert N.check("下路一共二十七个助攻。", "zh", R5_ZH, loose=True) == []
    assert N.check("下路二十七个助攻。", "zh", R5_ZH, loose=True)


def test_number_word_player_names_and_fed_with_an_object():
    """玩家叫 Zero：句子里的 zero deaths 不是他；「fed his lane opponent seven kills」给谁说不准，不核对；「coughed up N kills」是死亡。"""
    sq = [P(["Zero", "Twisted Fate"], 7, 14, 17), P(["Lucky7", "Kai'Sa"], 6, 0, 3), P(["Yasuo"], 6, 7, 14)]
    assert N.check("Kai'Sa finished with 6 kills, zero deaths and three assists.", "en", sq) == []
    assert N.check("Zero had seventeen assists.", "en", sq) == [] and N.check("Zero had three assists.", "en", sq)
    assert N.check("Yasuo fed his lane opponent seven kills.", "en", sq) == []
    assert N.check("Yasuo coughed up seven kills.", "en", sq) == [] and N.check("Yasuo coughed up nine kills.", "en", sq)


def test_name_parts_and_abbreviations():
    """多词名字：第一个词是数词（Ten Ton）不单独当名字；Dr. Mundo 的「Dr.」不是句号，Mundo 单独也认得。"""
    assert "Ten" not in N.player(["Ten Ton"], 0, 0, 0).names
    assert "Mundo" in N.player(["Dr. Mundo"], 0, 0, 0).names
    assert len(list(N._SENT_RE["en"].finditer("Dr. Mundo fed four kills, you did not."))) == 1


# ---------------------------------------------------------------- 第 7 轮（PM 裁定）：线上只拦明确点名的写法
R7 = [P(["亚索", "Yasuo"], 3, 12, 4), P(["金克丝", "Jinx"], 15, 2, 6), P(["锤石", "Thresh"], 1, 5, 14),
      P(["盲僧", "Lee Sin"], 4, 6, 9), P(["墨菲特", "Malphite"], 2, 3, 7)]


@pytest.mark.parametrize("t,lg", [
    ("亚索十次阵亡。", "zh"), ("亚索死了十次。", "zh"), ("金克丝十四个头。", "zh"), ("金克丝 14/2/6。", "zh"), ("亚索三杀十死四助攻。", "zh"),
    ("锤石这把十五个助攻。", "zh"), ("亚索就死了两次。", "zh"), ("亚索被对面拿了十个头。", "zh"), ("亚索喂了十个头。", "zh"),
    ("Yasuo died ten times.", "en"), ("Jinx had fourteen kills.", "en"), ("Jinx went 14/2/6.", "en"), ("Thresh: fifteen assists.", "en"),
    ("Yasuo fed 10 kills.", "en"), ("Yasuo had twenty deaths.", "en"),
])
def test_production_blocks_named_wrong_numbers(t, lg):
    assert N.check(t, lg, R7), t


@pytest.mark.parametrize("t,lg", [
    ("亚索前二十分钟就死了十次，最后十二次。", "zh"), ("金克丝前二十分钟就拿了五个人头，最后打到十五个。", "zh"),
    ("亚索被打野抓死了四次，团战又倒了八次。", "zh"), ("亚索又死了一次。", "zh"), ("比起上一把的二十次死亡，亚索这把死了十二次。", "zh"),
    ("盲僧参与了十三次击杀。", "zh"), ("金克丝至少拿了十个头。", "zh"), ("打到二十分钟，亚索已经死了八次了。", "zh"),
    ("Yasuo died twice to Lee Sin ganks alone.", "en"), ("By twenty minutes Yasuo had already died eight times.", "en"),
    ("Jinx had 5 kills by 15 minutes and finished with 15.", "en"), ("Lee Sin participated in 13 kills.", "en"),
    ("Yasuo died once again.", "en"), ("Yasuo died twice in the first five minutes, twelve times overall.", "en"),
])
def test_production_leaves_partial_and_timed_numbers_to_the_eval(t, lg):
    assert N.check(t, lg, R7) == [], N.check(t, lg, R7)


def test_comment_you_after_a_teammate_is_you():
    """短评：「T1小明 went 2/0/6 and you went 8/9/3」后面那个 KDA 是本人的（第 6 轮盲测）。"""
    me, mate = P(["七七"], 8, 9, 3), P(["T1小明", "Jinx"], 2, 0, 6)
    assert N.check("T1小明 went 2/0/6 and you went 8/9/3.", "en", [me, mate], own=me) == []
    assert N.check("T1小明 went 2/0/6 and you went 8/9/4.", "en", [me, mate], own=me)
    assert N.check("You and Jinx died 9 times between you.", "en", [me, mate], own=me) == []


def test_invented_layer_only_catches_numbers_nobody_has():
    """「凭空编的数」那一层：没点名、但这局谁都没有这个数（K / D / A / 参团 / 合计都不是）→ 拦；谁有就放。"""
    assert N.check("八次白给，奶的是对面吧。", "zh", R7, invented=True)            # 没人死 8 次
    assert N.check("十二次白给，奶的是对面吧。", "zh", R7, invented=True) == []    # 亚索死了 12 次
    assert N.check("八次白给，奶的是对面吧。", "zh", R7) == []                     # 这一层默认关（INVENTED_BLOCKS）


def test_dash_kda_is_checked():
    assert N.check("Rookie全场战绩22-2-11。", "zh", [P(["Rookie"], 22, 2, 11)]) == []
    assert N.check("Rookie全场战绩22-2-8。", "zh", [P(["Rookie"], 22, 2, 11)])
    assert N.check("Two Shot finished 15-8-11.", "en", [P(["Two Shot"], 16, 8, 11)])
    assert N.check("比赛在 2026-12-21 打的。", "zh", [P(["Rookie"], 22, 2, 11)]) == []


# ---------------------------------------------------------------- 第 8 轮：reviewer 7 / 盲测 7
@pytest.mark.parametrize("t,lg", [
    ("Yasuo had 10 kills and Thresh had 14 assists.", "en"), ("Yasuo went 12/4/5 while Jinx went 15/2/6.", "en"),
    ("Yasuo died 9 times and Jinx died twice.", "en"), ("Yasuo died 9 times so Jinx had to carry.", "en"),
    ("亚索死了九次而金克丝只死了两次。", "zh"), ("亚索九次阵亡让金克丝很无奈。", "zh"),
    ("亚索的战绩是9/4/5。", "zh"), ("亚索的KDA是9/4/5。", "zh"), ("二狗的墨菲特九次阵亡。", "zh"),
    ("亚索一共死了九次。", "zh"), ("Yasuo had a total of 12 kills.", "en"), ("Yasuo died 9 times in total.", "en"),
    ("亚索（12/4/5）。", "zh"), ("Yasuo (12/4/5).", "en"), ("亚索——12/4/5。", "zh"), ("Yasuo was killed 9 times.", "en"),
    ("亚索足足死了九次。", "zh"), ("Yasuo actually died 9 times.", "en"), ("亚索收下了九个人头。", "zh"),
    ("亚索击杀9次。", "zh"), ("全场MVP：亚索，12/4/5。", "zh"), ("我们的中单亚索拿了九个人头。", "zh"),
])
def test_round8_named_wrong_numbers_are_blocked(t, lg):
    sq = R7 + [P(["二狗", "墨菲特", "Malphite"], 2, 3, 7)]
    sq = [x for x in sq if "墨菲特" not in x.names or "二狗" in x.names]
    assert N.check(t, lg, sq), t


@pytest.mark.parametrize("t,lg", [
    ("说到亚索，12杀的劫把他打崩了。", "zh"), ("亚索，12杀的劫面前毫无办法。", "zh"), ("下路亚索死了 4 次。", "zh"),
    ("In the Baron fight, Yasuo picked up one kill.", "en"), ("At dragon, Yasuo died once.", "en"),
    ("Around mid, Yasuo died twice.", "en"), ("Yasuo died 3 times during the siege.", "en"), ("Jinx got 4 kills off Thresh's engages.", "en"),
    ("亚索有两个人头是在小龙团拿的。", "zh"), ("大龙团亚索收了两个头。", "zh"), ("Yasuo died nine times at the Herald fight.", "en"),
    ("亚索一死，团就崩了。", "zh"), ("金克丝帮亚索拿了1个人头。", "zh"), ("亚索的对手12杀。", "zh"),
    ("Yasuo died twice to Lee Sin ganks alone.", "en"), ("亚索对线期就死了四次。", "zh"), ("盲僧和金克丝一共拿下19个人头。", "zh"),
])
def test_round8_partial_and_other_people_numbers_pass(t, lg):
    assert N.check(t, lg, R7) == [], N.check(t, lg, R7)


def test_round8_comments_you():
    me = R7[0]
    for t, lg in (("You died 9 times and Jinx carried.", "en"), ("你死了九次让金克丝很无奈。", "zh"), ("你的战绩 9/4/5。", "zh"),
                  ("你的KDA是9/4/5。", "zh")):
        assert N.check(t, lg, R7, own=me), t
    for t in ("你帮金克丝拿了1个人头，自己却一个没捞着。", "你一死，团就崩了。", "你和金克丝一共死了14次。"):
        assert N.check(t, "zh", R7, own=me) == [], t


def test_invented_layer_is_off_by_default():
    """PM 第 7 轮：「凭空编的数」那一层量过按段误杀超 2%，默认关（变异：打开它，这里要红）。"""
    assert N.INVENTED_BLOCKS is False


def test_same_name_on_two_players_is_not_attributed():
    sq = [P(["Shi", "Jinx"], 7, 14, 18), P(["Shi", "Thresh"], 1, 2, 5)]
    assert N.check("Shi had eighteen assists.", "en", sq) == []


def test_round8_mutation_guards():
    sq = [P(["Shi", "Jinx"], 7, 14, 18), P(["Shi", "Thresh"], 1, 2, 5)]
    assert N.check("Shi had five assists.", "en", sq) == []               # 两个人同名：不归给第一个
    assert N.check("对线亚索死了四次。", "zh", R7) == []                     # 「对线」是部分说法
    sp = [P(["Thresh"], 2, 2, 15), P(["Lee Sin"], 4, 6, 15)]
    assert N.check("Lee Sin matched Thresh's fifteen assists with six deaths.", "en", sp) == []   # 所有格只管紧跟的数


# ---------------------------------------------------------------- 第 9 轮：reviewer 8
ME9, JX9, TH9 = P(["亚索", "Yasuo"], 3, 9, 5), P(["金克丝", "Jinx"], 15, 2, 6), P(["锤石", "Thresh"], 1, 4, 20)
T9 = [ME9, JX9, TH9]


@pytest.mark.parametrize("t,lg", [
    ("金克丝拿了十五个头，死了两次，你死了九次。", "zh"), ("锤石二十个助攻，死了四次。", "zh"), ("你看金克丝，十五个头，两次阵亡。", "zh"),
    ("你死了九次，三次死得很冤。", "zh"), ("你死了九次。三次死亡纯属白送。", "zh"), ("你拿了三个头，两个头是抢来的。", "zh"),
    ("你被金克丝拿了两个头。", "zh"), ("Jinx: 15 kills, 2 deaths. You: 9 deaths.", "en"),
    ("Jinx had 15 kills, died twice, and you died 9 times.", "en"), ("You got 3 kills, 2 kills were steals.", "en"),
    ("You died 9 times; 3 deaths were pure throws.", "en"), ("Thresh played for Jinx with 5 kills.", "en"),
    ("Jinx 15 kills Yasuo 3 kills.", "en"),
])
def test_round9_comment_comparisons_and_parts_pass(t, lg):
    assert N.check(t, lg, T9, own=ME9) == [], N.check(t, lg, T9, own=ME9)


@pytest.mark.parametrize("t,lg", [("你死了十次。", "zh"), ("死了十次，太惨。", "zh"), ("You died 10 times.", "en"),
                                  ("You've died 10 times.", "en"), ("Jinx 15 kills Yasuo 4 kills.", "en")])
def test_round9_comment_self_numbers_still_blocked(t, lg):
    assert N.check(t, lg, T9, own=ME9), t


def test_round9_team_line_yields_to_labels_and_earlier_names():
    for t in ("至于亚索，死了九次。", "亚索死了九次，三次死得很冤。", "亚索拿了三个头，两个头是抢来的。"):
        assert N.check(t, "zh", T9, whole_team=True) == [], t
    assert N.check("死了九十九次，散了吧。", "zh", T9, whole_team=True)
    # 前面点过别人，后面没主语的小句不再按全队核对（变异：去掉 not prior_other，评测里的 loose 会红）
    assert N.check("金克丝拿了十五个头。死了两次。", "zh", T9, whole_team=True, loose=True) == []


@pytest.mark.parametrize("t,lg", [("你让金克丝拿了五个头。", "zh"), ("你帮金克丝拿了五个头。", "zh"),
                                  ("You fed Jinx 5 kills.", "en"), ("你喂了金克丝五个头。", "zh")])
def test_round9_helped_words_are_not_refs(t, lg):
    """「让 / 帮 / fed / than + 名字」：名字不是数的主人（变异：删掉 _HELPED 里任一个词，这里要红）。"""
    assert N.check(t, lg, T9, own=ME9) == [], t


@pytest.mark.parametrize("t,lg", [("亚索被金克丝拿了两个头。", "zh"), ("亚索送了金克丝两个头。", "zh"), ("团战亚索拿了两个头。", "zh"),
                                  ("Jinx 15 kills Yasuo 3 kills.", "en")])
def test_round9_voice_partial_and_nearest(t, lg):
    assert N.check(t, lg, T9) == [], t


def test_round9_more_direct_forms():
    assert N.check("亚索死了整整十次。", "zh", T9) and N.check("亚索打出了3-10-5的数据。", "zh", T9)


# ---------------------------------------------------------------- 第 10 轮：reviewer 9
PL10 = [P(["盲僧", "Lee Sin"], 4, 6, 15), P(["金克丝", "Jinx"], 15, 2, 6), P(["亚索", "Yasuo"], 3, 9, 5)]


@pytest.mark.parametrize("t,lg", [("盲僧的 KDA 是 6/5/10。", "zh"), ("盲僧的KDA是6/5/10。", "zh"), ("Jinx finished the game 14/2/6.", "en"),
                                  ("Jinx finished the game with 14 kills.", "en"), ("Yasuo died five times.", "en"),
                                  ("Jinx ended the game 14/2/6.", "en"), ("Lee Sin ended up with 7 kills.", "en")])
def test_round10_named_forms_blocked(t, lg):
    assert N.check(t, lg, PL10), t


@pytest.mark.parametrize("t,lg", [("盲僧的 KDA 是 4/6/15。", "zh"), ("Jinx finished the game with 15 kills.", "en"),
                                  ("Yasuo died five times to Lee Sin.", "en"), ("Yasuo died twice to Jinx.", "en")])
def test_round10_correct_or_partial_pass(t, lg):
    """「died N times to X」是死在某人手上的那一部分（变异：删掉 _TAIL_PARTIAL 英文的 to，这里要红）。"""
    assert N.check(t, lg, PL10) == [], t


# ---------------------------------------------------------------- 第 11 轮：reviewer 10
PL11 = PL10 + [P(["锤石", "Thresh"], 1, 4, 20), P(["石头人", "Malphite"], 2, 7, 8)]


@pytest.mark.parametrize("t", ["Yasuo died twice top side.", "Yasuo died twice topside.", "Yasuo died twice mid.", "Yasuo died twice pre-six.",
                               "Yasuo died twice mid game.", "Jinx got six kills late.", "Yasuo picked up five kills post-twenty.",
                               "Thresh died five times engaging.", "Lee Sin died four times invading.", "Jinx picked up three kills cleaning up.",
                               "Thresh died three times solo.", "Yasuo died twice there.", "Malphite died three times diving.",
                               "Yasuo died twice bot and twice top.", "Jinx got six kills in the late game."])
def test_round11_en_tail_partials_pass(t):
    """数后面不带介词的部分说法（位置、时段、在做什么）：只记录（变异：删掉 _TAIL_PARTIAL 英文的任一类，这里要红）。"""
    assert N.check(t, "en", PL11) == [], t


@pytest.mark.parametrize("t,lg,own", [("Jinx died a total of five times.", "en", None), ("你一共十二个人头。", "zh", ME9),
                                      ("你总共死了五次。", "zh", ME9), ("Thresh had eleven kills, holding the line.", "en", None)])
def test_round11_named_totals_blocked(t, lg, own):
    players = T9 if own is not None else PL11
    assert N.check(t, lg, players, own=own), t


def test_round11_you_and_teammate_total_still_skipped():
    assert N.check("你和金克丝一共十八个人头。", "zh", T9, own=ME9) == []
    assert N.check("你一共三个人头。", "zh", T9, own=ME9) == []



# ---------------------------------------------------------------- 第 12 轮：盲测 11 + reviewer 11
@pytest.mark.parametrize("t,lg", [("龙魂团里金克丝拿了两个人头。", "zh"), ("二塔团金克丝拿了两个人头。", "zh"), ("守塔的时候金克丝拿了两个人头。", "zh"),
                                  ("残局金克丝拿了两个人头。", "zh"), ("亚索死了两次才回城。", "zh"), ("Mid game, Jinx took two kills.", "en"),
                                  ("Down bot, Jinx took two kills.", "en"), ("Yasuo died four times while split pushing.", "en"),
                                  ("Jinx got six kills toward the end.", "en"), ("Yasuo died twice through mid.", "en"),
                                  ("Yasuo died three times this way.", "en"), ("Malphite died four times blind.", "en"),
                                  ("Yasuo died three times trying to dive.", "en")])
def test_round12_partials_pass(t, lg):
    """团战 / 时段限定、英文数后面接别的内容：只记录（变异：删掉龙魂 / 才 / 英文反向尾巴规则，这里要红）。"""
    assert N.check(t, lg, PL11) == [], t


@pytest.mark.parametrize("t", ["Yasuo: 3 kills, 7 deaths, 5 assists.", "Yasuo had 3 kills, 7 deaths and 5 assists.",
                               "Lee Sin ended at 5/9/14.", "Lee Sin collected 20 assists.", "Yasuo led the game with 16 kills.",
                               "Jinx, 15/3/6 is a great game.", "Yasuo went 3/4/5 while Jinx went 15/2/6.", "Jinx posted a 15/4/6 line.",
                               "Yasuo died 7 times so Jinx had to carry."])
def test_round12_en_named_blocked(t):
    assert N.check(t, "en", PL11), t


@pytest.mark.parametrize("t", ["Yasuo: 3 kills, 9 deaths, 5 assists.", "Jinx had 15 kills, 2 deaths and 6 assists.", "Jinx had 15 kills, 4 deaths in lane.",
                               "Jinx had 15 kills with 2 deaths."])
def test_round12_en_lists_correct_pass(t):
    assert N.check(t, "en", PL11) == [], t


def test_round12_team_line_team_words():
    total_k = sum(p.k for p in T9)
    assert N.check("全队拿下四十个人头。", "zh", T9, whole_team=True)
    assert N.check(f"全队拿下{total_k}个人头。", "zh", T9, whole_team=True) == []
    assert N.check("We took 42 kills as a team.", "en", T9, whole_team=True)
    assert N.check("We died 99 times in total.", "en", T9, whole_team=True)
    assert N.check("We got 2 kills, then Baron.", "en", T9, whole_team=True) == []      # 光说 We：可能是某一段
    assert N.check("全队死了三次，都在下路。", "zh", T9, whole_team=True) == []
    assert N.check("全队死了五次，全是被对面打野抓的。", "zh", T9, whole_team=True) == []
    assert N.check("一共死了九十九次。", "zh", T9, whole_team=True)
    assert N.check("我们和对面一共死了九十九次。", "zh", T9, whole_team=True) == []     # 双方合计：不核对
    assert N.check("我们下路两个人一共死了九十九次。", "zh", T9, whole_team=True) == []  # 部分人的合计
    assert N.check("全队拿下四十个人头。", "zh", T9) == []                               # 只在全队那一句



# ---------------------------------------------------------------- 第 13 轮：reviewer 12
@pytest.mark.parametrize("t,lg", [("我们的打野死了九次。", "zh"), ("我们上单只死了五次。", "zh"), ("我们的辅助有二十次助攻。", "zh"),
                                  ("全队最惨的是打野，死了九次。", "zh"), ("全队只有一个人拿了十五个头。", "zh"),
                                  ("The team's jungler died 9 times.", "en"), ("Our ADC carried the team with 15 kills.", "en"),
                                  ("We had one player with 15 kills.", "en")])
def test_round13_team_line_roles_not_team_total(t, lg):
    """全队那一句说到位置 / 某一个人：数不是全队合计（变异：去掉 _ROLE 判断，这里要红）。"""
    assert N.check(t, lg, T9, whole_team=True) == [], t



@pytest.mark.parametrize("t,lg", [("我们死了五次，节奏全没了。", "zh"), ("We died 5 times, rough game.", "en"), ("打野最惨，死了六次。", "zh"),
                                  ("The jungler had it worst, died six times.", "en")])
def test_round14_team_line_guards(t, lg):
    """光说「我们 / We」、前面说到位置：不按全队合计（变异：_TEAM_WORD 加回我们 / we，或去掉 role_seen，这里要红）。"""
    assert N.check(t, lg, T9, whole_team=True) == [], t



@pytest.mark.parametrize("t,lg", [("全队拿下二十一个人头。", "zh"), ("全队一共拿了四十一个人头。", "zh"), ("我们一共死了九十九次。", "zh"),
                                  ("我们全队一共死了九十九次。", "zh"), ("The team got 40 kills in total.", "en"),
                                  ("Our team died 99 times in total.", "en"), ("Team total: 99 deaths.", "en")])
def test_round15_team_line_named_totals_blocked(t, lg):
    """reviewer 第 14 轮：「X十一个人头」不是「一个人」，「我们 / the team + 一共 / in total」是全队合计（变异：去掉 (?!头) 或 _WE，这里要红）。"""
    assert N.check(t, lg, T9, whole_team=True), t



@pytest.mark.parametrize("t,lg", [("我们俩一共拿了十个人头。", "zh"), ("咱们俩加起来十个人头。", "zh"), ("我们两个一共拿了十个人头。", "zh"),
                                  ("我们三个一共拿了十个人头。", "zh"), ("我们几个一共拿了十个人头。", "zh"), ("我们二人一共拿了十个人头。", "zh"),
                                  ("我们哥俩一共拿了十个人头。", "zh"), ("我们俩一共死了十次。", "zh"), ("我们开团一共拿了四个人头。", "zh"),
                                  ("Our team's two carries had 10 kills in total.", "en"), ("The two of us got 10 kills in total.", "en"),
                                  ("Our bot duo had 10 kills in total.", "en"), ("我们双人组一共十个人头。", "zh"),
                                  ("We got 4 kills in total on that dive.", "en")])
def test_round16_team_line_few_people_totals_pass(t, lg):
    """reviewer 第 15 轮：「我们俩 / two carries」是几个人的合计，不是全队（变异：_ROLE 去掉人数词，这里要红）。"""
    assert N.check(t, lg, T9, whole_team=True) == [], t



_ZH10 = "零一二三四五六七八九"
_EN1 = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_EN10 = "_ _ twenty thirty forty fifty".split()


def _zh_full(n):
    if n < 10:
        return _ZH10[n]
    return ("" if n < 20 else _ZH10[n // 10]) + "十" + (_ZH10[n % 10] if n % 10 else "")


def _en_full(n, sep):
    return _EN1[n] if n < 20 else _EN10[n // 10] + (sep + _EN1[n % 10] if n % 10 else "")


def test_round17_team_totals_brute_force():
    """reviewer 第 16 轮：全队合计 1–59 的中英文写法，错的全拦、对的全放（「三十四个头」里的「三个」、twenty-two 里的 two 不是人数）。"""
    tk, td, ta = (sum(p.k for p in T9), sum(p.d for p in T9), sum(p.a for p in T9))
    zh = [("全队一共拿了{}个人头。", tk), ("全队一共拿下{}个头。", tk), ("我们一共拿了{}个击杀。", tk), ("全队一共{}个助攻。", ta),
          ("全队一共死了{}次。", td), ("我们全队一共{}个头。", tk)]
    en = [("We got {} kills in total.", tk), ("The team died {} times in total.", td), ("We had {} assists in total.", ta)]
    bad = []
    for n in range(1, 60):
        cases = [(t.format(w), "zh", want) for t, want in zh for w in (_zh_full(n), str(n))]
        cases += [(t.format(w), "en", want) for t, want in en for w in (_en_full(n, "-"), _en_full(n, " "), str(n))]
        for text, lg, want in cases:
            got = N.check(text, lg, T9, whole_team=True)
            if bool(got) != (n != want):
                bad.append((text, got))
    assert bad == [], bad[:10]



@pytest.mark.parametrize("t,lg", [("全队这一套一共拿了四个人头。", "zh"), ("全队下半场一共死了三次。", "zh"), ("We got 3 kills in total on that last push.", "en"),
                                  ("The team got 4 kills in total on that play.", "en")])
def test_round17_team_line_episodes_pass(t, lg):
    assert N.check(t, lg, T9, whole_team=True) == [], t



@pytest.mark.parametrize("t,lg", [("金克丝和锤石，他俩一共拿了十六个人头。", "zh"), ("他俩一共拿了九个人头。", "zh"), ("我们这俩一共拿了九个人头。", "zh"),
                                  ("我们的两个C一共拿了九个人头。", "zh"), ("我们仨一共拿了九个人头。", "zh"), ("我们两位一共拿了九个人头。", "zh"),
                                  ("上野一共拿了九个人头。", "zh"), ("Jinx and Thresh, you two got 16 kills in total.", "en"),
                                  ("The pair of us got 9 kills in total.", "en"), ("The trio got 9 kills in total.", "en")])
def test_round18_few_people_totals_pass(t, lg):
    """人数词在去掉数本身之后再找（变异：不去掉数、或删掉俩 / 仨 / 两位 / pair / trio，这里要红）。"""
    assert N.check(t, lg, T9, whole_team=True) == [], t


def test_round18_bei_jisha_is_deaths():
    """「被击杀 N 次」是死亡数（变异：去掉 (?<!被)，这里要红）。"""
    td = sum(p.d for p in T9)
    assert N.check(f"全队被击杀{td}次。", "zh", T9, whole_team=True) == []
    assert N.check("全队总共被击杀99次。", "zh", T9, whole_team=True)
    assert N.check("亚索被击杀5次。", "zh", T9)
    assert N.check("亚索被击杀9次。", "zh", T9) == []


def test_round18_combined_altogether_tail():
    assert N.check("Our team racked up 99 assists combined.", "en", T9, whole_team=True)
    assert N.check("We finished with 99 deaths altogether.", "en", T9, whole_team=True)



@pytest.mark.parametrize("t,lg", [("我们的双C一共拿了十个人头。", "zh"), ("我们的前排一共死了十次。", "zh"), ("后排一共死了十次。", "zh"),
                                  ("我们的坦克一共死了十次。", "zh"), ("边路一共死了十次。", "zh"), ("法师们一共死了十次。", "zh"),
                                  ("The front line died 10 times in total.", "en"), ("Our backline had 10 deaths combined.", "en"),
                                  ("Our mages got 10 kills in total.", "en"), ("The supports had 10 assists in total.", "en"),
                                  ("Some of us died 10 times in total.", "en"), ("Half the team died 10 times in total.", "en")])
def test_round19_team_line_other_subjects_pass(t, lg):
    """全队那一句反过来认：数前面的主语只有全队的说法才按全队核（变异：去掉 _team_subject，这里要红）。"""
    assert N.check(t, lg, T9, whole_team=True) == [], t


@pytest.mark.parametrize("t,lg", [("As a team, we got 2 kills.", "en"), ("我们五个人一共拿了九个人头。", "zh"), ("我们五个一共拿了九个人头。", "zh"),
                                  ("All five of us got 9 kills in total.", "en"), ("The five of us got 9 kills in total.", "en")])
def test_round19_team_line_whole_team_subjects_blocked(t, lg):
    assert N.check(t, lg, T9, whole_team=True), t



@pytest.mark.parametrize("t,lg", [("除了金克丝，全队才十五个头。", "zh"), ("除了金克丝，我们一共死了22次。", "zh"), ("不算金克丝，全队一共四个头。", "zh"),
                                  ("金克丝之外，全队一共四个头。", "zh"), ("Minus Jinx, we had 4 kills total.", "en"),
                                  ("Apart from Jinx, we had 4 kills in total.", "en"), ("Not counting Jinx, the team got 4 kills in total.", "en"),
                                  ("Jinx aside, we had 4 kills in total.", "en"), ("除了我，全队一共四个头。", "zh"),
                                  ("全队一共四个头，金克丝不算。", "zh"), ("Except for our jungler, we had 4 kills in total.", "en")])
def test_round20_team_line_minus_someone_pass(t, lg):
    """「除了 + 人 / 位置」：不是五个人的合计（变异：去掉 _EXCEPT，这里要红）。"""
    assert N.check(t, lg, T9, whole_team=True) == [], t


@pytest.mark.parametrize("t,lg", [("我们队一共拿了九十九个人头。", "zh"), ("In total we died 99 times.", "en"),
                                  ("Everyone died 99 times in total.", "en"), ("The squad had 99 kills in total.", "en")])
def test_round20_more_team_subjects(t, lg):
    assert N.check(t, lg, T9, whole_team=True), t



@pytest.mark.parametrize("t,lg", [("除此之外，全队一共拿了二十个人头。", "zh"), ("意料之外，全队一共二十个头。", "zh"), ("不算太亏，全队一共二十个头。", "zh"),
                                  ("Besides that, we had 20 kills in total.", "en"), ("Without a doubt, we had 20 kills in total.", "en"),
                                  ("Apart from that, we had 20 kills in total.", "en"), ("金克丝很稳，全队一共二十个头。", "zh"),
                                  ("Jinx carried hard, and the team had 20 kills in total.", "en"), ("In total, we had 20 kills.", "en")])
def test_round21_team_totals_still_checked(t, lg):
    """「除此之外 / Besides that」不是排除某个人，前面点过人也照核全队合计（变异：_EXCEPT 放宽成只看词，这里要红）。"""
    assert N.check(t, lg, T9, whole_team=True), t


@pytest.mark.parametrize("t", ["In all the chaos, Yasuo died 3 times.", "In all those scraps, Jinx died once.", "In all the confusion, Thresh picked up 2 kills."])
def test_round21_in_all_the_is_partial(t):
    assert N.check(t, "en", T9) == [], t



@pytest.mark.parametrize("t,lg", [("Aside from Jinx, we had 4 kills in total.", "en"), ("Aside from me, we died 15 times in total.", "en"),
                                  ("金克丝除外，全队一共四个头。", "zh"), ("除金克丝外，全队一共四个头。", "zh"), ("撇开金克丝不谈，全队一共四个头。", "zh"),
                                  ("扣掉金克丝，全队一共四个头。", "zh"), ("Excepting Jinx, we had 4 kills in total.", "en"),
                                  ("Outside of Jinx, we had 4 kills in total.", "en"), ("If you don't count Jinx, we had 4 kills in total.", "en")])
def test_round22_more_exclusions_pass(t, lg):
    assert N.check(t, lg, T9, whole_team=True) == [], t


@pytest.mark.parametrize("t", ["Everyone except Jinx had 4 kills in total.", "Everyone except Jinx died 22 times.", "Everyone but Jinx had 4 kills."])
def test_round22_everyone_except_is_not_naming(t):
    assert N.check(t, "en", T9) == [], t
    assert N.check(t, "en", T9, whole_team=True) == [], t


@pytest.mark.parametrize("t", ["Other than that, we had 99 kills in total.", "More than that, we had 99 kills in total."])
def test_round22_other_than_that_still_checked(t):
    assert N.check(t, "en", T9, whole_team=True), t



def test_round22_but_before_name_still_named():
    assert N.check("Jinx died twice but Yasuo died 7 times.", "en", T9)



@pytest.mark.parametrize("t", ["All five of us combined for 99 kills.", "In all, we died 99 times."])
def test_round22_combined_for_in_all(t):
    assert N.check(t, "en", T9, whole_team=True), t



@pytest.mark.parametrize("t,lg,own", [("除了亚索死了七次，大家都还行。", "zh", None), ("除了金克丝拿了九个头，其他人都不行。", "zh", None),
                                      ("除了金克丝九个头，其他人都很拉。", "zh", None), ("撇开亚索死了七次不谈，这局还行。", "zh", None),
                                      ("除了你死了七次，其他都还好。", "zh", "own"), ("Except Yasuo died 7 times, it was fine.", "en", None)])
def test_round23_named_after_except_still_blocked(t, lg, own):
    """「除了 + 名字 + 紧跟的数」照样是点名（变异：_HELPED 里加回除了 / 撇开 / 光秃秃的 except，这里要红）。"""
    assert N.check(t, lg, T9, own=ME9 if own else None), t


@pytest.mark.parametrize("t", ["金克丝外加两个助攻，全队一共九十九个头。", "With Jinx out-farming everyone, we had 99 kills in total.",
                               "Leaving him behind, we had 99 kills in total."])
def test_round23_not_exclusions(t):
    lg = "en" if t[0].isascii() else "zh"
    assert N.check(t, lg, T9, whole_team=True), t


@pytest.mark.parametrize("t", ["大家除了金克丝一共十二个头。", "其他人除了金克丝一共十二个头。", "队友们除了金克丝一共十二个头。", "剩下的人除了金克丝一共十二个头。",
                               "All of us except Jinx had 12 kills in total.", "Everyone else besides Jinx had 12 kills in total.",
                               "The four of us besides Jinx had 12 kills in total.", "All of us but Jinx had 4 kills in total.",
                               "All but Jinx had 4 kills in total.", "The rest of the team except Jinx had 12 kills total."])
def test_round24_group_except_name_total_is_not_naming(t):
    """「一群人 + 除了 / except + 名字 + 合计」：数是那群人的，不是名字的（变异：去掉 _GROUP_EXCL 或其中的 all，这里要红）。"""
    lg = "en" if t[0].isascii() else "zh"
    assert N.check(t, lg, T9) == [], t
    assert N.check(t, lg, T9, whole_team=True) == [], t


@pytest.mark.parametrize("t", ["Except for Yasuo's 7 deaths, we played clean.", "Except for Jinx's 9 kills, nothing went right.",
                               "Except for Jinx with 9 kills, nothing went right.", "Other than Yasuo's 7 deaths, clean game.",
                               "Rather than Jinx's 9 kills, look at Thresh.", "Thanks for Jinx's 9 kills, we won."])
def test_round24_except_for_other_than_still_named(t):
    """for / than 前面是 except / thanks / other / rather 时不算「帮」或比较。"""
    assert N.check(t, "en", T9), t


@pytest.mark.parametrize("t", ["Discounting Jinx, we had 4 kills in total.", "Not including Jinx, we had 4 kills in total."])
def test_round24_discounting_not_including_exclusions(t):
    assert N.check(t, "en", T9, whole_team=True) == [], t


def test_round24_jinx_had_more_than_still_comparison():
    assert N.check("Jinx had more kills than Yasuo, 15 to 3.", "en", T9) == []


@pytest.mark.parametrize("t", ["Thresh shielded the others but Jinx died 8 times.", "We gave it our all but Yasuo died 7 times.",
                               "Jinx outscaled everyone but Yasuo died 7 times.", "We trusted our side but Yasuo died 7 times.",
                               "Thresh warded for the two of us but Jinx died 9 times.", "Jinx outfarmed everyone else but Yasuo died 7 times."])
def test_round25_group_then_conjunction_but_still_named(t):
    """but 前面的一群人不在小句开头时，but 是「但是」，后面照样点名（变异：but 回到 _GROUP_EXCL，这里要红）。"""
    assert N.check(t, "en", T9), t


@pytest.mark.parametrize("t", ["Honestly, all of us but Jinx had 4 kills in total.", "We fought hard and everyone but Jinx had 4 kills in total."])
def test_round25_group_but_at_clause_start_is_exclusion(t):
    assert N.check(t, "en", T9) == [], t


@pytest.mark.parametrize("t", ["Thanks to Jinx's 9 kills, we won.", "Due to Yasuo's 7 deaths, we lost.", "Shoutout to Jinx with 9 kills.",
                               "Save for Jinx's 9 kills, nothing went right."])
def test_round25_thanks_to_due_to_save_for_still_named(t):
    assert N.check(t, "en", T9), t


def test_round25_leaving_out_is_exclusion():
    assert N.check("Leaving out Jinx, we had 4 kills in total.", "en", T9, whole_team=True) == []


@pytest.mark.parametrize("t", ["So everyone but Jinx had 4 kills in total.", "Then all of us but Jinx had 4 kills in total.",
                               "Honestly everyone but Jinx had 4 kills in total.", "Basically all but Jinx had 4 kills in total.",
                               '"Everyone but Jinx had 4 kills in total."', "(everyone but Jinx had 4 kills in total)",
                               "We lost, but everyone but Jinx had 4 kills in total.", "Overall everyone but Jinx had 4 kills in total.",
                               "We fought hard and everyone but Jinx had 4 kills in total.", "Sadly the others but Jinx had 4 kills in total."])
def test_round26_lead_word_group_but_is_exclusion(t):
    """一群人前面是副词 / 连词 / 引号括号：but 是「除了」，合计不算点名（第 25 轮误杀 352/675）。"""
    assert N.check(t, "en", T9) == [], t
    assert N.check(t, "en", T9, whole_team=True) == [], t


@pytest.mark.parametrize("t", ["Thresh shielded Jinx and the others but Yasuo died 7 times.",
                               "Thresh shielded Jinx and everyone else but Yasuo died 7 times.", "Thresh shielded us all but Yasuo died 7 times."])
def test_round26_group_as_object_but_is_conjunction(t):
    """「Jinx and the others」整个是宾语：but 是「但是」，后面照样点名（变异：and 一律当小句开头，这里要红）。"""
    assert N.check(t, "en", T9), t


def test_round26_leaving_name_out_is_exclusion():
    assert N.check("Leaving Jinx out, we had 4 kills in total.", "en", T9, whole_team=True) == []


@pytest.mark.parametrize("lead", ["Today", "This game", "Of course", "Yeah", "Wow", "Interestingly", "Apparently", "All in all", "Anyway",
                                  "Pretty much", "GG", "It's crazy that", "Notice how", "I think", "The stats show", "Remember",
                                  "Jinx carried as", "Like", "Fun fact:", "We"])
def test_round27_group_but_default_is_exclusion(lead):
    """一群人 + but 默认是「除了」，不靠句首词表（第 26 轮 910 句模板误杀 305）。"""
    t = f"{lead} {'all' if lead == 'We' else 'everyone'} but Jinx had 4 kills in total."
    assert N.check(t, "en", T9) == [], t


@pytest.mark.parametrize("t", ["Thresh shielded him and the others but Yasuo died 7 times.", "Thresh never shielded Jinx or the others but Yasuo died 7 times.",
                               "Thresh protected Jinx plus everyone else but Yasuo died 7 times.", "Thresh peeled for everyone but Yasuo died 7 times.",
                               "Thresh carried us all but Yasuo died 7 times.", "Thresh gave it everything but Yasuo died 7 times."])
def test_round27_group_as_object_still_named(t):
    assert N.check(t, "en", T9), t



@pytest.mark.parametrize("t", ["Looks like everyone but Jinx had 4 kills in total.", "I'm surprised everyone but Jinx had 4 kills in total.",
                               "So indeed everyone but Jinx had 4 kills in total.", "I noticed everyone but Jinx had 4 kills in total.",
                               "Wow, like everyone but Jinx had 4 kills in total.", "Everyone else but Jinx had 1 kill in total."])
def test_round28_group_but_rest_total_is_exclusion(t):
    """一群人 + but + 名字：数正好是「全队减去这个人」（或再减本人）就是「除了」，跟前面用什么词无关。"""
    assert N.check(t, "en", T9, own=ME9 if "else" in t else None) == [], t


@pytest.mark.parametrize("t", ["Thresh fought everyone but Yasuo died 7 times.", "Thresh outshone everyone but Yasuo died 7 times.",
                               "Thresh dove on everyone but Yasuo died 7 times.", "Thresh took down everyone but Yasuo died 7 times.",
                               "Thresh beat everyone but Yasuo died 7 times.", "Thresh carries everyone but Yasuo died 7 times."])
def test_round28_group_but_mismatch_is_named(t):
    """数对不上其余人的合计：but 是「但是」，后面照样点名（变异：_rest_fits 恒为 True，这里要红）。"""
    assert N.check(t, "en", T9), t


@pytest.mark.parametrize("t", ["Everyone but Jinx went 4/13/25.", "Everyone but Jinx went 4 and 13.",
                               "Thresh had 1 kill, everyone else but Jinx had 3 kills.", "Yasuo carried, and everyone else but Thresh had 15 kills."])
def test_round29_rest_total_kda_and_else(t):
    """其余人合计写成 KDA / KD 逐项比；else / others / rest 可以再减一名队友（变异：去掉元组处理或 else 那一支，这里要红）。"""
    assert N.check(t, "en", T9) == [], t


@pytest.mark.parametrize("t", ["Everyone but Jinx went 4/13/20.", "Everyone but Jinx had 1 kill."])
def test_round29_rest_mismatch_still_named(t):
    """没有 else 时不再多减一个人：对不上就按 Jinx 核对。"""
    assert N.check(t, "en", T9), t


@pytest.mark.parametrize("t", ["Everyone else but Jinx had 3 kills.", "Everyone else but Jinx died 11 times."])
def test_round29_else_only_subtracts_people_seen(t):
    """else 只能再减本人或前面说到的人，不能是没出现过的队友，也不能把 Jinx 减两次（变异：seen 改成所有队友 / 去掉 p is not who，这里要红）。"""
    assert N.check(t, "en", T9), t


# ---------------------------------------------------------------- 01-02：v2 样稿里的「N 次倒」「Name, A and B」原来漏核
_V2P = [P(("Yasuo", "亚索"), 9, 2, 6), P(("Malphite", "墨菲特", "石头人"), 0, 14, 4), P(("Lee Sin", "盲僧"), 4, 5, 9)]


@pytest.mark.parametrize("t,lg,bad", [
    ("墨菲特十四次倒。", "zh", False), ("墨菲特十三次倒。", "zh", True),
    ("亚索九个头两次倒。", "zh", False), ("亚索九个头三次倒。", "zh", True),
    ("盲僧四个头五次倒，血亏一条命。", "zh", False), ("盲僧四个头九次倒。", "zh", True),
    ("墨菲特送了十四次。", "zh", False), ("墨菲特送了十三次。", "zh", True),
    ("墨菲特倒了十四次。", "zh", False), ("墨菲特倒了十次。", "zh", True),
    ("Yasuo, nine and two.", "en", False), ("Yasuo, nine and three.", "en", True),
    ("And Lee Sin, four and five.", "en", False), ("Lee Sin, four and six; ouch.", "en", True),
    ("Malphite, zero and fourteen. Smooth bus.", "en", False), ("Malphite, one and fourteen.", "en", True),
    ("Lee Sin went four and five.", "en", False), ("Lee Sin went four and six.", "en", True),
])
def test_v2_death_and_name_pair_forms_are_checked(t, lg, bad):
    assert bool(N.check(t, lg, _V2P)) is bad, N.check(t, lg, _V2P)


@pytest.mark.parametrize("t,lg", [
    ("这是墨菲特第三次倒下。", "zh"), ("墨菲特三次倒是都挺冤。", "zh"), ("墨菲特十次上去，回回都被抓。", "zh"),
    ("盲僧送了三次助攻。", "zh"), ("亚索倒也没那么菜。", "zh"),
    ("Still, two and two make four.", "en"), ("Honestly, one and one.", "en"),
    ("Thresh, one, three and eighteen assists.", "en"), ("Yasuo, nine and two assists.", "en"),
])
def test_v2_new_forms_do_not_misread_other_phrases(t, lg):
    got = [m for m in N.extract(N.mask_names(t, [nm for p in _V2P for nm in p.names]), lg) if m.stat in ("d", "kd")]
    assert not got, got
