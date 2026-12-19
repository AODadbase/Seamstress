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
    fr = [dict(f, sw=f["sw"]) for f in fr]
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
    manual(P); P.js(OWN)
    for n in range(1, 3):                               # 连换两次（第二次时上一次已经走完）
        st["data"].update(track=f"Song {n}", **({"playing": ["matchmaking", "lobby"][n - 1]} if kind == "scene" else {}))
        P.js(FEED, st["data"])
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


@pytest.mark.parametrize("motion", ["full", "lite", "off"])
def test_card_progress_line_transform_only(env, motion):
    st = playing()
    P, _ = open_page(env, motion=motion, state=st)
    P.p.wait_for_function("() => document.querySelector('#card-lobby').classList.contains('active')")
    P.p.wait_for_timeout(400)
    r = P.js(PROG)
    assert r["active"] and r["op"] > .8 and r["h"] == 2, r
    assert abs(r["sx"] - 40 / 200) < .02, r                             # pos / dur
    assert r["inline"].startswith("transform: scaleX(") and r["inline"].count(":") == 1, r     # 只写 transform
    assert "transform" not in r["tp"] and "all" not in r["tp"], r       # 没有 transform 过渡（不插值布局，不追帧）
    others = P.js("() => [...document.querySelectorAll('.card:not(#card-lobby) .prog')].map(p => +getComputedStyle(p).opacity)")
    assert max(others) == 0
    st["data"].update(playing="")
    P.p.wait_for_function("() => !document.querySelector('#card-lobby').classList.contains('active')")
    P.p.wait_for_timeout(300)
    assert P.js(PROG)["op"] == 0
    P.close()


# ---------------- 4. 本局时间轴当前节点呼吸 ----------------
HOLD = "() => { const m = document.createElement('div'); m.className = 'modal on'; m.style.display = 'none'; m.id = 'hold'; document.body.append(m); }"
BR = """(t) => { MUSIC.tick(t, {energy: .5, pulse: .5, accent: '#E8C77A'}); const b = document.querySelector('#mstrip .ms-seg:last-child .ms-br');
  return {op: +b.style.opacity || 0, tf: b.style.transform, n: document.querySelectorAll('#mstrip .ms-br').length,
          shown: [...document.querySelectorAll('#mstrip .ms-seg:not(:last-child) .ms-br')].map(x => getComputedStyle(x).display)}; }"""


def game_page(env, motion, w=1440):
    st = playing("lobby", game=True)
    P, _ = open_page(env, motion=motion, state=st, w=w)
    P.js(OWN)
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


def test_breath_lite_opacity_only_and_off_never(env):
    P, _ = game_page(env, "lite")
    B = P.js("() => MO.D.breath")
    fr = [P.js(BR, B * 100 + B * k / 12) for k in range(13)]
    assert all(f["tf"] == "" for f in fr), fr                             # lite：没有缩放，只有明暗
    ops = [f["op"] for f in fr]
    assert max(ops) - min(ops) > .4 and min(ops) > 0, ops
    P.close()
    P, _ = game_page(env, "off")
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
LINK = """() => { const g = document.querySelector('.mo-layer .ms-link'); if (!g) return null; const r = g.querySelector('clipPath rect');
  return {op: +(g.getAttribute('opacity') ?? 1), w: +r.getAttribute('width'), end: +g.querySelector(':scope > rect').getAttribute('opacity'),
          d: g.querySelector('path').getAttribute('d'), dash: g.querySelector('path').getAttribute('stroke-dasharray')}; }"""


def test_link_from_card_to_rail_full(env):
    st = playing()
    P, _ = open_page(env, motion="full", state=st)
    manual(P); P.js(OWN)
    st["data"].update(playing="dragon", track="Song 1")
    P.js(FEED, st["data"])
    D = P.js("() => ({link: MO.D.link, rev: MO.D.linkReveal, fast: MO.D.fast})")
    fr = frames(P, LINK, D["link"] // 16 + 2)
    assert fr[0] and fr[0]["dash"] == "3 2.4"
    card = P.js("() => document.querySelector('#card-dragon').getBoundingClientRect().toJSON()")
    title = P.js("() => document.querySelector('#mstrip .ms-title').getBoundingClientRect().toJSON()")
    x1, y1 = [float(v) for v in fr[0]["d"][1:].split(" C")[0].split(" ")]
    assert abs(x1 - card["right"]) < 1 and abs(y1 - (card["top"] + card["height"] / 2)) < 1
    assert fr[0]["d"].endswith(f"{title['left'] - 10:.1f} {title['top'] + min(title['height'], 40) / 2:.1f}")
    live = [f for f in fr if f]
    ws = [f["w"] for f in live]
    assert all(b >= a for a, b in zip(ws, ws[1:])) and ws[0] < 5
    k = D["rev"] // 16
    assert ws[k + 1] == ws[-1] and ws[k - 2] < ws[-1]                    # --d-link-reveal 揭开
    assert live[k - 1]["end"] == 0 and live[(D["rev"] + D["fast"]) // 16 + 1]["end"] > .99   # 终点方块线到了才出现（淡入，不弹）
    assert live[int(D["link"] * .6) // 16]["op"] > .99 and live[-1]["op"] < .1
    assert fr[-1] is None                                                 # --d-link 后整条拿掉
    P.close()


@pytest.mark.parametrize("w", [1000, 1099])
def test_link_not_drawn_in_bottom_bar_layout(env, w):
    st = playing()
    P, _ = open_page(env, motion="full", state=st, w=w)
    P.js(OWN)
    st["data"].update(playing="dragon", track="Song 1")
    P.js(FEED_RT, st["data"])
    assert P.js(LINK) is None and P.js("() => !!MUSIC._S.job")         # 歌名照样先退后揭开，只是没有线
    P.close()


def test_link_lite_opacity_only_off_none(env):
    st = playing()
    P, _ = open_page(env, motion="lite", state=st)
    manual(P); P.js(OWN)
    st["data"].update(playing="dragon", track="Song 1")
    P.js(FEED, st["data"])
    fr = [f for f in frames(P, LINK, 72) if f]
    assert len({f["w"] for f in fr}) == 1                                 # 不揭开
    assert fr[0]["op"] < .2 and max(f["op"] for f in fr) == 1 and fr[-1]["op"] < .2
    P.close()
    P, _ = open_page(env, motion="off", state=st)
    P.js(OWN)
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
    manual(P); P.js(OWN)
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
    manual(P); P.js(OWN)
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
    P.p.mouse.move(2, 600)
    P.p.wait_for_timeout(3200)
    assert P.js(I.IDLE) == I.QUIET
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
