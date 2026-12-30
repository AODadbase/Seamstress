"""R-007 PR C：动效（LANDING-PLAN C 节、DESIGN-V4.1 §1–§3 / §7、SKILL §3.5 / §7）的浏览器测试。

真实 seamstress/ui/index.html；/api/** 用桩（sw_env.Page）。逐帧的用例都用手动时钟：window.__moManual = true，触发以后把全部动画暂停，
P.adv 逐 16ms 推进（共享时钟 + 全部 WAAPI / CSS 动画同步推进，见 motion.js __moAdv），结果确定、不等真实时间。

规则（V4.1 §7）：出比进短；进在出走完一半以上后才开始；任何时候不能有两段文字同时清晰可见——
  每个文字过渡里，同一位置的两份（旧屏 / 新屏、旧歌名 / 新歌名、下层 / 针织成就整页）透明度从不同时 > .5；
  进来的一段第一次 > .05 时，退出的一段已经 < .5。
"""
import copy
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
import test_idle_f3 as I  # noqa: E402
import test_party_page as T  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")

LIB = {"ok": True, "data": {"songs": {}, "playlists": {}, "scenes": {}}}
TAROT = I.TAROT
# 14 张场景卡（stagger 要看第 11 张起）
IDS = ["lobby", "champ_select", "rift", "dragon", "baron", "herald", "first_blood", "double_kill", "triple_kill", "quadra_kill", "penta_kill",
       "victory", "defeat", "solo_kill"]
MOMENTS14 = {"ok": True, "data": [{"group": g, "items": [{"id": i, "enabled": True, "local": False, "phase": "", "type": "", "ref": "", "label": "",
                                                          "count": 0, "tarot": None} for i in ids]}
                                  for g, ids in (("client", IDS[:2]), ("rift", IDS[2:6]), ("fight", IDS[6:11]), ("result", IDS[11:]))]}


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port, E.big_hof(games=6, n_champs=20)       # 针织成就整页要真接口
        b.close()
    srv.terminate()


def playing(scene="lobby", track="Song 0", paused=False, game=False):
    st = T.fx("state.idle")
    st["data"] = dict(st["data"], party_rev=1, playing=scene, paused=paused, track=track, bpm=120, pos=40, dur=200, game=game)
    return st


def open_page(env, w=1440, h=900, motion="full", state=None, lang="zh", page="music", **kw):
    """state = None：不在放歌；否则是 'state' 接口的桩（index.html 每 250ms 轮询，MUSIC.onState 走同一个入口）。"""
    b, port, hof = env
    st = T.stubs(**{"tarot": TAROT, "library": copy.deepcopy(LIB), "preview": {"ok": True, "data": {}}, "pause": {"ok": True, "data": {}},
                    "scene_set": {"ok": True, "data": {}}, **kw})
    if state is not None:
        st["state"] = state
    P = E.Page(b, port, hof, w=w, h=h, motion=motion, lang=lang, stub=st, page=page)
    if state is not None and state["data"].get("playing"):
        P.p.wait_for_function("() => document.querySelector('#mstrip').classList.contains('on')")
    P.p.wait_for_function("() => document.getAnimations().every(a => a.playState !== 'running')", timeout=5000)
    return P, st


def manual(P):
    P.js("() => { window.__moManual = true; }")


# 状态由测试自己喂：index.html 每 250ms 的轮询也调 MUSIC.onState，在途的旧回包会在测试刚喂完新状态后把它改回去（偶发）。
# 逐帧的用例把轮询入口换成空函数，测试直接调原来的 onState（index.html 自己的 playing 变量照常由轮询更新，卡片的 .active 不受影响）。
OWN = "() => { if (!window.__os) { window.__os = MUSIC.onState; MUSIC.onState = () => {}; } }"
FEED = "(d) => { (window.__os || MUSIC.onState)(d); document.getAnimations().forEach(a => a.pause()); }"
FEED_RT = "(d) => (window.__os || MUSIC.onState)(d)"


def change(P, st, **kw):
    """改 state 桩并喂 MUSIC.onState（手动时钟的逐帧用例；轮询已由 own() 停住，桩只是保持一致）。"""
    st["data"].update(**kw)
    P.js(FEED, st["data"])


# 停住 index.html 的状态轮询（12-28 查明 CI 上连线 / 换场景类偶发红的根因）：
# 只把 MUSIC.onState 换成空函数（OWN）不够——poll() 自己还会用回包改 playing 并 markActive。测试改桩之前就已发出的那次轮询，
# 回包（旧场景）在测试喂完新状态之后才处理，就把卡片 .active 改回旧卡：连线终点那张卡没了 .active，被 NEAR 当成「别的卡」，d≈0；
# 换场景节奏用例 act 仍是旧卡。本地 -n 4 连跑约 1/5 复现。
# 做法：api('state') 换成永不返回的 Promise，并等到 poll() 真的走到下一次请求（= 在途的那次回包已经处理完），此后状态只由测试喂。
STALL_POLL = """() => { if (window.__pollStalled !== undefined) return; window.__pollStalled = false; const a = api;
  api = (name, args) => name === 'state' ? (window.__pollStalled = true, new Promise(() => {})) : a(name, args); }"""


def own(P):
    P.js(OWN)
    P.js(STALL_POLL)
    P.p.wait_for_function("() => window.__pollStalled === true", timeout=5000)


def frames(P, probe, n, step=16):
    """t = 0（触发后、暂停以后）起，每 step ms 取一次 probe；共 n + 1 帧。"""
    out = [P.js(probe)]
    for _ in range(n):
        P.adv(step, step)
        out.append(P.js(probe))
    return out


def never_doubled(fr, out_key, in_key, what):
    both = [(i * 16, f) for i, f in enumerate(fr) if f[out_key] > .5 and f[in_key] > .5]
    assert not both, (what, both[:3])
    i = next(i for i, f in enumerate(fr) if f[in_key] > .05)
    assert fr[i][out_key] < .5, (what, i * 16, fr[i])
    assert fr[-1][in_key] > .99 and fr[-1][out_key] < .01, (what, fr[-1])
    return i * 16


PAUSE_ALL = "() => document.getAnimations().forEach(a => a.pause())"

# 屏的"看得见程度"：自身透明度 × 轨道透明度 × 在不在 #screens 视口里 ×（1 − 针织成就整页的不透明度）
VIS = """() => { const sr = document.querySelector('#screens').getBoundingClientRect(), tk = +getComputedStyle(document.querySelector('#track')).opacity;
  const sw = document.querySelector('#sw'), so = sw && sw.classList.contains('on') && getComputedStyle(sw).display !== 'none' ? +getComputedStyle(sw).opacity : 0;
  const v = id => { const e = document.querySelector(id), cs = getComputedStyle(e), r = e.getBoundingClientRect();
    if (cs.visibility === 'hidden' || r.right <= sr.left + 1 || r.left >= sr.right - 1) return 0; return +cs.opacity * tk * (1 - so); };
  return {music: v('#scr-music'), party: v('#scr-party'), sw: so}; }"""


# ---------------- 1. 切页先退后进 ----------------
@pytest.mark.parametrize("motion", ["full", "lite"])
@pytest.mark.parametrize("how", ["key", "click"])
def test_page_switch_exit_then_enter(env, motion, how):
    P, _ = open_page(env, motion=motion)
    manual(P)
    if how == "click":                                  # 启动后第一次点击是剪刀档：先用掉
        P.js("() => NAV.go('party', 'click')"); P.adv(1000)
        P.js("() => NAV.go('music', 'key')"); P.adv(500)
    D = P.js("() => [MO.D.exitPage, MO.D.enterPageDelay, MO.D.enterPage, MO.D.lite]")
    end = D[1] + (D[2] if motion == "full" else D[3])
    for frm, to in (("music", "party"), ("party", "music")):
        P.js("([to, how]) => NAV.go(to, how)", [to, how])
        assert P.js("() => NAV.lastTier") == ("lite" if motion == "lite" and how == "click" else "click" if how == "click" else "fade")
        fr = frames(P, VIS, end // 16 + 2)
        t_in = never_doubled(fr, frm, to, (how, frm, to))
        assert D[1] <= t_in <= D[1] + 16, t_in            # 进场等 --d-enter-page-delay（退出已走完 90 / 110）
        assert fr[D[0] // 16 + 1][frm] == 0                # 退出 --d-exit-page 内走完
        assert D[0] < (D[2] if motion == "full" else D[3])  # 出比进短
        assert not P.js("() => NAV.busy()")
    assert P.errs == []
    P.close()


@pytest.mark.parametrize("motion", ["full", "lite"])
def test_stitchwork_page_exit_then_enter(env, motion):
    """针织成就整页（主页面之一）：打开 = 下层先退、整页晚 --d-enter-page-delay 再进；关闭反过来。"""
    P, _ = open_page(env, motion=motion)
    manual(P)
    P.js("() => { SW.open(); document.getAnimations().forEach(a => a.pause()); }")
    fr = frames(P, VIS, 30)
    never_doubled(fr, "music", "sw", "open")
    P.adv(200)
    P.js("() => { SW.close(); document.getAnimations().forEach(a => a.pause()); }")
    fr = frames(P, VIS, 30)
    never_doubled(fr, "sw", "music", "close")
    assert P.js("() => SW.isOpen()") is False and P.js("() => document.querySelector('#track').getAnimations().length") == 0
    P.close()


# ---------------- 2. 歌名先退后揭开 ----------------
TITLE = """() => { const g = document.querySelector('#mstrip .ms-ghost'), t = document.querySelector('#mstrip .ms-title');
  return {old: g ? +getComputedStyle(g).opacity : 0, new: +getComputedStyle(t).opacity, text: t.textContent, ghost: g ? g.textContent : ''}; }"""


@pytest.mark.parametrize("motion", ["full", "lite"])
@pytest.mark.parametrize("kind", ["scene", "song"])
def test_title_switch_never_doubled(env, motion, kind):
    st = playing()
    P, _ = open_page(env, motion=motion, state=st)
    manual(P); own(P)
    for n in range(1, 3):                               # 连换两次（第二次时上一次已经走完）
        change(P, st, track=f"Song {n}", **({"playing": ["matchmaking", "lobby"][n - 1]} if kind == "scene" else {}))
        f0 = P.js(TITLE)
        assert f0["text"] == f"Song {n}" and f0["ghost"] == f"Song {n - 1}" and f0["old"] == 1 and f0["new"] == 0, f0
        fr = frames(P, TITLE, 40)
        t_in = never_doubled(fr, "old", "new", (kind, n))
        D = P.js("() => [MO.D.exitTitle, MO.D.enterTitleDelay, MO.D.enterTitle]")
        assert D[1] <= t_in <= D[1] + 16 and D[0] < D[2]
        P.adv(1200)
        assert P.js("() => [MUSIC._S.job, document.querySelectorAll('.ms-ghost, .ms-link, .ms-thread').length]") == [None, 0]
    P.close()


# ---------------- 3. 播放卡底边进度线 ----------------
PROG = """() => { const p = document.querySelector('#card-lobby .prog'), cs = getComputedStyle(p);
  return {op: +cs.opacity, sx: new DOMMatrix(cs.transform).a, tp: cs.transitionProperty, inline: p.style.cssText, h: p.getBoundingClientRect().height,
          active: p.parentElement.classList.contains('active')}; }"""
# 进度线的淡入 / 淡出是 CSS 过渡，按真实时间走；它从样式重算那一刻才开始。满载 runner 上类名变了以后渲染要晚很久才轮到，
# 固定等 300 / 400ms 不够（12-30 PR 179 CI：淡出等了 300ms 还剩 0.09；本地 CPU 降速 30 倍必现，剩 0.84）。
# 改成等进度线上没有在跑的过渡，再断言终值；过渡有多长另由 cs.transitionDuration 断言（和 token 一致），不靠墙钟量。
PROG_SETTLED = "() => document.querySelector('#card-lobby .prog').getAnimations().length === 0"


@pytest.mark.parametrize("motion", ["full", "lite", "off"])
def test_card_progress_line_transform_only(env, motion):
    st = playing()
    P, _ = open_page(env, motion=motion, state=st)
    P.p.wait_for_function("() => document.querySelector('#card-lobby').classList.contains('active')")
    P.p.wait_for_function(PROG_SETTLED)
    r = P.js(PROG)
    assert r["active"] and r["op"] > .8 and r["h"] == 2, r
    assert abs(r["sx"] - 40 / 200) < .02, r                             # pos / dur
    assert r["inline"].startswith("transform: scaleX(") and r["inline"].count(":") == 1, r     # 只写 transform
    assert "transform" not in r["tp"] and "all" not in r["tp"], r       # 没有 transform 过渡（不插值布局，不追帧）
    others = P.js("() => [...document.querySelectorAll('.card:not(#card-lobby) .prog')].map(p => +getComputedStyle(p).opacity)")
    assert max(others) == 0
    st["data"].update(playing="")
    P.p.wait_for_function("() => !document.querySelector('#card-lobby').classList.contains('active')")
    if motion == "full":                                                # 淡出时长 = --d-exit-bar（不追帧、不拖尾）
        assert P.js("() => [getComputedStyle(document.querySelector('#card-lobby .prog')).transitionDuration, getComputedStyle(document.documentElement).getPropertyValue('--d-exit-bar').trim()]") == ["0.12s", "120ms"]
    P.p.wait_for_function(PROG_SETTLED)
    assert P.js(PROG)["op"] == 0
    P.close()


# ---------------- 4. 本局时间轴当前节点呼吸 ----------------
HOLD = "() => { window.__flowHold = true; }"
BR = """(t) => { MUSIC.tick(t, {energy: .5, pulse: .5, accent: '#E8C77A'}); const b = document.querySelector('#mstrip .ms-seg:last-child .ms-br');
  return {op: +b.style.opacity || 0, tf: b.style.transform, n: document.querySelectorAll('#mstrip .ms-br').length,
          shown: [...document.querySelectorAll('#mstrip .ms-seg:not(:last-child) .ms-br')].map(x => getComputedStyle(x).display)}; }"""


def game_page(env, motion, w=1440):
    st = playing("lobby", game=True)
    P, _ = open_page(env, motion=motion, state=st, w=w)
    own(P)
    for sc in ("rift", "dragon"):
        st["data"].update(playing=sc, track=sc)
        P.js(FEED_RT, st["data"])
    P.p.wait_for_function("() => document.querySelectorAll('#mstrip .ms-seg').length === 3 && !document.querySelector('#ms-game').hidden")
    P.js(HOLD)                                                     # 停掉 index.html 的 rAF，由测试喂 MUSIC.tick（确定的时刻）
    P.p.wait_for_timeout(100)
    return P, st


def test_breath_full_scales_and_fades(env):
    P, st = game_page(env, "full")
    B = P.js("() => MO.D.breath")
    fr = [P.js(BR, B * 100 + B * k / 20) for k in range(21)]
    assert all(s == "none" for s in fr[0]["shown"]), fr[0]                 # 只有当前节点有呼吸圈
    sc = [float(f["tf"][6:-1]) for f in fr[:14]]                          # 前 70%：.5 → 1.6，同时淡出
    assert abs(sc[0] - .5) < .01 and sc[-1] > 1.55 and all(b >= a for a, b in zip(sc, sc[1:])), sc
    ops = [f["op"] for f in fr[:14]]
    assert ops[0] > .85 and all(b <= a for a, b in zip(ops, ops[1:])), ops
    assert all(f["op"] == 0 for f in fr[14:20])                          # 后 30% 不显示
    # 暂停：收起（rAF 停了，render 那一刻收）
    st["data"].update(paused=True)
    P.js(FEED_RT, st["data"])
    r = P.js("() => { const b = document.querySelector('#mstrip .ms-seg:last-child .ms-br'); return [b.style.opacity, b.style.transform]; }")
    assert r == ["0", ""], r
    P.close()


def test_breath_only_in_full_lite_and_off_still(env):
    """PM 裁定 3 / reviewer 阻断 2：lite 的常驻动态只有放歌时的音浪和 #flow；呼吸只在 full。lite / off 一整个周期都不显示、不动。"""
    for m in ("lite", "off"):
        P, _ = game_page(env, m)
        B = P.js("() => MO.D.breath")
        fr = [P.js(BR, B * 100 + B * k / 12) for k in range(13)]
        assert all(f["op"] == 0 and f["tf"] == "" for f in fr), (m, fr)
        assert P.js("() => +getComputedStyle(document.querySelector('#mstrip .ms-seg:last-child .ms-br')).opacity") == 0, m
        P.close()


def test_breath_stops_when_switching_full_to_lite(env):
    """full 下正在呼吸时切到 lite：下一次 tick 收起（不停在半透明、不再变）。"""
    P, _ = game_page(env, "full")
    B = P.js("() => MO.D.breath")
    assert P.js(BR, B * 100)["op"] > .8
    P.js("() => { SET.general.motion_level = 'lite'; MO.sync(); }")
    assert P.js("() => MO.level()") == "lite"
    fr = [P.js(BR, B * 100 + B * k / 12) for k in range(13)]
    assert all(f["op"] == 0 and f["tf"] == "" for f in fr), fr
    P.close()


def test_breath_stops_off_screen(env):
    """不在配乐页（rAF 停）→ 不再写；窄窗底栏弹层没开 → 不显示。"""
    P, _ = game_page(env, "full", w=1000)
    B = P.js("() => MO.D.breath")
    r = P.js(BR, B * 100)
    assert r["op"] == 0, r                                                # < 1100，「本局」弹层没开
    P.js("() => document.querySelector('#mstrip .ms-gbtn').click()")
    assert P.js(BR, B * 100)["op"] > .8
    P.close()


# ---------------- 5. 场景卡到右栏的连线 ----------------
LINK = """() => { const g = document.querySelector('.mo-layer .ms-link'); if (!g) return null;
  return {op: +(g.getAttribute('opacity') ?? 1), w: +g.dataset.k, end: +g.querySelector(':scope > rect').getAttribute('opacity'),
          d: g.querySelector('.ms-link-path').getAttribute('d'), dash: g.querySelector('.ms-link-path').getAttribute('stroke-dasharray'), card: g.dataset.card}; }"""


def test_link_from_card_to_rail_full(env):
    st = playing()
    P, _ = open_page(env, motion="full", state=st)
    manual(P); own(P)
    change(P, st, playing="dragon", track="Song 1")
    D = P.js("() => ({link: MO.D.link, rev: MO.D.linkReveal, fast: MO.D.fast, ant: MO.D.anticip, bar: MO.D.exitBar})")
    fr = frames(P, LINK, (D["ant"] + D["link"]) // 16 + 2)
    assert fr[0] and fr[0]["dash"] == "3 2.4" and fr[0]["card"] == "card-dragon"
    card = P.js("() => document.querySelector('#card-dragon').getBoundingClientRect().toJSON()")
    title = P.js("() => document.querySelector('#mstrip .ms-title').getBoundingClientRect().toJSON()")
    x1, y1 = [float(v) for v in fr[0]["d"][1:].split(" L")[0].split(" ")]
    assert abs(x1 - card["right"]) < 1 and abs(y1 - (card["top"] + card["height"] / 2)) < 1
    assert fr[0]["d"].endswith(f"{title['left'] - 10:.1f} {title['top'] + min(title['height'], 40) / 2:.1f}")
    a = D["ant"] // 16                                                   # 高亮先换：线晚 --d-anticip 才出发
    assert all(f["op"] == 0 for f in fr[:a + 1]) and fr[a + 1]["op"] > .99
    live = [f for f in fr[a + 1:] if f]
    ws = [f["w"] for f in live]
    assert all(y >= x - 1e-6 for x, y in zip(ws, ws[1:])) and ws[0] < .1
    k = D["rev"] // 16
    assert ws[k] > .999 and ws[k - 3] < .99                              # --d-link-reveal 沿路径揭开
    assert live[k - 1]["end"] == 0 and live[(D["rev"] + D["fast"]) // 16]["end"] > .99   # 终点方块线到了才出现（淡入，不弹）
    # 出比进短（reviewer 建议 1）：整条只在最后 --d-exit-bar 里淡出，比揭开（--d-link-reveal）短
    i_fade = next(i for i, f in enumerate(live) if i > k and f["op"] < .99)
    fade = (len(live) - i_fade) * 16
    assert fade <= D["bar"] + 16 and fade < D["rev"], (fade, D)
    assert live[-1]["op"] < .3                                           # --ease-exit：最后一帧已经很淡，下一帧整条拿掉
    assert fr[-1] is None                                                 # --d-link 后整条拿掉
    P.close()


@pytest.mark.parametrize("w", [1000, 1099])
def test_link_not_drawn_in_bottom_bar_layout(env, w):
    st = playing()
    P, _ = open_page(env, motion="full", state=st, w=w)
    own(P)
    st["data"].update(playing="dragon", track="Song 1")
    P.js(FEED_RT, st["data"])
    assert P.js(LINK) is None and P.js("() => !!MUSIC._S.job")         # 歌名照样先退后揭开，只是没有线
    P.close()


def test_link_lite_opacity_only_off_none(env):
    st = playing()
    P, _ = open_page(env, motion="lite", state=st)
    manual(P); own(P)
    change(P, st, playing="dragon", track="Song 1")
    fr = [f for f in frames(P, LINK, 76) if f and f["op"] > 0]
    assert len({f["w"] for f in fr}) == 1 and fr[0]["w"] == 1             # 不揭开
    assert fr[0]["op"] < .2 and max(f["op"] for f in fr) == 1 and fr[-1]["op"] < .3
    n_in = next(i for i, f in enumerate(fr) if f["op"] == 1)
    n_out = len(fr) - 1 - max(i for i, f in enumerate(fr) if f["op"] == 1)
    assert n_out < n_in, (n_in, n_out)                                    # 出比进短：--d-exit-bar 出 < --d-lite 进
    P.close()
    P, _ = open_page(env, motion="off", state=st)
    own(P)
    st["data"].update(playing="lobby", track="Song 2")
    P.js(FEED_RT, st["data"])
    assert P.js(LINK) is None
    P.close()


# ---------------- 6. 卡片入场错开 ----------------
def test_card_stagger_32ms_first_10(env):
    P, _ = open_page(env, motion="full", moments=MOMENTS14)
    manual(P)
    assert P.js("() => document.querySelectorAll('#groups .card').length") == 14
    P.js("() => NAV.go('party', 'key')"); P.adv(600)
    P.js("() => { NAV.go('music', 'key'); document.getAnimations().forEach(a => a.pause()); }")
    d = P.js("() => [...document.querySelectorAll('#groups .card')].map(c => { const a = c.getAnimations(); return a.length ? a[0].effect.getTiming().delay : null; })")
    s, dl = P.js("() => [MO.D.staggerCard, MO.D.enterPageDelay]")
    assert s == 32
    assert d[:10] == [dl + k * s for k in range(10)], d                  # 第 1–10 张：间隔 32ms
    assert d[10:] == [d[9]] * 4, d                                       # 第 11 张起和第 10 张同时
    # 实际开始时刻：第 k 张在 dl + 32k 之前透明、之后开始显形
    for k in (0, 4, 9, 12):
        t0 = dl + min(k, 9) * s
        P.js("(t) => document.querySelectorAll('#groups .card').forEach(c => c.getAnimations().forEach(a => { a.currentTime = t; }))", t0 - 8)
        assert P.js("(k) => +getComputedStyle(document.querySelectorAll('#groups .card')[k]).opacity", k) == 0
        P.js("(t) => document.querySelectorAll('#groups .card').forEach(c => c.getAnimations().forEach(a => { a.currentTime = t; }))", t0 + 24)
        assert P.js("(k) => +getComputedStyle(document.querySelectorAll('#groups .card')[k]).opacity", k) > .05
    P.close()


def test_card_stagger_not_on_data_refresh(env):
    """数据刷新（重画卡片）不再整页重播入场；lite / off 不错开。"""
    P, _ = open_page(env, motion="full", moments=MOMENTS14)
    P.js("() => loadMoments()")
    P.p.wait_for_timeout(50)
    assert P.js("() => [...document.querySelectorAll('#groups .card')].filter(c => c.getAnimations().length).length") == 0
    P.close()
    for m in ("lite", "off"):
        P, _ = open_page(env, motion=m, moments=MOMENTS14)
        manual(P)
        P.js("() => NAV.go('party', 'key')"); P.adv(600)
        P.js("() => NAV.go('music', 'key')")
        assert P.js("() => [...document.querySelectorAll('#groups .card')].filter(c => c.getAnimations().length).length") == 0, m
        P.close()


# ---------------- 7. off：没有任何 > 0ms 的 transition / animation ----------------
SCAN = """() => { const ms = v => Math.max(0, ...String(v).split(',').map(x => { x = x.trim(); return x.endsWith('ms') ? parseFloat(x) : parseFloat(x) * 1000; }).filter(isFinite));
  const bad = [];
  for (const a of document.getAnimations()) { const t = a.effect && a.effect.getComputedTiming ? a.effect.getComputedTiming() : null, tg = a.effect && a.effect.target;
    if (t && (t.duration > 0 || t.delay > 0)) bad.push('anim:' + (a.animationName || a.transitionProperty || 'waapi') + '@' + (tg && (tg.id || tg.className && (tg.className.baseVal ?? tg.className))) + ':' + t.duration); }
  for (const e of document.querySelectorAll('*')) for (const ps of [null, '::before', '::after']) {
    const cs = getComputedStyle(e, ps);
    if (ms(cs.transitionDuration) > 0 || ms(cs.transitionDelay) > 0) bad.push('tr:' + (e.id || e.className.baseVal || e.className || e.tagName) + (ps || '') + ':' + cs.transitionDuration);
    if (cs.animationName !== 'none' && (ms(cs.animationDuration) > 0 || ms(cs.animationDelay) > 0)) bad.push('an:' + (e.id || e.className.baseVal || e.className || e.tagName) + (ps || '') + ':' + cs.animationName + ' ' + cs.animationDuration);
  }
  return [...new Set(bad)]; }"""


def actions(P, st):
    """切页（键盘 / 点击）、针织成就进出、换场景、同场景换歌、暂停 / 继续。"""
    P.js("() => NAV.go('party', 'key')"); P.adv(64)
    P.js("() => NAV.go('music', 'click')"); P.adv(64)
    P.js("() => SW.open()"); P.adv(64)
    P.js("() => SW.close()"); P.adv(64)
    st["data"].update(playing="dragon", track="Song 1")
    P.js(FEED_RT, st["data"]); P.adv(64)
    st["data"].update(track="Song 2")
    P.js(FEED_RT, st["data"]); P.adv(64)


def test_off_has_no_motion_at_all(env):
    st = playing()
    P, _ = open_page(env, motion="off", state=st)
    manual(P); own(P)
    assert P.js(SCAN) == []
    P.js("() => NAV.go('party', 'key')")
    assert P.js(SCAN) == []
    P.js("() => NAV.go('music', 'click')")
    assert P.js(SCAN) == []
    P.js("() => SW.open()")
    assert P.js(SCAN) == []
    P.js("() => SW.close()")
    st["data"].update(playing="dragon", track="Song 1")
    P.js(FEED_RT, st["data"])
    assert P.js(SCAN) == []
    st["data"].update(track="Song 2")
    P.js(FEED_RT, st["data"])
    assert P.js(SCAN) == []
    assert P.js("() => NAV.busy()") is False
    P.close()


# ---------------- 8. lite：没有位移类动画 ----------------
LITE_SCAN = """() => { const bad = [], MOVE = /^(transform|translate|scale|rotate|clipPath|offsetPath|offsetDistance|left|top|right|bottom|width|height|margin|inset)/;
  for (const a of document.getAnimations()) {
    const t = a.effect.getComputedTiming(), tg = a.effect.target, name = a.animationName || a.transitionProperty || 'waapi';
    if (!(t.duration > 1)) continue;
    const props = a.transitionProperty ? [a.transitionProperty] : a.effect.getKeyframes ? [...new Set(a.effect.getKeyframes().flatMap(k => Object.keys(k).filter(x => !['offset', 'computedOffset', 'easing', 'composite'].includes(x))))] : [];
    const mv = props.filter(p => MOVE.test(p.replace(/-([a-z])/g, (_, c) => c.toUpperCase())));
    if (mv.length) bad.push(name + '@' + (tg && (tg.id || tg.className && (tg.className.baseVal ?? tg.className))) + ':' + mv.join('/'));
  }
  const OK = new Set(['opacity', 'color', 'background-color', 'border-color', 'outline-color', 'fill', 'stroke', 'visibility', 'none', 'text-decoration-color',
                      'border-top-color', 'border-right-color', 'border-bottom-color', 'border-left-color', 'stroke-opacity', 'fill-opacity']);
  for (const e of document.querySelectorAll('*')) for (const ps of [null, '::before', '::after']) {
    const cs = getComputedStyle(e, ps);
    if (cs.transitionDuration.split(',').every(x => parseFloat(x) === 0)) continue;
    const p = cs.transitionProperty.split(',').map(x => x.trim()).filter(x => !OK.has(x));
    if (p.length) bad.push('tr:' + (e.id || e.className.baseVal || e.className || e.tagName) + (ps || '') + ':' + p.join('/'));
  }
  return [...new Set(bad)]; }"""
# 逐帧看这些元素在屏幕上的位置（看得见的时候）：lite 下整段过渡里不能变（屏在轨道上的换位发生在看不见的时候，不算位移）
TF = """() => Object.fromEntries(['#scr-music', '#scr-party', '#sw', '#mstrip .ms-title', '#mstrip .ms-ghost', '#mstrip .ms-in', '#card-dragon', '#card-lobby',
  '#mstrip .ms-seg:last-child', '#mstrip .ms-seg:last-child .ms-br', '.hdr-ink'].map(s => { const e = document.querySelector(s); if (!e) return [s, null];
  const cs = getComputedStyle(e), r = e.getBoundingClientRect(), sr = document.querySelector('#screens').getBoundingClientRect();
  const vis = cs.visibility !== 'hidden' && cs.display !== 'none' && +cs.opacity > 0 && r.right > sr.left + 1 && r.left < sr.right - 1;
  return [s, vis ? [Math.round(r.left * 10) / 10, Math.round(r.top * 10) / 10, cs.transform] : null]; }))"""


def test_lite_has_no_movement(env):
    st = playing(game=True)
    P, _ = open_page(env, motion="lite", state=st)
    manual(P); own(P)
    steps = [("() => NAV.go('party', 'key')", None), ("() => NAV.go('music', 'click')", None), ("() => SW.open()", None), ("() => SW.close()", None),
             (FEED_RT, dict(st["data"], playing="dragon", track="Song 1")), (FEED_RT, dict(st["data"], playing="dragon", track="Song 2"))]
    for code, arg in steps:
        if arg:
            st["data"].update(arg)
        P.js(code, arg)
        P.js(PAUSE_ALL)
        seen = {}
        for _ in range(20):
            assert P.js(LITE_SCAN) == [], code
            for k, v in P.js(TF).items():
                if v is not None:
                    seen.setdefault(k, set()).add(tuple(v))
            P.adv(16, 16)
        moved = {k: v for k, v in seen.items() if len(v) > 1}
        assert not moved, (code, moved)
        P.adv(1200)
    assert P.errs == []
    P.close()


# ---------------- 9. 空闲 3 秒零循环（SKILL §3.5 / F.3） ----------------
@pytest.mark.parametrize("motion", ["full", "lite"])
def test_idle_after_all_transitions_is_quiet(env, motion):
    st = playing(game=True)
    P, _ = open_page(env, motion=motion, state=st)
    P.js("() => NAV.go('party', 'key')"); P.p.wait_for_timeout(500)
    P.js("() => NAV.go('music', 'click')"); P.p.wait_for_timeout(500)
    P.js("() => SW.open()"); P.p.wait_for_timeout(500)
    P.js("() => SW.close()"); P.p.wait_for_timeout(500)
    st["data"].update(playing="dragon", track="Song 1"); P.p.wait_for_timeout(1500)
    # 放歌时：没有 iterations = Infinity 的动画（呼吸、进度线、音浪都不是 CSS 循环）
    assert P.js("() => document.getAnimations().filter(a => a.effect.getTiming().iterations === Infinity).length") == 0
    st["data"].update(paused=True)
    assert I.idle(P, 3200) == I.QUIET          # 按共享时钟等够 3.2s（见 test_idle_f3.idle）
    st["data"].update(paused=False, playing="")
    P.p.wait_for_timeout(3400)
    assert P.js(I.IDLE) == I.QUIET
    P.close()


def test_hidden_window_stops_lite_loop(env):
    """lite 的 12fps 也是同一个门：窗口隐藏 → 不再排 rAF、不再画。"""
    st = playing()
    P, _ = open_page(env, motion="lite", state=st)
    P.p.wait_for_timeout(300)
    a = P.js("() => MUSIC._WV.draws")
    P.p.wait_for_timeout(500)
    assert P.js("() => MUSIC._WV.draws") > a
    P.js("() => { Object.defineProperty(document, 'hidden', {configurable: true, get: () => true}); document.dispatchEvent(new Event('visibilitychange')); }")
    P.p.wait_for_timeout(200)
    b = P.js("() => MUSIC._WV.draws")
    P.p.wait_for_timeout(500)
    assert P.js("() => MUSIC._WV.draws") == b
    P.close()


# ================= PM 裁定（RULING-prC）补的用例 =================
# ---------------- A. 连线不压字：最坏情况（第一列 / 最下面一行 / 被点的卡一半滚出视口）× 1440、1920 ----------------
# 路径上每 2px 取一个点（线宽 1.5，取半宽 + 1px 余量），不得落进任何文字（Range 量出来的字形框）或按钮的矩形；
# 文字范围：卡片区全部卡片（含被点的卡自己）、分组标题、右栏主角条。路径也不得跑出卡片区可视范围 / 右栏（不压顶栏、底栏）。
CROSS = """() => { const path = document.querySelector('.mo-layer .ms-link .ms-link-path'); if (!path) return {none: true};
  const rects = [], add = (r, what) => { if (r.width > 0 && r.height > 0) rects.push([r.left - 1.75, r.top - 1.75, r.right + 1.75, r.bottom + 1.75, what]); };
  for (const root of [document.querySelector('#groups'), document.querySelector('#mstrip')]) {
    const tw = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let n = tw.nextNode(); n; n = tw.nextNode()) { if (!n.textContent.trim()) continue; const e = n.parentElement;
      if (!e.getClientRects().length || getComputedStyle(e).visibility === 'hidden' || e.closest('.ms-ghost')) continue;
      const r = document.createRange(); r.selectNodeContents(n); for (const q of r.getClientRects()) add(q, n.textContent.trim().slice(0, 12)); }
    for (const b of root.querySelectorAll('button, [role=button], input')) if (b.getClientRects().length) add(b.getBoundingClientRect(), 'btn:' + (b.className || b.tagName)); }
  const box = document.querySelector('#groups').getBoundingClientRect(), rail = document.querySelector('#rail').getBoundingClientRect();
  const L = path.getTotalLength(), hit = [], out = [];
  for (let s = 0; s <= L; s += 2) { const p = path.getPointAtLength(s);
    for (const [a, b, c, d, w] of rects) if (p.x > a && p.x < c && p.y > b && p.y < d) hit.push([Math.round(p.x), Math.round(p.y), w]);
    const inBox = p.x >= box.left && p.x <= box.right + 1 && p.y >= box.top && p.y <= box.bottom, inRail = p.x >= rail.left - 1 && p.x <= rail.right && p.y >= rail.top && p.y <= rail.bottom;
    if (!inBox && !inRail) out.push([Math.round(p.x), Math.round(p.y)]); }
  return {hit: hit.slice(0, 5), out: out.slice(0, 5), n: rects.length, len: L}; }"""
# 把卡片区滚到指定样子，返回 [被点的卡, 可见比例]。half_*：按 DOM 顺序找第一张"右边同一行还有卡"、并且滚得到"中线正好压在可视区上 / 下沿"的卡
SCROLL = """([id, how]) => { const g = document.querySelector('#groups'), max = g.scrollHeight - g.clientHeight, cards = [...g.querySelectorAll('.card')];
  const vis = c => { const r = c.getBoundingClientRect(), b = g.getBoundingClientRect(); return Math.max(0, Math.min(r.bottom, b.bottom) - Math.max(r.top, b.top)) / r.height; };
  if (how === 'bottom') g.scrollTop = max;
  if (how.startsWith('half')) {
    g.scrollTop = 0; const b = g.getBoundingClientRect();
    const need = c => { const r = c.getBoundingClientRect(); return how === 'half_bottom' ? r.top + r.height / 2 - b.bottom : r.top + r.height / 2 - b.top; };
    const right = c => cards.some(d => d !== c && Math.abs(d.getBoundingClientRect().top - c.getBoundingClientRect().top) < 1 && d.getBoundingClientRect().left > c.getBoundingClientRect().left);
    const c = cards.find(c => c.id !== 'card-lobby' && right(c) && need(c) >= 0 && need(c) <= max);
    if (!c) return [null, 0];
    id = c.id.slice(5); g.scrollTop = need(c);
  }
  return [id, vis(document.querySelector('#card-' + id))]; }"""
# 22 张（团战时刻里多 8 张自定义场景）：1920×1080 下 14 张卡只能滚 87px，滚不出"半张卡"，最坏情况用这一份
MOMENTS22 = copy.deepcopy(MOMENTS14)
MOMENTS22["data"][2]["items"] += [dict(MOMENTS22["data"][2]["items"][0], id=f"custom_{i}") for i in range(1, 9)]
WORST = [  # (名字, 被点的卡, 怎么滚, 可见比例范围)
    ("first_col", "first_blood", "none", (.99, 1.01)),       # 第一列、右边有整行卡
    ("bottom_row", "victory", "bottom", (.99, 1.01)),          # 最下面一行的第一列（滚到底）
    ("half_bottom", None, "half_bottom", (.45, .55)),          # 一半滚出下沿
    ("half_top", None, "half_top", (.45, .55)),                # 一半滚出上沿
]


@pytest.mark.parametrize("wh", [(1440, 900), (1920, 1080)], ids=["1440", "1920"])
@pytest.mark.parametrize("case", WORST, ids=[c[0] for c in WORST])
def test_link_never_crosses_text(env, wh, case):
    name, target, how, vis = case
    st = playing("lobby", game=True)
    P, _ = open_page(env, w=wh[0], h=wh[1], motion="full", state=st, moments=MOMENTS22)
    manual(P); own(P)
    target, k = P.js(SCROLL, [target, how])
    assert target and vis[0] <= k <= vis[1], (name, target, k)
    change(P, st, playing=target, track="Song 1")
    D = P.js("() => MO.D.anticip + MO.D.linkReveal + MO.D.fast")
    P.adv(D)
    r = P.js(CROSS)
    assert not r.get("none"), (name, "没画线")
    assert r["n"] > 40 and r["len"] > 100, r
    assert r["hit"] == [] and r["out"] == [], (name, wh, r)
    assert P.js(LINK)["card"] == "card-" + target
    P.close()


# ---------------- B. 因果：连线出发的卡 = 当前高亮的卡；旧卡高亮 / 进度线先退，新卡同时亮起，然后连线，最后歌名揭开 ----------------
CAUSE = """([old, nu]) => { const o = document.querySelector('#card-' + old), n = document.querySelector('#card-' + nu), g = document.querySelector('.mo-layer .ms-link');
  const t = document.querySelector('#mstrip .ms-title'), act = [...document.querySelectorAll('#groups .card.active')].map(c => c.id);
  const path = g && g.querySelector('.ms-link-path'), p0 = path ? path.getPointAtLength(0) : null, src = p0 ? [...document.querySelectorAll('#groups .card')].find(c => {
    const r = c.getBoundingClientRect(); return Math.abs(p0.x - r.right) < 1 && p0.y > r.top && p0.y < r.bottom; }) : null;
  return {act, linkOp: g ? +g.getAttribute('opacity') : 0, src: src ? src.id : null, data: g ? g.dataset.card : null,
          oldProg: +getComputedStyle(o.querySelector('.prog')).opacity, oldShadow: getComputedStyle(o).boxShadow, newProg: +getComputedStyle(n.querySelector('.prog')).opacity,
          title: +getComputedStyle(t).opacity}; }"""


@pytest.mark.parametrize("feed", ["poll_order", "music_only"])
def test_link_source_is_highlighted_card_frame_by_frame(env, feed):
    """poll_order = 和 index.html 轮询同序（先 markActive 再 MUSIC.onState）；music_only = 只喂 MUSIC.onState（之前截图里的情形）：两种都必须对。"""
    st = playing("dragon", game=True)
    P, _ = open_page(env, w=1920, h=1080, motion="full", state=st, moments=MOMENTS14)
    manual(P); own(P)
    P.p.wait_for_function("() => document.querySelector('#card-dragon').classList.contains('active')")
    if feed == "poll_order":
        st["data"].update(playing="baron", track="Baron Theme")
        P.js("(d) => { playing = d.playing; markActive(); window.__os(d); document.getAnimations().forEach(a => a.pause()); }", st["data"])
    else:
        change(P, st, playing="baron", track="Baron Theme")
    D = P.js("() => ({ant: MO.D.anticip, bar: MO.D.exitBar, td: MO.D.enterTitleDelay, link: MO.D.link})")
    fr = [P.js(CAUSE, ["dragon", "baron"])]
    for _ in range((D["ant"] + D["link"]) // 16):
        P.adv(16, 16)
        fr.append(P.js(CAUSE, ["dragon", "baron"]))
    for i, f in enumerate(fr):
        assert f["act"] == ["card-baron"], (i * 16, f)                       # 第 0 帧起：只有新卡高亮
        if f["linkOp"] > 0:
            assert f["src"] == "card-baron" == f["data"], (i * 16, f)       # 每一帧：线从当前高亮的卡出发
    t_link = next(i for i, f in enumerate(fr) if f["linkOp"] > 0) * 16
    t_title = next(i for i, f in enumerate(fr) if f["title"] > .05) * 16
    t_old = next(i for i, f in enumerate(fr) if f["oldProg"] == 0 and f["oldShadow"] == "none") * 16
    assert fr[0]["oldProg"] > .8 and fr[1]["oldProg"] < fr[0]["oldProg"]     # 旧卡进度线第 0 帧起就在退
    assert t_old <= D["bar"] + 16, t_old                                     # 旧卡高亮 / 进度线 --d-exit-bar 内退完
    assert D["ant"] <= t_link < t_title, (t_link, t_title)                   # 高亮先换 → 连线 → 歌名
    assert t_old <= t_title, (t_old, t_title)
    assert fr[t_link // 16]["oldProg"] < fr[0]["oldProg"]
    assert max(f["newProg"] for f in fr) > .8
    P.close()


# ---------------- C. 事件触发 / 窗口不可见 / 1 秒内连换三次 ----------------
HIDE = "(on) => { Object.defineProperty(document, 'hidden', {configurable: true, get: () => on}); document.dispatchEvent(new Event('visibilitychange')); }"


def test_event_scene_change_has_link_and_title_handoff(env):
    """游戏里的换场景是事件（后端状态变了，index.html 轮询拿到），不是点击：同样有连线和歌名交接。真实轮询，不手动喂。"""
    st = playing("rift", game=True, track="Rift Song")
    P, _ = open_page(env, w=1440, h=900, motion="full", state=st, moments=MOMENTS14)
    P.p.wait_for_timeout(300)
    st["data"].update(playing="first_blood", track="First Blood Song")
    P.p.wait_for_function("() => document.querySelector('.mo-layer .ms-link')", timeout=3000)
    r = P.js("() => ({card: document.querySelector('.mo-layer .ms-link').dataset.card, act: [...document.querySelectorAll('#groups .card.active')].map(c => c.id),"
             " ghost: (document.querySelector('#mstrip .ms-ghost') || {}).textContent, title: document.querySelector('#mstrip .ms-title').textContent})")
    assert r == {"card": "card-first_blood", "act": ["card-first_blood"], "ghost": "Rift Song", "title": "First Blood Song"}, r
    P.p.wait_for_function("() => document.querySelectorAll('.ms-link, .ms-ghost').length === 0 && !MUSIC._S.job", timeout=5000)
    P.close()


def test_hidden_window_queues_nothing_and_returns_to_end_state(env):
    st = playing("rift", game=True, track="Rift Song")
    P, _ = open_page(env, w=1440, h=900, motion="full", state=st, moments=MOMENTS14)
    P.p.wait_for_timeout(300)
    # ① 换场景进行到一半时窗口藏起来：直接到终态（线、旧歌名拿掉）
    st["data"].update(playing="dragon", track="Dragon Song")
    P.p.wait_for_function("() => document.querySelector('.mo-layer .ms-link')", timeout=3000)
    P.js(HIDE, True)
    assert P.js("() => [document.querySelectorAll('.ms-link, .ms-ghost').length, MUSIC._S.job]") == [0, None]
    # ② 藏着的时候连来两次换场景：不排任何动画 / 过渡 / 时钟任务（共享时钟藏着时不走：①留下的两个已作废的订阅回来第一帧就退订，不算新排的）
    mo0 = P.js("() => MO.activeCount()")
    st["data"].update(playing="baron", track="Baron Song")
    P.p.wait_for_function("() => document.querySelector('#mstrip .ms-title').textContent === 'Baron Song'", timeout=3000)
    st["data"].update(playing="herald", track="Herald Song")
    P.p.wait_for_function("() => document.querySelector('#mstrip .ms-title').textContent === 'Herald Song'"
                          " && document.querySelector('#card-herald').classList.contains('active')", timeout=3000)
    r = P.js("() => ({anims: document.getAnimations().length, nodes: document.querySelectorAll('.ms-link, .ms-ghost').length, mo: MO.activeCount(), job: MUSIC._S.job,"
             " title: document.querySelector('#mstrip .ms-title').textContent, act: [...document.querySelectorAll('#groups .card.active')].map(c => c.id)})")
    assert r == {"anims": 0, "nodes": 0, "mo": mo0, "job": None, "title": "Herald Song", "act": ["card-herald"]}, r
    # ③ 回来：直接是终态，不补播
    P.js(HIDE, False)
    P.p.wait_for_timeout(50)
    P.p.wait_for_function("() => MO.activeCount() === 0", timeout=3000)
    r = P.js("() => ({link: document.querySelectorAll('.ms-link, .ms-ghost').length, job: MUSIC._S.job, tr: document.getAnimations().filter(a => a.effect && a.effect.target && a.effect.target.closest && a.effect.target.closest('#groups, #rail')).length,"
             " op: +getComputedStyle(document.querySelector('#mstrip .ms-title')).opacity, shadow: getComputedStyle(document.querySelector('#card-dragon')).boxShadow})")
    assert r == {"link": 0, "job": None, "tr": 0, "op": 1, "shadow": "none"}, r
    P.close()


def test_three_scene_changes_within_one_second(env):
    """击杀接多杀：1 秒内三次换场景。不排队（任何时刻最多一条线、一份旧歌名），每次都从当时高亮的卡出发，最后停在正确的终态、没有残留。"""
    st = playing("rift", game=True, track="S0")
    P, _ = open_page(env, w=1920, h=1080, motion="full", state=st, moments=MOMENTS14)
    manual(P); own(P)
    P.p.wait_for_function("() => document.querySelector('#card-rift').classList.contains('active')")
    seen = []
    for i, sc in enumerate(["first_blood", "double_kill", "triple_kill"]):
        change(P, st, playing=sc, track=f"S{i + 1}")
        for _ in range(20):                                          # 320ms 后下一次
            r = P.js("() => ({links: [...document.querySelectorAll('.mo-layer .ms-link')].map(g => g.dataset.card), ghosts: document.querySelectorAll('#mstrip .ms-ghost').length,"
                     " act: [...document.querySelectorAll('#groups .card.active')].map(c => c.id)})")
            assert len(r["links"]) <= 1 and r["ghosts"] <= 1, r
            assert r["act"] == ["card-" + sc] and all(x == "card-" + sc for x in r["links"]), r
            seen += r["links"]
            P.adv(16, 16)
    assert {"card-first_blood", "card-double_kill", "card-triple_kill"} <= set(seen)
    P.adv(1500)
    r = P.js("""() => ({nodes: document.querySelectorAll('.ms-link, .ms-ghost, .ms-thread').length, job: MUSIC._S.job, title: document.querySelector('#mstrip .ms-title').textContent,
        op: +getComputedStyle(document.querySelector('#mstrip .ms-title')).opacity, act: [...document.querySelectorAll('#groups .card.active')].map(c => c.id),
        progs: [...document.querySelectorAll('#groups .card .prog')].filter(p => +getComputedStyle(p).opacity > 0).map(p => p.parentElement.id), layer: document.querySelector('.mo-layer').querySelectorAll('.ms-link, clipPath[id^=ms-link]').length})""")
    assert r == {"nodes": 0, "job": None, "title": "S3", "op": 1, "act": ["card-triple_kill"], "progs": ["card-triple_kill"], "layer": 0}, r
    P.close()


# ---------------- E. 键盘切页 500ms 内连按 5 次：能打断、不堆叠、落在正确的页 ----------------
@pytest.mark.parametrize("motion", ["full", "lite"])
def test_keyboard_five_presses_in_500ms(env, motion):
    P, _ = open_page(env, motion=motion)
    manual(P)
    keys = ["Control+ArrowRight", "Control+ArrowLeft", "Control+ArrowRight", "Control+ArrowLeft", "Control+ArrowRight"]
    for k in keys:
        P.p.keyboard.press(k)
        P.js(PAUSE_ALL)
        f = P.js(VIS)
        assert not (f["music"] > .5 and f["party"] > .5), (k, f)
        for _ in range(6):                                           # 每次之间 96ms（5 次共 < 500ms）
            P.adv(16, 16)
            f = P.js(VIS)
            assert not (f["music"] > .5 and f["party"] > .5), (k, f)  # 两屏的字从不同时清晰
            # 不堆叠：被打断的那次在下一帧就退订，共享时钟上只剩当前这一次切页
            assert P.js("() => [MO.activeCount(), NAV.busy()]") == [1, True], k
    assert P.js("() => NAV.page") == "party"
    P.adv(600)
    f = P.js(VIS)
    assert f["party"] == 1 and f["music"] == 0, f
    r = P.js("() => ({busy: NAV.busy(), mo: MO.activeCount(), st: ['#scr-music', '#scr-party'].map(s => document.querySelector(s).style.cssText.replace(/\\s/g, ''))})")
    assert r["busy"] is False and r["mo"] == 0, r
    assert all("opacity" not in s and "translate" not in s for s in r["st"]), r      # 收尾清掉行内样式
    assert P.errs == []
    P.close()


def test_keyboard_five_presses_realtime(env):
    """真实时间：500ms 内按 5 次（1、2、1、2、1），最后停在配乐页。"""
    P, _ = open_page(env, motion="full")
    for k in ["Control+2", "Control+1", "Control+2", "Control+1", "Control+2", "Control+1"][1:]:
        P.p.keyboard.press(k)
        P.p.wait_for_timeout(90)
    P.p.wait_for_function("() => !NAV.busy()", timeout=2000)
    P.p.wait_for_timeout(100)
    assert P.js("() => NAV.page") == "music"
    assert P.js(VIS) == {"music": 1, "party": 0, "sw": 0}
    P.close()


# ---------------- F. 进度线不和虚线缝、角上十字绣叠在一起 ----------------
PROG_GEO = """(id) => { const c = document.querySelector('#card-' + id), p = c.querySelector('.prog'), s = c.querySelector('.seam');
  const keep = p.style.transform; p.style.transform = 'none'; const pr = p.getBoundingClientRect().toJSON(); p.style.transform = keep;
  const sr = s.getBoundingClientRect().toJSON(), bw = parseFloat(getComputedStyle(s).borderBottomWidth);
  const xs = [...c.querySelectorAll('.xst')].flatMap(x => ['::before', '::after'].map(ps => { const r = x.getBoundingClientRect(); const cs = getComputedStyle(x, ps);
    const h = parseFloat(cs.height), w = parseFloat(cs.width), d = (h + w) / Math.SQRT2 / 2, cx = r.left + parseFloat(cs.left) + w / 2, cy = r.top + parseFloat(cs.top) + h / 2;
    return {left: cx - d, right: cx + d, top: cy - d, bottom: cy + d}; }));
  return {prog: pr, seam: sr, bw, xst: xs, card: c.getBoundingClientRect().toJSON()}; }"""


@pytest.mark.parametrize("wh", [(1440, 900), (1920, 1080)], ids=["1440", "1920"])
def test_progress_line_clear_of_seam_and_cross_stitch(env, wh):
    st = playing("dragon")
    P, _ = open_page(env, w=wh[0], h=wh[1], motion="full", state=st, moments=MOMENTS14)
    P.p.wait_for_function("() => document.querySelector('#card-dragon').classList.contains('active')")
    g = P.js(PROG_GEO, "dragon")
    pr, sr = g["prog"], g["seam"]
    assert abs(pr["bottom"] - g["card"]["bottom"]) < .5 and pr["height"] == 2
    assert pr["top"] >= sr["bottom"] + 2, g                          # 虚线缝（内缩 6px 的虚线框）最下面一条在进度线上方，至少隔 2px
    for x in g["xst"]:                                               # 十字绣两条斜线的外接框（旋转 45° 后）
        assert x["bottom"] <= pr["top"] - 2, (x, pr)
    P.close()


# ---------------- 裁定 3：系统「减弱动态效果」降到 lite → #flow 静止、音浪 12fps；手动选 lite → 两样都 12fps ----------------
COUNT = "() => { if (!window.__cl) { window.__cl = {n: 0}; const f = fx.clearRect.bind(fx); fx.clearRect = (...a) => { __cl.n++; return f(...a); }; } return [__cl.n, MUSIC._WV.draws]; }"


@pytest.mark.parametrize("src", ["system", "manual"])
def test_lite_flow_still_when_lite_comes_from_system(env, src):
    st = playing()
    P, _ = open_page(env, motion="full" if src == "system" else "lite", state=st)
    if src == "system":
        P.p.emulate_media(reduced_motion="reduce")
        P.js("() => MO.sync()")                                      # headless 的 emulate_media 不派发 change 事件；真机由 mqReduce 的 change 调同一个 MO.sync
        P.p.wait_for_function("() => document.documentElement.dataset.motion === 'lite'")
    assert P.js("() => [MO.level(), MO.liteBySystem()]") == ["lite", src == "system"]
    P.js(COUNT)
    P.p.wait_for_function("() => MUSIC._WV.draws >= (window.__w0 ??= MUSIC._WV.draws) + 3", timeout=3000)   # 先确认 12fps 已经稳定在跑，再数
    a = P.js(COUNT)
    P.p.wait_for_timeout(1000)
    b = P.js(COUNT)
    flow, wave = b[0] - a[0], b[1] - a[1]
    assert 4 <= wave <= 14, (src, wave)                              # 音浪：两种 lite 都是 12fps（下限放宽：软件合成负载高时会少几帧）
    if src == "system":
        assert flow == 0, flow                                       # 流线不动（一帧都不重画）
    else:
        assert 4 <= flow <= 14, flow
    P.close()


# ---------------- 裁定 4（B2 QA L6）：拖窗口跨过 1100，右栏 / 弹层没有残影 ----------------
GHOST = """() => { const rail = document.querySelector('#rail'), v = document.querySelector('.ms-vpop'), cs = getComputedStyle(v);
  return {tr: document.getAnimations().filter(a => a.effect && a.effect.target && rail.contains(a.effect.target) && a.playState === 'running').map(a => a.transitionProperty || a.animationName),
          vop: +cs.opacity, vvis: cs.visibility, snap: document.documentElement.classList.contains('bp-snap')}; }"""


@pytest.mark.parametrize("motion", ["full", "lite"])
def test_resize_across_1100_no_ghost(env, motion):
    st = playing(game=True)
    P, _ = open_page(env, w=1120, h=800, motion=motion, state=st)
    P.js("() => { window.__bpw = innerWidth; addEventListener('resize', () => { window.__bpw = innerWidth; }); }")   # resize 事件已派发的标记
    P.p.wait_for_timeout(300)
    for w, vop, vvis in ((1080, 0, "hidden"), (1120, 1, "visible"), (1080, 0, "hidden")):
        P.p.set_viewport_size({"width": w, "height": 800})
        # 先等断点生效（matchMedia 已经是新宽度、resize / change 事件已派发），再等一个 rAF，从这一帧起取样（reviewer 阻断 3：
        # set_viewport_size 之后马上取的第 0 帧在事件派发之前，真机上这一帧不会被画出来，抢的是测试自己的时序）
        P.p.wait_for_function("(n) => matchMedia('(max-width:1099.98px)').matches === n && window.__bpw === innerWidth", arg=w < 1100)
        P.js("() => new Promise(r => requestAnimationFrame(r))")
        fr = []
        for _ in range(8):                                           # 逐帧（rAF）看 8 帧
            fr.append(P.js(GHOST))
            P.js("() => new Promise(r => requestAnimationFrame(r))")
        for i, f in enumerate(fr):
            assert f["tr"] == [] and f["vop"] == vop and f["vvis"] == vvis, (w, i, f)
        assert not P.js(GHOST)["snap"]                               # 两帧后撤掉，之后悬停弹层照常有过渡
    P.close()


# ================= CHECK-1（reviewer 阻断 1–3 / 建议、QA 中-1 / 中-2 / 低-1）补的用例 =================
# ---------------- 阻断 1：切页被反向打断，屏幕不空白 ----------------
def vmax(f):
    return max(f["music"], f["party"])


def vsum(f):
    return f["music"] + f["party"]


@pytest.mark.parametrize("motion", ["full", "lite"])
def test_reverse_mid_switch_never_blank(env, motion):
    """去组排页途中 16–300ms 反向回配乐页：任何一帧两屏中看得最清楚的那屏不比上一帧掉超过 .3（之前目标屏先清零，整屏空白约 300ms）；
    两屏可见度之和不低于"没打断的一次切页"里的最低值 × 打断时的可见度；看得最清楚的那屏正是目标屏时，第一帧不比打断前低。两屏仍从不同时 > .5。"""
    P, _ = open_page(env, motion=motion)
    manual(P)
    P.js("() => NAV.go('party', 'key')"); P.js(PAUSE_ALL)
    base = min(vsum(f) for f in frames(P, VIS, 30))                  # 没打断的一次：两屏之和的最低值（旧屏退完、新屏刚进的那一刻）
    assert base > .2, base
    P.adv(600)
    for d in (16, 48, 80, 96, 112, 128, 200, 300):
        P.js("() => NAV.go('music', 'key')"); P.js(PAUSE_ALL)
        for _ in range(d // 16):
            P.adv(16, 16)
        pre = P.js(VIS)
        P.js("() => NAV.go('party', 'key')"); P.js(PAUSE_ALL)
        fr = [pre] + frames(P, VIS, 32)
        for i, (a, b) in enumerate(zip(fr, fr[1:])):
            assert vmax(a) - vmax(b) <= .3, (motion, d, i * 16, a, b)
        assert min(vsum(f) for f in fr) >= base * vmax(pre) - .02, (motion, d, pre, [round(vsum(f), 2) for f in fr])
        if pre["party"] >= pre["music"]:
            assert fr[1]["party"] >= pre["party"] - .01, (motion, d, pre, fr[1])
        assert not [f for f in fr if f["music"] > .5 and f["party"] > .5], (motion, d)
        assert fr[-1]["party"] == 1 and fr[-1]["music"] == 0, (motion, d, fr[-1])
        assert not P.js("() => NAV.busy()")
    assert P.errs == []
    P.close()


def test_keyboard_five_presses_never_blank(env):
    """裁定 E 的连按（每 96ms 反向一次）同样不许空白：逐帧最清楚的那屏不掉超过 .3，任何一帧都不是两屏全空。"""
    for motion in ("full", "lite"):
        P, _ = open_page(env, motion=motion)
        manual(P)
        fr = []
        for to in ["party", "music", "party", "music", "party"]:
            P.js("(to) => NAV.go(to, 'key')", to); P.js(PAUSE_ALL)
            fr.append(P.js(VIS))
            for _ in range(6):
                P.adv(16, 16)
                fr.append(P.js(VIS))
        for i, (a, b) in enumerate(zip(fr, fr[1:])):
            assert vmax(a) - vmax(b) <= .3, (motion, i, a, b)
        assert min(vsum(f) for f in fr) > .25, (motion, [round(vsum(f), 2) for f in fr])
        P.close()


# ---------------- QA 中-1：切页途中改窗口宽度，旧屏不横移 ----------------
SCR_X = """() => { const sr = document.querySelector('#screens').getBoundingClientRect();
  return Object.fromEntries(['music', 'party'].map(p => { const e = document.querySelector('#scr-' + p), cs = getComputedStyle(e), r = e.getBoundingClientRect();
    return [p, {dx: r.left - sr.left, w: r.width, sw: sr.width, op: cs.visibility === 'hidden' ? 0 : +cs.opacity}]; })); }"""


@pytest.mark.parametrize("motion", ["full", "lite"])
@pytest.mark.parametrize("w2", [1100, 1920])
def test_resize_mid_switch_old_screen_stays_put(env, motion, w2):
    """1440 宽去组排页，退场途中（48ms）改宽度：看得见的屏左缘一直在 #screens 左缘附近（最多差进出场自己的 10 / 16px 位移），不整屏横移"""
    P, _ = open_page(env, motion=motion)
    manual(P)
    P.js("() => NAV.go('party', 'key')"); P.js(PAUSE_ALL)
    P.adv(48, 16)
    P.p.set_viewport_size({"width": w2, "height": 900})
    P.p.wait_for_function("(w) => innerWidth === w", arg=w2)
    for i in range(24):
        r = P.js(SCR_X)
        for p, v in r.items():
            if v["op"] > .02 and -v["w"] + 1 < v["dx"] < v["sw"] - 1:      # 看得见（在 #screens 视口里）的屏
                assert abs(v["dx"]) <= 16.5 and abs(v["w"] - v["sw"]) < 1, (motion, w2, i * 16 + 48, p, r)
        P.adv(16, 16)
    P.adv(600)
    assert P.js(VIS)["party"] == 1
    P.close()


# ---------------- QA 中-2：切回配乐页的同时换场景：不画线，歌名照常交接 ----------------
@pytest.mark.parametrize("delay", [0, 48, 96, 200])
def test_scene_change_during_page_switch_no_link(env, delay):
    st = playing("rift", game=True, track="S0")
    P, _ = open_page(env, w=1440, h=900, motion="full", state=st, moments=MOMENTS14)
    manual(P); own(P)
    P.js("() => NAV.go('party', 'click')"); P.adv(1000)               # 第一次点击是剪刀档：先用掉
    P.js("() => NAV.go('music', 'key')"); P.js(PAUSE_ALL)
    for _ in range(delay // 16):
        P.adv(16, 16)
    assert P.js("() => NAV.busy()")
    change(P, st, playing="first_blood", track="S1")
    r = P.js("() => ({ghost: (document.querySelector('#mstrip .ms-ghost') || {}).textContent, title: document.querySelector('#mstrip .ms-title').textContent, job: !!MUSIC._S.job})")
    assert r == {"ghost": "S0", "title": "S1", "job": True}, r          # 歌名照常先退后揭开
    for _ in range(80):
        assert P.js(LINK) is None, (delay, "切页进行中画了线")
        P.adv(16, 16)
    assert not P.js("() => NAV.busy()") and P.js("() => document.querySelectorAll('.ms-link, .ms-ghost').length") == 0
    P.close()


# ---------------- QA 低-1：连线横走时离别的卡至少半个行距（不贴着卡片上沿描边） ----------------
NEAR = """() => { const p = document.querySelector('.mo-layer .ms-link .ms-link-path'); if (!p) return null; const L = p.getTotalLength();
  const cards = [...document.querySelectorAll('#groups .card:not(.active)')].map(c => [c.id, c.getBoundingClientRect()]);
  let best = [1e9, null]; for (let s = 0; s <= L; s += 1) { const q = p.getPointAtLength(s);
    for (const [id, r] of cards) { const d = Math.hypot(Math.max(r.left - q.x, 0, q.x - r.right), Math.max(r.top - q.y, 0, q.y - r.bottom)); if (d < best[0]) best = [d, id, Math.round(q.x), Math.round(q.y)]; } }
  return {d: best[0], at: best.slice(1), gap: parseFloat(getComputedStyle(document.querySelector('#groups .cards')).rowGap)}; }"""


@pytest.mark.parametrize("wh", [(1440, 900), (1920, 1080)], ids=["1440", "1920"])
@pytest.mark.parametrize("target", ["first_blood", "dragon", "double_kill", "rift"])
def test_link_keeps_half_row_gap_from_other_cards(env, wh, target):
    st = playing("lobby", game=True)
    P, _ = open_page(env, w=wh[0], h=wh[1], motion="full", state=st, moments=MOMENTS22)
    manual(P); own(P)
    change(P, st, playing=target, track="Song 1")
    P.adv(P.js("() => MO.D.anticip + MO.D.linkReveal + MO.D.fast"))
    r = P.js(NEAR)
    assert r is not None, (target, "没画线")
    assert r["d"] >= r["gap"] / 2 - .5, (target, wh, r)
    assert P.js(CROSS)["hit"] == []
    P.close()


# ---------------- reviewer 建议 3：连按切页，卡片入场动画不叠 ----------------
def test_card_intro_not_stacked_on_rapid_switches(env):
    P, _ = open_page(env, motion="full", moments=MOMENTS14)
    manual(P)
    for _ in range(3):
        P.js("() => NAV.go('party', 'key')"); P.adv(48, 16)
        P.js("() => NAV.go('music', 'key')"); P.adv(48, 16)
    n = P.js("() => [...document.querySelectorAll('#groups .card')].map(c => c.getAnimations().filter(a => a.playState !== 'finished').length)")
    assert max(n) == 1, n
    P.adv(1500)
    assert P.js("() => [...document.querySelectorAll('#groups .card')].filter(c => c.getAnimations().length).length") == 0
    P.close()


# ---------------- reviewer 建议 5：1100–1440 也画线；没有空隙 / 卡不在可视范围就不画，歌名照常交接 ----------------
@pytest.mark.parametrize("w", [1100, 1180, 1280, 1360])
def test_link_between_1100_and_1440(env, w):
    st = playing("lobby", game=True)
    P, _ = open_page(env, w=w, h=900, motion="full", state=st, moments=MOMENTS22)
    manual(P); own(P)
    for target in ("first_blood", "dragon"):
        change(P, st, playing=target, track="T " + target)
        P.adv(P.js("() => MO.D.anticip + MO.D.linkReveal + MO.D.fast"))
        r = P.js(CROSS)
        assert not r.get("none"), (w, target, "1100–1440 竖廊够宽（≥ 16px），应当画线")
        assert r["hit"] == [] and r["out"] == [], (w, target, r)
        P.adv(1500)
    # 被点的卡在卡片区可视范围外（滚到顶时最下面一行）：不画线，歌名照常先退后揭开
    P.js("() => { document.querySelector('#groups').scrollTop = 0; }")
    vis = P.js("() => { const r = document.querySelector('#card-victory').getBoundingClientRect(), b = document.querySelector('#groups').getBoundingClientRect(); return r.top < b.bottom - 8; }")
    if not vis:
        change(P, st, playing="victory", track="T victory")
        r = P.js("() => ({ghost: (document.querySelector('#mstrip .ms-ghost') || {}).textContent, job: !!MUSIC._S.job})")
        assert P.js(LINK) is None and r == {"ghost": "T dragon", "job": True}, r
    P.close()
