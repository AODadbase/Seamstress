"""内置短评的重复度和严谨性（George 2026-12-28：「默认评语重复性很高，导致很多时候不严谨，算法也会过多倾向于一些评语」；
PM 的验收条件）。数据：tests/fixtures/comment_contexts.jsonl.gz = 510 局 Riot 去名对局、两队各当一次我们这一队的 1020 队局，
每人只存短评要用的上下文（触发词、事实、档位、八维、占位符的数；没有名字 / 英雄 / puuid / 对局号）。
重新生成：python3 tools/comment_variety.py dump <riot-*.jsonl.gz> tests/fixtures/comment_contexts.jsonl.gz"""
import json
import re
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
from seamstress import score8  # noqa: E402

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


def test_new_lines_make_no_claim_their_trigger_does_not_check():
    """资源 / 出装 / 开团 / "大半" / 名次因为哪一维……触发词没看过的事，新句子一句都不说（pool_claims.CLAIMS）。"""
    new = [o for o in C.load_pool() if o["id"].startswith("v2-")]
    bad = [(o["id"], PC.unguaranteed(o)) for o in new if PC.unguaranteed(o)]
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
            if not set(o["requires"]) <= set(c["facts"]) | C.place_facts(c):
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
def _runner(monkeypatch, gs, scope=None):
    """按夹具里的第 gi 局真的出一次句（真实的 C.assign），返回 {key: 句子 id}。"""
    def run(gi):
        g = gs[gi]
        ctxs = {r["key"]: dict(r, facts=set(r["facts"]), afk=False, rated=True) for r in g["players"]}
        ps = [types.SimpleNamespace(key=k, comment="") for k in ctxs]
        rep = types.SimpleNamespace(game_id=gi + 1, mode="CLASSIC", length=g["mins"] * 60, win=g["win"], sample=False,
                                    score8={"profile": g["profile"]}, players=ps, comments={})
        if scope:
            rep.comment_scope, rep.channel_only = scope, True
        monkeypatch.setattr(C, "eligible", lambda r: ps)
        monkeypatch.setattr(C, "player_context", lambda p, r: dict(ctxs[p.key], key=p.key))
        return dict(C.assign(rep)["ids"])
    return run


@pytest.mark.parametrize("scope", [None, ("g111", "g222")])
def test_redrawing_old_games_again_and_again_gives_the_same_lines(tmp_path, monkeypatch, scope):
    """桌面端（按玩家 + 本机频道）和云端（只按服务器频道）：打了 40 局之后，反复、交替重画早先的局，每次都是当时那一句。"""
    gs = V.games(FX)[:40]
    C.set_history(str(tmp_path / "h.json"))
    try:
        run = _runner(monkeypatch, gs, scope)
        first = [run(i) for i in range(40)]
        for gi in (4, 1, 4, 1, 0, 20, 39, 0, 20, 4):
            assert run(gi) == first[gi], gi
        C.set_history(str(tmp_path / "h.json"))         # 重启（重新读文件）之后也一样
        run = _runner(monkeypatch, gs, scope)
        assert all(run(gi) == first[gi] for gi in (0, 4, 39))
    finally:
        C.set_history(None)


def test_out_of_order_games_do_not_change_an_earlier_draw(tmp_path, monkeypatch):
    """两局同时出战报、写入顺序和出句顺序相反：之后重画哪一局都不换句。"""
    gs = V.games(FX)[:3]
    C.set_history(str(tmp_path / "h.json"))
    try:
        run = _runner(monkeypatch, gs)
        a0 = run(0)
        h = C._history
        a, b = run(1), run(2)
        assert run(1) == a and run(2) == b and run(0) == a0
        assert len({r[0] for r in h.data["ch:local"]}) == 3
    finally:
        C.set_history(None)


def test_storage_holds_only_salted_hashes(tmp_path, monkeypatch):
    gs = V.games(FX)[:12]
    C.set_history(str(tmp_path / "h.json"))
    try:
        run = _runner(monkeypatch, gs, ("g123456789012345678",))
        for i in range(12):
            run(i)
        raw = open(tmp_path / "h.json", encoding="utf-8").read()
        data = json.loads(raw)
        salt = data.pop(C.SALT_KEY)
        assert len(salt) == 32 and len(data) == 1                         # 云端：只有一个频道，没有按玩家的记录
        (k, rows), = data.items()
        assert k.startswith("ch:") and "123456789012345678" not in raw   # 服务器 id 不落盘
        assert all(len(r) == 3 and len(r[0]) == 12 and len(r[2]) == 8 and r[1] in C.ids_of_pool() for r in rows)
        assert not any(str(i) == r[0] for r in rows for i in range(1, 13))
        assert not any(pk in raw for g in gs for pk in [r["key"] for r in g["players"]])    # 玩家 key 不落盘
        other = C.History(None)                                           # 另一台机器：盐不同 → 同一局散列不同
        assert other.token(1) != C._history.token(1) and other.chan_key("g1") != C._history.chan_key("g1")
    finally:
        C.set_history(None)


@pytest.mark.parametrize("bad", ['{"ch:local": [["x"]], "p1": 5}', '{"ch:local": [null, ["a", "b", "c", "d"]], "p1": [[1]]}',
                                 '{"p1": [[true, "x"]], "salt:": 3}', '[1, 2]', '{"ch:local": [[{}, "a"]]}'])
def test_a_damaged_history_file_never_stops_comments(tmp_path, monkeypatch, bad):
    (tmp_path / "h.json").write_text(bad, encoding="utf-8")
    gs = V.games(FX)[:2]
    C.set_history(str(tmp_path / "h.json"))
    try:
        run = _runner(monkeypatch, gs)
        assert run(0) and run(1)
        C._history.forget(1, ["p1"])
        data = json.load(open(tmp_path / "h.json", encoding="utf-8"))
        assert all(C._row_ok(r) for k, v in data.items() if k != C.SALT_KEY for r in v)   # 写盘一次就修好了
    finally:
        C.set_history(None)


@pytest.mark.parametrize("salt", ["z" * 80, "很长的中文盐" * 20, "a" * 16])
def test_any_stored_salt_works(tmp_path, monkeypatch, salt):
    (tmp_path / "h.json").write_text(json.dumps({"salt:": salt}), encoding="utf-8")
    gs = V.games(FX)[:2]
    C.set_history(str(tmp_path / "h.json"))
    try:
        run = _runner(monkeypatch, gs)
        assert run(0) and run(1) and C._history.salt == salt
    finally:
        C.set_history(None)


def test_salt_from_a_secret_is_never_written(tmp_path, monkeypatch):
    gs = V.games(FX)[:3]
    C.set_history(str(tmp_path / "h.json"), keep=15, keys_max=5, salt="from-the-secret-123456")
    try:
        run = _runner(monkeypatch, gs, ("g1",))
        first = [run(i) for i in range(3)]
        raw = open(tmp_path / "h.json", encoding="utf-8").read()
        assert "from-the-secret" not in raw and C.SALT_KEY not in json.loads(raw)
        C.set_history(str(tmp_path / "h.json"), keep=15, keys_max=5, salt="from-the-secret-123456")
        run = _runner(monkeypatch, gs, ("g1",))
        assert [run(i) for i in range(3)] == first                       # 重启后同一个盐：重画同一句
    finally:
        C.set_history(None)


def test_channel_keeps_only_its_cap_of_games():
    h = C.History(None, keep=20)
    for g in range(50):
        h.add_channel(g, "g7", {"a": "x", "b": "y"})
    assert len({r[0] for r in h.data[h.chan_key("g7")]}) == 20


def test_redraw_reselects_when_the_old_line_no_longer_holds(tmp_path, monkeypatch):
    """沿用的那一句不成立了（事实变了）→ 改抽，记录原地改成新的那一句；之后再重画就稳定在新句上。中英两轮始终是同一条。"""
    gs = V.games(FX)[:6]
    C.set_history(str(tmp_path / "h.json"))
    try:
        run = _runner(monkeypatch, gs)
        first = [run(i) for i in range(6)]
        g = gs[2]
        for r in g["players"]:
            r["facts"] = []                              # 事实全没了：带 requires 的具体句不再成立
        again = run(2)
        pool = {o["id"]: o for o in C.load_pool()}
        assert all(set(pool[lid].get("requires") or ()) <= set() for lid in again.values() if lid in pool)
        assert run(2) == again and len(set(again.values())) == len(again)
        changed = [k for k in again if again[k] != first[2][k]]
        assert changed                                   # 真的改抽了
        h = C._history
        assert all(h.prior(3, "local", [k])[k] == again[k] for k in changed)
        assert [run(i) for i in (0, 1, 3, 4, 5)] == [first[i] for i in (0, 1, 3, 4, 5)]
    finally:
        C.set_history(None)


def test_both_languages_get_the_same_line_on_redraw(tmp_path, monkeypatch):
    gs = V.games(FX)[:8]
    C.set_history(str(tmp_path / "h.json"))
    try:
        run = _runner(monkeypatch, gs)
        for i in range(8):
            run(i)
        seen = []
        real = C.TemplateProvider.pick

        def spy(self, g, c):
            ln = real(self, g, c)
            seen.append((g["lang"], c["key"], ln["id"]))
            return ln
        monkeypatch.setattr(C.TemplateProvider, "pick", spy)
        for i in (0, 3, 7):
            seen.clear()
            ids = run(i)
            zh = {k: lid for lg, k, lid in seen if lg == "zh"}
            en = {k: lid for lg, k, lid in seen if lg == "en"}
            assert zh == en == ids and ids
    finally:
        C.set_history(None)


def test_history_is_safe_across_threads(tmp_path):
    import threading
    h = C.History(str(tmp_path / "h.json"))
    errs = []

    def work(n):
        try:
            for i in range(60):
                gid = n * 1000 + i
                h.add(gid, {f"p{n}-{i % 7}": "a", f"q{i}": "b"})
                h.add_channel(gid, ("g1", "g2"), {"x": "a", "y": "b"})
                h.channel(gid, ("g1",)), h.prior(gid, "g2", ["x"]), h.recent(gid, ["q1"])
                if i % 5 == 0:
                    h.forget(gid, ["x"], ("g1",))
        except Exception as e:                           # noqa: BLE001
            errs.append(e)
    ts = [threading.Thread(target=work, args=(n,)) for n in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not errs
    json.load(open(tmp_path / "h.json", encoding="utf-8"))


def test_weight_prefers_unused_and_specific_lines():
    ln = {"id": "x", "requires": []}
    sp = {"id": "y", "requires": ["hi:dmg"]}
    assert C.weight(ln, {}, False) > C.weight(ln, {"x": 1}, False) > C.weight(ln, {"x": 3}, False)
    assert C.weight(sp, {}, C.specific(sp)) == C.SPECIFIC_W * C.weight(ln, {}, False)
    assert not C.specific(ln) and not C.specific({"requires": ["role_jungle"]})


def test_forget_also_drops_the_channel_rows():
    """AI 短评替换了池里那一句：按玩家和频道里这个人的记录都撤回（云端没有按玩家的记录也撤得回）。"""
    h = C.History(None)
    h.add(7, {"p1": "a", "p2": "b"})
    h.add_channel(7, ("local", "g9"), {"p1": "a", "p2": "b"})
    h.forget(7, ["p1"], ("local", "g9"))
    assert sorted(r[1] for r in h.data["ch:local"]) == ["b"] and sorted(r[1] for r in h.data[h.chan_key("g9")]) == ["b"]
    assert h.prior(7, "g9", ["p1", "p2"]) == {"p2": "b"}


def test_cloud_scope_records_only_the_channel(tmp_path):
    """云端：每个服务器一份频道历史，只记频道（不在服务器上按玩家存东西）；/最近战绩 之类不读不记。"""
    from tests.test_r212_voice import rift
    rep, rep2 = rift(3), rift(5)                         # 造局时自带的那次出句不算
    C.set_history(str(tmp_path / "h.json"))
    try:
        rep.game_id, rep.comment_scope, rep.channel_only = 4242, ("gabc", "gdef"), True
        C.assign(rep)
        want = {C.SALT_KEY, C._history.chan_key("gabc"), C._history.chan_key("gdef")}
        assert set(json.load(open(tmp_path / "h.json", encoding="utf-8"))) == want
        rep2.game_id, rep2.no_history = 4243, True
        C.assign(rep2)
        assert set(json.load(open(tmp_path / "h.json", encoding="utf-8"))) == want
    finally:
        C.set_history(None)


def test_cloud_adapter_sets_a_scope_per_server():
    from cloudbot import adapter
    import inspect
    src = inspect.getsource(adapter.build_report)
    assert "comment_scope" in src and "channel_only" in src and "no_history" in src and "hashlib" not in src


def test_new_lines_never_talk_about_the_score_and_read_like_the_pool():
    """短评不写评分 / 名次（语音也念不了带评分词的句子）；也不能是 AI 腔。"""
    from seamstress import ai_voice as AV, voice_script as VS
    new = [o for o in C.load_pool() if o["id"].startswith("v2-")]
    bad = [o["id"] for o in new if VS.has_score_words(o["zh"] + " " + o["en"]) or AV.ai_ese(o["zh"]) or AV.ai_ese(o["en"])]
    assert not bad, bad


SR_WORDS = re.compile(r"对线|兵线|小龙|大龙|先锋|视野|插眼|眼位|野区|打野|上路|中路|下路|三条路")
SR_WORDS_EN = re.compile(r"\b(lanes?|laning|dragons?|baron|herald|wards?|jungl\w*|minimap)\b", re.I)


@pytest.mark.parametrize("prof", ["aram", "arena"])
def test_aram_and_arena_picks_on_synthetic_games(prof):
    """夹具只有峡谷：大乱斗 / 斗魂用合成局跑通选句——不报错、只出这个模式能用的句子、不出峡谷专用词。"""
    import random as R
    rnd = R.Random(f"synthetic-{prof}")
    dims_k = list(C.DIM_ORDER)
    n = 2 if prof == "arena" else 5
    seen = set()
    for gi in range(600):
        g = {"lang": "zh", "game_id": gi, "profile": prof, "mode": "", "win": rnd.random() < 0.5, "mins": 20.0,
             "used": set(), "used_triggers": set(), "history": {}, "channel": {}, "prior": {}}
        for pos in range(n):
            dims = {k: rnd.randint(10, 90) for k in dims_k}
            d = rnd.randint(0, 20)
            c = dict(key=f"p{pos}", name="P", role="", profile=prof, win=g["win"], afk=False, rated=True,
                     total=float(rnd.randint(5, 85)), n=n, pos=pos, lobby_avg=50.0, med_deaths=float(rnd.randint(3, 12)),
                     k=rnd.randint(0, 20), d=d, a=rnd.randint(0, 30), dims=dims, share=rnd.random() * 0.6,
                     tshare=rnd.random() * 0.6, mshare=rnd.random() * 0.6, kp=rnd.random(), team_kills=rnd.randint(5, 60),
                     cs=5.0, dead=float(d) * 20, mins=20.0, damage=20000.0, heal=float(rnd.randint(0, 30000)),
                     cc=float(rnd.randint(0, 80)), gold_rank=pos + 1, gold_last=pos == n - 1, lane_cs=None, lane_adv=None,
                     obj=None, vis=None, ganks=0, place=rnd.randint(1, 8) if prof == "arena" else 0,
                     teams=8 if prof == "arena" else 2, band="top" if pos < n - (1 if n == 2 else 2) else "bottom",
                     dmg_rank=pos + 1, taken_rank=n - pos)
            c["kda"] = (c["k"] + c["a"]) / max(1, c["d"])
            best, worst = max(dims, key=dims.get), min(dims, key=dims.get)
            c["facts"] = ({f"hi:{best}"} if dims[best] >= C.DIM_HI else set()) | ({f"lo:{worst}"} if dims[worst] <= C.DIM_LO else set())
            c["triggers"] = C.triggers_for(c)
            if not c["triggers"]:
                continue
            c["trigger"] = c["triggers"][0]
            ln = C.TemplateProvider().pick(g, c)
            seen.add(ln["id"])
            assert ln.get("mode", "any") in ("any", prof), (prof, ln["id"])
            assert ln["trigger"] not in C.SR_ONLY and (prof != "arena" or ln["trigger"] not in C.NOT_ARENA), ln["id"]
            assert not SR_WORDS.search(ln["zh"]) and not SR_WORDS_EN.search(ln["en"]), (ln["id"], ln["zh"], ln["en"])
    assert len(seen) >= 60, len(seen)


# ---------------------------------------------------------------- 和数据矛盾的评语（必过）
def _claims_place(ln):
    """独立于实现的判定：这句话对队内名次说了什么。"""
    t = ln["zh"] + " " + ln["en"]
    last = ln["trigger"] == "decent_but_last" and re.search(r"垫底|最后一名|末位|倒数|\blast\b", t, re.I)
    mid = ln["trigger"] == "decent_but_last" and re.search(r"中间|中游|mid-table|\bmiddle\b", t, re.I)
    return bool(last), bool(mid)


@pytest.mark.parametrize("n", [2, 3, 4, 5])
def test_no_line_contradicts_the_players_team_place(n):
    """队内名次的说法和真实名次一致：后段每个位置、每种队伍人数，池里所有能被挑到的句子都核一遍。"""
    for prof in ("sr", "aram", "arena"):
        for pos in range(n):
            for ln in C.load_pool():
                if ln["band"] != "bottom" or not C.place_ok(ln, pos, n):
                    continue
                last, mid = _claims_place(ln)
                assert not last or pos == n - 1, (n, pos, ln["id"], ln["zh"])
                assert not mid or 2 * pos > n - 1, (n, pos, ln["id"], ln["zh"])


def test_arena_middle_player_is_never_told_they_could_rank_middle():
    """George 2026-12-28 的战报：斗魂 3 人队里排第 2 的人拿到了「换个队伍，你能排中间」。反复抽 300 次，一次都不能再出。"""
    for seed in range(300):
        c = dict(key=f"k{seed}", profile="arena", band="bottom", pos=1, n=3, win=True, triggers=["decent_but_last"],
                 trigger="decent_but_last", facts=set(), k=8, d=2, a=10, kda=9.0, share=0.3, tshare=0.3, kp=0.6,
                 cs=1, dead=20, heal=0, cc=20, mins=30, damage=30000)
        g = {"lang": "zh", "game_id": seed, "profile": "arena", "used": set(), "used_triggers": set(),
             "history": {}, "channel": {}, "prior": {}}
        ln = C.TemplateProvider().pick(g, c)
        assert ln["id"] != "any-bot-decent-but-last-12" and not _claims_place(ln)[1], ln


# ---------------------------------------------------------------- 名次 / 人数 / 队伍的说法：所有队列形态（必过，PM 2026-12-28 第二轮）
# (模式, 每队人数, 队伍数)：召唤师峡谷 5v5、海克斯大乱斗 5v5、斗魂 2 人队 × 8、斗魂 3 人队 × 6（George 截图那种），
# 外加峡谷自定义 3v3（人数不是 5 的峡谷局：说"四打五""一带四"的句子不能出）
SHAPES = [("sr", 5, 2), ("aram", 5, 2), ("arena", 2, 8), ("arena", 3, 6), ("sr", 3, 2)]


def _shape_contexts(prof, n, teams, per=60):
    """合成的整队：总分从高到低排好（pos = 队内名次），档位按 commentary.bands 的规则，经济 / 伤害名次随机打乱，
    斗魂名次 1..teams 每个都跑到。每个位置 × 胜负 × 名次都有 per 局。"""
    import random as R
    rnd = R.Random(f"shape-{prof}-{n}-{teams}")
    places = range(1, teams + 1) if prof == "arena" else [0]
    for place in places:
        for win in ((place <= teams // 2) if prof == "arena" else w for w in (True, False)):
            for gi in range(per):
                totals = sorted((float(rnd.randint(5, 90)) for _ in range(n)), reverse=True)
                if n >= 3 and gi % 5 == 0:
                    totals[n - 3:] = [totals[n - 3]] * 3        # 带边上并列：后段的人和前段同分 → 也算前段（bands 的规则）
                elif n == 2 and gi % 5 == 0:
                    totals[1] = totals[0]
                avg = float(rnd.randint(35, 60))
                gold = list(range(1, n + 1)); rnd.shuffle(gold)
                dmg = list(range(1, n + 1)); rnd.shuffle(dmg)
                bands = ["bottom" if (pos >= n - 2 if n >= 3 else pos == 1 and totals[1] < avg) else "top" for pos in range(n)]
                shown = {score8.disp(t) for t, b in zip(totals, bands) if b == "top"}
                bands = ["top" if b == "bottom" and score8.disp(t) in shown else b for t, b in zip(totals, bands)]
                for pos in range(n):
                    band = bands[pos]
                    dims = {k: rnd.randint(10, 90) for k in C.DIM_ORDER}
                    d = rnd.randint(0, 20)
                    c = dict(key=f"p{pos}", name="P", role=rnd.choice(["TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"]) if prof == "sr" else "",
                             profile=prof, win=win, afk=False, rated=True, total=totals[pos], n=n, pos=pos, lobby_avg=avg,
                             med_deaths=float(rnd.randint(3, 12)), k=rnd.randint(0, 25), d=d, a=rnd.randint(0, 30), dims=dims,
                             share=rnd.random() * 0.7, tshare=rnd.random() * 0.7, mshare=rnd.random() * 0.7, kp=rnd.random(),
                             team_kills=rnd.randint(5, 60), cs=6.0, dead=float(d) * 20, mins=float(rnd.randint(12, 40)),
                             damage=20000.0, heal=float(rnd.randint(0, 30000)), cc=float(rnd.randint(0, 120)),
                             gold_rank=gold[pos], gold_last=gold[pos] == n, dmg_rank=dmg[pos], taken_rank=rnd.randint(1, n),
                             lane_cs=rnd.choice([None, -40, 0, 40]), lane_adv=rnd.choice([None, -2000, 0, 2000]),
                             obj=rnd.choice([None, 0.2, 0.8]), vis=rnd.choice([None, 0.1, 0.8]), ganks=rnd.randint(0, 8),
                             place=place, teams=teams, band=band, grank=0, mvp=False)
                    c["kda"] = (c["k"] + c["a"]) / max(1, c["d"])
                    best, worst = max(dims, key=dims.get), min(dims, key=dims.get)
                    c["facts"] = ({f"hi:{best}"} if dims[best] >= C.DIM_HI else set()) | (
                        {f"lo:{worst}"} if dims[worst] <= C.DIM_LO else set()) | ({"has_carry"} if rnd.random() < 0.5 else set()) | (
                        {"role_laner", "role_in_lane"} if rnd.random() < 0.5 else set())
                    c["triggers"] = C.triggers_for(c)
                    if c["triggers"]:
                        c["trigger"] = c["triggers"][0]
                        yield gi, c


def _could_pick(c):
    """池里这名玩家这一局可能被挑到的全部句子（和 TemplateProvider.pick 的筛选一致：档位、模式、胜负、requires、
    名次文字核对、触发词成立、中英都放得下），外加保底句。"""
    facts = set(c["facts"]) | C.place_facts(c)
    res = "win" if c["win"] else "loss"
    out = [ln for ln in C.load_pool() if ln["band"] == c["band"] and C.usable(ln, c["profile"], res)
           and set(ln.get("requires") or ()) <= facts and C.place_ok(ln, c["pos"], c["n"]) and ln["trigger"] in c["triggers"]
           and all(0 < len(C.render(ln, c, lg)) <= C.MAX_LEN[lg] for lg in ("zh", "en"))]
    return out + [ln for ln in C.FALLBACK if ln["band"] == c["band"]]


@pytest.mark.parametrize("prof,n,teams", SHAPES)
def test_no_line_can_contradict_rank_team_size_or_placement(prof, n, teams):
    """所有队列形态、每个队内名次、每个斗魂名次、胜负：池里每条可能被挑到的句子，它说的名次 / 人数 / 队伍事实都要对
    （判定条件在 tests/pool_claims.py，只读本局数据，和选句实现无关）。实际抽到的句子也再核一遍。"""
    bad, said = [], set()
    for gi, c in _shape_contexts(prof, n, teams):
        for ln in _could_pick(c):
            for name, cond in PC.place_claims(ln):
                said.add(ln["id"])
                if not cond(c):
                    bad.append((name, ln["id"], ln["zh"], c["pos"], c["n"], c["place"], c["gold_rank"], c["dmg_rank"]))
        g = {"lang": "zh", "game_id": f"{prof}{n}-{gi}", "profile": prof, "used": set(), "used_triggers": set(),
             "history": {}, "channel": {}, "prior": {}}
        ln = C.TemplateProvider().pick(g, c)
        assert all(cond(c) for _n, cond in PC.place_claims(ln)), (ln["id"], ln["zh"], c["pos"], c["n"], c["place"])
    assert not bad, bad[:10]
    assert said, "这种队列形态一条带名次说法的句子都没跑到，测试没起作用"


def test_every_rank_or_team_claim_names_its_guarantee():
    """静态核对：池里每条说到名次 / 人数 / 队伍的句子，都能指出是哪条规则保证的（触发条件、requires 名次事实、选句时
    的名次文字核对、后段档位）。"""
    missing = [(name, ln["id"], ln["zh"]) for ln in list(C.load_pool()) + list(C.FALLBACK)
               for name, _c in PC.place_claims(ln) if not PC.guaranteed_by(ln, name)]
    assert not missing, missing


def test_no_unreviewed_superlative_or_count_wording():
    """换一种说法也躲不过：带"最高 / 第一 / 全队 / 四个 / highest / whole team…"之类词的句子，要么落在名次说法的某一类
    （有条件核），要么在人工核过的名单里（pool_claims.REVIEWED_NO_PLACE，写明为什么不涉及名次人数）。"""
    pool = list(C.load_pool()) + list(C.FALLBACK)
    assert not PC.unrecognized_claims(pool), PC.unrecognized_claims(pool)
    ids = {ln["id"] for ln in pool}
    assert not set(PC.REVIEWED_NO_PLACE) - ids, "名单里的句子已经不在池里了：" + str(set(PC.REVIEWED_NO_PLACE) - ids)


def test_pick_only_returns_lines_of_triggers_that_hold():
    """选不到句子时只退回保底句，不借别的触发词的句子（那些句子说的事这个人不一定成立）。"""
    c = dict(key="k", profile="sr", band="bottom", pos=4, n=5, win=False, triggers=["feed"], trigger="feed", facts=set(),
             k=0, d=12, a=1, kda=0.1, share=0.05, tshare=0.1, kp=0.1, cs=1, dead=200, heal=0, cc=0, mins=30, damage=3000)
    feed = {ln["id"] for ln in C.load_pool() if ln["trigger"] == "feed"}
    g = {"lang": "zh", "game_id": 1, "profile": "sr", "used": set(feed), "used_triggers": set(), "history": {},
         "channel": {}, "prior": {}}
    ln = C.TemplateProvider().pick(g, c)
    assert ln["id"] in {f["id"] for f in C.FALLBACK}, ln


def test_generic_lines_never_name_a_mode():
    """mode = any 的句子三种模式都会出，不许点名某个模式（"斗魂打得不错"会出现在峡谷战报里，也会被读成斗魂名次）。"""
    r = re.compile(r"斗魂|大乱斗|峡谷|竞技场|出局|淘汰|\barena\b|\baram\b|\brift\b|went out|knocked out|\bsquad", re.I)   # 出局 = 斗魂才有
    bad = [(o["id"], o["zh"]) for o in C.load_pool() if o["mode"] == "any" and r.search(o["zh"] + " " + o["en"])]
    assert not bad, bad


def test_arena_lines_do_not_assume_team_size():
    """斗魂有 2 人队也有 3 人队：斗魂专用句的英文不许写死队友是一个还是两个（"your teammate" / "your teammates"），
    只能说 "a teammate" / "someone" / "the team"。"""
    r = re.compile(r"\b(your|the|my) teammates?\b|\bteammate'?s\b|^teammates?\b|\b(both|two) (of )?(your )?teammates\b", re.I)
    bad = [(o["id"], o["en"]) for o in C.load_pool() if o["mode"] == "arena" and r.search(o["en"])]
    assert not bad, bad


def test_runtime_rank_words_cover_the_oracle():
    """选句时的名次核对（commentary.LAST_RE / MID_RE）认得测试判定里"垫底 / 中间"那几类的说法：判定说是垫底的
    decent_but_last 句子，要么 place_ok 能认出来，要么句子挂了 place:last。"""
    for ln in C.load_pool():
        if ln["trigger"] != "decent_but_last":
            continue
        for name, _c in PC.place_claims(ln):
            if name == "队内垫底":
                assert C.says_last(ln) or "place:last" in (ln.get("requires") or ()), ln["id"]
            if name.startswith("换队能排中间"):
                assert C.says_mid(ln), ln["id"]
