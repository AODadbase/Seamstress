"""2026-12-16 George Mac 录屏（webkit-cut/george-mac-cut-60fps.jpg）：拖动剪开后，布只开到一条细缝 2–3 帧，下一帧直接是新屏——
没有 --d-reveal-hold 的衬里停顿、没有 --d-reveal 的揭示。

根因不在 WebKit，而在共享时钟（motion.js）：rAF 回调里 rafId 已清 0，tick 中的任务再 MO.run()（末剪雾环 MO.mistRing → MO.wait）
会进 wake()，原来按 !rafId 当成"停着"，把上次真正空闲以来的全部真实时间（整个手势 + 剪，常 > 1s）再加进虚拟时间一次，转场越过终点。
test_nav.py 用 __moManual 冻结时钟（wake 不加真实时间），所以一直没测出来；这里全部用真实时间（不冻结时钟、真鼠标）。
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_nav import app, browser, server  # noqa: E402,F401  (fixtures)

FIN, OPEN, END = 480, 560, 960

# 每个 rAF 记一帧：共享时钟、转场的时间轴位置、衬里透明度、有没有剪口裁切；另记按压事件
REC = r"""() => { window.__rt = []; window.__ev = [];
  const f = () => { const lf = NAV.lastFrame, l = document.querySelector('.nav-lining');
    __rt.push({now: performance.now(), mo: MO.now(), busy: NAV.busy(), ft: lf && lf.t != null ? lf.t : null, clip: !!(lf && lf.clip),
               lin: l ? +getComputedStyle(l).opacity : null, cut: document.querySelectorAll('.mo-layer .nav-cut').length});
    requestAnimationFrame(f); };
  requestAnimationFrame(f);
  for (const k of ['pointerdown', 'pointerup', 'click']) addEventListener(k, e => __ev.push({type: k, now: performance.now()}), true); }"""


def _mid_point(a):
    return a.js("""() => { const r = document.querySelector('#screens').getBoundingClientRect();
        for (let y = r.top + r.height * .45; y < r.bottom - 40; y += 6) for (let x = r.left + r.width * .1; x < r.left + r.width * .4; x += 9) {
          const e = document.elementFromPoint(x, y); if (e && e.closest('#scr-' + NAV.page) && !e.closest(NAV.NOSWIPE)) return [x, y]; }
        return null; }""")


def _check_full_reveal(a, t_start):
    """转场从 t_start（真实时间）起：时钟不跳、停顿 / 揭示的中间帧都在、按时长走完。"""
    a.p.wait_for_function("() => !NAV.busy()", timeout=5000)
    # 等录像器真的录到一帧「不忙」：原来固定等 50ms，CI runner 慢时一帧就超过 50ms，录像里还没有结束后的那一帧，取 t1 时 StopIteration（12-28）
    a.p.wait_for_function("() => __rt.length && !__rt[__rt.length - 1].busy", timeout=5000)
    rt = [f for f in a.js("() => __rt") if f["now"] >= t_start - 1]
    run = [f for f in rt if f["busy"] and f["ft"] is not None]
    assert run, rt[:5]
    # 1) 共享时钟每帧最多走 50ms（loop 的上限），永不倒退、永不跳
    steps = [g["mo"] - f["mo"] for f, g in zip(run, run[1:])]
    assert all(-1e-6 <= s <= 50.5 for s in steps), [round(s, 1) for s in steps]
    fts = [f["ft"] for f in run]
    assert all(-1e-6 <= g - f <= 50.5 for f, g in zip(fts, fts[1:])), fts
    # 2) 末剪之后、终点之前确实有画面：停顿里衬里不透明，揭示里布在退开（裁切还在、衬里在退）
    hold = [f for f in run if FIN < f["ft"] <= OPEN]
    assert hold and all(f["clip"] and f["lin"] == 1 for f in hold), hold
    reveal = [f for f in run if OPEN < f["ft"] < END]
    assert len(reveal) >= 3 and all(f["clip"] for f in reveal), reveal
    assert max(f["ft"] for f in run) >= END - 50
    # 3) 真实时长：从开剪到结束不少于 ~960ms（时钟每帧上限 50ms，卡顿只会变慢，不会提前结束）
    # 起点取「第一帧忙」之前的那一帧：真正开剪在这两帧之间。CI runner 上开剪那一帧本身可能很长（建剪刀层），
    # 第一帧忙被录得晚了将近一帧，量出来 911ms（12-28）；取前一帧作起点不会把真实时长量短
    i0 = next(i for i, f in enumerate(rt) if f["busy"])
    t0 = rt[i0 - 1]["now"] if i0 else rt[i0]["now"]
    t1 = next(f["now"] for f in rt[i0:] if not f["busy"])
    assert t1 - t0 >= END - 40, (t0, t1)
    assert a.js("() => document.querySelectorAll('.mo-layer .nav-cut, .nav-lining, .nav-veil').length") == 0


def test_realtime_drag_cut_holds_then_reveals(app):
    """真鼠标从左往右拖（不冻结时钟）：松手 → 剪 → 停在衬里 → 揭示；拖动结束产生的 click 不算"跳到终态"的按压。"""
    a = app(manual=False, w=1280, h=800)
    a.p.wait_for_timeout(600)                         # 先让共享时钟真正停一会儿（原 bug 的跳变 = 上次空闲以来的全部时长）
    a.js(REC)
    x, y = _mid_point(a)
    m = a.p.mouse
    m.move(x, y)
    m.down()
    for i in range(1, 25):
        m.move(x + 640 * i / 24, y)
        a.p.wait_for_timeout(8)
    t_up = a.js("() => performance.now()")
    m.up()
    _check_full_reveal(a, t_up)
    ev = a.js("() => __ev")
    assert any(e["type"] == "click" and e["now"] >= t_up for e in ev), ev    # 松手那一下的 click 确实派发过，却没有打断转场
    assert a.js("() => [NAV.page, NAV.lastTier]") == ["party", "full"]


@pytest.mark.parametrize("how", ["click", "wheel"])
def test_realtime_click_and_wheel_cut_hold_then_reveal(app, how):
    """启动后第一次点把手（完整剪刀档）/ 触控板横扫：同样的剪 → 停 → 揭示（真实时间）。"""
    a = app(manual=False, w=1280, h=800)
    a.p.wait_for_timeout(600)
    a.js(REC)
    t = a.js("() => performance.now()")
    if how == "click":
        a.p.click("#scr-music .seam-handle")
    else:
        x, y = _mid_point(a)
        a.p.mouse.move(x, y)
        # 一下横扫 -120（>= 100 就切）。原来分 4 次各 -40：累计要求相邻两下间隔 <= --d-wheel-gap（160ms），
        # 而每次 mouse.wheel 都是一次 Playwright 往返，慢 runner 上间隔超过 160ms，累计清零，根本不切（12-28 PR 164 CI）。
        # 累计 / 冷却由 test_nav 的 test_wheel_accumulates_100px_then_cooldown_700ms 在手动时钟下测；这里只测真实时间下的剪 → 停 → 揭示。
        a.p.mouse.wheel(-120, 0)
    a.p.wait_for_function("() => NAV.busy()", timeout=2000)
    assert a.js("() => NAV.lastTier") == "full"
    _check_full_reveal(a, t)


def test_run_inside_a_tick_does_not_add_stale_idle_time(app):
    """直接测时钟：空闲 500ms 后开一个任务，第 3 帧里再 MO.run() 一个任务（雾环、MO.wait 都是这样挂上去的）——
    虚拟时间每帧仍只走一帧的长度；tick 里读 MO.now() 也不含停顿时长。任务结束后时钟回到空闲、不排 rAF。"""
    a = app(manual=False)
    r = a.js("""() => new Promise(res => setTimeout(() => {
        const log = []; let n = 0;
        MO.run(v => { n++; log.push({v, now: MO.now(), idle: MO.clockIdle()});
                      if (n === 3) MO.run(() => false);
                      if (n === 3) log.push({inner: MO.now()});
                      if (n >= 8) { res(log); return false; } });
      }, 500))""")
    vs = [e["v"] for e in r if "v" in e]
    assert all(0 <= b - a_ <= 50.5 for a_, b in zip(vs, vs[1:])), vs
    assert all(abs(e["now"] - e["v"]) < 1e-6 and e["idle"] is False for e in r if "v" in e), r
    inner = next(e["inner"] for e in r if "inner" in e)
    assert abs(inner - vs[2]) < 1e-6, (inner, vs)
    a.p.wait_for_timeout(100)
    assert a.js("() => [MO.activeCount(), MO.rafLive(), MO.clockIdle()]") == [0, False, True]
    # 空闲时 MO.now() 仍按真实时间走（合并窗口之类的计时要用）
    t0 = a.js("() => MO.now()")
    a.p.wait_for_timeout(200)
    assert a.js("() => MO.now()") - t0 >= 150


def test_raf_timestamp_earlier_than_wake_never_runs_clock_backwards(app):
    """WebKit / Chromium 的 rAF 时间戳是"这一帧开始"的时刻，可能早于 wake() 里取的 performance.now()：
    第一帧的 dt 夹到 0，虚拟时间不倒退。用一个把时间戳往前拨 200ms 的 rAF 包装模拟。"""
    a = app(manual=False)
    r = a.js("""() => new Promise(res => {
        const raf = window.requestAnimationFrame.bind(window);
        window.requestAnimationFrame = cb => raf(t => cb(t - 200));
        setTimeout(() => { const seen = [MO.now()]; let n = 0;
          MO.run(v => { seen.push(v); if (++n >= 6) { window.requestAnimationFrame = raf; res(seen); return false; } }); }, 200);
      })""")
    assert all(b >= a_ - 1e-6 for a_, b in zip(r, r[1:])), r
