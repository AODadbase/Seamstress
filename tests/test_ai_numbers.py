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
    assert N.check(t, "zh", SQUAD)


@pytest.mark.parametrize("t", [
    "Ten deaths on Malphite. He's gravel.", "And Zed? Zero assists.", "Sett died once.", "Nami had fifteen assists.",
    "Malphite 1/10/4.", "A few deaths on Soraka.", "Zed got a penta kill.", "Sett: eight kills, one death.",
])
def test_right_numbers_pass_en(t):
    assert N.check(t, "en", SQUAD_EN) == []


@pytest.mark.parametrize("t", [
    "Sett died twice.", "Eight deaths. Healing the other team?", "Zed never died.", "Malphite 1/9/4.", "Nami had fourteen assists.",
    "Then there's Sett: eight kills, two deaths.",
])
def test_wrong_numbers_are_caught_en(t):
    assert N.check(t, "en", SQUAD_EN)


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
    assert N.check("Two kills for 2B", "en", [], own=ME)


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
EN_FORMS = {"k": ("{n} kills", "{n} kills total"), "d": ("{n} deaths", "died {n} times"), "a": ("{n} assists",)}
ZH_ZERO = {"k": ("零杀", "零个头"), "d": ("零死", "一次没死", "一次都没死"), "a": ("零助攻",)}
EN_ZERO = {"k": ("zero kills", "no kills"), "d": ("zero deaths", "no deaths", "never died"), "a": ("zero assists", "no assists")}


def sentence(rng, lang: str, who: str, stat: str, n: int) -> str:
    if lang == "zh":
        if n == 0 and rng.random() < 0.5:
            body = rng.choice(ZH_ZERO[stat])
        else:
            body = rng.choice(ZH_FORMS[stat]).format(n=zh_num(n, rng))
        return rng.choice(("{w}{b}，", "{w}这局{b}。", "至于{w}，{b}。", "{b}，说的就是{w}。")).format(w=who, b=body)
    if n == 0 and rng.random() < 0.5:
        body = rng.choice(EN_ZERO[stat])
    else:
        body = rng.choice(EN_FORMS[stat]).format(n=en_num(n, rng))
    if body.startswith("died"):
        return rng.choice(("{w} {b}. ", "And {w}? {w} {b}. ")).format(w=who, b=body)
    return rng.choice(("{w} with {b}. ", "{w}: {b}. ", "{b} on {w}. ")).format(w=who, b=body)


ZH_NAMES = ("亚索", "盲僧", "锤石", "金克丝", "墨菲特")
EN_NAMES = ("Yasuo", "Lee Sin", "Thresh", "Jinx", "Malphite")


def test_brute_force_10000_sentences():
    rng = random.Random(SEED)
    n_ok = n_bad = 0
    misses, false = [], []
    for i in range(5200):
        lang = "zh" if i % 2 else "en"
        names = ZH_NAMES if lang == "zh" else EN_NAMES
        squad = [P([nm], rng.randint(0, 25), rng.randint(0, 15), rng.randint(0, 35)) for nm in names]
        j = rng.randrange(5)
        stat = rng.choice("kda")
        true = squad[j].get(stat)
        good = sentence(rng, lang, names[j], stat, true)
        if N.check(good, lang, squad):
            false.append(good)
        n_ok += 1
        wrong = true + rng.choice((-3, -2, -1, 1, 2, 3, 5))
        if wrong < 0:
            wrong = true + 4
        # 只有在这一句点名的那个人身上对不上才算「错」：句子里点了名，就按这个人核对
        bad = sentence(rng, lang, names[j], stat, wrong)
        if not N.check(bad, lang, squad):
            misses.append((bad, squad[j]))
        n_bad += 1
    assert n_ok + n_bad >= 10000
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
