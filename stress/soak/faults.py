"""第 2 层：故障注入。每个场景一个独立子进程（真 App + 沙箱），让一个依赖坏一次，记：日志、界面状态（/api/state）、
是否抛出（线程未捕获异常 / exc_info 日志）、故障解除后下一次是否正常。

    python stress/soak/faults.py --out /home/user/stress-out/faults.json            # 全部场景
    python stress/soak/faults.py --only lcu_phase_blip,webhook_500                 # 指定场景
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))


# ============================================================ 子进程里用的工具
def _env(general=None, relay=True, bob=True, overlay=True, bets=True):
    sys.path.insert(0, HERE)
    import sandbox as S
    sb = S.Sandbox(prefix="ss-fault-", relay=relay, bob=bob, overlay=overlay, bets=bets, general=general)
    a = sb.boot()
    sb.set_phase("Lobby", 3)
    if relay:
        sb.wait(lambda: len(a.party.proto2_peers()) >= 2, 10)
    return S, sb, a


def game(sb, S, gid, mode="CLASSIC", seed=None, in_select=None, before_eog=None, eog_wait=40, want_overlay=True):
    """一局：大厅 → 选人 → 游戏中 → 结算。返回 dict（是否出战报 / 小窗 / 用时）。"""
    a, w = sb.app, sb.world
    w.mode, w.gid = mode, gid
    w.queue_id = {"CLASSIC": 420, "ARAM": 450, "CHERRY": 1700}[mode]
    w.qtype = {"CLASSIC": "RANKED_SOLO_5x5", "ARAM": "ARAM_UNRANKED_5x5", "CHERRY": "CHERRY"}[mode]
    w.game = S.make_game(seed or gid % 100000, mode, gid)
    w.eog_ready, w.live_ok = False, False
    sb.set_phase("Lobby", 2)
    sb.set_phase("ChampSelect", 3)
    r = {"gid": gid}
    if in_select:
        in_select(r)
    w.live_events, w.live_ok = S.live_events(w.game), True
    sb.set_phase("InProgress", 3)
    w.live_ok = False
    sb.set_phase("WaitingForStats", 1)
    if before_eog:
        before_eog(r)
    w.eog_ready = True
    sb.set_phase("EndOfGame", 1)
    t0 = time.monotonic()
    r["postgame"] = sb.wait(lambda: a.postgame.last is not None and a.postgame.last.game_id == gid and not a.watcher.postgame_busy,
                            eog_wait)
    r["t_postgame"] = round(time.monotonic() - t0, 2)
    if want_overlay:
        r["overlay"] = sb.wait(lambda: a.overlay.win is not None, 10)
    sb.wait(lambda: not a.watcher.postgame_busy, eog_wait)
    from seamstress import postgame
    r["on_disk"] = postgame.HallOfFame(os.path.join(sb.data, "hall_of_fame.json")).seen(gid)
    return r


def state(sb):
    import soak as L1
    try:
        return L1.api(sb, "state").get("data") or {}
    except Exception as e:
        return {"_err": repr(e)}


def logs(sb, mark=0, keys=None):
    out = []
    for r in sb.collector.since(mark):
        if any(k in r["msg"] for k in ("找不到音乐", "打开网易云客户端失败")):
            continue
        out.append(f'{r["level"]} {r["name"]} [{r["thread"]}] {r["msg"]}' + (("\n" + r["exc"][-1500:]) if r["exc"] else ""))
    return out


def info_lines(sb, needles):
    return [x for x in list(sb.collector.tail) if any(n in x for n in needles)][-20:]


# ============================================================ 场景
def sc_lcu_disconnect_eog(res):
    """结算时客户端断开（连接被拒），20 秒内恢复：战报应在恢复后补上；之后下一局正常。"""
    S, sb, a = _env()

    def cut(r):
        sb.world.lcu_down = True
        sb.lcu.remove_lockfile()
        r["cut_at"] = time.time()

    def restore_later():
        time.sleep(8)
        sb.world.lcu_down = False
        sb.lcu.write_lockfile()
    import threading
    th = threading.Thread(target=restore_later, daemon=True)

    def before(r):
        cut(r)
        th.start()
    mark = sb.collector.mark()
    r1 = game(sb, S, 7_700_000_001, before_eog=before, eog_wait=45)
    res["during"] = {"game": r1, "status_lcu_seen_false": True, "logs": logs(sb, mark)}
    mark = sb.collector.mark()
    r2 = game(sb, S, 7_700_000_002)
    res["after"] = {"game": r2, "logs": logs(sb, mark)}
    res["state"] = {k: state(sb).get(k) for k in ("lcu", "phase", "report_fail")}
    res["thread_exc"] = list(S.THREAD_EXC)
    res["verdict"] = {"recovered_same_game": r1["postgame"], "next_ok": r2["postgame"] and r2["on_disk"]}


def sc_lcu_down_long(res):
    """结算时客户端断开 40 秒（超过 15 次 × 2 秒的重试）：这局战报丢失（期望：日志说清楚、不卡住）；恢复后下一局正常。"""
    S, sb, a = _env()

    def before(r):
        sb.world.lcu_down = True

    import threading

    def restore():
        time.sleep(40)
        sb.world.lcu_down = False
    mark = sb.collector.mark()
    t0 = time.monotonic()

    def before2(r):
        before(r)
        threading.Thread(target=restore, daemon=True).start()
    r1 = game(sb, S, 7_700_000_011, before_eog=before2, eog_wait=50, want_overlay=False)
    res["during"] = {"game": r1, "busy_after": a.watcher.postgame_busy, "t": round(time.monotonic() - t0, 1), "logs": logs(sb, mark),
                     "info": info_lines(sb, ("没读到本局结算数据", "客户端阶段"))}
    sb.wait(lambda: not sb.world.lcu_down, 30, poll=False)
    mark = sb.collector.mark()
    r2 = game(sb, S, 7_700_000_012)
    res["after"] = {"game": r2, "logs": logs(sb, mark)}
    res["thread_exc"] = list(S.THREAD_EXC)
    res["verdict"] = {"lost_game_logged": any("没读到本局结算数据" in x for x in res["during"]["info"]), "next_ok": r2["postgame"]}


def sc_eog_missing_long(res):
    """客户端在、但结算块接口一直 500 超过 30 秒（Watcher 15 次 × 2 秒重试）：期望日志说「没读到本局结算数据」、不卡住；
    这局战报丢了（之后不会再补）；接口恢复后下一局正常。"""
    S, sb, a = _env()
    w = sb.world
    mark = sb.collector.mark()
    import threading

    def before(r):
        w.status["/lol-end-of-game/v1/eog-stats-block"] = 500

        def heal():
            time.sleep(36)
            w.status.clear()
        threading.Thread(target=heal, daemon=True).start()
    r1 = game(sb, S, 7_700_000_015, before_eog=before, eog_wait=45, want_overlay=False)
    res["during"] = {"game": r1, "busy_after": a.watcher.postgame_busy, "logs": logs(sb, mark),
                     "info": info_lines(sb, ("没读到本局结算数据", "赛后"))}
    sb.wait(lambda: not w.status, 40, poll=False)
    sb.poll(2)
    sb.wait(lambda: False, 3)
    res["same_game_later"] = a.postgame.hof.seen(7_700_000_015)
    r2 = game(sb, S, 7_700_000_016)
    res["after"] = {"game": r2}
    res["thread_exc"] = list(S.THREAD_EXC)


def sc_lcu_phase_blip(res):
    """选人中、押注小窗开着时，gameflow-phase 一次读失败（超时 / 半截 JSON / 500 各测一次）：阶段会不会被当成 None 闪一下，
    押注小窗 / 这一轮押注会不会因此被收掉。"""
    out = {}
    for kind in ("half", "500", "timeout", "half_hold1s"):
        S, sb, a = _env()
        w = sb.world
        w.gid, w.mode = 7_700_000_020, "CLASSIC"
        w.game = S.make_game(20, "CLASSIC", w.gid)
        sb.set_phase("ChampSelect", 3)
        opened = sb.wait(lambda: a.bets_mini.win is not None and a.bets_mini._loaded, 8)
        rnd = a.party.round
        import soak as L1
        st = L1.api(sb, "bets_mini_stage", {"market": "dmg", "add": 10})     # 撤回期里有一笔注（1.5 秒）
        mark = sb.collector.mark()
        phases = []
        a.watcher.on_phase = _orig_on_phase(a, phases)
        if kind in ("half", "half_hold1s"):
            w.half_json.add("/lol-gameflow/v1/gameflow-phase")
        elif kind == "500":
            w.status["/lol-gameflow/v1/gameflow-phase"] = 500
        else:
            w.delay["/lol-gameflow/v1/gameflow-phase"] = 2.5        # LcuClient.get 超时 2 秒
        a.watcher._poll_phase()                                      # 恰好一次轮询碰上
        w.half_json.clear(), w.status.clear(), w.delay.clear()
        if kind == "half_hold1s":
            time.sleep(1.05)                                         # 产品的 Watcher 每 1 秒才再问一次阶段：None 会持续约 1 秒
            pend_mid = dict(a.bets_mini._pending)
        pend_after = dict(a.bets_mini._pending)
        note = dict(a.bets_mini.note or {})
        mini_after_blip = a.bets_mini.win is not None and not a.bets_mini.closing
        closing = a.bets_mini.closing
        sb.poll(3)
        time.sleep(3.5)                                              # 让押注小窗的退场动画（最长 3.3 秒）走完
        sb.poll(3)
        reopened = sb.wait(lambda: a.bets_mini.win is not None, 10) if kind == "half_hold1s" else None
        out[kind] = {"mini_reopened_within_10s": reopened, "round_final": a.party.round, "party_cancelled": a.party.cancelled, "stage": st, "pending_after_blip": pend_after, "note_after_blip": note,
                     "escrow_dmg_3s_later": a.coinhub.coins.escrow_view().get("dmg"),
                     "mini_open_before": opened, "phases_seen": phases[:], "mini_open_right_after": mini_after_blip,
                     "mini_closing": closing, "mini_open_3s_later": a.bets_mini.win is not None,
                     "round_before": rnd, "round_after": a.party.round, "bet_state_after": a.party.bet_state(),
                     "watcher_phase": a.watcher.phase, "logs": logs(sb, mark),
                     "info": info_lines(sb, ("客户端阶段", "押注小窗", "取消", "cancel"))}
        sb.stop()
    res["cases"] = out
    res["verdict"] = {k: {"phase_flipped_to_None": "None" in v["phases_seen"],
                          "staged_bet_voided_by_blip": bool(v["stage"].get("ok")) and not v["pending_after_blip"] and bool(v["note_after_blip"]),
                          "bets_mini_closed_by_blip": v["mini_open_before"] and not v["mini_open_3s_later"]} for k, v in out.items()}


def _orig_on_phase(a, phases):
    """拿到 App 构造时传给 Watcher 的那个 on_phase 闭包（a.watcher.on_phase 原值）并包一层记录。"""
    f = getattr(a, "_soak_on_phase", None) or a.watcher.on_phase
    a._soak_on_phase = f
    return lambda ph: (phases.append(ph), f(ph))[1]


def sc_lcu_half_json(res):
    """结算块 / 对局详情 / 时间线各返回一次半截 JSON。结算块：应该重试拿到；对局详情：退回只用结算数据评分。"""
    S, sb, a = _env()
    w = sb.world
    out = {}
    for path, gid in (("/lol-end-of-game/v1/eog-stats-block", 7_700_000_031), ("/lol-match-history/v1/games/", 7_700_000_032),
                      ("/lol-match-history/v1/game-timelines/", 7_700_000_033)):
        mark = sb.collector.mark()
        import threading

        def heal(p=path):
            time.sleep(5)
            w.half_json.discard(p)
        w.half_json.add(path)
        threading.Thread(target=heal, daemon=True).start()
        r = game(sb, S, gid, eog_wait=40)
        rep = a.postgame.last
        out[path] = {"game": r, "has_match": bool(rep and rep.match), "has_timeline": bool(rep and rep.timeline),
                     "logs": logs(sb, mark), "info": info_lines(sb, ("对局详情", "时间线", "赛后数据"))}
    w.half_json.clear()
    r = game(sb, S, 7_700_000_034)
    out["after"] = {"game": r, "has_match": bool(a.postgame.last.match)}
    res["cases"] = out
    res["thread_exc"] = list(S.THREAD_EXC)


def sc_lcu_match_429(res):
    """对局详情接口（客户端替 Riot 代理）回 429 / 500 / 超时：期望只用结算数据出战报、不抛；恢复后下一局有详情。"""
    S, sb, a = _env()
    w = sb.world
    out = {}
    for kind, gid in (("429", 7_700_000_041), ("500", 7_700_000_042), ("timeout", 7_700_000_043)):
        mark = sb.collector.mark()
        if kind == "timeout":
            w.delay["/lol-match-history/"] = 2.6
        else:
            w.status["/lol-match-history/"] = int(kind)
        t0 = time.monotonic()
        r = game(sb, S, gid, eog_wait=60)
        w.status.clear(), w.delay.clear()
        rep = a.postgame.last
        out[kind] = {"game": r, "has_match": bool(rep and rep.match and rep.game_id == gid), "t_total": round(time.monotonic() - t0, 1),
                     "logs": logs(sb, mark), "info": info_lines(sb, ("对局详情", "时间线", "赛后数据"))}
    r = game(sb, S, 7_700_000_044)
    out["after"] = {"game": r, "has_match": bool(a.postgame.last.match)}
    res["cases"] = out
    res["thread_exc"] = list(S.THREAD_EXC)


def sc_riot_api(res):
    """cloudbot/riot.py（云端机器人用的 Riot API 客户端）：429（带 / 不带 Retry-After）、一直 429、超时、5xx、200 但半截 JSON；
    每种之后下一次正常请求是否成功。sleep 打桩成记录（不真等）。"""
    sys.path.insert(0, HERE)
    import sandbox as S  # noqa: F401（只为 sys.path）
    import requests
    sys.path.insert(0, os.path.join(S.ROOT, "cloudbot"))
    from cloudbot import riot as R
    slept = []

    class Sess:
        def __init__(self, script):
            self.script = list(script)
            self.n = 0

        def get(self, url, headers=None, params=None, timeout=None):
            self.n += 1
            step = self.script.pop(0) if self.script else ("ok",)
            if step[0] == "timeout":
                raise requests.exceptions.ReadTimeout("read timed out")
            r = requests.Response()
            r.status_code = {"ok": 200, "429": 429, "500": 500, "503": 503, "half": 200, "404": 404}[step[0]]
            r._content = b'{"metadata": {"matchId": "NA1_1"}, "info": {}}' if step[0] == "ok" else \
                (b'{"metadata": {"matchId"' if step[0] == "half" else b"{}")
            if len(step) > 1:
                r.headers["Retry-After"] = step[1]
            r.url = url
            return r
    cases = {"429_retry_after_then_ok": [("429", "2"), ("ok",)], "429_no_header_then_ok": [("429",), ("ok",)],
             "429_forever": [("429", "1")] * 10, "timeout_forever": [("timeout",)] * 10, "5xx_then_ok": [("503",), ("500",), ("ok",)],
             "half_json": [("half",)] * 10, "404": [("404",)]}
    out = {}
    for name, script in cases.items():
        sess = Sess(script)
        lim = R.RateLimiter()                       # 限流器用真 sleep（429 的 Retry-After 会真等）；客户端的退避 sleep 只记录
        cli = R.RiotClient("RGAPI-test", session=sess, limiter=lim, sleep=lambda s: slept.append(s))
        slept.clear()
        try:
            v = cli.match("NA1_1", "na1")
            got = ("ok", "None" if v is None else "json")
        except Exception as e:
            got = ("raise", f"{type(e).__name__}: {e}")
        # 恢复：同一个客户端，下一次请求正常
        sess.script = [("ok",)]
        try:
            nxt = cli.match("NA1_1", "na1") is not None
        except Exception as e:
            nxt = f"raise {type(e).__name__}"
        out[name] = {"result": got, "requests": sess.n, "sleep_calls": len(slept), "slept_total_s": round(sum(slept), 1),
                     "next_ok": nxt}
    res["cases"] = out


def sc_relay_down(res):
    """组排中转（websocket）在选人中断开、10 秒后恢复：押注小窗 / 这一轮押注的表现；恢复后是否自动重连、下一局能押。"""
    import socket
    import threading
    sys.path.insert(0, HERE)
    import sandbox as S
    from mock_relay import MockRelay
    relay = MockRelay()
    up = relay.start()
    rport = int(up.rsplit(":", 1)[1])
    # 可开关的 TCP 转发：down = 拒绝新连接 + 掐断现有连接；blackhole = 接受但不回任何字节（超时）
    ctl = {"down": False, "blackhole": False, "socks": []}
    lsock = socket.socket()
    lsock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    lsock.bind(("127.0.0.1", 0))
    lsock.listen(32)
    pport = lsock.getsockname()[1]

    def pipe(src, dst):
        try:
            while True:
                b = src.recv(65536)
                if not b:
                    break
                dst.sendall(b)
        except Exception:
            pass
        for s in (src, dst):
            try:
                s.close()
            except Exception:
                pass

    def accept():
        while True:
            c, _ = lsock.accept()
            if ctl["down"]:
                c.close()
                continue
            if ctl["blackhole"]:
                ctl["socks"].append(c)
                continue
            u = socket.create_connection(("127.0.0.1", rport))
            ctl["socks"] += [c, u]
            threading.Thread(target=pipe, args=(c, u), daemon=True, name="fwd").start()
            threading.Thread(target=pipe, args=(u, c), daemon=True, name="fwd").start()
    threading.Thread(target=accept, daemon=True, name="fwd-accept").start()
    sb = S.Sandbox(prefix="ss-fault-relay-", relay=False, bob=False)
    sb.relay = relay
    sb.relay_url = f"http://127.0.0.1:{pport}"
    a = sb.boot(start_threads=False)
    a.cfg.general.update(party_relay=sb.relay_url, relay_mode="custom")
    sb.start_threads()
    # Bob 直连中转（不经过转发）
    sb.relay_url = up
    sb._start_bob()
    sb.relay_url = f"http://127.0.0.1:{pport}"
    sb.set_phase("Lobby", 3)
    res["connected"] = sb.wait(lambda: len(a.party.proto2_peers()) >= 2, 10)
    w = sb.world
    w.gid, w.mode = 7_700_000_051, "CLASSIC"
    w.game = S.make_game(51, "CLASSIC", w.gid)
    sb.set_phase("ChampSelect", 3)
    res["mini_open"] = sb.wait(lambda: a.bets_mini.win is not None and a.bets_mini._loaded, 8)
    mark = sb.collector.mark()
    for mode in ("down", "blackhole"):
        ctl[mode] = True
        for s in ctl["socks"]:
            try:
                s.shutdown(socket.SHUT_RDWR)
                s.close()
            except Exception:
                pass
        ctl["socks"] = []
        sb.wait(lambda: a.party.ws is None, 8)
        res[f"{mode}_ws_none"] = a.party.ws is None
        res[f"{mode}_window_reason"] = a.party.window_reason()
        res[f"{mode}_bets_mini_view"] = {k: v for k, v in a.bets_mini.view().items() if k in ("state", "reason", "can_bet", "phase")}
        import soak as L1
        try:
            res[f"{mode}_stage_api"] = L1.api(sb, "bets_mini_stage", {"market": "dmg", "add": 10})
        except Exception as e:
            res[f"{mode}_stage_api"] = repr(e)
        sb.wait(lambda: False, 10)
        ctl[mode] = False
        t0 = time.monotonic()
        res[f"{mode}_reconnected"] = sb.wait(lambda: a.party.ws is not None and len(a.party.proto2_peers()) >= 2, 40)
        res[f"{mode}_reconnect_s"] = round(time.monotonic() - t0, 1)
    res["logs"] = logs(sb, mark)
    res["info"] = info_lines(sb, ("中转", "组队同步"))
    sb.set_phase("Lobby", 3)
    w.gid = 7_700_000_052
    w.game = S.make_game(52, "CLASSIC", w.gid)
    sb.set_phase("ChampSelect", 3)
    res["next_round_mini_open"] = sb.wait(lambda: a.bets_mini.win is not None, 10)
    res["thread_exc"] = list(S.THREAD_EXC)


def sc_relay_old(res):
    """中转是旧版（proto 1，2.0.1 的中转）：押注 / 小窗应关着并说明原因，不抛；对局照常出战报。"""
    sys.path.insert(0, HERE)
    import sandbox as S
    from mock_relay import MockRelay
    sb = S.Sandbox(prefix="ss-fault-old-", relay=False, bob=False)
    sb.relay = MockRelay(proto=1)
    sb.relay_url = sb.relay.start()
    a = sb.boot(start_threads=False)
    a.cfg.general.update(party_relay=sb.relay_url, relay_mode="custom")
    sb.start_threads()
    sb._start_bob()
    sb.set_phase("Lobby", 3)
    sb.wait(lambda: a.party.ws is not None, 8)
    mark = sb.collector.mark()
    r = game(sb, S, 7_700_000_061, in_select=lambda r: r.update(
        mini=sb.wait(lambda: a.bets_mini.win is not None, 4), reason=a.party.window_reason(), bet_state=a.party.bet_state()))
    res["game"] = r
    res["proto"] = a.party.proto
    res["logs"] = logs(sb, mark)
    res["thread_exc"] = list(S.THREAD_EXC)


def sc_relay_http(res):
    """中转 HTTP 接口 5xx / 超时 / 旧版本回执：Discord 机器人模式发战报（经中转）→ 期望退回 Webhook；都失败 → report_fail。
    以及「检查更新」走中转（updater.relay_latest）回 5xx / 超时 / 旧格式。"""
    sys.path.insert(0, HERE)
    import requests
    import sandbox as S
    hook = "https://discord.com/api/webhooks/123456789012345678/abcDEF_-x"
    gen = {"discord_report": True, "discord_mode": "bot", "discord_bot_token": "x" * 59, "discord_channel_id": "123456789012345678",
           "relay_mode": "custom", "discord_hooks": [{"name": "Hook", "url": hook}]}
    S_, sb, a = _env(general=gen, relay=False, bob=False)
    a.cfg.general.update(party_relay="https://relay.test", relay_mode="custom")
    posted = []

    def discord(req, **kw):
        posted.append(req.url)
        return S.make_response(req, 200, {"id": "999", "channel_id": "1"})
    S.Net.handlers["discord.com"] = discord
    out = {}
    for kind, gid in (("502", 7_700_000_071), ("timeout", 7_700_000_072), ("old", 7_700_000_073)):
        calls = []

        def relay_h(req, k=kind, **kw):
            calls.append(req.url.split("relay.test", 1)[-1])
            if k == "timeout":
                raise requests.exceptions.ReadTimeout("relay timed out")
            if k == "502":
                return S.make_response(req, 502, b"<html>Bad gateway</html>", headers={"Content-Type": "text/html"})
            return S.make_response(req, 200, {"ok": True, "v": 1})               # 旧中转：/ping 没有 discord_late 等新字段
        S.Net.handlers["relay.test"] = relay_h
        posted.clear()
        mark = sb.collector.mark()
        r = game(sb, S, gid)
        sb.wait(lambda: False, 2, poll=False)
        out[kind] = {"game": r, "relay_calls": calls[:8], "webhook_posts": len(posted), "report_fail": a.postgame.report_fail,
                     "report_msg": {k: v for k, v in (a.postgame.last.report_msg or {}).items() if k in ("bot_err", "hook", "id", "bot")},
                     "logs": logs(sb, mark), "info": info_lines(sb, ("Discord", "战报", "Webhook"))}
    # 更新检查走中转
    from seamstress import updater
    upd = {}
    for kind in ("502", "timeout", "old"):
        S.Net.handlers["api.github.com"] = lambda req, **kw: (_ for _ in ()).throw(requests.exceptions.ConnectionError("gh down"))
        S.Net.handlers["github.com"] = S.Net.handlers["api.github.com"]

        def rel(req, k=kind, **kw):
            if k == "timeout":
                raise requests.exceptions.ReadTimeout("t")
            if k == "502":
                return S.make_response(req, 502, b"bad")
            return S.make_response(req, 200, {"version": "9.9.9"})            # 旧格式：没有 latest / assets
        for h in ("relay.test", "seamstress-relay.aodadbase.workers.dev"):
            S.Net.handlers[h] = rel
        try:
            v = updater.check("2.3.1")
            upd[kind] = {"ok": True, "result": v}
        except Exception as e:
            upd[kind] = {"ok": False, "raise": f"{type(e).__name__}: {e}"}
    res["update_check"] = upd
    res["cases"] = out
    res["thread_exc"] = list(S.THREAD_EXC)


def sc_webhook(res):
    """Discord Webhook：500 / 429 / 超时 / 连不上，各一局；之后一局正常 → report_fail 应清掉（顶栏芯片恢复）。"""
    sys.path.insert(0, HERE)
    import requests
    import sandbox as S
    hook = "https://discord.com/api/webhooks/123456789012345678/abcDEF_-x"
    S_, sb, a = _env(general={"discord_report": True, "discord_hooks": [{"name": "Hook", "url": hook}]}, relay=False, bob=False)
    out = {}
    seq = (("500", 7_700_000_081), ("429", 7_700_000_082), ("timeout", 7_700_000_083), ("refused", 7_700_000_084),
           ("ok", 7_700_000_085))
    for kind, gid in seq:
        hits = []

        def h(req, k=kind, **kw):
            hits.append(req.method)
            if k == "timeout":
                raise requests.exceptions.ReadTimeout("discord timed out")
            if k == "refused":
                raise requests.exceptions.ConnectionError("refused")
            if k == "429":
                return S.make_response(req, 429, {"retry_after": 1.5, "message": "You are being rate limited."})
            if k == "500":
                return S.make_response(req, 500, {"message": "500: Internal Server Error"})
            return S.make_response(req, 200, {"id": "1234", "channel_id": "1"})
        S.Net.handlers["discord.com"] = h
        mark = sb.collector.mark()
        r = game(sb, S, gid)
        st = state(sb)
        out[kind] = {"game": r, "http_calls": len(hits), "report_fail": a.postgame.report_fail,
                     "ui_state_report_fail": st.get("report_fail"), "logs": logs(sb, mark),
                     "info": info_lines(sb, ("Discord", "战报"))}
    res["cases"] = out
    res["verdict"] = {"fail_flagged": all(out[k]["report_fail"] for k in ("500", "429", "timeout", "refused")),
                      "cleared_after_ok": out["ok"]["report_fail"] is None}
    res["thread_exc"] = list(S.THREAD_EXC)


def sc_disk_full(res):
    """磁盘写不进去（数据目录下所有写入 → OSError ENOSPC）一局，然后恢复：这一局的战报 / 名人堂 / SS币在内存里是否还在、
    恢复后下一次写盘是否把它补上、存档是否完好（不留半截文件）。"""
    import builtins
    import errno
    sys.path.insert(0, HERE)
    import sandbox as S
    S_, sb, a = _env()
    from seamstress import postgame
    r0 = game(sb, S, 7_700_000_090)
    data = sb.data
    real_open, real_replace = builtins.open, os.replace
    blocked = []
    on = {"v": False}

    def bad_open(f, mode="r", *x, **k):
        if on["v"] and isinstance(f, (str, bytes, os.PathLike)) and str(os.fspath(f)).startswith(data) and any(c in mode for c in "wax+"):
            blocked.append(os.path.basename(str(f)))
            raise OSError(errno.ENOSPC, "No space left on device", str(f))
        return real_open(f, mode, *x, **k)

    def bad_replace(s, d, *x, **k):
        if on["v"] and str(d).startswith(data):
            blocked.append("replace:" + os.path.basename(str(d)))
            raise OSError(errno.ENOSPC, "No space left on device", str(d))
        return real_replace(s, d, *x, **k)
    builtins.open, os.replace = bad_open, bad_replace
    mark = sb.collector.mark()
    on["v"] = True
    bal0 = a.coinhub.coins.data.get("balance")
    r1 = game(sb, S, 7_700_000_091)
    on["v"] = False
    res["during"] = {"game": r1, "in_memory_seen": a.postgame.hof.seen(7_700_000_091), "blocked_files": sorted(set(blocked)),
                     "logs": logs(sb, mark), "ui_state": {k: state(sb).get(k) for k in ("report_fail",)},
                     "balance_mem": a.coinhub.coins.data.get("balance"), "balance_before": bal0}
    mark = sb.collector.mark()
    r2 = game(sb, S, 7_700_000_092)
    a.coinhub.flush()
    hof = postgame.HallOfFame(os.path.join(data, "hall_of_fame.json"))
    leftovers = [f for f in os.listdir(data) if f.endswith(".tmp")]
    with real_open(os.path.join(data, "coins.json"), encoding="utf-8") as f:
        disk_bal = json.load(f).get("balance")
    res["after"] = {"game": r2, "disk_has_failed_game": hof.seen(7_700_000_091), "disk_has_next": hof.seen(7_700_000_092),
                    "tmp_leftovers": leftovers, "coins_disk_balance": disk_bal, "coins_mem_balance": a.coinhub.coins.data.get("balance"),
                    "logs": logs(sb, mark)}
    builtins.open, os.replace = real_open, real_replace
    res["thread_exc"] = list(S.THREAD_EXC)


def sc_augments(res):
    """海克斯表取不到（cherry-augments.json 500 / 半截 JSON / 超时），且本机没有缓存：斗魂对局照常出战报？
    恢复后：表要等到下一次连上客户端（on_lcu 只在连接变化时跑）才重读 —— 验证这一点。"""
    sys.path.insert(0, HERE)
    import sandbox as S
    out = {}
    for kind in ("500", "half", "timeout"):
        sb = S.Sandbox(prefix="ss-fault-aug-", relay=False, bob=False)
        w = sb.world
        p = "/lol-game-data/assets/v1/cherry-augments.json"
        if kind == "500":
            w.status[p] = 500
        elif kind == "half":
            w.half_json.add(p)
        else:
            w.delay[p] = 2.5
        a = sb.boot()
        from seamstress import augments
        augments.set_table({})
        mark = sb.collector.mark()
        sb.set_phase("Lobby", 3)
        sb.wait(lambda: False, 4)
        n_fail = len(augments.table())
        r = game(sb, S, 7_700_000_100 + len(out), mode="CHERRY")
        rep = a.postgame.last
        augs = []
        try:
            from seamstress import postgame as P
            me = next(x for x in rep.players if x.me)
            augs = [getattr(me, k, None) for k in ("augments",)]
        except Exception as e:
            augs = [repr(e)]
        w.status.clear(), w.half_json.clear(), w.delay.clear()
        sb.poll(4)
        sb.wait(lambda: False, 2)
        n_after_heal_same_conn = len(augments.table())
        # 客户端重启（连接变了：新端口）→ on_lcu 再跑
        w.lcu_down = True                         # 客户端关掉：现有连接断开（否则 keep-alive 连接还连着旧服务）
        sb.lcu.remove_lockfile()
        sb.poll(3)
        sb.lcu.stop()
        w.lcu_down = False
        sb.lcu = S.FakeLcuServer(w, sb.tmp).start()      # 客户端重开：新端口、新 lockfile
        sb.poll(4)
        sb.wait(lambda: len(augments.table()) > 0, 8)
        out[kind] = {"table_rows_during_fault": n_fail, "game": r, "my_augments": augs, "rows_after_heal_same_connection": n_after_heal_same_conn,
                     "rows_after_client_restart": len(augments.table()), "logs": logs(sb, mark),
                     "info": info_lines(sb, ("海克斯", "增强符文"))}
        sb.stop()
    res["cases"] = out
    res["thread_exc"] = list(S.THREAD_EXC)


def sc_netease_window(res):
    """网易云窗口找不到（进程在、窗口枚举为空 / user32 不可用）。Linux 上没有 Win32：把 netease 模块看到的 sys.platform 换成 win32，
    只验证 Python 侧的判断逻辑；真正的枚举 / 隐身 / 恢复是 Win32 调用，未测（进 George 真机清单）。"""
    sys.path.insert(0, HERE)
    import types
    import sandbox as S  # noqa: F401
    from seamstress import netease
    out = {}
    real_sys = netease.sys
    netease.sys = types.SimpleNamespace(platform="win32", **{k: getattr(sys, k) for k in ("argv", "executable", "frozen")
                                                            if hasattr(sys, k)})
    try:
        # 1) user32 / 枚举直接抛（窗口找不到的极端情况）
        netease._netease_windows = lambda *a, **k: (_ for _ in ()).throw(OSError("EnumWindows failed"))
        out["visible_when_enum_raises"] = netease._netease_window_visible()
        # 2) 进程在、但一个窗口都没有（只在托盘里 / 窗口被别的程序藏了）→ play()
        netease._netease_windows = lambda *a, **k: []
        netease.is_running = lambda: True
        bg = []
        netease._play_windows_background = lambda url, fresh=False: bg.append((url, fresh))
        netease._save_owner = lambda procs: None
        netease._player_procs = lambda: []
        netease.launched_by_us, netease.commanded = None, False
        netease.play("song", "186016")
        time.sleep(0.3)
        out["play_no_window"] = {"launched_by_us": netease.launched_by_us, "commanded": netease.commanded, "bg_calls": bg}
        # 3) 进程在、窗口也在 → 本来就开着
        netease._netease_windows = lambda *a, **k: [1234]
        netease.launched_by_us, netease.commanded = None, False
        netease.play("song", "186016")
        time.sleep(0.3)
        out["play_with_window"] = {"launched_by_us": netease.launched_by_us}
        # 4) now_playing_title：窗口标题拿不到
        out["now_playing_title_no_user32"] = repr(netease.now_playing_title())
    except Exception as e:
        import traceback
        out["raise"] = traceback.format_exc()
    finally:
        netease.sys = real_sys
    res["cases"] = out


def sc_update_half(res):
    """更新包下载到一半断了（GitHub 连接中途 ProtocolError）：状态、半截文件是否删掉、退到中转（中转也连不上）、
    再点一次更新能否重新下载；以及哈希不符。"""
    sys.path.insert(0, HERE)
    import hashlib
    import urllib3
    import sandbox as S
    import soak as L1
    S_, sb, a = _env(relay=False, bob=False)
    total = 3_000_000
    blob = os.urandom(total)
    sha = hashlib.sha256(blob).hexdigest()
    mode = {"v": "half"}

    class Raw:
        def __init__(self):
            self.pos = 0

        def read(self, n=-1, *x, **k):
            if mode["v"] == "half" and self.pos >= total // 2:
                raise urllib3.exceptions.ProtocolError("Connection broken: IncompleteRead")
            n = 256 * 1024 if n is None or n < 0 else n
            b = blob[self.pos:self.pos + n]
            self.pos += len(b)
            return b

        def close(self):
            pass
    S.Net.handlers["github.com"] = lambda req, **k: S.make_response(req, 200, raw=Raw(), headers={"Content-Length": str(total)})
    info = {"newer": True, "latest": "2.4.0", "asset": "https://github.com/a/b/releases/download/v2.4.0/Seamstress-Setup.exe",
            "asset_name": "Seamstress-Setup.exe", "sha256": sha, "size": total}
    a.update_info = dict(info)
    dest = os.path.join(os.environ["TMPDIR"], "seamstress-update.exe")
    out = {}
    for step in ("half", "ok", "hash"):
        mode["v"] = step
        if step == "hash":
            a.update_info = dict(info, sha256="0" * 64)
        mark = sb.collector.mark()
        r = L1.api(sb, "update_install")
        sb.wait(lambda: not a.installer.busy(), 30, poll=False)
        st = state(sb)
        out[step] = {"api": r, "installer_state": dict(a.installer.state), "partial_file_left": os.path.exists(dest),
                     "ui_update": {k: st.get(k) for k in st if "update" in k}, "logs": logs(sb, mark),
                     "info": info_lines(sb, ("更新", "下载", "安装"))}
    res["cases"] = out
    res["thread_exc"] = list(S.THREAD_EXC)


SCENARIOS = {f.__name__[3:]: f for f in (sc_lcu_disconnect_eog, sc_lcu_down_long, sc_eog_missing_long, sc_lcu_phase_blip, sc_lcu_half_json,
                                         sc_lcu_match_429, sc_riot_api, sc_relay_down, sc_relay_old, sc_relay_http, sc_webhook,
                                         sc_disk_full, sc_augments, sc_netease_window, sc_update_half)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--out", default="/home/user/stress-out/faults.json")
    ap.add_argument("--child", default="")
    x = ap.parse_args()
    if x.child:
        res = {"scenario": x.child}
        t0 = time.monotonic()
        try:
            SCENARIOS[x.child](res)
        except Exception:
            import traceback
            res["driver_error"] = traceback.format_exc()
        res["elapsed_s"] = round(time.monotonic() - t0, 1)
        sys.stdout.write("\nRESULT " + json.dumps(res, ensure_ascii=False, default=str) + "\n")
        sys.stdout.flush()
        os._exit(0)
    names = [n for n in (x.only.split(",") if x.only else SCENARIOS)]
    allres = {}
    if os.path.exists(x.out) and x.only:
        with open(x.out, encoding="utf-8") as f:
            allres = json.load(f)
    for n in names:
        t0 = time.monotonic()
        try:
            cp = subprocess.run([sys.executable, os.path.abspath(__file__), "--child", n], capture_output=True, text=True, timeout=400,
                                env=dict(os.environ, PYTHONUNBUFFERED="1"))
            line = next((l for l in cp.stdout.splitlines() if l.startswith("RESULT ")), None)
            res = json.loads(line[7:]) if line else {"scenario": n, "driver_error": "no result rc=%s\n%s" % (
                cp.returncode, "\n".join(l for l in cp.stderr.splitlines() if "ALSA" not in l)[-3000:])}
        except subprocess.TimeoutExpired:
            res = {"scenario": n, "driver_error": "timeout 400s"}
        allres[n] = res
        print(f"{n:22s} {round(time.monotonic() - t0, 1):6}s {'DRIVER ERROR' if res.get('driver_error') else 'done'}", flush=True)
        with open(x.out, "w", encoding="utf-8") as f:
            json.dump(allres, f, ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    main()
