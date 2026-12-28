"""内置短评的重复度和严谨性（George 2026-12-28：「默认评语重复性很高，导致很多时候不严谨，算法也会过多倾向于一些评语」；
PM 的验收条件）。数据：tests/fixtures/comment_contexts.jsonl.gz = 510 局 Riot 去名对局、两队各当一次我们这一队的 1020 队局，
每人只存短评要用的上下文（触发词、事实、档位、八维、占位符的数；没有名字 / 英雄 / puuid / 对局号）。
重新生成：python3 tools/comment_variety.py dump <riot-*.jsonl.gz> tests/fixtures/comment_contexts.jsonl.gz"""
import json
import os
import sys
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import comment_variety as V  # noqa: E402
import pool_claims as PC  # noqa: E402
from seamstress import commentary as C  # noqa: E402

FX = os.path.join(HERE, "fixtures", "comment_contexts.jsonl.gz")


@pytest.fixture(scope="module")
def picks():
    return V.replay(FX)


@pytest.fixture(scope="module")
def ctx_by_game():
    return [{r["key"]: r for r in g["players"]} for g in V.games(FX)]


def pool():
    return {o["id"]: o for o in C.load_pool()}


# ---------------------------------------------------------------- 严谨
def test_new_lines_say_only_what_their_trigger_guarantees():
    new = [o for o in C.load_pool() if o["id"].startswith("v2-")]
    assert len(new) >= 200
    bad = [(o["id"], sorted(PC.overreach(o))) for o in new if PC.overreach(o)]
    assert not bad, bad


def test_generic_triggers_now_have_specific_lines():
    p = C.load_pool()
    for trig, facts in (("mediocre", ("hi:dmg", "hi:cc", "hi:support", "hi:tank", "hi:farm", "hi:map", "lo:survive", "lo:kda", "lo:map")),
                        ("decent_but_last", ("hi:dmg", "hi:cc", "hi:farm", "hi:kda", "hi:survive", "hi:support", "hi:tank", "hi:map")),
                        ("solid", ("hi:dmg", "hi:tank", "hi:support"))):
        for f in facts:
            assert sum(1 for o in p if o["trigger"] == trig and f in o["requires"]) >= 5, (trig, f)


def test_every_fact_a_picked_line_states_holds_on_real_games(picks, ctx_by_game):
    """PM：1020 队局上，挑出来的每一句说到的事都和数据一致，0 例外。"""
    P = pool()
    bad, checked = [], 0
    for g, ctx in zip(picks, ctx_by_game):
        for key, lid in g:
            o, c = P.get(lid), ctx[key]
            if o is None:
                continue
            if not set(o["requires"]) <= set(c["facts"]):
                bad.append((lid, "requires", key))
            if o["trigger"] not in c["triggers"] or o["band"] != c["band"]:
                bad.append((lid, "trigger/band", key))
            for r in o["requires"]:
                kind, _, dim = r.partition(":")
                if kind in ("hi", "lo"):
                    checked += 1
                    d = c["dims"]
                    if kind == "hi" and not (d.get(dim, 0) >= C.DIM_HI and d[dim] == max(d.values())):
                        bad.append((lid, r, d))
                    if kind == "lo" and not (d.get(dim, 100) <= C.DIM_LO and d[dim] == min(d.values())):
                        bad.append((lid, r, d))
            if o["id"].startswith("v2-") and PC.overreach(o):
                bad.append((lid, "overreach"))
    assert checked > 300 and not bad, bad[:5]


# ---------------------------------------------------------------- 重复度（PM 钉的阈值）
def test_distribution_meets_the_targets(picks):
    s = V.stats(picks)
    assert s["same_player"] == 0.0
    assert s["channel"] <= 0.08, s["channel"]          # 修改前 21.9%
    assert s["top10"] <= 0.08, s["top10"]              # 修改前 14.6%
    assert s["never_fair"] <= 0.05, s["never_fair"]    # 触发词出现得够多的句子里，从没轮到的
    assert s["top1"] <= 0.01


def test_every_trigger_has_twelve_usable_lines():
    p = C.load_pool()
    for prof in ("sr", "aram", "arena"):
        for t, ress in C.reachable(prof).items():
            for res in ress:
                n = sum(1 for o in p if o["trigger"] == t and C.usable(o, prof, res) and not o["requires"])
                assert n >= 12, (prof, t, res, n)


# ---------------------------------------------------------------- 可复现 / 存储
def test_redrawing_an_old_game_gives_the_same_lines(tmp_path):
    gs = V.games(FX)[:20]                                # 历史里留得住的范围（频道 2 × CHANNEL_GAMES 局）
    path = tmp_path / "c.jsonl.gz"
    import gzip
    with gzip.open(path, "wt", encoding="utf-8") as f:
        for g in gs:
            f.write(json.dumps(g) + "\n")
    first = V.replay(str(path))
    h = C.History(None)
    h.data = {}
    for gi, g in enumerate(first):                       # 同一份频道历史，后来又打了 30 局
        h.add_channel(gi + 1, "local", [lid for _k, lid in g])
    before = h.channel(5, "local")
    assert before == h.channel(5, "local") and set(before) <= {lid for g in first[:4] for _k, lid in g}
    assert not set(before) & {lid for _k, lid in first[4]} - {lid for g in first[:4] for _k, lid in g}


def test_reassign_same_game_keeps_its_lines_even_after_more_games(tmp_path, monkeypatch):
    C.set_history(str(tmp_path / "h.json"))
    try:
        gs = V.games(FX)[:12]

        def run(gi):
            g = gs[gi]
            ctxs = {r["key"]: dict(r, facts=set(r["facts"]), afk=False, rated=True) for r in g["players"]}
            ps = [types.SimpleNamespace(key=k, comment="") for k in ctxs]
            rep = types.SimpleNamespace(game_id=gi + 1, mode="CLASSIC", length=g["mins"] * 60, win=g["win"], sample=False,
                                        score8={"profile": g["profile"]}, players=ps, comments={})
            monkeypatch.setattr(C, "eligible", lambda r: ps)
            monkeypatch.setattr(C, "player_context", lambda p, r: dict(ctxs[p.key], key=p.key))
            return dict(C.assign(rep)["ids"])
        first = [run(i) for i in range(12)]
        assert run(3) == first[3] and run(0) == first[0]                # 编辑消息 / 重出图：同一句
        data = json.load(open(tmp_path / "h.json", encoding="utf-8"))
        rows = data[C.chan_key("local")]
        assert all(len(r) == 2 and len(r[0]) == 12 and r[1] in C.ids_of_pool() for r in rows)   # 只有「局的散列 + 句子 id」
        assert not any(str(i) == r[0] for r in rows for i in range(1, 13))
    finally:
        C.set_history(None)


def test_weight_prefers_unused_and_specific_lines():
    ln = {"id": "x", "requires": []}
    sp = {"id": "y", "requires": ["hi:dmg"]}
    assert C.weight(ln, {}, False) > C.weight(ln, {"x": 1}, False) > C.weight(ln, {"x": 3}, False)
    assert C.weight(sp, {}, C.specific(sp)) == C.SPECIFIC_W * C.weight(ln, {}, False)
    assert not C.specific(ln) and not C.specific({"requires": ["role_jungle"]})


def test_forget_also_drops_the_channel_rows():
    h = C.History(None)
    h.data = {}
    h.add(7, {"p1": "a", "p2": "b"})
    h.add_channel(7, "local", ["a", "b"])
    h.forget(7, ["p1"])
    assert sorted(r[1] for r in h.data[C.chan_key("local")]) == ["b"]


def test_cloud_scope_records_only_the_channel(tmp_path):
    """云端：按服务器散列成一个频道，只记频道历史（不在服务器上按玩家存东西）；/最近战绩 之类不读不记。"""
    from tests.test_r212_voice import rift
    rep, rep2 = rift(3), rift(5)                         # 造局时自带的那次出句不算
    C.set_history(str(tmp_path / "h.json"))
    try:
        rep.game_id, rep.comment_scope, rep.channel_only = 4242, "gabc", True
        C.assign(rep)
        data = json.load(open(tmp_path / "h.json", encoding="utf-8"))
        assert list(data) == [C.chan_key("gabc")]
        rep2.game_id, rep2.no_history = 4243, True
        C.assign(rep2)
        assert list(json.load(open(tmp_path / "h.json", encoding="utf-8"))) == [C.chan_key("gabc")]
    finally:
        C.set_history(None)


def test_cloud_adapter_sets_a_hashed_scope():
    from cloudbot import adapter
    import inspect
    src = inspect.getsource(adapter.build_report)
    assert "comment_scope" in src and "channel_only" in src and "no_history" in src


def test_new_lines_never_talk_about_the_score_and_read_like_the_pool():
    """短评不写评分 / 名次（语音也念不了带评分词的句子）；也不能是 AI 腔。"""
    from seamstress import ai_voice as AV, voice_script as VS
    new = [o for o in C.load_pool() if o["id"].startswith("v2-")]
    bad = [o["id"] for o in new if VS.has_score_words(o["zh"] + " " + o["en"]) or AV.ai_ese(o["zh"]) or AV.ai_ese(o["en"])]
    assert not bad, bad
