"""R-007 PR B2 第二阶段：配乐页场景卡 4 列（卡片外观和 main 一样，不 clamp 高度）、卡片光斑漂移、图鉴 / 成就网格左右对称、
未解锁图标不靠 SVG 滤镜、粉笔字只给子集全覆盖的短批注、墨白 40px 银徽章外缘。

真实 seamstress/ui/index.html，接口用桩（sw_env / codex_env，同 test_shell_b1 / test_aug_codex_page）。
"""
import io
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import codex_env as C  # noqa: E402
import sw_env as E  # noqa: E402
import test_idle_f3 as F  # noqa: E402
import test_shell_b1 as T  # noqa: E402
from ui_wait import wait_until  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")

THEMES = ["", "ink", "blue-white"]
# 新装默认 15 个场景（app.py GROUPS，单杀~四杀默认隐藏）：分组 3 / 6 / 4 / 2
GROUPS = [("client", ["lobby", "matchmaking", "champ_select"]),
          ("rift", ["rift", "first_blood", "dragon", "voidgrubs", "baron", "elder_dragon"]),
          ("fight", ["pentakill", "last_alive", "ally_wipe", "enemy_wipe"]),
          ("result", ["victory", "defeat"])]
SONGS = ["Welcome to Planet Urf", "Rise", "Legends Never Die", "Warriors", "Awaken", "Phoenix", "Take Over", "Burn It All Down",
         "GODS", "Enemy", "Bones", "Silver Scrapes", "Ignite", "Edge of Infinity", "", ""]


def moments():
    k = iter(range(100))
    return {"ok": True, "data": [{"group": g, "items": [{"id": i, "enabled": True, "local": False, "phase": "", "type": "playlist", "ref": "x",
            "label": SONGS[n % len(SONGS)], "count": 12 if SONGS[n % len(SONGS)] else 0, "tarot": None} for i in ids for n in [next(k)]]}
            for g, ids in GROUPS]}


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.terminate()


def music(env, w=1920, h=1080, motion="off", play=False, **kw):
    return T.page(env, w=w, h=h, motion=motion, play=play, moments=moments(), **kw)


GRID = """() => { const g = document.querySelector('#groups .cards'), cs = [...document.querySelectorAll('#groups .card')];
  return {cols: getComputedStyle(g).gridTemplateColumns.split(' ').length, gw: g.getBoundingClientRect().width,
          cards: cs.map(c => { const r = c.getBoundingClientRect(), b = c.querySelector('.actions .btn').getBoundingClientRect();
                               return {h: r.height, w: r.width, bb: b.bottom - r.top, clip: c.scrollHeight - c.clientHeight}; })}; }"""


# ================= 1. 场景卡：列数只看网格宽度、最多 4 列；卡片外观（含高度和间距）和 main 一样 =================
def test_scene_columns_follow_grid_width_and_never_bounce(env):
    """1590–1720 每 10px + 960–2560 粗扫：列数 = min(4, ⌊(网格宽 + 14) / 264⌋)，随窗口变宽单调不减（不会 4 → 5 → 4）。"""
    P = music(env, w=960, h=900)
    seen = []
    for w in list(range(960, 1590, 40)) + list(range(1590, 1721, 10)) + list(range(1760, 2561, 80)):
        P.p.set_viewport_size({"width": w, "height": 900})
        P.p.wait_for_timeout(30)
        g = P.js(GRID)
        assert g["cols"] == min(4, int((g["gw"] + 14) // 264)), (w, g["cols"], g["gw"])
        seen.append((w, g["cols"]))
    cols = [c for w, c in seen if w >= 1100]                              # < 1100 是 B1 的底栏布局（右栏收起，网格反而更宽），另一套
    assert cols == sorted(cols), seen
    assert all(c == 4 for w, c in seen if 1590 <= w <= 1720), seen
    assert max(cols) == 4
    P.close()


# CHECK-1 B-1：卡片外观和 main 一样（George「外观一点不动」、PM 12-19「卡片样式一点不动」）——只改列数，不压间距、不 clamp 卡高。
# main 66d35ec 实测（同一测试数据）：zh 每张卡 138px（曲目行 y = 52 / 54，试听按钮 y = 88 / 90，按名字一行的字形高低）；en 134px（52 / 88）。
# 任何视口高度下都是这组整数（同一行的卡按 grid 拉齐到同高，和 main 一样）。
MAIN_CARD = {"zh": (138, {(52, 88), (54, 90)}), "en": (134, {(52, 88)})}


@pytest.mark.parametrize("w,h,cols", [(1920, 1080, 4), (1600, 1300, 4), (1600, 900, 4), (1280, 800, 3), (960, 680, 3)])
@pytest.mark.parametrize("lang", ["zh", "en"])
def test_scene_card_height_and_spacing_same_as_main(env, w, h, cols, lang):
    P = music(env, w=w, h=h, lang=lang)
    g = P.js(GRID)
    assert g["cols"] == cols
    r = P.js("""() => [...document.querySelectorAll('#groups .card')].map(c => { const r = c.getBoundingClientRect();
        const y = s => c.querySelector(s).getBoundingClientRect().top - r.top;
        return [r.height, y('.track'), y('.actions .btn')]; })""")
    hh, ys = MAIN_CARD[lang]
    for ch, ty, by in r:
        assert ch == hh, (w, h, r[:3])                                    # 和 main 一样高，而且是整数（不是 131.9 / 121.56）
        assert (ty, by) in ys, (w, h, ty, by)                             # 曲目行、按钮行的位置也和 main 一样
    for c in g["cards"]:
        assert c["clip"] <= 0, c
    P.close()


def test_scene_card_style_same_as_main(env):
    """卡片样式不动：内边距 16/16/14、曲目行上下 12/14、不是 flex、没有 min-height；圆角、名字字号、按钮尺寸、装饰层也和原来一样。"""
    P = music(env, w=1920, h=1080)
    r = P.js("""() => { const c = document.querySelector('#groups .card'), s = getComputedStyle(c), b = c.querySelector('.actions .btn').getBoundingClientRect();
      const tk = getComputedStyle(c.querySelector('.track')), ac = getComputedStyle(c.querySelector('.actions'));
      return [s.borderTopLeftRadius, s.paddingLeft, s.paddingRight, getComputedStyle(c.querySelector('.name')).fontSize === getComputedStyle(document.documentElement).getPropertyValue('--fs-2xl').trim(),
              Math.round(b.height), [...c.children].slice(0, 5).map(e => e.className),
              [s.paddingTop, s.paddingBottom, s.display, s.minHeight, tk.marginTop, tk.marginBottom, ac.marginTop]]; }""")
    assert r[:3] == ["14px", "16px", "16px"] and r[3] and r[4] == 34, r
    assert r[5] == ["glow", "lace", "seam", "xst a", "xst b"], r
    assert r[6] == ["16px", "14px", "block", "auto", "12px", "14px", "0px"], r
    P.close()


def test_scene_card_css_has_no_height_clamp():
    """源码守卫：B2 只加列数那一条；#groups .card 不再有 clamp / cqh / min-height / flex（防止有人把 clamp 方案加回来）。"""
    import re
    src = open(os.path.join(E.ROOT, "seamstress", "ui", "index.html"), encoding="utf-8").read()
    rules = re.findall(r"#groups \.card(?![\w-])[^{]*\{[^}]*\}", src)
    assert rules == [], rules
    assert "13.9cqh" not in src and "clamp(92px" not in src


def test_scene_card_click_preview_and_open_unchanged(env):
    """单击「试听」= 试听（不打开选歌面板）；单击卡片 = 打开选歌面板（双击在面板里用）。"""
    P = music(env, w=1600, h=900, test={"ok": True, "data": None})
    P.p.click("#card-lobby .actions .btn.fill")
    wait_until(P.p, lambda: [a for n, a in P.calls if n == "test"])
    assert [a for n, a in P.calls if n == "test"] == [{"id": "lobby"}]
    assert P.js("() => target") is None
    P.p.click("#card-dragon .track")
    P.p.wait_for_function("() => target === 'dragon'")
    P.close()


# ================= 2. 光斑漂移：有人在用时慢慢漂，空闲 / 看不见 / off 就停 =================
POS = "() => [...document.querySelectorAll('#groups .card .glow')].map(g => g.style.translate || '')"
AMB = "() => [MUSIC._AMB.seen.size, MO.activeCount(), MO.rafLive()]"


def _xy(v):
    if not v:
        return (0.0, 0.0)
    p = [float(x[:-2]) for x in v.split()]
    return (p[0], p[1] if len(p) > 1 else 0.0)


def manual(env, motion, **kw):
    P = music(env, motion=motion, **kw)
    P.js("() => { window.__moManual = true; }")
    return P


def test_glow_drift_full_starts_at_rest_and_moves_slowly(env):
    P = manual(env, "full")
    assert all(abs(x) < .3 and abs(y) < .3 for x, y in map(_xy, P.js(POS)))   # 卡片画出来 = 业务事件，刚开始漂，还在原位
    P.p.mouse.move(200, 300)
    P.adv(16)
    first = [_xy(v) for v in P.js(POS)]
    assert all(abs(x) < .3 and abs(y) < .3 for x, y in first), first     # 起步不跳
    P.adv(1000)
    a = [_xy(v) for v in P.js(POS)]
    assert sum(1 for p in a if p != (0.0, 0.0)) >= 10                   # 视口里的卡都在动
    P.p.mouse.move(210, 300)
    P.adv(1000)
    b = [_xy(v) for v in P.js(POS)]
    step = max(((bx - ax) ** 2 + (by - ay) ** 2) ** .5 for (ax, ay), (bx, by) in zip(a, b))
    assert 0 < step <= 7.5, step                                         # 缓慢：每秒 ≤ 2π·7 / 9.6 ≈ 4.6px（两轴合成）
    assert all(abs(x) <= 14 and abs(y) <= 8 for x, y in b)
    P.close()


def test_glow_drift_stops_when_idle(env):
    P = manual(env, "full")
    P.p.mouse.move(200, 300)
    P.adv(1000)
    assert P.js(AMB)[1] == 1
    P.adv(2100)
    near_end = P.js(POS)
    assert P.js(AMB)[1] == 0                                             # 最后一次输入后 --idle-after 退订
    P.adv(500)
    assert P.js(POS) == near_end                                         # 停在原处，不跳回
    P.close()


def test_glow_drift_idle_is_quiet_in_real_time(env):
    """真实时间：full + 动过鼠标，3.2 秒后 F.3 空闲条件全部满足（running 动画 0、MO 任务 0、不排 rAF）。"""
    P = music(env, motion="full")
    P.p.mouse.move(400, 400)
    P.p.wait_for_timeout(400)
    assert P.js(AMB)[1] == 1
    assert F.idle(P) == F.QUIET
    P.close()


@pytest.mark.parametrize("start", ["lite", "full"])
def test_glow_drift_lite_is_static_like_off(env, start):
    """CHECK-1 B-2（SKILL §7：lite 只保留 opacity / 颜色）：lite 下光斑不位移、不订阅时钟；从 full 切到 lite 时已写的位置清掉。"""
    P = manual(env, start)
    P.p.mouse.move(200, 300)
    P.adv(800)
    if start == "full":
        assert any(P.js(POS))
        P.js("() => { SET.general.motion_level = 'lite'; MO.sync(); }")
        P.p.wait_for_timeout(50)
    for i in range(3):
        P.p.mouse.move(210 + i * 5, 300)
        P.adv(500)
        assert set(P.js(POS)) == {""}, P.js(POS)
        assert P.js(AMB)[1] == 0
    assert P.js("() => MUSIC._AMB.wrote") == 0
    P.close()


def test_glow_drift_off_is_static_and_zero_duration(env):
    P = manual(env, "off")
    P.p.mouse.move(200, 300)
    P.adv(1000)
    assert set(P.js(POS)) == {""} and P.js(AMB)[1] == 0
    r = P.js("""() => { const out = []; for (const e of document.querySelectorAll('#groups .card, #groups .card *')) {
        for (const pe of [null, '::before', '::after']) { const s = getComputedStyle(e, pe);
          const t = (s.transitionDuration + ',' + s.animationDuration).split(',').map(parseFloat);
          if (t.some(x => x > 0.0011)) out.push(e.className + (pe || '') + ' ' + s.transitionDuration + ' / ' + s.animationDuration); } } return out; }""")
    assert not r, r[:5]                                                  # off：没有任何 > 1ms 的过渡 / 动画
    P.close()


def test_glow_drift_off_clears_after_switching_level(env):
    P = manual(env, "full")
    P.p.mouse.move(200, 300)
    P.adv(800)
    assert any(P.js(POS))
    P.js("() => { SET.general.motion_level = 'off'; MO.sync(); }")
    P.p.wait_for_timeout(50)
    P.adv(100)
    assert set(P.js(POS)) == {""} and P.js(AMB)[1] == 0
    P.close()


def test_glow_drift_only_cards_in_view(env):
    """只有视口里的卡漂；滚到看不见的卡不写；切到组排页（配乐屏被 #screens 裁掉）后输入也不起循环。"""
    P = manual(env, "full", w=1280, h=680)
    P.p.wait_for_timeout(100)
    vis = P.js("""() => [...document.querySelectorAll('#groups .card')].map(c => { const r = c.getBoundingClientRect(), g = document.querySelector('#groups').getBoundingClientRect();
        return r.bottom > g.top && r.top < Math.min(innerHeight, g.bottom); })""")
    assert not all(vis) and any(vis)
    P.p.mouse.move(200, 300)
    P.adv(1000)
    pos = P.js(POS)
    assert all(p for p, v in zip(pos, vis) if v) and not any(p for p, v in zip(pos, vis) if not v)
    P.js("() => NAV.go('party', 'click')")
    P.js("() => { window.__moManual = false; }")
    P.p.wait_for_function("() => document.getAnimations().filter(a => a.playState === 'running').length === 0 && MUSIC._AMB.seen.size === 0", timeout=5000)
    P.js("() => { window.__moManual = true; }")
    P.p.mouse.move(300, 300)
    P.adv(200)
    assert P.js(AMB)[:2] == [0, 0]
    P.close()


def test_glow_drift_stops_when_window_hidden(env):
    P = manual(env, "full")
    P.p.mouse.move(200, 300)
    P.adv(200)
    assert P.js(AMB)[1] == 1
    P.js("() => { Object.defineProperty(document, 'hidden', {configurable: true, get: () => true}); document.dispatchEvent(new Event('visibilitychange')); }")
    P.adv(100)
    P.p.mouse.move(250, 300)
    P.adv(100)
    assert P.js(AMB)[1:] == [0, False]
    P.js("() => { Object.defineProperty(document, 'hidden', {configurable: true, get: () => false}); document.dispatchEvent(new Event('visibilitychange')); }")
    P.adv(50)
    assert P.js(AMB)[1] == 1                                             # 回来时还在"用"的窗口里：接着漂
    P.close()


def test_glow_drift_leaves_active_card_to_beat(env):
    """正在播放的卡光斑归进度 / --beat 管（music.js 原规则），漂移不写它。"""
    P = manual(env, "full")
    P.js("() => { playing = 'lobby'; markActive(); }")
    v0 = P.js("() => document.querySelector('#card-lobby .glow').style.translate")
    P.p.mouse.move(200, 300)
    P.adv(1000)
    assert P.js("() => document.querySelector('#card-lobby').classList.contains('active')")
    assert P.js("() => document.querySelector('#card-lobby .glow').style.translate") == v0
    assert P.js("() => document.querySelector('#card-dragon .glow').style.translate") != v0
    P.close()


# ---- CHECK-1 M1–M3 / review 建议 1、4：光斑不跳。每张卡自己记漂移时间和相位，重新参与时从当前位置接上 ----
MAXSTEP = .6     # 一帧（16ms）里光斑最多走多远：漂移本身 ≤ 0.1px / 帧，回位 / 缓入 ≤ 0.45px / 帧；QA 量到的跳变是 10–15px


def _track(P, sel, frames, move=None):
    """逐帧推进，记下 sel 光斑每帧的位置；move = 每隔几帧动一下指针（保持"在看"）。"""
    seq = [_xy(P.js(f"() => document.querySelector('{sel}').style.translate"))]
    for i in range(frames):
        if move and i % 20 == 0:
            P.p.mouse.move(move[0] + (i // 20) % 7, move[1])
        P.adv(16)
        seq.append(_xy(P.js(f"() => document.querySelector('{sel}').style.translate")))
    return seq


def _maxstep(seq):
    return max(((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** .5 for a, b in zip(seq, seq[1:]))


def test_glow_drift_scroll_in_no_jump(env):
    """M1：卡片在视口外时位置停住、自己的时间不走；滚进视口后从原处（原位）缓起，不会一帧跳到"全局时钟现在该在的位置"。"""
    P = manual(env, "full", w=1280, h=680)
    P.p.wait_for_timeout(100)
    last = P.js("() => [...document.querySelectorAll('#groups .card')].pop().id")
    sel = f"#{last} .glow"
    for i in range(6):
        P.p.mouse.move(300 + i, 300)
        P.adv(1000)
    assert P.js(f"() => document.querySelector('{sel}').style.translate") == ""
    P.js("() => { const s = [...document.querySelectorAll('#groups, #screens, .screen, main')].find(e => e.scrollHeight > e.clientHeight + 5 && getComputedStyle(e).overflowY != 'visible'); s.scrollTop = s.scrollHeight; }")
    P.p.wait_for_function(f"() => MUSIC._AMB.seen.has(document.getElementById('{last}'))")
    seq = _track(P, sel, 150, move=(310, 300))
    assert _maxstep(seq) <= MAXSTEP, seq[:6]
    assert seq[-1] != (0.0, 0.0)                                         # 之后照常漂
    P.close()


def test_glow_drift_redraw_keeps_position_and_phase(env):
    """M2：loadMoments 重画（新 DOM）后，光斑在原来的位置上，相位不变（按卡 id 记账，不重新编号），之后接着同一条轨迹走。"""
    P = manual(env, "full")
    for i in range(3):
        P.p.mouse.move(300 + i * 3, 330)
        P.adv(1000)
    st0 = P.js("() => MUSIC._AMB.st.get('card-dragon')")
    pre = _xy(P.js("() => document.querySelector('#card-dragon .glow').style.translate"))
    assert pre != (0.0, 0.0)
    P.js("() => loadMoments()")
    P.p.wait_for_function("() => MUSIC._AMB.seen.size > 0 && [...MUSIC._AMB.seen].every(c => c.isConnected)")
    post = _xy(P.js("() => document.querySelector('#card-dragon .glow').style.translate"))
    assert post == pre, (pre, post)                                      # 新 DOM 第一帧就在原处
    assert P.js("() => MUSIC._AMB.st.get('card-dragon').ph") == st0["ph"]
    seq = _track(P, "#card-dragon .glow", 120, move=(340, 330))
    assert _maxstep([pre] + seq) <= MAXSTEP, seq[:6]
    P.close()


def test_glow_drift_stop_playing_no_jump(env):
    """M3：正在播放的卡（光斑归进度 / --beat）停下后，漂移从原位缓起，不跳到全局时钟算出的位置。"""
    P = manual(env, "full")
    P.js("() => { playing = 'lobby'; markActive(); }")
    for i in range(5):
        P.p.mouse.move(300 + i * 3, 320)
        P.adv(1000)
    assert P.js("() => document.querySelector('#card-lobby .glow').style.translate") == ""
    P.js("() => { playing = null; markActive(); }")
    seq = _track(P, "#card-lobby .glow", 150, move=(330, 320))
    assert _maxstep(seq) <= MAXSTEP, seq[:6]
    assert seq[-1] != (0.0, 0.0)
    P.close()


@pytest.mark.parametrize("how", ["play", "disable"])
def test_glow_drift_residual_eases_back_when_card_leaves_drift(env, how):
    """review 建议 1：漂到一半的卡开始播放 / 被停用 → 残留偏移在 --d-hero 内平滑回到原位（不和进度写的 transform 叠着留下来），
    之后共享时钟退订；不需要再有输入。"""
    P = manual(env, "full")
    P.p.mouse.move(200, 300)
    P.adv(2000)
    assert _xy(P.js("() => document.querySelector('#card-dragon .glow').style.translate")) != (0.0, 0.0)
    P.adv(3200)                                                          # 先空闲下来：时钟已退订，光斑停在半路
    assert P.js(AMB)[1] == 0
    if how == "play":
        P.js("() => { playing = 'dragon'; markActive(); }")
    else:
        P.js("() => document.querySelector('#card-dragon').classList.add('off')")
    P.p.wait_for_function("() => MO.activeCount() === 1")              # 状态变化自己会起回位
    hero = P.js("() => MO.D.hero")
    seq = _track(P, "#card-dragon .glow", hero // 16 + 4)
    assert _maxstep(seq) <= MAXSTEP, seq[:6]
    assert P.js("() => document.querySelector('#card-dragon .glow').style.translate") == ""
    P.adv(100)
    assert P.js(AMB)[1] == 0
    others = [v for v in P.js(POS)]
    assert sum(1 for v in others if v) >= 5                              # 别的卡不受影响，停在原处
    P.close()


def test_glow_drift_recovers_after_frame_error(env):
    """review 建议 4：帧回调抛错 → 共享时钟删掉任务，AMB.sub 也清掉；下一次输入能重新订阅、接着漂。"""
    P = manual(env, "full")
    P.p.mouse.move(200, 300)
    P.adv(500)
    assert P.js(AMB)[1] == 1
    P.js("() => { const c = document.querySelector('#card-dragon'); window.__orig = c.closest; c.closest = () => { throw new Error('boom'); }; }")
    P.adv(32)
    assert P.js(AMB)[1] == 0 and P.js("() => MUSIC._AMB.sub") is None
    P.js("() => { const c = document.querySelector('#card-dragon'); delete c.closest; }")
    a = P.js(POS)
    P.p.mouse.move(220, 300)
    P.adv(500)
    assert P.js(AMB)[1] == 1 and P.js(POS) != a
    P.close()


# ================= 3. 图鉴 / 成就网格左右对称 =================
SYM = """(sel) => { const sc = document.querySelector(sel.scroll), pr = sc.getBoundingClientRect();
  const cs = [...document.querySelectorAll(sel.card)].filter(c => c.getClientRects().length).map(c => c.getBoundingClientRect());
  return {l: Math.min(...cs.map(r => r.left)) - pr.left, r: pr.right - Math.max(...cs.map(r => r.right)), sb: sc.offsetWidth - sc.clientWidth, pw: pr.width}; }"""


@pytest.mark.parametrize("w", [1920, 1280, 960])
def test_codex_grid_symmetric(env, w):
    P = C.page(env, C.Codex([("16.24", "16.24", C.make_items(300, no_icon_every=9))]), w=w, h=900 if w > 1000 else 680)
    C.open_codex(P)
    m = P.js(SYM, {"scroll": ".cx-scroll", "card": ".cx-card[data-i]"})
    assert m["sb"] > 0                                                   # 常规滚动条（WebView2 同款）占宽，也要对称
    cols = P.js("() => CODEX.state.cols")
    assert 30 <= m["l"] <= 30 + cols / 2 and abs(m["r"] - m["l"]) <= 1, m    # 列宽取整的余数（< 列数）两边平分
    assert P.js("() => CODEX.state.cols") == int((m["pw"] - 48) // 168)
    P.close()


@pytest.mark.parametrize("w", [1920, 1280, 960])
def test_achievement_grid_symmetric(env, w):
    P = C.page(env, C.Codex([]), w=w, h=900 if w > 1000 else 680)
    P.js("() => SW.open({})")
    P.p.wait_for_function("() => SW.tti > 0 && document.querySelector('.sw-card[data-i]')")
    m = P.js(SYM, {"scroll": ".sw-scroll", "card": ".sw-grid .sw-card[data-i]"})
    n = P.js("() => document.querySelectorAll('.sw-grid .sw-card[data-i]').length")
    cols = P.js("() => SW.state.cols")
    assert cols == int((m["pw"] - 48) // 168)
    if n >= cols:                                                        # 至少满一行才谈右边
        assert 30 <= m["l"] <= 30 + cols / 2 and abs(m["r"] - m["l"]) <= 1, m
    P.close()


# ================= 4. 未解锁图标：不靠 SVG 滤镜 =================
def _sat(png, box):
    from PIL import Image
    im = Image.open(io.BytesIO(png)).convert("RGB").crop(box)
    return max(max(p) - min(p) for p in im.getdata())


@pytest.mark.parametrize("theme", THEMES)
def test_locked_icon_stays_grey_and_faded_without_svg_filters(env, theme):
    """拿掉页面里所有 <filter>、所有 CSS filter 之后，未解锁图标仍是去色 + .45（等同 WKWebView 滤镜不生效）；像素和拿掉之前一样。"""
    P = C.page(env, C.Codex([("16.24", "16.24", C.make_items(60))]), w=1280, h=800, theme=theme)
    C.open_codex(P)
    P.p.click(".cx-rar .t-silver")
    P.p.wait_for_function("() => CODEX.state.rarity === 'silver' && !CODEX.state.pend && document.querySelector('.cx-card.lock .bdg-img.lock')")
    P.p.wait_for_timeout(300)
    box = P.js("""() => { const c = document.querySelector('.cx-card.lock .bdg-img.lock'), r = c.getBoundingClientRect();
                         return [r.left + r.width * .3, r.top + r.height * .3, r.left + r.width * .7, r.top + r.height * .7].map(Math.round); }""")
    assert P.js("() => document.querySelector('.cx-card.lock .bdg-img.lock').getAttribute('opacity')") == ".45"
    before = P.p.screenshot()
    P.js("() => { document.querySelectorAll('filter').forEach(f => f.remove()); const s = document.createElement('style'); s.textContent = '*{filter:none!important}'; document.head.append(s); }")
    P.p.wait_for_timeout(100)
    after = P.p.screenshot()
    # 同一张图标原色画出来对照：未解锁的彩度只剩粉笔色调那一点（格温的 --chalk 本身偏蓝）
    P.js("""() => { const h = document.querySelector('.cx-card.lock .bdg-img.lock rect').getAttribute('mask').slice(5, -1);
        const src = document.getElementById(h).querySelector('image').getAttribute('href'), i = new Image(); i.src = src; i.id = 'refimg';
        i.style.cssText = 'position:fixed;left:0;top:0;width:80px;height:80px;z-index:99999'; document.body.append(i); return i.decode(); }""")
    ref = _sat(P.p.screenshot(), (25, 25, 55, 55))
    assert ref > 120 and _sat(after, box) < ref * .4, (ref, _sat(after, box))
    from PIL import Image, ImageChops
    d = ImageChops.difference(Image.open(io.BytesIO(before)).convert("RGB").crop(box), Image.open(io.BytesIO(after)).convert("RGB").crop(box))
    assert max(max(px) for px in d.getdata()) == 0                       # 本来就不依赖滤镜
    P.close()


# ================= 5. 粉笔字：只给子集全覆盖的文字 =================
CHARS = set(open(os.path.join(E.UI, "assets", "fonts", "wenkai-subset.chars.txt"), encoding="utf-8").read())
CHALKED = """() => [...document.querySelectorAll('#sw *')].filter(e => e.getClientRects().length && /^"?Seamstress Chalk/.test(getComputedStyle(e).fontFamily))
  .map(e => [...e.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join('')).filter(Boolean)"""


@pytest.mark.parametrize("lang", ["zh", "en", "es", "ja", "ko"])
def test_chalk_font_only_on_fully_covered_text(env, lang):
    P = C.page(env, C.Codex([]), w=1280, h=800, lang=lang)
    P.js("() => SW.open({})")
    P.p.wait_for_function("() => SW.tti > 0")
    P.p.wait_for_timeout(200)
    texts = P.js(CHALKED)
    C.open_codex(P)
    texts += P.js(CHALKED)
    for s in texts:
        miss = {c for c in s if c not in CHARS and not c.isspace()}
        assert not miss, (lang, s, miss)                                 # 不会一句话里一半粉笔字一半黑体
    P.close()


def test_chalk_font_rules_in_source():
    src = {f: open(os.path.join(E.UI, f), encoding="utf-8").read() for f in ("stitchwork.js", "codex.js")}
    import re
    for f, s in src.items():
        for sel in re.findall(r"\n(\.[\w .-]+)\{[^}]*--chalk-font", s):
            assert sel.strip() in (".sw-sealtxt",), (f, sel)             # 只剩短批注「封口 · 再解锁 N 个」
    i18n = open(os.path.join(E.UI, "i18n.js"), encoding="utf-8").read()
    for m in re.finditer(r"\bchalk_sealed\s*:\s*'([^']*)'", i18n):
        assert not {c for c in m.group(1).replace("{n}", "") if c not in CHARS and not c.isspace()}, m.group(1)


# ================= 6. 墨白 40px：银 = 亮外缘的圆，金 = 深外缘的六边形 =================
RIM = """(size) => { const d = document.createElement('div'); d.id = 'rimprobe'; document.body.append(d);
  d.innerHTML = ['silver', 'gold'].map(r => BADGE.svg({rarity: r, state: 'unlocked', size, family: 'kiwi_aug'})).join('');
  const out = [...d.querySelectorAll('.bdg-metal > path')].map(p => getComputedStyle(p).stroke); d.remove(); return out; }"""
COL = "(v) => { const e = document.createElement('i'); e.style.color = `var(${v})`; document.body.append(e); const c = getComputedStyle(e).color; e.remove(); return c; }"


@pytest.mark.parametrize("theme", THEMES)
def test_ink_small_silver_rim_is_bright(env, theme):
    P = music(env, w=1280, h=800, theme=theme)
    small, big = P.js(RIM, 40), P.js(RIM, 64)
    hi, lo, glo = P.js(COL, "--metal-silver-hi"), P.js(COL, "--silver-lo"), P.js(COL, "--metal-gold-lo")
    assert small[0] == (hi if theme == "ink" else lo), (theme, small, hi, lo)   # 只改墨白 ≤ 40px
    assert small[1] == glo and big == [lo, glo]                                  # 金外缘、≥ 41px 不变
    if theme == "ink":
        assert hi != glo
    P.close()
