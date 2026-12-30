"""配乐背景形态（bgforms.js）+ 音浪风格（music.js waveStyled）+ 设置 › 常规两行方块（方案 George 2026-12-21 确认；PM 评估 6 条）。"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_refresh_music as M  # noqa: E402
import test_shell as TS  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")
env = M.env

# 在离屏画布上调 BGF.draw，返回 {rows: 有像素的行范围, n: 有像素的点数, morph}
DRAW = """([w, h, t, a]) => {
  const c = document.createElement('canvas'); c.width = w; c.height = h; const x = c.getContext('2d');
  const m = BGF.draw(x, w, h, t, Object.assign({energy: .5, pulse: .6, accent: '#E8C77A', bpm: 96, bar: 0, downbeat: false, live: false}, a), 1);
  const d = x.getImageData(0, 0, w, h).data; let lo = h, hi = -1, n = 0;
  for (let y = 0; y < h; y++) for (let i = 0; i < w; i++) if (d[(y * w + i) * 4 + 3] > 8) { n++; if (y < lo) lo = y; if (y > hi) hi = y; }
  return {lo, hi, n, morph: m};
}"""


def page(env, **kw):
    P = M.open_page(env, state=M.playing_state(), **kw)
    P.js("() => { window.__flowHold = true; }")          # 停掉 index.html 的 rAF，由测试自己调 BGF.draw
    # 也停掉轮询对 MUSIC 状态的改写：index.html 每 250ms 轮询一次，回包（桩里 pos=40、未暂停）经 MUSIC.onState 覆盖测试刚设的
    # MUSIC._S（pos / dur / at / paused）并重画音浪。12-28 CI 上两种偶发红都是它：
    #   test_no_rotation_near_song_edges[190]：reset_rot 设好 pos=190（结尾 15 秒内不许换形态），轮询把 pos 改回 40 → 换成了别的形态；
    #   test_paused_every_style_is_calm：设好暂停画了平静短针，轮询把 paused 改回 false 并重画 → 音浪高度超过 40%。
    # 机器忙时测试两步之间更容易夹进一次轮询。同 test_c_motion 的 OWN：入口换成空函数，测试自己设状态
    P.js("() => { if (!window.__os) { window.__os = MUSIC.onState; MUSIC.onState = () => {}; } }")
    return P


# ---------------- 设置值 ----------------
def test_config_clean_values():
    from seamstress import config as C
    assert C._clean_general("bg_form", "ripple") == "ripple"
    assert C._clean_general("bg_form", "spool") == "auto" and C._clean_general("bg_form", None) == "auto"
    assert C._clean_general("wave_style", "cross") == "cross"
    assert C._clean_general("wave_style", 3) == "auto"          # round9 PR-4：新默认 auto（跟外观走；经典 = bars，样子和以前一样）
    assert C._clean_general("wave_style", "auto") == "auto"
    assert {"bg_form", "wave_style"} <= set(C.SETTINGS_GENERAL_KEYS)


# ---------------- 颜色：不再有写死的六色 PALETTE、不用 --gwen ----------------
def test_no_hardcoded_palette_and_no_gwen():
    root = os.path.join(os.path.dirname(__file__), "..", "..", "seamstress", "ui")
    src = open(os.path.join(root, "index.html"), encoding="utf-8").read()
    assert "const PALETTE" not in src and "'#B26BFF', '#FF4D8D'" not in src
    bg = open(os.path.join(root, "bgforms.js"), encoding="utf-8").read()
    assert "--gwen" not in bg.split("'use strict'")[1]      # 头注释里提到它"不用"，代码里一次都不读


# ---------------- 三段式变形：每一帧要么是某个形态，要么都在同一条平线上 ----------------
@pytest.mark.parametrize("pair", [("ripple", "wrap"), ("wrap", "ripple"), ("flow", "ripple")])
def test_morph_middle_is_one_flat_line(env, pair):
    P = page(env)
    W, H = 600, 300
    for r in (.45, .5, .55):
        P.js(f"() => BGF._at('{pair[0]}', '{pair[1]}', {r})")
        o = P.js(DRAW, [W, H, 5, {}])
        assert o["n"] > 200 and o["hi"] - o["lo"] <= 6, (r, o)       # 平线：线宽 + 抗锯齿以内
    # 两端：r=0 就是旧形态、r=1 就是新形态（逐像素和直接画那个形态一样）
    for r, form in ((0, pair[0]), (1, pair[1])):
        P.js(f"() => BGF._at('{pair[0]}', '{pair[1]}', {r})")
        a = P.js("([w, h]) => { const c = document.createElement('canvas'); c.width = w; c.height = h; BGF.draw(c.getContext('2d'), w, h, 5, {energy: .5, pulse: .6, accent: '#E8C77A', bpm: 96, bar: 0, downbeat: false, live: false}, 1); return c.toDataURL(); }", [W, H])
        P.js(f"() => BGF._at(null, '{form}', null)")
        b = P.js("([w, h]) => { const c = document.createElement('canvas'); c.width = w; c.height = h; BGF.draw(c.getContext('2d'), w, h, 5, {energy: .5, pulse: .6, accent: '#E8C77A', bpm: 96, bar: 0, downbeat: false, live: false}, 1); return c.toDataURL(); }", [W, H])
        assert a == b, (r, form)
    assert not P.errs


def test_squash_phase_never_leaves_the_band(env):
    """压平段（0–40%）：所有点在旧形态的 y 和中线之间，不会飞出画面或打结到别处。"""
    P = page(env)
    P.js("() => BGF._at(null, 'wrap', null)")
    full = P.js(DRAW, [600, 300, 5, {}])
    assert full["lo"] > 10 and full["hi"] < 290, full          # 缠线在画面中间：上下边界有意义
    for r in (.1, .2, .3):
        P.js(f"() => BGF._at('wrap', 'flow', {r})")
        o = P.js(DRAW, [600, 300, 5, {}])
        assert o["lo"] >= full["lo"] - 2 and o["hi"] <= full["hi"] + 2, (r, o, full)


# ---------------- 轮换规则 ----------------
ROT = """([t, a]) => { const c = document.createElement('canvas'); c.width = 200; c.height = 100;
  return BGF.draw(c.getContext('2d'), 200, 100, t, Object.assign({energy: .5, pulse: .5, accent: '#E8C77A', bpm: 96, bar: 0, downbeat: false, live: true}, a), 1); }"""


def reset_rot(P, track="Song 0", pos=60, dur=200):
    P.js(f"""() => {{ SET.general.bg_form = 'auto'; const S = MUSIC._S; S.track = '{track}'; S.pos = {pos}; S.dur = {dur}; S.at = performance.now();
                     Object.assign(BGF._B, {{from: null, queue: null, fixR: null, pick: '', track: null, lastT: NaN}}); }}""")


def test_song_change_morphs_but_bars_need_64_and_90s(env):
    P = page(env)
    reset_rot(P)
    P.js(ROT, [0, {"bar": 0}])                                # 第一首：直接定形，不演变形
    assert not P.js("() => BGF.morphing()")
    f0 = P.js("() => BGF.form()")
    P.js(ROT, [10, {"bar": 63, "downbeat": True}])            # 不到 64 小节
    P.js(ROT, [95, {"bar": 63, "downbeat": True}])
    assert P.js("() => BGF.form()") == f0
    P.js(ROT, [50, {"bar": 64, "downbeat": True}])            # 64 小节但不到 90 秒（时钟倒退被夹住也不该换）
    assert P.js("() => BGF.form()") == f0
    P.js(ROT, [100, {"bar": 64, "downbeat": False}])          # 不在小节第一拍
    assert P.js("() => BGF.form()") == f0
    P.js(ROT, [101, {"bar": 65, "downbeat": True}])           # 64 小节 + 90 秒 + 第一拍 → 换
    assert P.js("() => BGF.morphing()") and P.js("() => BGF.form()") != f0
    P.js(ROT, [103, {"bar": 66}])                             # 900ms 后变完
    assert not P.js("() => BGF.morphing()")
    P.js("() => { MUSIC._S.track = 'Song 1'; }")              # 换歌 → 马上变
    P.js(ROT, [104, {"bar": 66}])
    assert P.js("() => BGF.morphing()")


@pytest.mark.parametrize("pos", [5, 190])
def test_no_rotation_near_song_edges(env, pos):
    P = page(env)
    reset_rot(P, pos=pos)
    P.js(ROT, [0, {"bar": 0}])
    f0 = P.js("() => BGF.form()")
    P.js(ROT, [200, {"bar": 100, "downbeat": True}])
    assert P.js("() => BGF.form()") == f0 and not P.js("() => BGF.morphing()")


@pytest.mark.parametrize("motion", ["lite", "off"])
def test_no_rotation_outside_full(env, motion):
    P = page(env, motion=motion)
    reset_rot(P)
    P.js(ROT, [0, {"bar": 0}])
    f0 = P.js("() => BGF.form()")
    P.js(ROT, [200, {"bar": 100, "downbeat": True}])
    P.js("() => { MUSIC._S.track = 'Song 9'; }")
    P.js(ROT, [201, {"bar": 101}])
    assert P.js("() => BGF.form()") == f0 and not P.js("() => BGF.morphing()")


def test_fixed_setting_and_queue_mid_morph(env):
    P = page(env)
    reset_rot(P)
    P.js("() => { SET.general.bg_form = 'flow'; }")
    P.js(ROT, [0, {}])
    P.js("() => { BGF._B.form = 'flow'; BGF._B.from = null; BGF._B.queue = null; SET.general.bg_form = 'ripple'; }")
    P.js(ROT, [1, {}])
    assert P.js("() => BGF.morphing()") and P.js("() => BGF.form()") == "ripple"
    P.js("() => { SET.general.bg_form = 'wrap'; }")          # 变形途中又换：排队，不从半路跳
    P.js(ROT, [1.3, {}])
    assert P.js("() => BGF._B.from") == "flow" and P.js("() => BGF._B.queue") == "wrap"
    P.js(ROT, [2.0, {}])                                      # 第一段变完 → 接着变到 wrap
    assert P.js("() => BGF.form()") == "wrap" and P.js("() => BGF._B.from") == "ripple"


def test_bad_setting_falls_back_to_auto(env):
    P = page(env)
    reset_rot(P)
    P.js("() => { SET.general.bg_form = 'nope'; }")
    P.js(ROT, [0, {}])
    assert P.js("() => BGF._B.pick") == "auto"


# ---------------- 音浪四种风格 ----------------
def wave_png(P, style, paused=False):
    return P.js(f"""() => {{ SET.general.wave_style = '{style}'; MUSIC._S.paused = {str(paused).lower()};
      MUSIC.tick(performance.now(), {{energy: .7, pulse: .8, accent: '#E8C77A', once: {str(paused).lower()}}});
      MUSIC.waveRestyle(); return document.getElementById('ms-wave').toDataURL(); }}""")


def test_four_wave_styles_draw_differently(env):
    P = page(env)
    P.p.wait_for_function("() => document.getElementById('ms-wave') && document.getElementById('ms-wave').width > 0")
    pngs = {s: wave_png(P, s) for s in ("bars", "line", "cross", "matte")}
    assert len(set(pngs.values())) == 4
    blank = P.js("() => { const c = document.getElementById('ms-wave'); const b = document.createElement('canvas'); b.width = c.width; b.height = c.height; return b.toDataURL(); }")
    assert blank not in pngs.values()
    assert not P.errs


@pytest.mark.parametrize("style", ["bars", "line", "cross", "matte"])
def test_paused_every_style_is_calm(env, style):
    """暂停 = 一排平静短针（PR A）：每种风格的画都收在中线附近（高度 ≤ 画布的 40%）。"""
    P = page(env)
    P.p.wait_for_function("() => document.getElementById('ms-wave') && document.getElementById('ms-wave').width > 0")
    wave_png(P, style, paused=True)
    span = P.js("""() => { const c = document.getElementById('ms-wave'), x = c.getContext('2d'), d = x.getImageData(0, 0, c.width, c.height).data;
      let lo = c.height, hi = -1; const nx = Math.round((MUSIC._S.k || 0) * c.width);
      for (let y = 0; y < c.height; y++) for (let i = 0; i < c.width; i++) { if (Math.abs(i - nx) < 20) continue; if (d[(y * c.width + i) * 4 + 3] > 20) { lo = Math.min(lo, y); hi = Math.max(hi, y); } }
      return [lo, hi, c.height]; }""")
    assert span[1] >= span[0] and (span[1] - span[0]) <= span[2] * .4, span


# ---------------- 设置 › 常规 ----------------
def test_settings_tiles_save_and_lock(env):
    P = page(env)
    TS.open_sec(P, "general")
    assert P.js("() => document.querySelectorAll('#setbody .vtiles').length") == 2
    assert P.js("() => [...document.querySelectorAll('#setbody .vtiles')[0].querySelectorAll('.vtile')].map(b => b.dataset.v)") == ["auto", "flow", "ripple", "wrap"]
    assert P.js("() => [...document.querySelectorAll('#setbody .vtiles')[1].querySelectorAll('.vtile')].map(b => b.dataset.v)") == ["auto", "bars", "line", "cross", "matte"]
    assert P.js("() => document.querySelector('#setbody .vtile[data-v=auto]').getAttribute('aria-checked')") == "true"
    P.p.click("#setbody .vtile[data-v=ripple]")
    P.p.click("#setbody .vtile[data-v=cross]")
    deadline = 30
    while deadline and not {"bg_form", "wave_style"} <= {a.get("path", "").split(".")[-1] for n, a in P.calls if n == "settings_patch"}:
        P.p.wait_for_timeout(100); deadline -= 1
    saved = {a["path"].split(".")[-1]: a["value"] for n, a in P.calls if n == "settings_patch"}
    assert saved.get("bg_form") == "ripple" and saved.get("wave_style") == "cross", saved
    assert P.js("() => visPref('bg_form')") == "ripple"      # 立刻生效，不等保存回来
    assert P.js("() => document.querySelector('#setbody .vtile[data-v=ripple]').getAttribute('aria-checked')") == "true"
    assert P.js("() => [...document.querySelectorAll('#setbody .vlock')].every(n => n.hidden)")   # 完整档：没有锁定说明
    assert not P.errs


def test_settings_lock_note_when_off(env):
    P = page(env, motion="off")
    TS.open_sec(P, "general")
    notes = P.js("() => [...document.querySelectorAll('#setbody .vlock')].map(n => n.hidden ? '' : n.textContent)")
    assert all(notes), notes


def test_tile_preview_only_runs_while_hovered(env):
    P = page(env)
    TS.open_sec(P, "general")
    P.p.wait_for_timeout(200)
    n0 = P.js("() => MO.activeCount()")
    P.p.hover("#setbody .vtile[data-v=wrap]")
    P.p.wait_for_timeout(150)
    assert P.js("() => MO.activeCount()") == n0 + 1
    P.p.mouse.move(5, 5)
    P.p.wait_for_timeout(150)
    assert P.js("() => MO.activeCount()") == n0


def test_light_theme_uses_normal_blending(env):
    P = page(env)
    P.js("() => { THEME.apply('ink'); BGF._at(null, 'flow', null); }")
    P.js(DRAW, [400, 200, 5, {}])
    assert P.js("() => BGF._B.col.light") is False
    P.js("() => THEME.apply('blue-white')")                    # 不手动清缓存：按主题自动失效
    o = P.js(DRAW, [400, 200, 5, {}])
    assert o["n"] > 100 and P.js("() => BGF._B.col.light") is True


def test_wave_colors_follow_theme(env):
    P = page(env)
    P.p.wait_for_function("() => document.getElementById('ms-wave') && document.getElementById('ms-wave').width > 0")
    P.js("() => THEME.apply('ink')"); wave_png(P, "matte")
    a = P.js("() => [MUSIC._WV.col.light, MUSIC._WV.col.silver]")
    P.js("() => THEME.apply('blue-white')"); wave_png(P, "matte")
    b = P.js("() => [MUSIC._WV.col.light, MUSIC._WV.col.silver]")
    assert a[0] is False and b[0] is True and a[1] != b[1], (a, b)


def test_fixed_form_applies_when_time_is_frozen(env):
    """关闭档 / 系统减弱动态：时间不走，固定形态也要直接生效（reviewer #1），变到一半的直接落到终点（#5）。"""
    P = page(env, motion="off")
    P.js("() => { SET.general.bg_form = 'ripple'; Object.assign(BGF._B, {form: 'flow', from: null, queue: null, fixR: null}); }")
    P.js(DRAW, [300, 150, 5, {"live": False}])
    assert P.js("() => [BGF.form(), BGF.morphing()]") == ["ripple", False]
    P.js("() => { Object.assign(BGF._B, {form: 'wrap', from: 'flow', m0: 0, mDur: .9, queue: null, fixR: null}); SET.general.bg_form = 'wrap'; }")
    P.js(DRAW, [300, 150, .3, {"live": False}])
    assert P.js("() => [BGF.form(), BGF.morphing()]") == ["wrap", False]


def test_queued_change_starts_from_squash_without_flash(env):
    """排队的变形接上的那一帧 = 压平段开头（新旧形态里的"旧"），不先画一帧排队目标的终态（reviewer #2）。"""
    P = page(env)
    reset_rot(P)
    P.js("() => { SET.general.bg_form = 'ripple'; Object.assign(BGF._B, {form: 'ripple', from: 'flow', m0: 0, mDur: .9, queue: 'wrap', fixR: null, lastT: 0}); }")
    got = P.js("""() => { SET.general.bg_form = 'wrap'; const c = document.createElement('canvas'); c.width = 300; c.height = 150;
      BGF.draw(c.getContext('2d'), 300, 150, 1.0, {energy: .5, pulse: .6, accent: '#E8C77A', bpm: 96, bar: 0, downbeat: false, live: true}, 1); return c.toDataURL(); }""")
    assert P.js("() => [BGF._B.from, BGF.form()]") == ["ripple", "wrap"]
    want = P.js("""() => { SET.general.bg_form = 'auto'; Object.assign(BGF._B, {form: 'ripple', from: null, queue: null, fixR: null}); const c = document.createElement('canvas'); c.width = 300; c.height = 150;
      BGF.draw(c.getContext('2d'), 300, 150, 1.0, {energy: .5, pulse: .6, accent: '#E8C77A', bpm: 96, bar: 0, downbeat: false, live: false}, 1); return c.toDataURL(); }""")
    assert got == want


def test_theme_change_repaints_while_still(env):
    """暂停 / 静止时换主题：没有下一帧，THEME.apply 自己补画音浪（reviewer 第二轮 #1）。"""
    P = page(env)
    P.p.wait_for_function("() => document.getElementById('ms-wave') && document.getElementById('ms-wave').width > 0")
    P.js("() => THEME.apply('ink', {instant: true})")
    a = wave_png(P, "matte", paused=True)
    b = P.js("() => { THEME.apply('blue-white', {instant: true}); return document.getElementById('ms-wave').toDataURL(); }")
    assert a != b
