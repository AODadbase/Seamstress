"""第 3 层：退出与进程。每个状态 × N 次，每次一个**独立子进程**（真 App + 沙箱），按界面的两条退出路径之一退出：
  A. 界面「退出」→ POST /api/quit（_close_minis → 销毁主窗口）→ run() 里 webview.start() 返回后 App.shutdown()
  B. 系统关主窗口（Alt+F4 / 任务栏）→ 主窗口 closing 事件（_on_main_closing）→ App.shutdown()
然后子进程**正常返回**（不 os._exit），父进程量「子进程多久真的结束」——有非守护线程挂着就会超时。

状态：idle（大厅空闲）/ playing（网易云在放：Seamstress 打开的 or 本来开着）/ champselect（选人中、押注小窗开着，一半带撤回期里的注）/
      overlay（战报小窗开着）/ updating（更新包下载到一半）/ stuck（音频线程收尾卡住 → 15 秒兜底，定时器缩短到 2 秒）

    python stress/soak/exits.py --runs 20 --seed 33 --out /home/user/stress-out/exits.json
"""
from __future__ import annotations

import argparse
import json
import os
import random
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
STATES = ("idle", "playing", "champselect", "overlay", "updating", "stuck")


# ============================================================ 子进程
def child(state: str, seed: int, path: str) -> dict:
    sys.path.insert(0, HERE)
    import threading
    import sandbox as S
    import soak as L1
    rng = random.Random(seed)
    res = {"state": state, "seed": seed, "path": path}
    calls: list = []
    os_exit_calls: list = []
    real_exit = os._exit
    os._exit = lambda code=0: (os_exit_calls.append((code, time.monotonic())), calls.append(f"os._exit({code})"))
    sb = S.Sandbox(prefix=f"ss-exit-{state}-", overlay=True, bets=True)
    sb.calls = calls
    from seamstress import app as A, netease, updater
    timers_made = []

    class _T(threading.Timer):                      # 记下 app 起的定时器（兜底 os._exit 那个）
        def __init__(self, interval, fn, *a, **k):
            if state == "stuck" and interval == 15:
                interval = 2.0                     # 只为不让每次等 15 秒；逻辑不变
            super().__init__(interval, fn, *a, **k)
            timers_made.append(self)
    import types
    A.threading = types.SimpleNamespace(**{k: getattr(threading, k) for k in dir(threading) if not k.startswith("__")})
    A.threading.Timer = _T
    a = sb.boot()
    netease.launched_by_us, netease.commanded, netease.exiting = None, False, False

    def wrap(obj, name, label):
        f = getattr(obj, name)

        def w(*x, **k):
            calls.append(label)
            return f(*x, **k)
        setattr(obj, name, w)
    wrap(a.bets_mini, "shutdown", "bets_mini.shutdown")
    wrap(a.overlay, "hide", "overlay.hide")
    wrap(a.engine, "shutdown", "engine.shutdown")
    wrap(a.party, "stop", "party.stop")
    wrap(a.watcher, "stop", "watcher.stop")
    wrap(a.director, "shutdown", "director.shutdown")
    wrap(updater, "launch_pending", "updater.launch_pending")
    mw = a.window
    orig_destroy = mw.destroy
    mw.destroy = lambda: (calls.append("main_window.destroy"), orig_destroy())
    w = sb.world
    own = rng.random() < 0.5                     # playing：一半「网易云是 Seamstress 打开的」，一半「本来就开着」（要在第一次放歌前定）
    if state == "playing" and not own:
        netease.is_running = lambda: True
        netease._netease_window_visible = lambda: True
    if state == "idle":                          # 真·空闲：不放任何场景音乐
        for m in a.cfg.moments.values():
            m.enabled = False
    sb.set_phase("Lobby", 3)
    sb.wait(lambda: len(a.party.proto2_peers()) >= 2, 8)

    if state in ("playing", "stuck"):
        # 大厅场景的歌：library 里没有本地歌 → 交给网易云（netease.play）→ commanded = True。一半模拟「网易云本来就开着」
        from seamstress import config
        a.engine.play(a.cfg.moments["lobby"], force=True)
        res["playing"] = sb.wait(lambda: a.engine.current is not None and netease.commanded, 5, poll=False)
        res["launched_by_us"] = netease.launched_by_us
        if state == "stuck":
            def hang():
                calls.append("backend.ext_pause_verified(hang)")
                time.sleep(30)
            a.engine.backend.ext_pause_verified = hang
            a.engine.backend.ext_pause = hang
            netease.launched_by_us = False         # 走「暂停播放器」那条路（会卡住）
    if state == "champselect":
        w.gid, w.mode = 7_500_000_000 + seed, "CLASSIC"
        w.game = S.make_game(seed, "CLASSIC", w.gid)
        sb.set_phase("ChampSelect", 2)
        res["mini_open"] = sb.wait(lambda: a.bets_mini.win is not None and a.bets_mini._loaded, 8)
        res["pending_bet"] = rng.random() < 0.5
        if res["pending_bet"] and res["mini_open"]:
            r = L1.api(sb, "bets_mini_stage", {"market": "dmg", "add": 10})
            res["stage"] = r.get("ok"), r.get("error")
            res["escrow_before"] = dict(a.coinhub.coins.escrow_view())
    if state == "overlay":
        w.gid, w.mode = 7_600_000_000 + seed, "ARAM"
        w.game = S.make_game(seed, "ARAM", w.gid)
        w.live_events, w.live_ok = S.live_events(w.game), True
        sb.set_phase("ChampSelect", 2)
        sb.set_phase("InProgress", 3)
        w.live_ok, w.eog_ready = False, True
        sb.set_phase("EndOfGame", 2)
        res["overlay_open"] = sb.wait(lambda: a.overlay.win is not None, 20)
    if state == "updating":
        total = 5_000_000

        class Slow:
            def __init__(self):
                self.sent = 0

            def read(self, n=-1, *a, **k):
                if self.sent >= total:
                    return b""
                time.sleep(0.05)
                n = min(64 * 1024, total - self.sent)
                self.sent += n
                return b"\0" * n

            def close(self):
                pass
        S.Net.handlers["github.com"] = lambda req, **k: S.make_response(req, 200, raw=Slow(),
                                                                        headers={"Content-Length": str(total)})
        a.update_info = {"newer": True, "latest": "2.4.0", "asset": "https://github.com/x/y/releases/download/v2.4.0/Seamstress-Setup.exe",
                         "asset_name": "Seamstress-Setup.exe", "sha256": "0" * 64, "size": total}
        r = L1.api(sb, "update_install")
        res["update_started"] = r.get("data")
        sb.wait(lambda: a.installer.state.get("done", 0) > 200_000, 5, poll=False)
        res["update_state_at_quit"] = dict(a.installer.state)

    res["threads_before_quit"] = sorted(t.name for t in threading.enumerate())
    res["minis_before"] = sb.minis()
    calls.append("--- quit ---")
    t0 = time.monotonic()
    if path == "api":
        r = L1.api(sb, "quit")
        res["quit_api"] = r
    else:
        mw.events.closing.fire()                 # pywebview：主窗口要关了
        calls.append("main_window.destroy(system)")
    res["minis_after_quit"] = sb.minis()
    t1 = time.monotonic()
    a.shutdown()                                 # run()：webview.start() 返回 → shutdown()
    t2 = time.monotonic()
    res["t_quit_ms"] = round((t1 - t0) * 1000, 1)
    res["t_shutdown_s"] = round(t2 - t1, 2)
    if state == "stuck":
        time.sleep(2.5)                          # 等缩短后的兜底定时器
    time.sleep(1.0)
    res["calls"] = calls
    res["os_exit"] = os_exit_calls
    res["hard_exit_timer"] = [{"interval": t.interval, "daemon": t.daemon, "alive": t.is_alive(),
                               "fn": getattr(t.function, "__qualname__", "")} for t in timers_made]
    sandbox = L1.SANDBOX_THREADS + ("MainThread", "Thread-1 (run)")
    left = []
    for t in threading.enumerate():
        if any(k in t.name for k in sandbox) or t in timers_made:
            continue
        left.append({"name": t.name, "daemon": t.daemon, "timer": isinstance(t, threading.Timer),
                     "fn": getattr(getattr(t, "function", None), "__qualname__", "") or getattr(getattr(t, "_target", None), "__qualname__", "")})
    res["threads_left"] = left
    res["minis_end"] = sb.minis()
    res["engine_alive"] = a.engine.is_alive()
    res["restored"] = getattr(a.engine, "restored", False)
    res["bets_note"] = os.path.exists(os.path.join(sb.data, "bets_mini_note.json"))
    if state == "champselect":
        res["escrow_after"] = dict(a.coinhub.coins.escrow_view())
    if state == "updating":
        res["update_state_after"] = dict(a.installer.state)
        res["installer_thread_alive"] = a.installer.busy()
        dest = os.path.join(os.environ["TMPDIR"], "seamstress-update.exe")
        res["partial_file"] = os.path.getsize(dest) if os.path.exists(dest) else None
    warn = [f'{r["level"]} {r["name"]} {r["msg"]}' + ("\n" + r["exc"] if r["exc"] else "") for r in sb.collector.records
            if not any(k in r["msg"] for k in L1.ENV_WARN)]
    res["warnings"] = warn
    res["thread_exc"] = list(S.THREAD_EXC)
    res["log_tail"] = [x for x in list(sb.collector.tail) if "退出" in x or "兜底" in x][-25:]
    for t in timers_made:                         # 测试卫生：别让 15 秒兜底在子进程收尾时打断输出
        t.cancel()
    sb.stop()
    os._exit = real_exit
    return res


def check(res: dict) -> list[str]:
    """把一次退出的记录对照期望，返回问题列表。"""
    p = []
    c = res.get("calls", [])
    q = c.index("--- quit ---") if "--- quit ---" in c else 0
    after = c[q + 1:]

    def idx(label):
        return after.index(label) if label in after else None
    destroy = idx("main_window.destroy") if res["path"] == "api" else idx("main_window.destroy(system)")
    bm, ov = idx("bets_mini.shutdown"), idx("overlay.hide")
    if bm is None or ov is None:
        p.append("退出时没有关小窗（bets_mini.shutdown / overlay.hide 没调）")
    elif destroy is not None and not (bm < destroy and ov < destroy):
        p.append(f"小窗在主窗口销毁之后才关：{after[:8]}")
    if res["state"] in ("playing",):
        stop = [x for x in after if x in ("netease.quit_player", "backend.ext_pause_verified", "backend.ext_pause")]
        if not stop:
            p.append("播放中退出：没有发生网易云停声调用（quit_player / ext_pause）")
        want = "netease.quit_player" if res.get("launched_by_us") else "backend.ext_pause_verified"
        if want not in stop:
            p.append(f"播放中退出：launched_by_us={res.get('launched_by_us')} 应该 {want}，实际 {stop}")
        es = idx("engine.shutdown")
        un = idx("netease.uncloak_all")
        if es is not None and un is not None and es > un:
            p.append("停声（engine.shutdown）排在恢复网易云窗口之后（2.3.3 的修复要求先停声）")
    if res["state"] == "stuck":
        if not res.get("os_exit"):
            p.append("音频线程卡住时兜底定时器没有 os._exit")
    elif res.get("os_exit"):
        p.append(f"正常退出却走了 os._exit：{res['os_exit']}")
    hx = [t for t in res.get("hard_exit_timer", []) if "_hard_exit" in t["fn"]]
    if not hx or not all(t["daemon"] for t in hx):
        p.append(f"兜底定时器缺失或不是守护线程：{res.get('hard_exit_timer')}")
    # main() 在 run() 返回后 logging.shutdown(); os._exit(0)：守护线程残留不影响进程结束（只记录）；非守护线程才会拖住进程
    left = [t for t in res["threads_left"] if not t["daemon"]]
    if left:
        p.append("退出后残留非守护产品线程（会拖住进程）：" + ", ".join(t["name"] for t in left))
    m = res.get("minis_end") or {}
    if m.get("overlay") or m.get("bets_mini") or m.get("fake_windows_alive"):
        p.append(f"退出后还有小窗：{m}")
    if res["state"] != "stuck" and res.get("t_shutdown_s", 0) > 5:
        p.append(f"shutdown 用了 {res['t_shutdown_s']} 秒")
    if res["state"] == "champselect" and res.get("pending_bet") and res.get("stage", (None,))[0]:
        if not res.get("bets_note"):
            p.append("撤回期里的注在退出时没写 bets_mini_note.json（下次启动的提示）")
        if (res.get("escrow_after") or {}).get("dmg"):
            p.append(f"撤回期里的注在退出后被扣了：escrow={res.get('escrow_after')}")
    if res.get("thread_exc"):
        p.append("线程未捕获异常：" + res["thread_exc"][0][-400:])
    return p


# ============================================================ 父进程
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=20)
    ap.add_argument("--seed", type=int, default=33)
    ap.add_argument("--states", default=",".join(STATES))
    ap.add_argument("--out", default="/home/user/stress-out/exits.json")
    ap.add_argument("--child", default="")
    a = ap.parse_args()
    if a.child:
        st, seed, path = a.child.split(":")
        res = child(st, int(seed), path)
        sys.stdout.write("\nRESULT " + json.dumps(res, ensure_ascii=False, default=str) + "\n")
        sys.stdout.flush()
        return                                   # 正常返回：看进程自己能不能结束
    rng = random.Random(a.seed)
    out = {"seed": a.seed, "runs": a.runs, "results": [], "summary": {}}
    t_all = time.monotonic()
    for st in a.states.split(","):
        ok = 0
        for k in range(a.runs):
            seed = rng.randint(1, 10 ** 6)
            path = "api" if k % 2 == 0 else "closing"
            t0 = time.monotonic()
            env = dict(os.environ, PYTHONUNBUFFERED="1")
            try:
                cp = subprocess.run([sys.executable, os.path.abspath(__file__), "--child", f"{st}:{seed}:{path}"],
                                    capture_output=True, text=True, timeout=90, env=env)
                rc, so, se = cp.returncode, cp.stdout, cp.stderr
            except subprocess.TimeoutExpired as e:
                rc, so, se = "timeout", (e.stdout or b"").decode() if isinstance(e.stdout, bytes) else (e.stdout or ""), ""
            wall = round(time.monotonic() - t0, 2)
            line = next((x for x in so.splitlines() if x.startswith("RESULT ")), None)
            if line is None:
                res = {"state": st, "seed": seed, "path": path, "problems": [f"子进程没有输出结果（rc={rc}）"],
                       "stderr_tail": [x for x in (se or "").splitlines() if "ALSA" not in x][-30:]}
            else:
                res = json.loads(line[7:])
                res["problems"] = check(res)
            # 子进程从「打印完结果」到真正结束：有非守护线程就会拖住
            t_after = None
            res["rc"], res["wall_s"] = rc, wall
            if rc != 0:
                res["problems"].append(f"子进程退出码 {rc}")
            out["results"].append(res)
            ok += not res["problems"]
            print(f"{st:12s} #{k:2d} {path:8s} rc={rc} wall={wall}s shut={res.get('t_shutdown_s')}s "
                  f"{'OK' if not res['problems'] else 'PROBLEM: ' + ' | '.join(res['problems'])[:300]}", flush=True)
        out["summary"][st] = {"runs": a.runs, "ok": ok}
    out["elapsed_s"] = round(time.monotonic() - t_all, 1)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, default=str)
    print("SUMMARY", json.dumps(out["summary"], ensure_ascii=False), "elapsed", out["elapsed_s"])


if __name__ == "__main__":
    main()
