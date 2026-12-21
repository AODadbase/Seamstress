"""离线称号 · 云端机器人（PR 1）：绑定者装备的称号从中转取来，只加进 rep.fame（整卡胶囊 / 本队第一名的整卡皮肤）。
- fame.merge_offline 的规则（PM 同意）：在线优先；离线撞称号 → 今天的占有者，否则都不显示（含 3 人以上）；
- fetch_titles 只查本队绑定者、≤ 10 个；中转坏了（异常 / 乱码 / 非 dict / 未知称号 / 别人的 pid）一律当没有；
- deliver：取称号失败也照发战报；不开 → 和以前逐字节一样的整卡。"""
import asyncio
import copy
import itertools
import json
import os
import random
import types

import pytest

from cloudbot import adapter as A, config as C, main as M
from seamstress import charts, fame, report_skin as RS, title_visual as V
from seamstress.friends import pid as pid_of

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = json.load(open(os.path.join(ROOT, "tests", "fixtures", "match_v5_sample.json"), encoding="utf-8"))
PARTS = FIX["match"]["info"]["participants"]
SKIN = sorted(k for k, t in V.TITLES.items() if t.tier in RS.SKIN_TIERS)
PLAIN = sorted(k for k, t in V.TITLES.items() if t.tier not in RS.SKIN_TIERS)


def cfg():
    return C.load({"DISCORD_TOKEN": "t" * 30, "RELAY_URL": "https://relay.example.workers.dev", "CLOUD_SECRET": "s3",
                   "RIOT_API_KEY": "RGAPI-x", "VOICE": "0"})


def bot(titles_get):
    b = M.CloudBot.__new__(M.CloudBot)
    b.cfg, b.titles_get = cfg(), titles_get
    return b


def build(linked):
    return A.build_report(copy.deepcopy(FIX["match"]), copy.deepcopy(FIX["timeline"]), linked, "zh")


# ---------------------------------------------------------------- merge_offline（纯函数，穷举）
def test_merge_offline_rules():
    assert fame.merge_offline({}, {"a": "hf_x"}) == {"a": "hf_x"}
    assert fame.merge_offline({"me": "hf_x"}, {"a": "hf_x"}) == {}                       # 在线优先
    assert fame.merge_offline({"me": "hf_y"}, {"a": "hf_x", "b": "hf_z"}) == {"a": "hf_x", "b": "hf_z"}
    assert fame.merge_offline({}, {"a": "hf_x", "b": "hf_x"}) == {}                       # 撞了、没占有者
    assert fame.merge_offline({}, {"a": "hf_x", "b": "hf_x"}, {"hf_x": {"pid": "b"}}) == {"b": "hf_x"}
    assert fame.merge_offline({}, {"a": "hf_x", "b": "hf_x", "c": "hf_x"}) == {}          # PM：三个以上离线撞同一称号
    assert fame.merge_offline({}, {"a": "hf_x", "b": "hf_x", "c": "hf_x", "d": "hf_x"}, {"hf_x": {"pid": "c"}}) == {"c": "hf_x"}
    assert fame.merge_offline({}, {"a": "hf_x", "b": "hf_x", "c": "hf_x"}, {"hf_x": {"pid": "zz"}}) == {}   # 占有者不在本局
    assert fame.merge_offline({"a": "hf_q"}, {"a": "hf_x"}) == {}                         # 已经在线生效的人不再加
    assert fame.merge_offline({}, {"a": "", "": "hf_x", "b": None}) == {}
    assert fame.merge_offline(None, None, None) == {}


def test_merge_offline_exhaustive_invariants():
    """5 个离线 pid × 每人 {不装, t1, t2, t3}（4^5）× 在线占用 {无, t1, t2} × 占有者 {无, 每个 pid} 全部组合。"""
    pids, ts = ["p0", "p1", "p2", "p3", "p4"], ["", "hf_t1", "hf_t2", "hf_t3"]
    n = 0
    for combo in itertools.product(ts, repeat=5):
        off = {p: t for p, t in zip(pids, combo)}
        for on in ("", "hf_t1", "hf_t2"):
            active = {"me": on} if on else {}
            for h in [None] + pids:
                holds = {t: {"pid": h} for t in ts[1:]} if h else {}
                before = (dict(active), dict(off), copy.deepcopy(holds))
                out = fame.merge_offline(active, off, holds)
                n += 1
                assert (active, off, holds) == before                                # 不改入参
                vals = list(out.values()) + [t for t in active.values() if t]
                assert len(vals) == len(set(vals))                                    # 同一称号一局最多一个人
                assert all(off[p] == t and p not in active for p, t in out.items())   # 只用他自己装备的
                for t in set(combo) - {""}:
                    owners = [p for p in pids if off[p] == t]
                    if t == on:
                        assert t not in out.values()
                    elif len(owners) == 1:
                        assert out.get(owners[0]) == t
                    else:
                        assert [p for p, x in out.items() if x == t] == ([h] if h in owners else [])
    assert n == 4 ** 5 * 3 * 6


# ---------------------------------------------------------------- fetch_titles
def test_fetch_titles_only_asks_for_linked_teammates():
    linked = [PARTS[0]["puuid"], PARTS[1]["puuid"]]
    rep = build(linked)
    asked = []

    def get(pids):
        asked.append(list(pids))
        return {"ok": True, "titles": {pid_of(linked[0]): SKIN[0], pid_of(linked[1]): PLAIN[0]}}
    out = bot(get).fetch_titles(rep)
    assert sorted(asked[0]) == sorted(pid_of(x) for x in linked) and len(asked) == 1
    assert out == {pid_of(linked[0]): SKIN[0], pid_of(linked[1]): PLAIN[0]}
    assert all(len(x) == 16 for x in asked[0]) and not any(p in json.dumps(asked) for p in linked)   # puuid 不出去


def test_fetch_titles_nobody_linked_on_our_team_asks_nothing():
    rep = build([PARTS[0]["puuid"]])
    rep.bound = set()
    assert bot(lambda p: pytest.fail("asked")).fetch_titles(rep) == {}


@pytest.mark.parametrize("body", [None, "x", [], {"titles": None}, {"titles": []}, {"titles": "hf_x"}, {"ok": True},
                                  {"titles": {"0" * 16: "hf_x"}}, {"titles": {"bad": SKIN[0]}}])
def test_fetch_titles_garbage_is_nothing(body):
    rep = build([PARTS[0]["puuid"]])
    assert bot(lambda p: body).fetch_titles(rep) == {}


def test_fetch_titles_drops_unknown_titles_and_strangers():
    me = PARTS[0]["puuid"]
    rep = build([me])
    stranger = pid_of(PARTS[1]["puuid"])
    got = bot(lambda p: {"titles": {pid_of(me): "hf_not_in_catalog", stranger: SKIN[0]}}).fetch_titles(rep)
    assert got == {}


@pytest.mark.parametrize("exc", [RuntimeError("down"), TimeoutError(), ValueError("bad json")])
def test_fetch_titles_errors_are_nothing(exc):
    def boom(p):
        raise exc
    assert bot(boom).fetch_titles(build([PARTS[0]["puuid"]])) == {}


def test_default_transport_is_offline_in_tests():
    b = bot(None)
    b.titles_get = b._titles_get
    assert b.fetch_titles(build([PARTS[0]["puuid"]])) == {}


# ---------------------------------------------------------------- 整卡：皮肤 / 胶囊
def _rows(rep):
    return charts.rank_rows_from_report(rep, "mine", "zh", fame=rep.fame)


def test_card_gets_capsules_and_owner_skin():
    linked = [p["puuid"] for p in PARTS[:5]]
    rep = build(linked)
    rows0 = _rows(rep)
    owner = RS.owner_row(rows0)
    assert owner is not None and RS.skin_for(rows0) is None
    owner_pid = pid_of(owner["key"])
    rep.fame = bot(lambda p: {"titles": {owner_pid: SKIN[0]}}).fetch_titles(rep)
    rows = _rows(rep)
    assert RS.skin_for(rows) is not None and RS.skin_for(rows).tid == SKIN[0]
    assert [r.get("fame") for r in rows if r.get("fame")] == [SKIN[0]]


def test_plain_title_on_owner_gives_capsule_but_no_skin():
    linked = [p["puuid"] for p in PARTS[:5]]
    rep = build(linked)
    owner = RS.owner_row(_rows(rep))
    rep.fame = bot(lambda p: {"titles": {pid_of(owner["key"]): PLAIN[0]}}).fetch_titles(rep)
    rows = _rows(rep)
    assert RS.skin_for(rows) is None and any(r.get("fame") == PLAIN[0] for r in rows)


def test_without_titles_card_is_byte_identical():
    """不开 / 中转没有：rep.fame 仍是 {}，整卡和 main 一样（同一进程里画两次逐字节比较）。"""
    rep = build([PARTS[0]["puuid"], PARTS[1]["puuid"]])
    head = charts.head_from_report(rep, "zh")
    a = charts.render_card(_rows(rep), head, "zh", None, None, {}, skin=False, dims=True, me_mark=False)
    rep.fame = bot(lambda p: None).fetch_titles(rep)
    assert rep.fame == {}
    b = charts.render_card(_rows(rep), head, "zh", None, None, {}, skin=RS.skin_for(_rows(rep)) or False, dims=True, me_mark=False)
    assert a == b


def test_random_cards_never_crash_and_one_title_per_row():
    """L3：随机 300 张（固定种子）：随机绑定人数、随机称号（含撞名、未知 id），出图不抛异常，每个称号最多一行。"""
    rnd = random.Random(20261221)
    allt = sorted(V.TITLES) + ["hf_unknown"]
    for i in range(300):
        k = rnd.randint(1, 5)
        linked = [p["puuid"] for p in rnd.sample(PARTS[:5], k)]
        rep = build(linked)
        titles = {pid_of(x): rnd.choice(allt) for x in linked if rnd.random() < .8}
        rep.fame = bot(lambda p, t=titles: {"titles": t}).fetch_titles(rep)
        rows = _rows(rep)
        f = [r["fame"] for r in rows if r.get("fame")]
        assert len(f) == len(set(f)) and "hf_unknown" not in f
        if i % 30 == 0:
            head = charts.head_from_report(rep, "zh")
            png = charts.render_card(rows, head, "zh", None, None, {}, skin=RS.skin_for(rows) or False, dims=True, me_mark=False)
            assert png and png[:8] == b"\x89PNG\r\n\x1a\n"


# ---------------------------------------------------------------- deliver 接线
@pytest.mark.parametrize("mode", ["ok", "boom", "none"])
def test_deliver_sets_fame_before_posting_and_survives_errors(mode):
    import sys
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    import test_cloudbot_main as TM
    from cloudbot import presence as PR
    seen = []

    def tg(pids):
        if mode == "boom":
            raise RuntimeError("relay down")
        return {"titles": {pid_of(TM.PA): SKIN[0]}} if mode == "ok" else None
    b = M.CloudBot(TM.cfg(), lib=TM.fake_lib(), riot=TM.FakeRiot(), links=TM.FakeLinks({}),
                   poster=lambda rep, ch, gid="": seen.append(dict(rep.fame)) or True, titles_get=tg)
    ready = PR.Ready(PR.Game(key=("na1", 1), platform="na1"), TM.FIX["match"], TM.FIX["timeline"], {(TM.G, TM.VC): [TM.A]}, [TM.PA])
    asyncio.run(b.deliver(ready))
    assert seen == [{pid_of(TM.PA): SKIN[0]} if mode == "ok" else {}]


def test_fetch_titles_caps_at_ten_in_team_order():
    fake = [types.SimpleNamespace(key=f"puuid-x-{i}") for i in range(14)]
    rep = types.SimpleNamespace(mine=fake, bound={p.key for p in fake})
    asked = []
    bot(lambda pids: asked.append(list(pids)) or {}).fetch_titles(rep)
    assert asked == [[pid_of(p.key) for p in fake[:10]]]


def test_deliver_posts_even_if_title_lookup_explodes_outside_fetch(monkeypatch):
    import sys
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    import test_cloudbot_main as TM
    from cloudbot import presence as PR
    seen = []
    b = M.CloudBot(TM.cfg(), lib=TM.fake_lib(), riot=TM.FakeRiot(), links=TM.FakeLinks({}),
                   poster=lambda rep, ch, gid="": seen.append(dict(rep.fame)) or True)

    def explode(rep):
        raise RuntimeError("bug outside the lookup")
    monkeypatch.setattr(b, "fetch_titles", explode)
    ready = PR.Ready(PR.Game(key=("na1", 1), platform="na1"), TM.FIX["match"], TM.FIX["timeline"], {(TM.G, TM.VC): [TM.A]}, [TM.PA])
    asyncio.run(b.deliver(ready))
    assert seen == [{}]
