"""2026-12-28 语音播报第一阶段（「简化并打通 AI 语音播报」，PM 批）：先用会红的测试把两个嫌疑变成事实，再修。

嫌疑 2：软件交的语音素材用本机客户端（LCU）的 puuid。LCU 的 puuid 是 36 位 UUID（带横线），云端 spectator 名单里的是
        Riot 接口按密钥加密的 78 位串：长度过不了素材校验，就算过了也对不上名单 → 素材整包作废、没有日志。
嫌疑 16：云端文字战报发失败或「这个频道已经有人发过」时，语音跟着不念（cloudbot/main.py 的 deliver）。"""
from __future__ import annotations

import asyncio
import copy
import os
import sys
import uuid

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import test_hextech_voice_relay as HX  # noqa: E402
import test_cloud_voice_when_client_posted as CP  # noqa: E402
from seamstress import voice_relay as VR  # noqa: E402

M = CP.M


def lcu_rep():
    """和真客户端一样：结算数据里的 puuid 是本机客户端的 UUID（不是 Riot 接口的加密串），名字 / tag 照常。"""
    rep = HX.client_rep()
    for p in rep.players:
        u = str(uuid.uuid5(uuid.NAMESPACE_URL, p.puuid))
        p.puuid = u
        p.key = u
        if not p.tag:
            p.tag = "NA1"
    return rep


# ======================================================================= 嫌疑 2
def test_lcu_puuid_report_is_packed():
    rep = lcu_rep()
    assert all(len(p.puuid) == 36 for p in rep.players)
    assert VR.pack(rep) is not None, "本机 puuid 的对局打不出语音素材：云端永远收不到"


def test_lcu_puuid_report_matches_the_cloud_roster():
    vr = VR.parse(VR.pack(lcu_rep()))
    assert vr is not None
    rep, why = VR.rebuild(vr, HX.roster(), HX.GAME, 2400, linked=[HX.PA])
    assert why == "" and rep is not None
    assert {p.puuid for p in rep.players} <= set(HX.roster())          # 还原后是云端名单里的 puuid（绑定、去重都按它）


# ======================================================================= 嫌疑 16
def test_channel_dup_still_tries_to_speak(monkeypatch):
    """这个频道已经有人发过文字战报：文字不重发，语音照样去认领（念不念由语音认领决定，不由文字决定）。"""
    bot, posted, log, claims = CP._bot(monkeypatch, "")
    CP._deliver(bot)
    assert claims, "文字战报「已有人发过」时语音被跳过了"


def test_text_post_failure_still_tries_to_speak(monkeypatch):
    import logging
    from seamstress import discord_bot as D
    monkeypatch.setattr(D, "post_info", lambda g, data, **k: (False, "http_500", {}))
    bot, posted, log, claims = CP._bot(monkeypatch, "")
    bot.poster = bot._post                                              # 走真的 _post：中转回 500
    CP._deliver(bot)
    assert claims, "文字战报发失败时语音被跳过了"


# ======================================================================= 按 Riot ID 对人：规整、改名、同名不同 tag
def test_rid_key_normalizes_width_case_and_spaces():
    k = VR.rid_key("Sona酱", "NA1")
    assert k.startswith(VR.RID_PREFIX) and VR.PUUID_RE.match(k) and len(k) == 44
    assert VR.rid_key("ｓｏｎａ酱", "na1") == k == VR.rid_key(" Sona 酱", "#NA1") == VR.rid_of_riot_id("SONA酱#Na1")
    assert VR.rid_key("Sona酱", "NA2") != k                                # 同名不同 tag 是两个人
    assert VR.rid_key("Sona酱", "") == "" and VR.rid_key("", "NA1") == "" and VR.rid_of_riot_id("Sona酱") == ""


def test_pack_carries_no_name_or_puuid():
    import json
    rep = lcu_rep()
    raw = json.dumps(VR.pack(rep), ensure_ascii=False)
    for p in rep.players:
        assert p.puuid not in raw and p.name not in raw


def test_renamed_player_is_dropped_alone():
    vr = VR.parse(VR.pack(lcu_rep()))
    mvp_rid = next(p["u"] for p in vr["p"] if p["m"])
    other = next(p for p in HX.PARTS if p["teamId"] == 100 and p["puuid"] != HX.PA and VR.rid_key(p["riotIdGameName"], "NA1") != mvp_rid)
    rep, why = VR.rebuild(vr, HX.roster(rename={other["puuid"]: "改了名"}), HX.GAME, 2400, linked=[HX.PA])
    assert why == "" and len(rep.players) == 4
    assert [p.total for p in rep.players] == [99.0, 98.0, 97.0, 96.0]      # 名次往前补，连续
    mvp = next(p for p in HX.PARTS if VR.rid_key(p["riotIdGameName"], "NA1") == mvp_rid)
    rep, why = VR.rebuild(vr, HX.roster(rename={mvp["puuid"]: "改了名"}), HX.GAME, 2400, linked=[HX.PA])
    assert why == "" and rep.score8.get("no_mvp")                           # MVP 对不上：退路，念不点 MVP 的版本（PM 复核 1）
    assert mvp["puuid"] not in {p.puuid for p in rep.players}


def test_same_riot_id_twice_in_the_roster_is_not_trusted():
    vr = VR.parse(VR.pack(lcu_rep()))
    ros = HX.roster()
    a, b = HX.PARTS[1]["puuid"], HX.PARTS[6]["puuid"]                        # 我方一个、敌方一个，规整后撞成同一个 Riot ID
    ros[b] = dict(ros[b], name=ros[a]["name"].upper())
    rep, why = VR.rebuild(vr, ros, HX.GAME, 2400, linked=[HX.PA])
    assert why in ("", "not_in_roster")
    if rep is not None:
        assert a not in {p.puuid for p in rep.players} and b not in {p.puuid for p in rep.players}


def test_v2_numbers_follow_the_rid_key():
    rep = lcu_rep()
    rep.score8 = dict(rep.score8 or {}, profile="aram")
    d = VR.pack2(rep)
    if d is None:                                                           # 这份样例没算八维：第 1 版照发即可
        assert VR.pack(rep) is not None
        return
    assert all(p["u"].startswith(VR.RID_PREFIX) for p in d["p"])


# ======================================================================= PM 复核 1：MVP 对不上名单的退路
def _mvp_renamed(extra=()):
    vr = VR.parse(VR.pack(lcu_rep()))
    mvp_rid = next(p["u"] for p in vr["p"] if p["m"])
    mvp = next(p for p in HX.PARTS if VR.rid_key(p["riotIdGameName"], "NA1") == mvp_rid)
    ren = {mvp["puuid"]: "改了名"}
    ren.update({x: "也改了" for x in extra})
    return vr, mvp, HX.roster(rename=ren)


@pytest.mark.parametrize("win", [1, 0])
def test_unmatched_mvp_speaks_without_naming_an_mvp(win):
    from seamstress import voice_script as VS
    vr, mvp, ros = _mvp_renamed()
    vr = dict(vr, w=win)
    rep, why = VR.rebuild(vr, ros, HX.GAME, 2400, linked=[HX.PA])
    assert why == "" and rep.score8["no_mvp"] and not any(p.mvp for p in rep.players)
    for lang in ("zh", "en"):
        s = VS.build(rep, lang)
        kinds = {k for k, _t in s["parts"]}
        assert s["skip"] == "" and s["text"]
        assert not kinds & {"mvp", "mvp_title", "mvp_line", "dragged", "dragged_line"}   # 不夸 MVP、也不「心疼 MVP」
        assert mvp["riotIdGameName"] not in s["text"]


def test_unmatched_mvp_plus_another_is_not_trusted():
    """MVP 和别人一起对不上：更像别的对局的包 → 整份不念（不走退路）。"""
    vr, mvp, _ = _mvp_renamed()
    other = next(p for p in HX.PARTS if p["teamId"] == 100 and p["puuid"] not in (HX.PA, mvp["puuid"]))
    _, _, ros = _mvp_renamed(extra=[other["puuid"]])
    assert VR.rebuild(vr, ros, HX.GAME, 2400, linked=[HX.PA]) == (None, "not_in_roster")


def test_unmatched_mvp_on_a_normal_queue_waits_for_match_details(monkeypatch, caplog):
    """普通队列（不是只靠素材）：MVP 对不上 → 不念缺 MVP 的版本，交给对局详情（那边名单全、MVP 准）。"""
    import logging
    import test_voice_outcomes as VO
    caplog.set_level(logging.INFO)
    rep0 = lcu_rep()
    v1 = VR.pack(rep0)
    vr = VR.parse(VR.pack2(rep0, v1) or v1)
    assert VR.has_numbers(vr)                                    # 第 2 版（不然会先因为「只有第 1 版」交给对局详情）
    _, mvp, ros = _mvp_renamed()
    bot = VO._bot(**VO.PMC.AZ)

    def ready(vr_only):
        r = VO._vr_ready({str(VO.TM.G): {"vr": vr, "t": 0}}, vr_only=vr_only, roster=ros)
        return VO.PR.Ready(r.game, None, None, r.channels, [HX.PA], vr=r.vr)
    spoken = []

    async def speak(*a, **k):
        spoken.append(k)
        return "ok"
    monkeypatch.setattr(bot, "speak", speak)
    asyncio.run(bot.deliver_vr(ready(False)))
    assert spoken == [] and "MVP 对不上名单，交给对局详情" in caplog.text
    asyncio.run(bot.deliver_vr(ready(True)))
    assert len(spoken) == 1 and spoken[0]["classic"] is True       # 只靠素材：念不点 MVP 的经典版


def test_unmatched_mvp_with_only_one_player_left_is_not_spoken():
    """第 3 轮 reviewer：丢了 MVP 只剩一个人 → 只有开场 + 收尾，没什么可念；也挡住「一个假 MVP + 一个真人」的包。"""
    vr, mvp, ros = _mvp_renamed()
    keep = next(p for p in vr["p"] if not p["m"])
    two = dict(vr, p=[dict(next(p for p in vr["p"] if p["m"]), r=1), dict(keep, r=2, m=0)])
    assert VR.rebuild(two, ros, HX.GAME, 2400, linked=[HX.PA]) == (None, "not_in_roster")


def test_two_rows_resolving_to_the_same_player_reject_the_whole_pack():
    """PM 变异复核：素材里两行（一行按 puuid、一行按 Riot ID 的 rid 键）对上名单里同一个人 → 整包不认。"""
    vr = VR.parse(VR.pack(lcu_rep()))
    ros = HX.roster()
    rid = next(p["u"] for p in vr["p"] if not p["m"])
    puuid = next(k for k, v in ros.items() if VR.rid_of_riot_id(v["name"]) == rid)
    other = next(p for p in vr["p"] if not p["m"] and p["u"] != rid)
    vr["p"] = [dict(p, u=puuid) if p is other else p for p in vr["p"]]
    assert VR.match_roster(vr["p"], ros) == ([], "not_in_roster")
    assert VR.rebuild(vr, ros, HX.GAME, 2400, linked=[HX.PA]) == (None, "not_in_roster")
