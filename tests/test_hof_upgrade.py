"""P4c 迁移与接线（B.0.2 turrets、B.0.13 瘦身、B.14.0 @名字 → @cid、Amendment 7 / gate P4b 条件 1–3、5）：
真实形状的 2.0.1 hall_of_fame.json 升级后每个旧解锁都还在，老队友 / 老英雄不触发"初次合作""首秀五杀""新手好运"；
每局接线顺序走真实的 HallOfFame.record()。"""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hof_fixtures as F  # noqa: E402

from seamstress import ach_hidden as H  # noqa: E402
from seamstress import achgen as A  # noqa: E402
from seamstress import champs as C  # noqa: E402
from seamstress import friends  # noqa: E402
from seamstress.postgame import BAK_NAME, HallOfFame  # noqa: E402

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "champion_summary.json")
NAMES = {887: "格温", 37: "娑娜", 222: "金克斯", 64: "李青", 86: "盖伦", 901: "Smolder", 1: "安妮"}


def catalog():
    return C.Catalog(json.load(open(FIX, encoding="utf-8")), "cache")


def upgrade(tmp_path, champs=None, **kw):
    path = str(tmp_path / "hall_of_fame.json")
    old = F.old_hof_201(path, **kw)
    return HallOfFame(path, champs=champs), old, path


def me_of(hof):
    return next(st for st in hof.data["players"].values() if st.get("me"))


def play(hof, gid, **kw):
    kw.setdefault("kills", 30)
    kw.setdefault("champ_names", NAMES)
    rep = F.report(gid, **kw)
    hof.record(rep)
    return rep


# ---------------------------------------------------------------- 旧解锁全部保留
def test_upgrade_keeps_every_unlock(tmp_path):
    hof, old, path = upgrade(tmp_path)
    assert os.path.exists(os.path.join(str(tmp_path), BAK_NAME))                 # 迁移前整文件备份
    assert json.load(open(os.path.join(str(tmp_path), BAK_NAME), encoding="utf-8")) == old
    assert hof.data["v"] == 2 and hof.upgraded
    me = me_of(hof)
    old_me = old["players"]["pu-me"]["ach"]
    rename = {"champ_games@格温": "champ_games@887"}                             # 有 cid 的 → @cid；Smolder 没有 cid 保留原样
    for k, v in old_me.items():
        if k.startswith("turrets_"):
            continue
        nk = rename.get(k, k)
        assert nk in me["ach"], k
        assert me["ach"][nk] == {"t": v["t"], "game": v["first"]["game"]}       # B.0.13：first 只存 {t, game}，值不变
    assert "champ_games@Smolder" in me["ach"] and "Smolder" in me["champ"]
    for m in ("pu-sona", "pu-jinx"):                                             # 队友的旧解锁也在
        st = hof.data["players"][m]
        assert {"games_10", "champ_games@37"} <= set(st["ach"]) and "turrets_50" in st["legacy_invalid"]
        assert not ({"hx", "hist", "champ_c"} & set(st))
    assert "penta" in hof.data["hidden"] and "comeback" in hof.data["party"]
    # 重启后仍然一样（迁移只做一次，不重复备份 / 不重复补解锁）
    again = HallOfFame(path)
    assert me_of(again)["ach"] == me["ach"] and not again.backfill and not again.upgraded


def test_turrets_201_revoked_into_legacy_invalid(tmp_path):
    """B.0.2 M13：2.0.1 按塔伤害解锁的 turrets_50/200/500 撤销，挪到 legacy_invalid，不显示、不计入任何条件；
    turret_kills 从 0 开始。hf_seam_ripper（f:turrets:gold = turrets_200）因此不能靠旧记录解锁（名人堂目录在 P5）。"""
    hof, _old, _p = upgrade(tmp_path)
    me = me_of(hof)
    assert set(me["legacy_invalid"]) == {"turrets_50", "turrets_200", "turrets_500"}
    assert not [a for a in me["ach"] if a.startswith("turrets_")]
    assert me["counters"].get("turret_kills", 0) == 0
    lst = hof.ach_list({"kind": "personal", "q": "turret", "collapse": False, "limit": 120})
    assert not [i for i in lst["items"] if i["family"] == "turrets" and i["got"]]
    assert hof.ach_get("turrets_200")["got"] is False
    assert not [b for b in hof.backfill if b["id"].startswith("turrets_")]
    play(hof, 5001, party=("sona",))                                             # 推了 0–3 座塔：只按真实推塔累计
    assert me_of(hof)["counters"].get("turret_kills", 0) <= 3 and "turrets_200" not in me_of(hof)["ach"]


def test_backfill_for_legacy_gift(tmp_path):
    """首次加载时按旧计数补解锁（P4d 的老裁缝礼包用，格式同 coins.unlocks()）；first.game = 0。"""
    hof, old, _p = upgrade(tmp_path)
    me = me_of(hof)
    ids = [b["id"] for b in hof.backfill]
    assert ids and len(ids) == len(set(ids))
    assert {"wins_100", "kills_500"} <= set(ids)                                  # 118 胜 / 1500 杀：旧计数已够、旧存档里没有的档
    for b in hof.backfill:
        assert set(b) == {"id", "kind", "rarity", "handwritten"} and not b["handwritten"]
        assert b["id"] not in old["players"]["pu-me"]["ach"] and me["ach"][b["id"]]["game"] == 0
    assert not [i for i in ids if A.is_hidden(i)]


def test_champ_records_migrated_to_cid_only_15_keys(tmp_path):
    hof, _old, _p = upgrade(tmp_path)
    me = me_of(hof)
    assert me["champ_c"]["887"] == {"games": 30, "wins": 18, "kills": 210, "dmg": 900000, "mvps": 6, "pentas": 0, "quadras": 1}
    assert set(me["champ_c"]["64"]) <= set(C.CHAMP_COUNTERS)
    assert "格温" not in me["champ"] and set(me["champ"]["Smolder"]) <= set(C.CHAMP_COUNTERS)
    # 之后拿到英雄目录：Smolder 按名字找到 cid 901，记录和 @名字 成就都迁移
    assert hof.set_champs(catalog()) >= 1
    me = me_of(hof)
    assert "champ_games@901" in me["ach"] and "champ_games@Smolder" not in me["ach"]
    assert me["champ_c"]["901"]["games"] == 3 and not me["champ"]


# ---------------------------------------------------------------- gate P4b 条件 1：hx.met 预填
def test_old_teammate_no_first_collab(tmp_path):
    hof, _old, _p = upgrade(tmp_path)
    met = set(me_of(hof)["hx"]["met"])
    assert {friends.pid("pu-sona"), friends.pid("pu-jinx"), "k:路人王"} <= met
    text = json.dumps(me_of(hof)["hx"], ensure_ascii=False)
    assert "pu-" not in text                                                      # hx 里没有 puuid 原文
    rep = play(hof, 6001, party=("sona",), win=True)                             # 升级后第一局：和老队友双排赢
    me = next(p for p in rep.players if p.me)
    assert me.party and len(rep.party) == 2
    assert "tx_first_collab" not in me_of(hof)["ach"] and "tx_first_collab" not in me.unlocked


def test_friends_json_only_no_first_collab_but_newcomer_does(tmp_path):
    (tmp_path / "friends.json").write_text(json.dumps({"v": 1, "me": "", "views": 0, "friends": {
        friends.pid("pu-pal"): {"name": "pal", "duo": {"games": 12, "wins": 6}}}}), encoding="utf-8")
    hof, _old, _p = upgrade(tmp_path)
    assert friends.pid("pu-pal") in me_of(hof)["hx"]["met"]
    play(hof, 6101, party=("pal",), mine_names=["me", "pal", "x2", "x3", "x4"])
    assert "tx_first_collab" not in me_of(hof)["ach"]
    rep = play(hof, 6102, party=("newbie",), mine_names=["me", "newbie", "x2", "x3", "x4"])
    assert "tx_first_collab" in me_of(hof)["ach"] and "tx_first_collab" in next(p for p in rep.players if p.me).unlocked


def test_hx_prefill_only_once(tmp_path):
    hof, _old, path = upgrade(tmp_path)
    me_of(hof)["hx"]["met"] = ["custom"]
    hof._save()
    assert me_of(HallOfFame(path))["hx"]["met"] == ["custom"]                    # 已经有 hx → 不再重填


def test_hx_prefill_cap_keeps_most_games(tmp_path):
    extra = {f"pu-x{i}": {"name": f"x{i}", "me": False, "counters": {"games": i}, "champ": {}, "ach": {}}
             for i in range(1, 1011)}
    hof, _old, _p = upgrade(tmp_path, extra_players=extra)
    met = me_of(hof)["hx"]["met"]
    assert len(met) == H.HX_MET_MAX
    assert friends.pid("pu-x1010") in met and friends.pid("pu-sona") in met       # games 多的留下
    assert friends.pid("pu-x1") not in met and "k:路人王" not in met               # games 少的丢掉


# ---------------------------------------------------------------- gate P4b 条件 2：2.0.1 英雄记录
def test_old_champion_no_debut_penta_or_beginners_luck(tmp_path):
    hof, _old, _p = upgrade(tmp_path)
    play(hof, 7001, me_penta=1, win=True)                                         # 格温打过 30 局
    assert "hx_debut_penta" not in me_of(hof)["ach"]
    play(hof, 7002, win=True)
    assert "hx_beginners_luck" not in me_of(hof)["ach"]
    # 找不到 cid 的 2.0.1 记录（Smolder，没有目录）：按名字回退，也不触发
    play(hof, 7003, me_penta=1, mine_cids=(901, 37, 222, 64, 86))
    assert "hx_debut_penta" not in me_of(hof)["ach"]
    assert me_of(hof)["champ_c"]["901"]["games"] == 3 + 1 and "champ_games@901" in me_of(hof)["ach"]


def test_name_fallback_when_cid_unknown():
    """champ_c 里没有（cid 为 0 或记录还在 st["champ"][名字]）→ 按名字回退到 2.0.1 的记录。"""
    from seamstress.postgame import GameCtx, PlayerLine, Report
    p = PlayerLine(key="pu-me", name="me", champion="Smolder", champion_id=0, team=100, mine=True, me=True, win=True, pentas=1)
    g = GameCtx(Report(game_id=1, mode="CLASSIC", length=1800, win=True, players=[p], t=F.ts(2026, 12, 5)))
    assert not H.SPECIAL["hx_debut_penta"](p, g, {"champ": {"Smolder": {"games": 3}}})
    assert H.SPECIAL["hx_debut_penta"](p, g, {"champ": {"Lux": {"games": 3}}})


def test_new_champion_still_triggers_debut_penta(tmp_path):
    hof, _old, _p = upgrade(tmp_path)
    play(hof, 7101, me_penta=1, mine_cids=(1, 37, 222, 64, 86))                   # 从没玩过的英雄
    assert "hx_debut_penta" in me_of(hof)["ach"]


# ---------------------------------------------------------------- gate P4b 条件 3：接线顺序（真实 record）
def fresh(tmp_path):
    return HallOfFame(str(tmp_path / "hall_of_fame.json"))


def test_mirror_self_only_second_game(tmp_path):
    hof = fresh(tmp_path)
    play(hof, 1, me_kda=(5, 3, 7))
    assert "hx_mirror_self" not in me_of(hof)["ach"]
    play(hof, 2, me_kda=(5, 3, 7))
    assert "hx_mirror_self" in me_of(hof)["ach"]
    me = me_of(hof)
    assert me["hist"][-1]["kda"] == [5, 3, 7] and {"enemy_pids", "ally_pids"} <= set(me["hist"][-1])
    assert all(len(x) == 16 for h in me["hist"] for x in h["enemy_pids"])         # 只存 pid


def test_streak_20_on_twentieth_win(tmp_path):
    hof = fresh(tmp_path)
    for i in range(19):
        play(hof, 100 + i, win=True, timeline=False)
    assert "hx_streak_20" not in me_of(hof)["ach"] and me_of(hof)["counters"]["cur_win_streak"] == 19
    play(hof, 200, win=True, timeline=False)
    assert "hx_streak_20" in me_of(hof)["ach"]


@pytest.mark.parametrize("last_start, want", [((12, 6, 6, 59), True), ((12, 6, 7, 0), False)])
def test_fifteen_day_and_marathon_across_0700(tmp_path, last_start, want):
    """同一个 07:00 日：12/5 20:00 起每 30 分钟开一局组队局（14 局，最后一局 02:30 开），第 15 局 12/6 06:59 开 → 两个都触发；
    07:00 开 → 新的一天，从 1 数，都不触发。"""
    hof = fresh(tmp_path)
    L = 1200
    for i in range(14):
        start = F.ts(2026, 12, 5, 20) + i * 1800
        play(hof, 300 + i, t=start + L, length=L, party=("sona",), timeline=False)
    assert not ({"hx_fifteen_day", "tx_marathon_session"} & set(me_of(hof)["ach"]))
    assert me_of(hof)["hx"]["n"] == 14 and me_of(hof)["hx"]["party_n"] == 14
    start = F.ts(2026, *last_start)
    play(hof, 400, t=start + L, length=L, party=("sona",), timeline=False)
    got = set(me_of(hof)["ach"])
    assert ("hx_fifteen_day" in got) is want and ("tx_marathon_session" in got) is want


def test_state_keys_maintained(tmp_path):
    """gate P4a：st 键维护 modes_seen、party_days；B.0.4 的 hist / days / since / role_wins / champ_wins_set。"""
    hof = fresh(tmp_path)
    play(hof, 1, party=("sona",), win=True, mode="CLASSIC")
    play(hof, 2, party=(), win=True, mode="ARAM")
    me = me_of(hof)
    assert me["modes_seen"] == ["ARAM", "CLASSIC"] and len(me["party_days"]) == 1
    assert me["since"] and sum(me["days"].values()) == 2 and me["role_wins"]["TOP"] == 2
    assert me["champ_wins_set"] == [887] and len(me["hist"]) == 2
    assert set(me["hist"][0]) >= {"t", "day", "champ", "win", "d", "pentas", "mvp", "role", "kda", "enemy_pids", "ally_pids"}
    assert me["counters"]["modes"] >= 1                                           # META：modes 读 modes_seen


# ---------------------------------------------------------------- gate P4b 条件 5：secret_rule / configure / items.json
def test_secret_rule_wired_into_champ_counts(tmp_path):
    """英雄开启后，彩蛋按 ach_hidden.secret_rule（覆盖表 Gwen = 五杀）计数并解锁。"""
    hof = HallOfFame(str(tmp_path / "hall_of_fame.json"), champs=catalog())
    me_st = {"me": True, "name": "me", "ach": {f"{b}@887": {"t": 1, "game": 0} for b in C.GENERIC_IDS[:5]},
             "counters": {}, "champ_c": {"887": {"games": 60}}, "hx": {"met": []}}
    hof.data["players"]["pu-me"] = me_st
    play(hof, 1, me_penta=1, champ_names={887: "Gwen"})
    assert "cs_secret@887" in me_of(hof)["ach"] and me_of(hof)["champ_c"]["887"]["secret"] == 1
    assert hof.ach_champ(887)["secret"]["got"] is True


def test_wire_catalog_loads_cache_and_configures(tmp_path):
    from seamstress import app, postgame

    class Lcu:
        def get(self, path):
            if path == C.SUMMARY_PATH:
                return json.load(open(FIX, encoding="utf-8"))
            if path == C.ITEMS_PATH:
                return [{"id": 9999, "categories": ["Boots"], "name": "x"}, {"id": 3078, "categories": ["Damage"]}]
            raise OSError(path)
    pg = postgame.PostGame(type("Cfg", (), {"general": {"language": "zh"}})(), str(tmp_path / "hall_of_fame.json"))
    saved = dict(H._CFG)
    try:
        class W:
            champ_names = {}
        w = W()
        cat, items = app.wire_catalog(pg, Lcu(), str(tmp_path), watcher=w)
        assert len(cat) == 170 and len(pg.hof.cat.champs) == 170 and w.champ_names[887] == "Gwen"
        assert H._CFG["champs"] is cat and H._CFG["boots"] == frozenset({9999})
        assert os.path.exists(tmp_path / "champions.json") and os.path.exists(tmp_path / "items.json")
        cached = json.load(open(tmp_path / "items.json", encoding="utf-8"))["items"]
        assert cached == [{"id": 9999, "categories": ["Boots"]}, {"id": 3078, "categories": ["Damage"]}]
        # LCU 不可用：用缓存（items.json 与 champions.json 同一方式）
        cat2, items2 = app.wire_catalog(pg, None, str(tmp_path))
        assert len(cat2) == 170 and cat2.source == "cache" and items2 == cached
        assert app.wire_catalog(pg, None, str(tmp_path / "nothing"))[1] is None
    finally:
        H._CFG.clear()
        H._CFG.update(saved)


def test_discord_ach_names_use_cid_catalog(tmp_path):
    """_ach_name()（Discord 成就行）：@cid 换回本地化英雄名；2.0.2 新 id、2.0.1 @名字 都能显示，不再 KeyError。"""
    from seamstress import postgame
    HallOfFame(str(tmp_path / "h.json"), champs=catalog())
    assert postgame._ach_name("champ_games@887", "zh") == "Gwen专精"
    assert "Gwen" in postgame._ach_name("champ_pentas_1@887", "en")
    assert postgame._ach_name("champ_games@Gwen", "zh") == "Gwen专精"
    assert postgame._ach_name("champ_games@99999", "zh", "某英雄").startswith("某英雄")
    assert postgame._ach_name("hx_pi", "en") == A.build().get("hx_pi")["en"]
    rep = F.report(1, champ_names=NAMES, kills=20)
    me = next(p for p in rep.players if p.me)
    me.unlocked = ["games_10", "champ_games_10@887", "hx_pi", "tx_first_collab", "champ_games@Gwen"]
    txt = json.dumps(postgame.discord_full(rep, "zh"), ensure_ascii=False)
    assert "Gwen" in txt and A.build().get("hx_pi")["zh"] in txt
