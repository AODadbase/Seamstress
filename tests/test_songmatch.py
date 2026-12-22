"""PR D：songmatch——判断网易云正在放的是不是要的那首。规则：宁可「读不出」（False / None），绝不把别的歌认成这首（True）。"""
import pytest

from seamstress import songmatch as sm


def test_norm_width_case_punct_and_traditional():
    assert sm.norm("Ｌｅｇｅｎｄｓ  Never Die！") == sm.norm("legends never die")
    assert sm.norm("後來") == sm.norm("后来")
    assert sm.norm("愛你") == sm.norm("爱你")
    assert sm.norm("【夢】") == sm.norm("(梦)")


def test_split_version_tags():
    assert sm.split_version("Awaken") == ("awaken", frozenset())
    assert sm.split_version("Awaken (Live)") == ("awaken", frozenset({"live"}))
    assert sm.split_version("Awaken（伴奏）") == ("awaken", frozenset({"inst"}))
    assert sm.split_version("Awaken [Instrumental]") == ("awaken", frozenset({"inst"}))
    assert sm.split_version("Awaken (feat. Valerie Broussard)") == ("awaken", frozenset({"feat"}))
    assert sm.split_version("Awaken feat. Valerie") == ("awaken", frozenset({"feat"}))
    assert sm.split_version("Awaken - Remix") == ("awaken", frozenset({"remix"}))
    assert sm.split_version("后来（翻唱）") == ("后来", frozenset({"cover"}))
    assert sm.split_version("Awaken 纯音乐") != sm.split_version("Awaken")
    # 不是版本关键字的括号留在主名里（不同就对不上，不会误判）
    assert sm.split_version("Song (电影《X》主题曲)")[0] != sm.split_version("Song")[0]
    # 英文关键字按词：Alive / Instant 不是 Live / Inst
    assert sm.split_version("Alive (Instant)")[1] == frozenset()


@pytest.mark.parametrize("got,want", [
    (("Awaken", "Valerie Broussard", 210.4), ("Awaken", "Valerie Broussard", 210)),
    (("AWAKEN", "valerie broussard / League of Legends", 211), ("Awaken", "Valerie Broussard", 210)),
    (("後來", "劉若英", 340), ("后来", "刘若英", 341)),
    (("Ｌｅｇｅｎｄｓ Never Die", "Against The Current", None), ("Legends Never Die", "Against the Current", 234)),
    (("Awaken (Live)", "Valerie", 250), ("Awaken（Live）", "", 0)),
])
def test_same_song_true(got, want):
    assert sm.same_song(*got, *want) is True


@pytest.mark.parametrize("got,want", [
    (("Awaken", "Someone Else", 210), ("Awaken", "Valerie Broussard", 210)),         # 同名不同歌手
    (("Awaken (Live)", "Valerie Broussard", 210), ("Awaken", "Valerie Broussard", 210)),   # Live 版
    (("Awaken (伴奏)", "Valerie Broussard", 210), ("Awaken", "Valerie Broussard", 210)),   # 伴奏
    (("Awaken (feat. X)", "Valerie Broussard", 210), ("Awaken", "Valerie Broussard", 210)),  # feat.
    (("Awaken (Remix)", "Valerie Broussard", 210), ("Awaken", "Valerie Broussard", 210)),
    (("Awaken", "Valerie Broussard", 260), ("Awaken", "Valerie Broussard", 210)),      # 时长差太多
    (("Legends Never Die", "", None), ("Awaken", "", None)),                           # 完全不同
])
def test_same_song_false(got, want):
    assert sm.same_song(*got, *want) is False


def test_missing_info_with_homonym_is_unknown():
    """同一场景里有同名歌（比如两个歌手唱的「后来」）：读不到歌手（或我们不知道歌手）就分不出 → None，不确认。"""
    assert sm.same_song("后来", "", 340, "后来", "刘若英", 341, ambiguous=True) is None
    assert sm.same_song("后来", "刘若英", 340, "后来", "", 0, ambiguous=True) is None
    assert sm.same_song("后来", "刘若英", None, "后来", "刘若英", 0, ambiguous=True) is True     # 两边都有歌手：缺时长也行
    assert sm.same_song("后来", "别人", None, "后来", "刘若英", 0, ambiguous=True) is False
    # 没有同名歌：缺歌手 / 缺时长不影响
    assert sm.same_song("后来", "", None, "后来", "刘若英", 341) is True
    assert sm.same_song("", "x", 1, "后来") is None and sm.same_song("后来", "x", 1, "") is None


def test_never_true_on_any_mismatch():
    """任何一项不一致都不返回 True（主名 / 版本 / 歌手 / 时长）。"""
    base = ("Awaken", "Valerie Broussard", 210)
    variants = [("Awakens", "Valerie Broussard", 210), ("Awaken (Live)", "Valerie Broussard", 210),
                ("Awaken", "Nobody", 210), ("Awaken", "Valerie Broussard", 214)]
    for v in variants:
        for amb in (False, True):
            assert sm.same_song(*v, *base, ambiguous=amb) is not True, v


def test_window_title_tries_every_split():
    """窗口标题「歌名 - 歌手」：歌名、歌手里也可能带「 - 」，每个切分位置都试。"""
    assert sm.window_title_match("song2 - 歌手", "song2") is True
    assert sm.window_title_match("Song - Live - 歌手", "Song (Live)", "歌手") is True     # 歌名里带「 - 」
    assert sm.window_title_match("Song - A - B", "Song", "A - B") is True                 # 歌手里带「 - 」
    assert sm.window_title_match("Song - Live - 歌手", "Song", "歌手") is False            # 是 Live 版
    assert sm.window_title_match("原歌单的歌 - 别人", "song2") is False
    assert sm.window_title_match("Awaken (feat. X) - Riot", "Awaken") is False
    assert sm.window_title_match("后来 - 刘若英", "后来", "", ambiguous=True) is None       # 同名歌、我们不知道歌手
    assert sm.window_title_match("後來 - 劉若英", "后来", "刘若英", ambiguous=True) is True
    assert sm.window_title_match("", "x") is None and sm.window_title_match("x - y", "") is None


def test_traditional_fallback_table_is_consistent():
    """小表：键都是繁体、值都是简体；没有「简体字被当成繁体又转走」的情况（两边同样处理才不会误判）。"""
    for k, v in sm.T2S.items():
        assert k != v
        assert v not in sm.T2S or sm.T2S[v] == v, (k, v)
